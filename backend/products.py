"""Registration pipeline: serial -> canonical payload -> SHA-256 -> ledger -> signed QR."""
import secrets

from .crypto_utils import canonical, manual_code, sha256_hex
from .db import audit, now, transaction

UNIT_QUERY = """
SELECT u.id unit_id, u.serial_no, u.nonce, u.sha256 stored_sha256, u.created_at unit_created,
       b.id batch_id, b.batch_no, b.mfg_date, b.expiry_date,
       p.id product_id, p.product_uid, p.name, p.category, p.description,
       m.id manufacturer_id, m.ref_code manufacturer_ref, m.company_name manufacturer,
       t.token, t.manual_code
FROM product_units u
JOIN product_batches b ON b.id = u.batch_id
JOIN products p ON p.id = b.product_id
JOIN manufacturers m ON m.id = p.manufacturer_id
JOIN qr_tokens t ON t.unit_id = u.id
"""


def canonical_payload(row):
    """Everything a customer is shown is covered by the hash."""
    keys = ("product_uid", "name", "category", "description", "batch_no", "mfg_date",
            "expiry_date", "serial_no", "nonce", "manufacturer_ref", "manufacturer")
    return {k: row[k] for k in keys}


def payload_hash(row):
    return sha256_hex(canonical(canonical_payload(row)))


def create_units(conn, ledger, signer, batch_id, quantity, user, ip=None, when=None):
    when_ts = when or now()
    with transaction(conn):
        base = conn.execute(
            "SELECT b.batch_no, b.mfg_date, b.expiry_date, p.product_uid, p.name, p.category, p.description,"
            " m.ref_code manufacturer_ref, m.company_name manufacturer FROM product_batches b"
            " JOIN products p ON p.id=b.product_id JOIN manufacturers m ON m.id=p.manufacturer_id"
            " WHERE b.id=?", (batch_id,)).fetchone()
        existing = conn.execute("SELECT COUNT(*) FROM product_units WHERE batch_id=?", (batch_id,)).fetchone()[0]
        units = []
        for i in range(existing + 1, existing + quantity + 1):
            row = dict(base)
            # random suffix keeps serials unguessable and unique across resets
            row["serial_no"] = f"{base['manufacturer_ref']}-B{batch_id:04d}-{i:04d}-{secrets.token_hex(3).upper()}"
            row["nonce"] = secrets.token_hex(16)
            row["sha256"] = payload_hash(row)
            units.append(row)
        # Anchor first: if the ledger rejects, nothing is saved in the database.
        receipts = ledger.anchor(units)  # ledger time is always the real time
        ids = []
        for row, receipt in zip(units, receipts):
            unit_id = conn.execute(
                "INSERT INTO product_units (batch_id,serial_no,nonce,sha256,created_at) VALUES (?,?,?,?,?)",
                (batch_id, row["serial_no"], row["nonce"], row["sha256"], when_ts)).lastrowid
            token = signer.make_token({"pid": row["product_uid"], "sn": row["serial_no"], "n": row["nonce"],
                                       "h": row["sha256"], "m": row["manufacturer_ref"]})
            conn.execute("INSERT INTO qr_tokens (unit_id,token,manual_code,created_at) VALUES (?,?,?,?)",
                         (unit_id, token, manual_code(), when_ts))
            conn.execute("INSERT INTO blockchain_records (unit_id,tx_ref,block_number,ledger_mode,anchored_at)"
                         " VALUES (?,?,?,?,?)",
                         (unit_id, receipt["tx_ref"], receipt["block_number"], ledger.mode, receipt["timestamp"]))
            ids.append(unit_id)
        audit(conn, "UNITS_ANCHORED", f"{quantity} unit(s) of {base['product_uid']} batch {base['batch_no']}",
              user=user, ip=ip, when=when_ts)
    return ids
