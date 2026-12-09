import sqlite3

import pytest

from backend.app import create_app
from backend.config import Config
from backend.db import connect
from database.seed import seed, tamper_name


@pytest.fixture()
def env(tmp_path):
    app = create_app(Config(tmp_path, LEDGER_MODE="local", DUPLICATE_THRESHOLD=1, VERIFY_PER_MINUTE=1000))
    samples = seed(app)
    return app, app.test_client(), samples


def login(client, email, password, portal):
    res = client.post("/api/auth/login", json={"email": email, "password": password, "portal": portal})
    assert res.status_code == 200, res.json
    return {"Authorization": "Bearer " + res.json["token"]}


def admin(c):
    return login(c, "admin@trustchain.demo", "Admin@Demo123", "admin")


def maker(c, name="medico"):
    return login(c, f"{name}@trustchain.demo", "Maker@Demo123", "manufacturer")


def verify(c, value):
    res = c.post("/api/verify", json={"value": value})
    assert res.status_code == 200, res.json
    return res.json


def db(app):
    return connect(app.config["TC"].DB_PATH)


def test_pages_load(env):
    _, c, _ = env
    for path in ["/", "/verify", "/result", "/account", "/manufacturer/login", "/manufacturer",
                 "/manufacturer/new-product", "/manufacturer/qr", "/admin/login", "/admin"]:
        assert c.get(path).status_code == 200, path


def test_verified_then_duplicate(env):
    _, c, s = env
    first = verify(c, s["1_genuine_scan_once.png"])
    assert first["status"] == "VERIFIED" and all(first["checks"].values())
    assert first["product"]["batch_no"] == "PCM-2610" and first["previous_scans"] == 0
    second = verify(c, s["1_genuine_scan_once.png"])
    assert second["status"] == "DUPLICATE" and second["total_scans"] == 2


def test_bad_inputs_are_never_genuine(env):
    _, c, s = env
    for key in ["4_tampered_database_record.png", "5_forged_signature.png", "6_phishing_link.png"]:
        r = verify(c, s[key])
        assert r["status"] == "TAMPERED" and r["product"] is None, key
    for value in ["PRD-DEMO1001", "TC-AAAA-BBBB-CCCC-DDDD", "TC1.a.b", "TC1.é.é"]:
        assert verify(c, value)["status"] == "TAMPERED", value


def test_forged_token_does_not_count_against_real_unit(env):
    _, c, s = env
    token = s["1_genuine_scan_once.png"]
    verify(c, token[:-8] + ("AAAAAAAA" if not token.endswith("AAAAAAAA") else "BBBBBBBB"))
    assert verify(c, token)["status"] == "VERIFIED"


def test_manual_code_works(env):
    app, c, s = env
    code = db(app).execute("SELECT manual_code FROM qr_tokens WHERE token=?", (s["2_spare_genuine.png"],)).fetchone()[0]
    assert verify(c, code.lower())["status"] == "VERIFIED"
    assert verify(c, s["2_spare_genuine.png"])["status"] == "DUPLICATE"


def test_database_edit_is_blocked_then_detected(env):
    app, c, s = env
    conn = db(app)
    token = s["7_for_live_tamper_test.png"]
    unit = conn.execute("SELECT unit_id FROM qr_tokens WHERE token=?", (token,)).fetchone()[0]
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE product_units SET sha256='0' WHERE id=?", (unit,))
    tamper_name(conn, unit)
    r = verify(c, token)
    assert r["status"] == "TAMPERED" and r["checks"]["signature"] and r["checks"]["hash"] is False


def test_rehashing_database_still_detected(env):
    """Attacker rewrites the data AND the stored hash: the ledger still disagrees."""
    from backend.products import UNIT_QUERY, payload_hash
    app, c, s = env
    conn = db(app)
    token = s["7_for_live_tamper_test.png"]
    unit = conn.execute("SELECT unit_id FROM qr_tokens WHERE token=?", (token,)).fetchone()[0]
    tamper_name(conn, unit)
    conn.execute("DROP TRIGGER protect_units")
    row = conn.execute(UNIT_QUERY + " WHERE u.id=?", (unit,)).fetchone()
    conn.execute("UPDATE product_units SET sha256=? WHERE id=?", (payload_hash(row), unit))
    assert verify(c, token)["status"] == "TAMPERED"


def test_ledger_edit_is_detected(env):
    app, c, s = env
    ledger = app.extensions["ledger"]
    conn = sqlite3.connect(ledger.path)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE blocks SET sha256='0' WHERE height=1")
    conn.execute("DROP TRIGGER no_update")
    conn.execute("UPDATE blocks SET sha256=? WHERE height=1", ("0" * 64,))
    conn.commit()
    assert ledger.verify_chain() == {"valid": False, "broken_at": 1, "blocks": ledger.verify_chain()["blocks"]}
    assert verify(c, s["1_genuine_scan_once.png"])["status"] == "TAMPERED"


def test_rbac(env):
    _, c, _ = env
    assert c.get("/api/admin/audit").status_code == 401
    assert c.get("/api/manufacturer/products").status_code == 401
    assert c.get("/api/admin/audit", headers=maker(c)).status_code == 403
    assert c.get("/api/manufacturer/products", headers=admin(c)).status_code == 403
    assert c.get("/api/admin/audit", headers={"Authorization": "Bearer junk"}).status_code == 401
    bad = c.post("/api/auth/register", json={"role": "admin", "name": "Eve", "email": "e@x.io", "password": "Passw0rd1"})
    assert bad.status_code == 400
    wrong_portal = c.post("/api/auth/login", json={"email": "medico@trustchain.demo", "password": "Maker@Demo123", "portal": "admin"})
    assert wrong_portal.status_code == 401


def test_manufacturer_isolation(env):
    _, c, _ = env
    a, b = maker(c, "medico"), maker(c, "voltedge")
    other_unit = c.get("/api/manufacturer/units", headers=b).json[0]["id"]
    other_batch = c.get("/api/manufacturer/batches", headers=b).json[0]
    for path in [f"/api/manufacturer/units/{other_unit}", f"/api/manufacturer/units/{other_unit}/qr.png",
                 f"/api/manufacturer/batches/{other_batch['id']}/qr.zip",
                 f"/api/manufacturer/units?batch_id={other_batch['id']}"]:
        assert c.get(path, headers=a).status_code == 404, path
    assert c.post(f"/api/manufacturer/batches/{other_batch['id']}/units", json={"quantity": 1}, headers=a).status_code == 404
    assert c.post("/api/manufacturer/batches", headers=a, json={
        "product_id": other_batch["product_id"], "batch_no": "X1", "mfg_date": "2026-01-01"}).status_code == 404
    names = {p["name"] for p in c.get("/api/manufacturer/products", headers=a).json}
    assert "65W USB-C Charger" not in names


def test_registration_to_verification(env):
    _, c, _ = env
    new = {"role": "manufacturer", "name": "Neha", "email": "neha@new.demo", "password": "Strong123",
           "company_name": "New Co", "license_no": "LIC-9999", "city": "Udupi"}
    assert c.post("/api/auth/register", json=new).status_code == 201
    creds = {"email": new["email"], "password": new["password"], "portal": "manufacturer"}
    assert c.post("/api/auth/login", json=creds).status_code == 403
    a = admin(c)
    mid = next(m["id"] for m in c.get("/api/admin/manufacturers", headers=a).json if m["company_name"] == "New Co")
    assert c.post(f"/api/admin/manufacturers/{mid}/review", json={"decision": "approved"}, headers=a).status_code == 200
    h = login(c, new["email"], new["password"], "manufacturer")
    pid = c.post("/api/manufacturer/products", json={"name": "Widget", "category": "Other"}, headers=h).json["id"]
    bid = c.post("/api/manufacturer/batches", json={"product_id": pid, "batch_no": "w1", "mfg_date": "2026-01-02"}, headers=h).json["id"]
    ids = c.post(f"/api/manufacturer/batches/{bid}/units", json={"quantity": 3}, headers=h).json["unit_ids"]
    details = [c.get(f"/api/manufacturer/units/{i}", headers=h).json for i in ids]
    assert len({d["token"] for d in details}) == len({d["sha256"] for d in details}) == 3
    assert c.get(f"/api/manufacturer/units/{ids[0]}/qr.png", headers=h).data.startswith(b"\x89PNG")
    assert c.get(f"/api/manufacturer/batches/{bid}/qr.zip", headers=h).data.startswith(b"PK")
    assert verify(c, details[0]["token"])["status"] == "VERIFIED"
    user = next(u for u in c.get("/api/admin/users", headers=a).json if u["email"] == new["email"])
    c.post(f"/api/admin/users/{user['id']}/disable", headers=a)
    assert c.get("/api/manufacturer/products", headers=h).status_code == 401


def test_validation(env):
    _, c, _ = env
    h = maker(c)
    for payload in [{}, {"name": "x", "category": "Other"}, {"name": "Good", "category": "Nope"}, {"name": 5, "category": "Other"}]:
        assert c.post("/api/manufacturer/products", json=payload, headers=h).status_code == 400, payload
    assert c.post("/api/verify", json={}).status_code == 400
    assert c.post("/api/verify", data="nope").status_code == 400
    assert c.post("/api/verify", json={"value": "abc", "latitude": 999}).status_code == 400
    bid = c.get("/api/manufacturer/batches", headers=h).json[0]["id"]
    for q in [0, 101, "5", True]:
        assert c.post(f"/api/manufacturer/batches/{bid}/units", json={"quantity": q}, headers=h).status_code == 400


def test_lockout_logout_and_audit(env):
    app, c, _ = env
    creds = {"email": "glowleaf@trustchain.demo", "password": "wrong", "portal": "manufacturer"}
    for _ in range(5):
        assert c.post("/api/auth/login", json=creds).status_code == 401
    assert c.post("/api/auth/login", json={**creds, "password": "Maker@Demo123"}).status_code == 429
    a = admin(c)
    assert len(c.get("/api/admin/failed-logins", headers=a).json) >= 6
    assert c.get("/api/admin/audit", headers=a).json["integrity"]["valid"]
    for path in ["overview", "products", "ledger", "alerts", "scans"]:
        assert c.get(f"/api/admin/{path}", headers=a).status_code == 200
    with pytest.raises(sqlite3.IntegrityError):
        db(app).execute("DELETE FROM audit_logs")
    assert c.post("/api/auth/logout", headers=a).status_code == 200
    assert c.get("/api/admin/audit", headers=a).status_code == 401
    stored = db(app).execute("SELECT password_hash FROM users LIMIT 1").fetchone()[0]
    assert stored.startswith("scrypt:")


def test_customer_history(env):
    _, c, s = env
    h = login(c, "customer@trustchain.demo", "Customer@Demo123", "customer")
    c.post("/api/verify", json={"value": s["4_tampered_database_record.png"]}, headers=h)
    rows = c.get("/api/my/scans", headers=h).json
    assert len(rows) == 1 and rows[0]["product"] is None
