"""Store encrypted, expiring authentication state shared by backend workers."""

import sqlalchemy as sa
from alembic import op

revision = "0004_shared_auth_state"
down_revision = "0003_user_identity"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "browser_auth_state",
        sa.Column("key_hash", sa.LargeBinary(), primary_key=True),
        sa.Column("scope", sa.LargeBinary(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('login', 'session')", name=op.f("ck_browser_auth_state_kind")),
        sa.CheckConstraint("valid_until <= expires_at", name=op.f("ck_browser_auth_state_deadlines")),
    )
    op.create_index("ix_browser_auth_state_valid_until", "browser_auth_state", ["valid_until"])
    op.execute("""
        CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON browser_auth_state
        FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('key_hash')
    """)


def downgrade():
    op.drop_table("browser_auth_state")
