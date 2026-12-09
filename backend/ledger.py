"""Ledger back-ends.

LocalLedger   - a SINGLE-NODE BLOCKCHAIN SIMULATION: hash-linked, Ed25519-signed blocks in
                its own file. Tamper-evident, not decentralised, no consensus.
GanacheLedger - the ProductRegistry Solidity contract on a local Ganache chain.
"""
import json
import sqlite3
from datetime import datetime, timezone

from .config import BASE_DIR
from .crypto_utils import canonical, sha256_hex

FIELDS = ("product_uid", "serial_no", "sha256", "manufacturer_ref")


class LedgerError(Exception):
    pass


def _stamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class LocalLedger:
    mode = "local"
    label = "Local blockchain simulation (single node)"

    def __init__(self, path, signer):
        self.path, self.signer = path, signer
        with self._db() as c:
            c.executescript("""
              CREATE TABLE IF NOT EXISTS blocks (
                height INTEGER PRIMARY KEY, product_uid TEXT, serial_no TEXT UNIQUE, sha256 TEXT,
                manufacturer_ref TEXT, timestamp TEXT, prev_hash TEXT, block_hash TEXT, signature TEXT);
              CREATE TRIGGER IF NOT EXISTS no_update BEFORE UPDATE ON blocks
              BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
              CREATE TRIGGER IF NOT EXISTS no_delete BEFORE DELETE ON blocks
              BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
            """)
        self._db().close()

    def _db(self):
        c = sqlite3.connect(self.path, timeout=15)
        c.row_factory = sqlite3.Row
        return c

    @staticmethod
    def _hash(b):
        return sha256_hex(canonical({k: b[k] for k in ("height", *FIELDS, "timestamp", "prev_hash")}))

    def anchor(self, records):
        conn = self._db()
        receipts = []
        try:
            conn.execute("BEGIN IMMEDIATE")
            last = conn.execute("SELECT height, block_hash FROM blocks ORDER BY height DESC LIMIT 1").fetchone()
            height, prev = (last["height"], last["block_hash"]) if last else (0, "0" * 64)
            for r in records:
                height += 1
                block = {**{k: r[k] for k in FIELDS}, "height": height, "timestamp": _stamp(), "prev_hash": prev}
                prev = self._hash(block)
                conn.execute("INSERT INTO blocks VALUES (?,?,?,?,?,?,?,?,?)",
                             (height, *[block[k] for k in FIELDS], block["timestamp"], block["prev_hash"],
                              prev, self.signer.sign(prev.encode())))
                receipts.append({"tx_ref": "0x" + prev, "block_number": height, "timestamp": block["timestamp"]})
            conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            raise LedgerError(f"Ledger write failed: {exc}") from exc
        finally:
            conn.close()
        return receipts

    def verify_chain(self):
        conn = self._db()
        rows = conn.execute("SELECT * FROM blocks ORDER BY height").fetchall()
        conn.close()
        prev = "0" * 64
        for n, b in enumerate(rows, 1):
            if (b["height"] != n or b["prev_hash"] != prev or self._hash(b) != b["block_hash"]
                    or not self.signer.check(b["block_hash"].encode(), b["signature"])):
                return {"valid": False, "broken_at": b["height"], "blocks": len(rows)}
            prev = b["block_hash"]
        return {"valid": True, "broken_at": None, "blocks": len(rows)}

    def get(self, serial_no):
        """Record for a unit, or None. Raises if the chain itself has been altered."""
        if not self.verify_chain()["valid"]:
            raise LedgerError("Ledger integrity check failed")
        conn = self._db()
        row = conn.execute("SELECT * FROM blocks WHERE serial_no=?", (serial_no,)).fetchone()
        conn.close()
        return self._public(row) if row else None

    @staticmethod
    def _public(b):
        return {**{k: b[k] for k in FIELDS}, "timestamp": b["timestamp"], "block_number": b["height"],
                "tx_ref": "0x" + b["block_hash"], "prev_hash": b["prev_hash"]}

    def recent(self, limit=200):
        conn = self._db()
        rows = conn.execute("SELECT * FROM blocks ORDER BY height DESC LIMIT ?", (limit,)).fetchall()
        conn.close()
        return [self._public(r) for r in rows]


class GanacheLedger:
    mode = "ganache"
    label = "Ganache local Ethereum chain (Solidity contract)"

    def __init__(self, url, instance_dir):
        try:
            from web3 import Web3
        except ImportError as exc:
            raise LedgerError("Ganache mode needs: pip install -r requirements-ganache.txt") from exc
        self.w3 = Web3(Web3.HTTPProvider(url, request_kwargs={"timeout": 20}))
        self.url = url
        self.address_file = instance_dir / "contract_address.json"
        self.artifact = json.loads((BASE_DIR / "blockchain" / "ProductRegistry.json").read_text())
        self._contract = None

    def contract(self):
        if not self.w3.is_connected():
            raise LedgerError(f"Cannot reach Ganache at {self.url}")
        if self._contract is None:
            if self.address_file.exists():
                address = json.loads(self.address_file.read_text())["address"]
            else:
                factory = self.w3.eth.contract(abi=self.artifact["abi"], bytecode=self.artifact["bytecode"])
                tx = factory.constructor().transact({"from": self.w3.eth.accounts[0]})
                address = self.w3.eth.wait_for_transaction_receipt(tx).contractAddress
                self.address_file.write_text(json.dumps({"address": address}))
            if not self.w3.eth.get_code(address):
                raise LedgerError("Contract not found: Ganache was restarted. Run init_db.py --reset")
            self._contract = self.w3.eth.contract(address=address, abi=self.artifact["abi"])
        return self._contract

    def anchor(self, records):
        contract, receipts = self.contract(), []
        try:
            for r in records:
                tx = contract.functions.register(
                    r["serial_no"], r["product_uid"], bytes.fromhex(r["sha256"]), r["manufacturer_ref"]
                ).transact({"from": self.w3.eth.accounts[0]})
                rc = self.w3.eth.wait_for_transaction_receipt(tx)
                if rc.status != 1:
                    raise LedgerError("Transaction reverted")
                ts = self.w3.eth.get_block(rc.blockNumber).timestamp
                receipts.append({"tx_ref": "0x" + rc.transactionHash.hex().removeprefix("0x"),
                                 "block_number": rc.blockNumber,
                                 "timestamp": datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
        except LedgerError:
            raise
        except Exception as exc:
            raise LedgerError(f"Ledger write failed: {exc}") from exc
        return receipts

    def get(self, serial_no):
        uid, digest, ref, ts, block = self.contract().functions.records(serial_no).call()
        if not ts:
            return None
        return {"serial_no": serial_no, "product_uid": uid, "sha256": digest.hex(), "manufacturer_ref": ref,
                "timestamp": datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "block_number": block}

    def verify_chain(self):
        self.contract()
        return {"valid": True, "broken_at": None, "blocks": self.w3.eth.block_number}

    def recent(self, limit=200):
        events = self.contract().events.Registered().get_logs(from_block=0)
        out = []
        for e in reversed(events[-limit:]):
            record = self.get(e.args.serialNo)
            record["tx_ref"] = "0x" + e.transactionHash.hex().removeprefix("0x")
            out.append(record)
        return out


def create_ledger(config, signer):
    if config.LEDGER_MODE == "ganache":
        return GanacheLedger(config.GANACHE_URL, config.INSTANCE_DIR)
    return LocalLedger(config.LEDGER_PATH, signer)
