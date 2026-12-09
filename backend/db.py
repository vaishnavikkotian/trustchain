"""SQLite access and the hash-chained audit log."""
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import BASE_DIR
from .crypto_utils import canonical, sha256_hex


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect(path):
    conn = sqlite3.connect(path, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def transaction(conn):
    """Write lock taken up front, so concurrent scans of one unit are serialised."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def init_schema(path):
    conn = connect(path)
    conn.executescript((BASE_DIR / "database" / "schema.sql").read_text())
    conn.close()


def _audit_hash(prev, user_id, actor, action, details, ip, created_at):
    return sha256_hex(canonical([prev, user_id, actor, action, details, ip, created_at]))


def audit(conn, action, details="", user=None, actor=None, ip=None, when=None):
    """Append one entry. Call inside transaction()."""
    last = conn.execute("SELECT entry_hash FROM audit_logs ORDER BY id DESC LIMIT 1").fetchone()
    prev = last["entry_hash"] if last else "0" * 64
    user_id = user["id"] if user else None
    actor = actor or (user["email"] if user else "anonymous")
    when = when or now()
    conn.execute(
        "INSERT INTO audit_logs (user_id,actor,action,details,ip,created_at,prev_hash,entry_hash)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (user_id, actor, action, details, ip, when, prev,
         _audit_hash(prev, user_id, actor, action, details, ip, when)),
    )


def verify_audit_chain(conn):
    prev = "0" * 64
    for r in conn.execute("SELECT * FROM audit_logs ORDER BY id"):
        expected = _audit_hash(prev, r["user_id"], r["actor"], r["action"], r["details"], r["ip"], r["created_at"])
        if r["prev_hash"] != prev or r["entry_hash"] != expected:
            return {"valid": False, "broken_at": r["id"]}
        prev = r["entry_hash"]
    return {"valid": True, "broken_at": None}
