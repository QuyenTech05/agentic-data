"""Verify identity independently of EDI membership and roles."""
import hashlib
import re
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Principal:
    issuer: str
    subject: str


class IdentityProvider(Protocol):
    def authenticate(self, credential: str) -> Principal | None: ...


class LocalIdentityProvider:
    def __init__(self, connection):
        self.connection = connection

    def authenticate(self, credential: str) -> Principal | None:
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", credential):
            return None
        digest = hashlib.sha256(credential.encode("ascii")).digest()
        row = self.connection.execute("""
            SELECT issuer, subject FROM edi.dev_credentials
            WHERE digest=%s AND expires_at > now() AND revoked_at IS NULL
        """, (digest,)).fetchone()
        return Principal(**row) if row else None
