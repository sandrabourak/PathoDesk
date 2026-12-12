"""Single-owner, per-user synthetic workspaces with no durable clinical data."""

from threading import RLock

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .db_runtime import DatabaseFailure, DatabaseProblem
from .patients import PatientSession


class TemporaryWorkspaces:
    def __init__(self, runtime):
        self.lock = RLock()
        self.repositories = {}
        self.connection = runtime.engine.connect()
        # Never return a connection holding a session lock to the main pool.
        self.connection.detach()
        try:
            self.pid, acquired = self.connection.execute(text("""
                SELECT pg_backend_pid(),
                       pg_try_advisory_lock(hashtextextended(current_schema() || :suffix, 0))
            """), {"suffix": ":pathodesk-temporary"}).one()
            self.connection.commit()
            if not acquired:
                raise DatabaseFailure(DatabaseProblem.CONFIGURATION)
        except BaseException:
            self.connection.close()
            raise

    def close(self):
        with self.lock:
            self.connection.close()
            self.repositories.clear()

    def repository(self, user_id):
        with self.lock:
            try:
                pid = self.connection.scalar(text("SELECT pg_backend_pid()"))
                self.connection.commit()
            except SQLAlchemyError:
                pid = None
            if pid != self.pid:
                self.close()
                raise DatabaseFailure(DatabaseProblem.UNAVAILABLE)
            if user_id not in self.repositories:
                self.repositories[user_id] = PatientSession()
            return self.repositories[user_id]
