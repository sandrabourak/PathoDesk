"""Link explicitly provisioned synthetic users to OIDC identities."""

import sqlalchemy as sa
from alembic import op

revision = "0003_user_identity"
down_revision = "0002_lab_identifier_sequence"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("oidc_issuer", sa.String()))
    op.add_column("users", sa.Column("oidc_subject", sa.String()))
    op.add_column("users", sa.Column("synthetic_access", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_unique_constraint("uq_users_oidc_identity", "users", ["oidc_issuer", "oidc_subject"])
    op.create_check_constraint(op.f("ck_users_oidc_identity_pair"), "users",
                               "(oidc_issuer IS NULL) = (oidc_subject IS NULL)")


def downgrade():
    op.drop_constraint(op.f("ck_users_oidc_identity_pair"), "users", type_="check")
    op.drop_constraint("uq_users_oidc_identity", "users", type_="unique")
    for column in ("synthetic_access", "oidc_subject", "oidc_issuer"):
        op.drop_column("users", column)
