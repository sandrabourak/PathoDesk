"""Shared authentication state with atomic PostgreSQL operations."""

from hashlib import sha256
import json
from os import urandom
import re

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import delete, func, select, update

from .db_models import BrowserAuthState as State
from .db_runtime import DatabaseFailure, DatabaseProblem


# Session and login cookie values come from token_urlsafe(32).
_COOKIE = re.compile(r"[A-Za-z0-9_-]{43}")


class AuthStore:
    def __init__(self, runtime, key: bytes, issuer: str, client_id: str, origin: str, idle_seconds=900):
        self.runtime = runtime
        self.cipher = AESGCM(key)
        self.scope = sha256(json.dumps([issuer, client_id, origin]).encode()).digest()
        self.idle_seconds = idle_seconds

    def _identity(self, kind, key):
        digest = sha256(self.scope + kind.encode() + key.encode()).digest()
        return digest, b"pathodesk-auth-v1:" + self.scope + kind.encode() + digest

    def _match(self, kind, digest):
        return (State.key_hash == digest, State.scope == self.scope, State.kind == kind)

    def _encrypt(self, payload, aad):
        nonce = urandom(12)
        return nonce + self.cipher.encrypt(nonce, json.dumps(payload).encode(), aad)

    def _decrypt(self, encrypted, aad):
        try:
            return json.loads(self.cipher.decrypt(encrypted[:12], encrypted[12:], aad))
        except (InvalidTag, ValueError):
            raise DatabaseFailure(DatabaseProblem.AUTHENTICATION) from None

    def put(self, kind, key, payload, expires, *, replace=""):
        digest, aad = self._identity(kind, key)
        ciphertext = self._encrypt(payload, aad)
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
                         expires_at=deadline, valid_until=func.least(
                             deadline, func.clock_timestamp() + func.make_interval(0, 0, 0, 0, 0, 0, self.idle_seconds),
                         )))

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
        return self._decrypt(encrypted, aad)

    def change_session(self, key, change):
        """Serialize token rotation by cookie, without renewing either deadline."""
        if not _COOKIE.fullmatch(key):
            return None
        digest, aad = self._identity("session", key)
        match = self._match("session", digest)
        live = (*match, State.valid_until > func.clock_timestamp())
        with self.runtime.transaction() as db:
            encrypted = db.scalar(select(State.ciphertext).where(*live).with_for_update())
            if encrypted is None:
                return None
            current = self._decrypt(encrypted, aad)
            revised = change(current)
            if revised is None:
                db.execute(delete(State).where(*match))
                return None
            if revised is not current and db.scalar(update(State).where(*live).values(
                ciphertext=self._encrypt(revised, aad),
            ).returning(State.key_hash)) is None:
                return None
            return revised

    def session_digest(self, key: str) -> bytes:
        """Return the opaque database lookup key for an authenticated cookie."""
        return self._identity("session", key)[0]

    def confirm(self, key, *, activity):
        """Recheck after provider I/O. A concurrent delete or expiry cannot be reversed."""
        digest, _ = self._identity("session", key)
        conditions = (*self._match("session", digest), State.valid_until > func.clock_timestamp())
        deadlines = (State.valid_until, State.expires_at)
        if activity:
            with self.runtime.transaction() as db:
                idle = func.make_interval(0, 0, 0, 0, 0, 0, self.idle_seconds)
                return db.execute(update(State).where(*conditions).values(valid_until=func.least(
                    State.expires_at, func.greatest(State.valid_until, func.clock_timestamp() + idle)
                )).returning(*deadlines)).one_or_none()
        with self.runtime.session() as db:
            return db.execute(select(*deadlines).where(*conditions)).one_or_none()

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
