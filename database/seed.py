"""Demonstration data, created through the real registration and verification code.

The sample scan history and registration dates are SYNTHETIC (backdated so charts have
something to show). Ledger timestamps are the real time of anchoring.
"""
from datetime import date, datetime, timedelta, timezone

from backend import qr, verification
from backend.auth import hash_password
from backend.db import audit, connect, transaction
from backend.products import create_units

ADMIN = ("Demo Admin", "admin@trustchain.demo", "Admin@Demo123")
MFR_PASSWORD = "Maker@Demo123"
CUSTOMER = ("Demo Customer", "customer@trustchain.demo", "Customer@Demo123")

# (contact, email, company, licence, city, status, products[(name, category, description, batch, units)])
MANUFACTURERS = [
    ("Asha Rao", "medico@trustchain.demo", "MediCure Labs (Demo)", "DEMO-DL-1001", "Mangaluru", "approved", [
        ("Paracetamol 500 mg Strip", "Medicines", "Strip of 15 tablets", "PCM-2610", 4),
        ("Vitamin D3 Capsules", "Medicines", "Bottle of 60 capsules", "VD3-2609", 3)]),
    ("Ravi Shenoy", "voltedge@trustchain.demo", "VoltEdge Electronics (Demo)", "DEMO-EL-2002", "Bengaluru", "approved", [
        ("65W USB-C Charger", "Electronics", "GaN fast charger", "CHG-A11", 4),
        ("Wireless Earbuds", "Electronics", "Bluetooth 5.3 with case", "EBD-B07", 3)]),
    ("Meera Nair", "glowleaf@trustchain.demo", "GlowLeaf Cosmetics (Demo)", "DEMO-CS-3003", "Kochi", "approved", [
        ("Aloe Face Serum", "Cosmetics", "30 ml serum", "SRM-0926", 3),
        ("Cold-Pressed Coconut Oil", "Food", "500 ml edible oil", "OIL-1026", 3)]),
    ("Karan Das", "freshfarm@trustchain.demo", "FreshFarm Foods (Demo)", "DEMO-FD-4004", "Mysuru", "pending", []),
]
CITIES = {"Mangaluru": (12.91, 74.86), "Bengaluru": (12.97, 77.59), "Mumbai": (19.08, 72.88),
          "Delhi": (28.61, 77.21), "Kochi": (9.93, 76.27), "Hyderabad": (17.39, 78.49)}


def stamp(days_ago, minutes=0):
    t = datetime.now(timezone.utc) - timedelta(days=days_ago) + timedelta(minutes=minutes)
    return min(t, datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")


def place(city):
    return {"city": city, "latitude": CITIES[city][0], "longitude": CITIES[city][1]}


def tamper_name(conn, unit_id, suffix=" (EXTRA STRENGTH)"):
    """Simulate an attacker with direct database access who bypasses the write-protection trigger."""
    product = conn.execute("SELECT p.id, p.name FROM products p JOIN product_batches b ON b.product_id=p.id"
                           " JOIN product_units u ON u.batch_id=b.id WHERE u.id=?", (unit_id,)).fetchone()
    trigger = conn.execute("SELECT sql FROM sqlite_master WHERE name='protect_products'").fetchone()[0]
    with transaction(conn):
        conn.execute("DROP TRIGGER protect_products")
        conn.execute("UPDATE products SET name=? WHERE id=?", (product["name"] + suffix, product["id"]))
        conn.execute(trigger)
    return product


def seed(app, out_dir=None):
    cfg, ledger, signer = app.config["TC"], app.extensions["ledger"], app.extensions["signer"]
    conn = connect(cfg.DB_PATH)
    if conn.execute("SELECT 1 FROM users").fetchone():
        raise SystemExit("Database already has data. Use: python init_db.py --reset")

    def add_user(name, email, password, role):
        return conn.execute("INSERT INTO users (name,email,password_hash,role,is_demo,created_at) VALUES (?,?,?,?,1,?)",
                            (name, email, hash_password(password), role, stamp(30))).lastrowid

    add_user(*ADMIN, "admin")
    add_user(*CUSTOMER, "customer")
    units = {}
    for n, (contact, email, company, licence, city, status, products) in enumerate(MANUFACTURERS, 1):
        uid = add_user(contact, email, MFR_PASSWORD, "manufacturer")
        mid = conn.execute("INSERT INTO manufacturers (user_id,company_name,license_no,city,ref_code,status) VALUES (?,?,?,?,?,?)",
                           (uid, company, licence, city, f"MFR{n:03d}", status)).lastrowid
        user = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        for p, (name, category, desc, batch_no, count) in enumerate(products, 1):
            pid = conn.execute("INSERT INTO products (product_uid,manufacturer_id,name,category,description,created_at)"
                               " VALUES (?,?,?,?,?,?)", (f"PRD-DEMO{n}{p:03d}", mid, name, category, desc, stamp(25))).lastrowid
            mfg = date.today() - timedelta(days=60 + 5 * p)
            bid = conn.execute("INSERT INTO product_batches (product_id,batch_no,mfg_date,expiry_date,created_at) VALUES (?,?,?,?,?)",
                               (pid, batch_no, mfg.isoformat(), (mfg + timedelta(days=730)).isoformat(), stamp(25))).lastrowid
            units[batch_no] = create_units(conn, ledger, signer, bid, count, user, when=stamp(24))
    with transaction(conn):
        audit(conn, "DEMO_DATA_LOADED", "demonstration data", actor="seed script")

    token = lambda unit_id: conn.execute("SELECT token FROM qr_tokens WHERE unit_id=?", (unit_id,)).fetchone()[0]

    def scan(unit_id, city, when, value=None):
        return verification.verify(conn, ledger, signer, value or token(unit_id), cfg.DUPLICATE_THRESHOLD,
                                   location=place(city), when=when)

    # Ordinary genuine scans spread over two weeks (first unit of some batches).
    for days, batch, city in [(12, "PCM-2610", "Mangaluru"), (9, "CHG-A11", "Bengaluru"), (7, "SRM-0926", "Kochi"),
                              (5, "EBD-B07", "Hyderabad"), (3, "OIL-1026", "Kochi"),
                              (1, "VD3-2609", "Mangaluru")]:
        scan(units[batch][0], city, stamp(days))
    # Duplicate scenario: one charger label seen in three cities.
    clone = units["CHG-A11"][1]
    for days, city in [(8, "Bengaluru"), (6, "Mumbai"), (2, "Delhi")]:
        scan(clone, city, stamp(days))
    # Forged QR: payload kept, signature broken.
    real = token(units["PCM-2610"][1])
    head, body, sig = real.split(".")
    forged = f"{head}.{body}.{'A' if sig[0] != 'A' else 'B'}{sig[1:]}"
    scan(None, "Mumbai", stamp(4), value=forged)
    # Tampered scenario: database edited after anchoring (all units of this product are affected).
    tampered = units["SRM-0926"][1]
    tamper_name(conn, tampered, " PLUS")
    scan(tampered, "Delhi", stamp(0, -5))

    # Fresh, never-scanned units for the live demonstration.
    samples = {
        "1_genuine_scan_once.png": token(units["PCM-2610"][2]),
        "2_spare_genuine.png": token(units["EBD-B07"][1]),
        "3_duplicate_already_scanned.png": token(clone),
        "4_tampered_database_record.png": token(tampered),
        "5_forged_signature.png": forged,
        "6_phishing_link.png": "http://trustchain-verify.example/check",
        "7_for_live_tamper_test.png": token(units["VD3-2609"][1]),
    }
    if out_dir:
        out_dir.mkdir(exist_ok=True)
        lines = []
        for filename, value in samples.items():
            (out_dir / filename).write_bytes(qr.png_bytes(value))
            row = conn.execute("SELECT manual_code, unit_id FROM qr_tokens WHERE token=?", (value,)).fetchone()
            lines.append(f"{filename:36s} {row['manual_code'] if row else '(image only)'}")
        (out_dir / "codes.txt").write_text("\n".join(lines) + "\n")
    conn.close()
    return samples
