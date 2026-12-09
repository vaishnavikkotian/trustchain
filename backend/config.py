"""Configuration. Secrets and signing keys are generated locally on first run."""
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Config:
    def __init__(self, instance_dir=None, **overrides):
        self.INSTANCE_DIR = Path(instance_dir or os.getenv("INSTANCE_DIR") or BASE_DIR / "instance")
        self.INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
        self.DB_PATH = self.INSTANCE_DIR / "trustchain.db"
        self.LEDGER_PATH = self.INSTANCE_DIR / "ledger.db"
        self.LEDGER_MODE = os.getenv("LEDGER_MODE", "local").lower()
        self.GANACHE_URL = os.getenv("GANACHE_URL", "http://127.0.0.1:8545")
        self.DUPLICATE_THRESHOLD = max(1, int(os.getenv("DUPLICATE_THRESHOLD", "1")))
        self.JWT_HOURS = float(os.getenv("JWT_HOURS", "4"))
        self.LOGIN_MAX_FAILURES = 5
        self.LOGIN_LOCK_MINUTES = 15
        self.VERIFY_PER_MINUTE = 60
        for key, value in overrides.items():
            setattr(self, key, value)
        self.JWT_SECRET = os.getenv("JWT_SECRET") or self._persisted_secret()

    def _persisted_secret(self):
        path = self.INSTANCE_DIR / "jwt_secret"
        if not path.exists():
            path.write_text(secrets.token_hex(32))
        return path.read_text().strip()
