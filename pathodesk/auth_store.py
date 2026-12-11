"""Shared authentication state with atomic PostgreSQL operations."""

from hashlib import sha256
import json
from os import urandom
import re

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import delete, func, select, text, update

from .db_models import BrowserAuthState as State
from .db_runtime import DatabaseFailure, DatabaseProblem


# Session and login cookie values come from token_urlsafe(32).
_COOKIE = re.compile(r"[A-Za-z0-9_-]{43}")
_IDLE = text("interval '15 minutes'")


class AuthStore:
    def __init__(self, runtime, key: bytes, issuer: str, client_id: str, origin: str):
        self.runtime = runtime
        self.cipher = AESGCM(key)
        self.scope = sha256(json.dumps([issuer, client_id, origin]).encode()).digest()

    def _identity(self, kind, key):
        digest = sha256(self.scope + kind.encode() + key.encode()).digest()
        return digest, b"pathodesk-auth-v1:" + self.scope + kind.encode() + digest

    def _match(self, kind, digest):
        return (State.key_hash == digest, State.scope == self.scope, State.kind == kind)

    def put(self, kind, key, payload, expires, *, replace=""):
        digest, aad = self._identity(kind, key)
        nonce = urandom(12)
        ciphertext = nonce + self.cipher.encrypt(nonce, json.dumps(payload).encode(), aad)
        deadline = func.to_timestamp(expires)
        with self.runtime.transaction() as db:
            quota_lock = int.from_bytes(sha256(self.scope + kind.encode()).digest()[:8], "big", signed=True)
            db.execute(select(func.pg_advisory_xact_lock(quota_lock)))
            if _COOKIE.fullmatch(replace):
                old, _ = self._identity(kind, replace)
                db.execute(delete(State).where(*self._match(kind, old)))
            count = db.scalar(select(func.count()).select_from(State).where(
                State.scope == self.scope, State.kind == kind, State.valid_until > func.clock_timestamp()
            ))
            if count >= 500:
                raise DatabaseFailure(DatabaseProblem.UNAVAILABLE)
            db.add(State(key_hash=digest, scope=self.scope, kind=kind, ciphertext=ciphertext,
                         expires_at=deadline, valid_until=func.least(deadline, func.now() + _IDLE)))

    def read(self, kind, key, *, consume=False):
        if not _COOKIE.fullmatch(key):
            return None
        digest, aad = self._identity(kind, key)
        conditions = (*self._match(kind, digest), State.valid_until > func.clock_timestamp())
        if consume:
            # Commit the delete before the caller exchanges the authorization code.
            with self.runtime.transaction() as db:
                encrypted = db.scalar(delete(State).where(*conditions).returning(State.ciphertext))
        else:
            with self.runtime.session() as db:
                encrypted = db.scalar(select(State.ciphertext).where(*conditions))
        if encrypted is None:
            return None
        try:
            return json.loads(self.cipher.decrypt(encrypted[:12], encrypted[12:], aad))
        except (InvalidTag, ValueError):
            raise DatabaseFailure(DatabaseProblem.AUTHENTICATION) from None

    def confirm(self, key, *, activity):
        """Recheck after provider I/O. A concurrent delete or expiry cannot be reversed."""
        digest, _ = self._identity("session", key)
        conditions = (*self._match("session", digest), State.valid_until > func.clock_timestamp())
        if activity:
            with self.runtime.transaction() as db:
                return db.scalar(update(State).where(*conditions).values(valid_until=func.least(
                    State.expires_at, func.greatest(State.valid_until, func.clock_timestamp() + _IDLE)
                )).returning(State.key_hash)) is not None
        with self.runtime.session() as db:
            return db.scalar(select(State.key_hash).where(*conditions)) is not None

    def revoke(self, key):
        if _COOKIE.fullmatch(key):
            digest, _ = self._identity("session", key)
            with self.runtime.transaction() as db:
                db.execute(delete(State).where(*self._match("session", digest)))

    def cleanup(self):
        expired = select(State.key_hash).where(State.valid_until <= func.now()).order_by(
            State.valid_until
        ).limit(1000).with_for_update(skip_locked=True)
        with self.runtime.transaction() as db:
            return db.execute(delete(State).where(State.key_hash.in_(expired))).rowcount
