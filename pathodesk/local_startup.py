"""Read-only preflight for the Windows development launcher."""

import json

from sqlalchemy import select, text

from .api_persistent import DEV_ACTOR
from .db_config import DatabaseConfigurationError, RuntimeDatabaseSettings
from .db_models import User
from .db_runtime import DatabaseFailure, DatabaseRuntime


def main() -> None:
    try:
        settings = RuntimeDatabaseSettings.from_environment()
        runtime = DatabaseRuntime(settings)
        try:
            runtime.verify_ready()
            with runtime.session() as session:
                session.execute(text("SET TRANSACTION READ ONLY"))
                actor = session.scalar(select(User.id).where(User.username == DEV_ACTOR, User.is_active))
                if actor is None:
                    print("The approved active synthetic development actor could not be found.")
                    raise SystemExit(1)
                counts = session.execute(text("""
                    SELECT (SELECT count(*) FROM patients), (SELECT count(*) FROM cases),
                           (SELECT count(*) FROM specimens), (SELECT count(*) FROM report_drafts)
                """)).one()
            print(json.dumps({"actor": str(actor), "patients": counts[0], "cases": counts[1],
                              "specimens": counts[2], "drafts": counts[3]}))
        finally:
            runtime.close()
    except DatabaseConfigurationError:
        print("The local PostgreSQL runtime settings are invalid.")
        raise SystemExit(1) from None
    except DatabaseFailure as failure:
        print(f"PostgreSQL preflight failed ({failure.problem.value}). Check the application password and database readiness.")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
