"""Add an internal review status without changing existing report rows."""

from alembic import op
import sqlalchemy as sa

revision = "0011_report_review_status"
down_revision = "0010_laboratory_referrals"
branch_labels = None
depends_on = None

LEGACY = ("draft", "in_progress", "completed", "finalized", "amendment_in_progress", "amended", "cancelled")
CONSTRAINT = "ck_reports_status_vocabulary"


def replace_constraint(statuses):
    op.drop_constraint(op.f(CONSTRAINT), "reports", type_="check")
    values = ", ".join(f"'{value}'" for value in statuses)
    op.create_check_constraint(op.f(CONSTRAINT), "reports", f"status IN ({values})")


def upgrade():
    replace_constraint((*LEGACY, "ready_for_review"))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM reports WHERE status = 'ready_for_review')")):
        raise RuntimeError("Return reports ready for review to Draft before downgrading.")
    replace_constraint(LEGACY)
