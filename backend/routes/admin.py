"""Admin APIs."""
from flask import Blueprint, current_app, g, jsonify

from .. import analytics
from ..auth import require_role
from ..db import audit, now, transaction, verify_audit_chain
from ..util import ApiError, body, client_ip, get_db

bp = Blueprint("admin", __name__, url_prefix="/api/admin")


def _rows(sql, args=()):
    return jsonify([dict(r) for r in get_db().execute(sql, args)])


@bp.get("/overview")
@require_role("admin")
def overview():
    conn = get_db()
    data = analytics.summary(conn)
    one = lambda sql: conn.execute(sql).fetchone()[0]
    data["admin"] = {
        "pending": one("SELECT COUNT(*) FROM manufacturers WHERE status='pending'"),
        "manufacturers": one("SELECT COUNT(*) FROM manufacturers"),
        "open_alerts": one("SELECT COUNT(*) FROM alerts WHERE status='open'"),
        "failed_logins": one("SELECT COUNT(*) FROM audit_logs WHERE action='LOGIN_FAILED'"),
    }
    return jsonify(data)


@bp.get("/manufacturers")
@require_role("admin")
def manufacturers():
    return _rows("SELECT m.id, m.company_name, m.license_no, m.city, m.ref_code, m.status, u.name contact, u.email,"
                 " (SELECT COUNT(*) FROM products p WHERE p.manufacturer_id=m.id) products"
                 " FROM manufacturers m JOIN users u ON u.id=m.user_id ORDER BY m.status!='pending', m.id")


@bp.post("/manufacturers/<int:mid>/review")
@require_role("admin")
def review(mid):
    decision = body().get("decision")
    if decision not in ("approved", "rejected"):
        raise ApiError("Decision must be approved or rejected.")
    conn = get_db()
    with transaction(conn):
        m = conn.execute("SELECT * FROM manufacturers WHERE id=?", (mid,)).fetchone()
        if not m:
            raise ApiError("Manufacturer not found.", 404)
        conn.execute("UPDATE manufacturers SET status=?, reviewed_at=? WHERE id=?", (decision, now(), mid))
        audit(conn, f"MANUFACTURER_{decision.upper()}", m["company_name"], user=g.user, ip=client_ip())
    return jsonify(message=f"{m['company_name']} {decision}.")


@bp.get("/users")
@require_role("admin")
def users():
    return _rows("SELECT id, name, email, role, is_active, is_demo, created_at,"
                 " (locked_until IS NOT NULL AND locked_until > ?) locked FROM users ORDER BY id", (now(),))


@bp.post("/users/<int:uid>/<action>")
@require_role("admin")
def user_action(uid, action):
    if action not in ("enable", "disable", "unlock"):
        raise ApiError("Unknown action.", 404)
    if uid == g.user["id"] and action == "disable":
        raise ApiError("You cannot disable your own account.")
    conn = get_db()
    with transaction(conn):
        user = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if not user:
            raise ApiError("User not found.", 404)
        if action == "unlock":
            conn.execute("UPDATE users SET failed_logins=0, locked_until=NULL WHERE id=?", (uid,))
        else:  # bumping token_version ends existing sessions immediately
            conn.execute("UPDATE users SET is_active=?, token_version=token_version+1 WHERE id=?",
                         (int(action == "enable"), uid))
        audit(conn, f"USER_{action.upper()}", user["email"], user=g.user, ip=client_ip())
    return jsonify(message=f"{user['email']}: {action} done.")


@bp.get("/products")
@require_role("admin")
def products():
    return _rows("SELECT p.product_uid, p.name, p.category, m.company_name manufacturer,"
                 " COUNT(DISTINCT b.id) batches, COUNT(u.id) units FROM products p"
                 " JOIN manufacturers m ON m.id=p.manufacturer_id LEFT JOIN product_batches b ON b.product_id=p.id"
                 " LEFT JOIN product_units u ON u.batch_id=b.id GROUP BY p.id ORDER BY p.id DESC")


@bp.get("/ledger")
@require_role("admin")
def ledger():
    chain = current_app.extensions["ledger"]
    return jsonify(label=chain.label, mode=chain.mode, integrity=chain.verify_chain(), records=chain.recent())


@bp.get("/audit")
@require_role("admin")
def audit_log():
    conn = get_db()
    rows = conn.execute("SELECT id, created_at, actor, action, details, ip, entry_hash FROM audit_logs ORDER BY id DESC LIMIT 500")
    return jsonify(integrity=verify_audit_chain(conn), entries=[dict(r) for r in rows])


@bp.get("/failed-logins")
@require_role("admin")
def failed_logins():
    return _rows("SELECT created_at, actor, details, ip FROM audit_logs WHERE action='LOGIN_FAILED' ORDER BY id DESC LIMIT 200")


@bp.get("/alerts")
@require_role("admin")
def alerts():
    return _rows("SELECT a.id, a.type, a.message, a.occurrences, a.status, a.updated_at FROM alerts a"
                 " ORDER BY a.status!='open', a.updated_at DESC LIMIT 300")


@bp.post("/alerts/<int:alert_id>/resolve")
@require_role("admin")
def resolve(alert_id):
    conn = get_db()
    with transaction(conn):
        if not conn.execute("UPDATE alerts SET status='resolved', updated_at=? WHERE id=? AND status='open'",
                            (now(), alert_id)).rowcount:
            raise ApiError("Open alert not found.", 404)
        audit(conn, "ALERT_RESOLVED", f"alert {alert_id}", user=g.user, ip=client_ip())
    return jsonify(message="Alert marked resolved.")


@bp.get("/scans")
@require_role("admin")
def scans():
    return jsonify(analytics.scan_history(get_db()))
