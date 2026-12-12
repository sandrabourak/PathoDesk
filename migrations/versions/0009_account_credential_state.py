"""Separate credential enrollment and recovery from administrative suspension."""

from alembic import op
import sqlalchemy as sa

revision = "0009_account_credential_state"
down_revision = "0008_demo_maintenance"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("credential_state", sa.String(), nullable=True))
    op.create_check_constraint(op.f("ck_users_credential_state"), "users",
                               "credential_state IN ('invitation', 'recovery')")
    op.execute("""
        UPDATE users u SET credential_state = CASE WHEN latest.action = 'account.invited'
                                                   THEN 'invitation' ELSE 'recovery' END
        FROM account_activations a LEFT JOIN LATERAL (
            SELECT e.action FROM audit_events e
            WHERE e.resource_type = 'user' AND e.resource_id = a.user_id
              AND e.action IN ('account.invited', 'account.recovery_started', 'account.mfa_reset')
            ORDER BY e.occurred_at DESC, e.id DESC LIMIT 1
        ) latest ON true
        WHERE u.id = a.user_id AND NOT u.is_active
    """)
    op.execute("""
        UPDATE users SET deactivated_at = modified_at
        WHERE NOT is_active AND oidc_subject IS NOT NULL AND credential_state IS NULL AND deactivated_at IS NULL
    """)


def downgrade():
    op.drop_constraint(op.f("ck_users_credential_state"), "users", type_="check")
    op.drop_column("users", "credential_state")
