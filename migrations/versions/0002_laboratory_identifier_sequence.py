"""Add the approved independent laboratory patient identifier sequence."""

from alembic import op

revision = "0002_lab_identifier_sequence"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "CREATE SEQUENCE laboratory_patient_sequence AS BIGINT START WITH 1 "
        "MINVALUE 1 MAXVALUE 999999999999 NO CYCLE"
    )


def downgrade():
    op.execute("DROP SEQUENCE laboratory_patient_sequence")
