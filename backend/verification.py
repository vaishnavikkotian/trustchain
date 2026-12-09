"""The three-state decision: VERIFIED, DUPLICATE or TAMPERED."""
import re

from .db import audit, now, transaction
from .products import UNIT_QUERY, payload_hash

CODE_RE = re.compile(r"^TC-?([2-9A-Z]{4})-?([2-9A-Z]{4})-?([2-9A-Z]{4})-?([2-9A-Z]{4})$")


def _alert(conn, unit_id, kind, message, when):
    row = conn.execute("SELECT id FROM alerts WHERE unit_id IS ? AND type=? AND status='open'",
                       (unit_id, kind)).fetchone()
    if row:
        conn.execute("UPDATE alerts SET occurrences=occurrences+1, message=?, updated_at=? WHERE id=?",
                     (message, when, row["id"]))
    else:
        conn.execute("INSERT INTO alerts (unit_id,type,message,created_at,updated_at) VALUES (?,?,?,?,?)",
                     (unit_id, kind, message, when, when))


def _find(conn, ledger, signer, value):
    """Return (unit row or None, checks, failure reason or None, method)."""
    checks = {"signature": None, "hash": None, "ledger": None}
    match = CODE_RE.match(value.upper().replace(" ", ""))
    if match:
        code = "TC-" + "-".join(match.groups())
        row = conn.execute(UNIT_QUERY + " WHERE t.manual_code=?", (code,)).fetchone()
        if not row:
            return None, checks, "Unknown verification code.", "code"
        token, method = row["token"], "code"
    else:
        row, token, method = None, value, "token"
        if not value.startswith("TC1."):
            if value.upper().startswith(("HTTP:", "HTTPS:", "WWW.")):
                return None, checks, ("This QR contains a web link. Genuine TRUSTCHAIN codes never do. "
                                      "Do not open it: it may be a phishing site."), method
            return None, checks, ("A product ID or serial number alone cannot prove authenticity. Scan the QR "
                                  "or enter the verification code printed under it."), "id"
    payload = signer.read_token(token)
    checks["signature"] = payload is not None
    if payload is None:
        return row, checks, "The QR digital signature is invalid. The code was forged or altered.", method
    if row is None:
        row = conn.execute(UNIT_QUERY + " WHERE u.serial_no=?", (payload.get("sn"),)).fetchone()
        if not row:
            checks["ledger"] = False
            return None, checks, "No registered unit matches this signed code.", method

    record = ledger.get(payload.get("sn"))
    checks["ledger"] = bool(record)
    if not record:
        return row, checks, "No blockchain record exists for this unit.", method
    computed = payload_hash(row)
    checks["hash"] = (computed == record["sha256"] == payload.get("h")
                      and record["serial_no"] == row["serial_no"]
                      and record["product_uid"] == row["product_uid"]
                      and record["manufacturer_ref"] == row["manufacturer_ref"]
                      and token == row["token"])
    row = dict(row, computed_sha256=computed, record=record)
    if not checks["hash"]:
        return row, checks, "SHA-256 mismatch: the stored product data differs from the blockchain record.", method
    return row, checks, None, method


def verify(conn, ledger, signer, value, threshold, user=None, ip=None, location=None, when=None):
    from .ledger import LedgerError
    value = value.strip()
    location = location or {}
    when = when or now()
    with transaction(conn):
        try:
            row, checks, failure, method = _find(conn, ledger, signer, value)
        except LedgerError as exc:
            if "integrity" not in str(exc):
                raise  # ledger offline: report an error, do not guess a result
            row, method, failure = None, "token", "The blockchain ledger failed its integrity check."
            checks = {"signature": None, "hash": None, "ledger": False}

        # A forged token must not raise alerts against a real unit it merely names.
        unit_id = row["unit_id"] if row else None
        previous = []
        if unit_id:
            previous = conn.execute("SELECT scanned_at, city FROM verification_scans WHERE unit_id=?"
                                    " AND result!='TAMPERED' ORDER BY id", (unit_id,)).fetchall()
        if failure:
            status, reason = "TAMPERED", failure
        elif len(previous) >= threshold:
            status = "DUPLICATE"
            reason = (f"This unit was already verified {len(previous)} time(s). The QR code may have been "
                      "copied. Have the product inspected before using it.")
        else:
            status, reason = "VERIFIED", "Signature valid, SHA-256 matches the blockchain record, normal scan activity."

        conn.execute(
            "INSERT INTO verification_scans (unit_id,user_id,result,reason,method,city,latitude,longitude,ip,scanned_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (unit_id, user["id"] if user else None, status, reason, method, location.get("city"),
             location.get("latitude"), location.get("longitude"), ip, when))
        label = row["serial_no"] if row else "unrecognised code"
        if status != "VERIFIED":
            _alert(conn, unit_id, status, f"{label}: {reason}", when)
        audit(conn, f"SCAN_{status}", label, user=user, ip=ip, when=when)

    result = {"status": status, "message": reason, "checks": checks, "previous_scans": len(previous),
              "total_scans": len(previous) + (status != "TAMPERED"), "scanned_at": when,
              "ledger_label": ledger.label, "product": None}
    # Never present database fields as product facts when the check failed.
    if row and status != "TAMPERED":
        record = row["record"]
        result["product"] = {k: row[k] for k in ("name", "category", "manufacturer", "product_uid", "serial_no",
                                                 "batch_no", "mfg_date", "expiry_date")}
        result["computed_sha256"] = row["computed_sha256"]
        result["ledger_record"] = {k: record.get(k) for k in ("sha256", "block_number", "timestamp", "tx_ref")}
        if not result["ledger_record"]["tx_ref"]:
            tx = conn.execute("SELECT tx_ref FROM blockchain_records WHERE unit_id=?", (unit_id,)).fetchone()
            result["ledger_record"]["tx_ref"] = tx["tx_ref"] if tx else None
        result["first_scan"] = dict(previous[0]) if previous else None
    return result
