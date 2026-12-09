"""SHA-256, canonical payloads, Ed25519 signatures and signed QR tokens."""
import base64
import hashlib
import json
import os
import secrets

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

TOKEN_PREFIX = "TC1"
CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def canonical(data):
    """One byte representation per value: sorted keys, no spaces, UTF-8."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sha256_hex(data: bytes):
    return hashlib.sha256(data).hexdigest()


def b64e(data: bytes):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64d(text: str):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def manual_code():
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(16))
    return "TC-" + "-".join(raw[i:i + 4] for i in range(0, 16, 4))


class Signer:
    def __init__(self, key_path):
        if not key_path.exists():
            pem = Ed25519PrivateKey.generate().private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption())
            key_path.write_bytes(pem)
            os.chmod(key_path, 0o600)
        self.private = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
        self.public = self.private.public_key()

    def sign(self, data: bytes):
        return b64e(self.private.sign(data))

    def check(self, data: bytes, signature: str):
        try:
            self.public.verify(b64d(signature), data)
            return True
        except (InvalidSignature, ValueError):
            return False

    def make_token(self, payload: dict):
        body = b64e(canonical(payload))
        return f"{TOKEN_PREFIX}.{body}.{self.sign(f'{TOKEN_PREFIX}.{body}'.encode())}"

    def read_token(self, token: str):
        """Return the payload only if the signature is valid, else None."""
        parts = token.split(".")
        if len(parts) != 3 or parts[0] != TOKEN_PREFIX or not token.isascii():
            return None
        if not self.check(f"{parts[0]}.{parts[1]}".encode(), parts[2]):
            return None
        # reject alternative base64 spellings of the same signature
        try:
            if b64e(b64d(parts[2])) != parts[2]:
                return None
            payload = json.loads(b64d(parts[1]))
        except ValueError:
            return None
        return payload if isinstance(payload, dict) else None
