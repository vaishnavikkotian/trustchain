"""Live tamper test (slide: "Modify SQL record, rescan, inspect logs").

    python tamper_demo.py "<verification code>"            alter that unit's product name
    python tamper_demo.py "<verification code>" --restore  put the original name back
"""
import sqlite3
import sys

from backend.config import Config
from backend.db import connect, transaction
from database.seed import tamper_name

SUFFIX = " (EXTRA STRENGTH)"

if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    conn = connect(Config().DB_PATH)
    row = conn.execute("SELECT unit_id FROM qr_tokens WHERE manual_code=?", (sys.argv[1].strip().upper(),)).fetchone()
    if not row:
        raise SystemExit("Unknown verification code (see demo_qr/codes.txt).")
    product = conn.execute("SELECT p.id, p.name FROM products p JOIN product_batches b ON b.product_id=p.id"
                           " JOIN product_units u ON u.batch_id=b.id WHERE u.id=?", (row[0],)).fetchone()
    if "--restore" in sys.argv:
        if not product["name"].endswith(SUFFIX):
            raise SystemExit("Nothing to restore.")
        trigger = conn.execute("SELECT sql FROM sqlite_master WHERE name='protect_products'").fetchone()[0]
        with transaction(conn):
            conn.execute("DROP TRIGGER protect_products")
            conn.execute("UPDATE products SET name=? WHERE id=?", (product["name"][:-len(SUFFIX)], product["id"]))
            conn.execute(trigger)
        print("Original record restored.")
    else:
        print("Step 1: a plain UPDATE statement ...")
        try:
            conn.execute("UPDATE products SET name=? WHERE id=?", (product["name"] + SUFFIX, product["id"]))
        except sqlite3.IntegrityError as exc:
            print(f"        BLOCKED by the database: {exc}")
        print("Step 2: attacker with full database access drops the trigger first ...")
        tamper_name(conn, row[0], SUFFIX)
        print(f"        Changed '{product['name']}' to '{product['name'] + SUFFIX}'.")
        print("Now verify the same code again: the SHA-256 no longer matches the ledger.")
