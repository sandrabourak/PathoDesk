"""Read-only preflight for the Windows development launcher."""

import json

import httpx2
from sqlalchemy.exc import SQLAlchemyError

from sqlalchemy import select, text

from .authentication import Authentication, ROLES, Settings
from .db_config import DatabaseConfigurationError, RuntimeDatabaseSettings
from .db_models import Role, User, UserRole
from .permissions import OPERATING_LAB, active_roles, development_override_id, has_development_override
from .db_runtime import DatabaseFailure, DatabaseRuntime


def main() -> None:
    try:
        identity_settings = Settings.from_environment()
        settings = RuntimeDatabaseSettings.from_environment()
        runtime = DatabaseRuntime(settings)
        try:
            auth = Authentication(identity_settings, runtime)
            auth.metadata()
            runtime.verify_ready()
            with runtime.session(read_only=True) as session:
                configured_id = development_override_id()
                development_override = "not_configured"
                if configured_id is not None:
                    configured = session.get(User, configured_id)
                    eligible = (configured and configured.is_active and configured.synthetic_access
                                and configured.laboratory_id == OPERATING_LAB
                                and configured.oidc_issuer == auth.settings.issuer and configured.oidc_subject
                                and has_development_override(configured_id, active_roles(session, configured_id)))
                    development_override = "active" if eligible else "unmatched"
                actor = session.scalar(select(User.id).join(UserRole, UserRole.user_id == User.id).join(Role, Role.id == UserRole.role_id).where(
                    Role.is_active, Role.name.in_(ROLES), User.oidc_issuer == auth.settings.issuer,
                    User.oidc_subject.is_not(None), User.is_active, User.synthetic_access, User.laboratory_id == OPERATING_LAB).limit(1))
                if actor is None:
                    print("No active synthetic user has been provisioned for this Keycloak realm.")
                    raise SystemExit(1)
                counts = session.execute(text("""
                    SELECT (SELECT count(*) FROM patients), (SELECT count(*) FROM cases),
                           (SELECT count(*) FROM specimens), (SELECT count(*) FROM report_drafts)
                """)).one()
            print(json.dumps({"patients": counts[0], "cases": counts[1],
                              "specimens": counts[2], "drafts": counts[3], "development_override": development_override}))
        finally:
            runtime.close()
    except DatabaseConfigurationError:
        print("The local PostgreSQL runtime settings are invalid.")
        raise SystemExit(1) from None
    except (ValueError, KeyError, httpx2.HTTPError):
        print("Keycloak configuration or discovery is invalid.")
        raise SystemExit(1) from None
    except SQLAlchemyError:
        print("PostgreSQL identity verification failed. Check that the migration is applied.")
        raise SystemExit(1) from None
    except DatabaseFailure as failure:
        print(f"PostgreSQL preflight failed ({failure.problem.value}). Check the application password and database readiness.")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
