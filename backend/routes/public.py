"""Authentication and customer verification APIs."""
import math
import time
from collections import defaultdict, deque

from flask import Blueprint, current_app, jsonify

from .. import analytics, auth, verification
from ..db import audit, now, transaction
from ..util import ApiError, body, client_ip, email, get_db, new_password, text

bp = Blueprint("public", __name__, url_prefix="/api")


def _rate_limit(limit):
    hits = current_app.extensions.setdefault("tc_hits", defaultdict(deque))[client_ip()]
    cutoff = time.monotonic() - 60
    while hits and hits[0] < cutoff:
        hits.popleft()
    if len(hits) >= limit:
        raise ApiError("Too many requests. Please wait a minute.", 429)
    hits.append(time.monotonic())


@bp.post("/auth/login")
def login():
    data = body()
    portal = data.get("portal")
    if portal not in ("admin", "manufacturer", "customer"):
        raise ApiError("Unknown portal.")
    password = data.get("password")
    if not isinstance(password, str) or not 1 <= len(password) <= 128:
        raise ApiError("Password is required.")
    return jsonify(auth.login(email(data), password, portal))


@bp.post("/auth/register")
def register():
    """Customers are active at once; manufacturers wait for admin approval. Admins cannot self-register."""
    _rate_limit(30)
    data = body()
    role = data.get("role")
    if role not in ("customer", "manufacturer"):
        raise ApiError("Role must be customer or manufacturer.")
    name, mail, password = text(data, "name", "Name", 2, 80), email(data), new_password(data)
    if role == "manufacturer":
        company = text(data, "company_name", "Company name", 2, 100)
        licence = text(data, "license_no", "Licence number", 4, 40).upper()
        city = text(data, "city", "City", 2, 60)
    conn = get_db()
    with transaction(conn):
        if conn.execute("SELECT 1 FROM users WHERE email=?", (mail,)).fetchone():
            raise ApiError("That email is already registered.", 409)
        if role == "manufacturer" and conn.execute(
                "SELECT 1 FROM manufacturers WHERE lower(company_name)=lower(?) OR license_no=?",
                (company, licence)).fetchone():
            raise ApiError("That company name or licence number is already registered.", 409)
        uid = conn.execute("INSERT INTO users (name,email,password_hash,role,created_at) VALUES (?,?,?,?,?)",
                           (name, mail, auth.hash_password(password), role, now())).lastrowid
        if role == "manufacturer":
            n = conn.execute("SELECT COUNT(*) FROM manufacturers").fetchone()[0] + 1
            conn.execute("INSERT INTO manufacturers (user_id,company_name,license_no,city,ref_code) VALUES (?,?,?,?,?)",
                         (uid, company, licence, city, f"MFR{n:03d}"))
        audit(conn, "REGISTERED", role, actor=mail, ip=client_ip())
    return jsonify(message="Registration submitted for admin approval." if role == "manufacturer"
                   else "Account created. You can log in now."), 201


@bp.post("/auth/logout")
def logout():
    user = auth.current_user()
    conn = get_db()
    with transaction(conn):  # invalidates every token issued to this account
        conn.execute("UPDATE users SET token_version=token_version+1 WHERE id=?", (user["id"],))
        audit(conn, "LOGOUT", "", user=user, ip=client_ip())
    return jsonify(message="Logged out.")


def _coordinate(data, key, limit):
    value = data.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or abs(value) > limit:
        raise ApiError(f"Invalid {key}.")
    return round(float(value), 2)  # about 1 km: enough for hotspots, kinder to privacy


@bp.post("/verify")
def verify():
    cfg = current_app.config["TC"]
    _rate_limit(cfg.VERIFY_PER_MINUTE)
    data = body()
    value = text(data, "value", "QR token or code", 3, 1200)
    location = {"city": text(data, "city", "City", 2, 60, required=False).title() or None,
                "latitude": _coordinate(data, "latitude", 90), "longitude": _coordinate(data, "longitude", 180)}
    user = auth.current_user(optional=True)
    return jsonify(verification.verify(
        get_db(), current_app.extensions["ledger"], current_app.extensions["signer"], value,
        cfg.DUPLICATE_THRESHOLD, user=user if user and user["role"] == "customer" else None,
        ip=client_ip(), location=location))


@bp.get("/my/scans")
@auth.require_role("customer")
def my_scans():
    from flask import g
    return jsonify(analytics.scan_history(get_db(), user_id=g.user["id"]))


@bp.get("/status")
def status():
    ledger = current_app.extensions["ledger"]
    return jsonify(ledger_mode=ledger.mode, ledger_label=ledger.label)
