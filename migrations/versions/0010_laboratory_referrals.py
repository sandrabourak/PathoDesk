"""Extend the operating profile and add reusable, historically stable referrals."""

import uuid

import sqlalchemy as sa
from alembic import op

revision = "0010_laboratory_referrals"
down_revision = "0009_account_credential_state"
branch_labels = None
depends_on = None

LAB = uuid.UUID("76b734b7-97d8-4357-9011-764510daa2e4")
PROFILE = {
    "affiliated_institution": 240, "street_address": 240, "address_line_2": 240,
    "postal_code": 40, "city": 120, "region": 120, "country": 120, "telephone": 80,
    "fax": 80, "email": 254, "website": 500, "director": 240,
}
GRANTS = {
    "Development Superadmin": ("laboratory.read", "laboratory.manage", "referral.read", "referral.create", "referral.manage"),
    "Administrator": ("laboratory.read", "laboratory.manage", "referral.read", "referral.manage"),
    "Accessioning Staff": ("referral.read", "referral.create"),
    "Pathologist": ("referral.read", "referral.create"),
}


def attribution(name, nullable=True, deferred=False):
    return sa.Column(name, sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT",
                     deferrable=True if deferred else None, initially="DEFERRED" if deferred else None),
                     nullable=nullable)


def timestamp(name):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade():
    for field, length in PROFILE.items():
        op.add_column("laboratories", sa.Column(field, sa.String(length)))
    op.add_column("laboratories", timestamp("modified_at"))
    op.add_column("laboratories", attribution("modified_by"))
    for field in ("created_by", "modified_by"):
        op.add_column("organizations", attribution(field, deferred=True))
    op.add_column("organizations", sa.Column("referral_eligible", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "referring_physicians", sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(240), nullable=False), sa.Column("given_name", sa.String(240)),
        sa.Column("family_name", sa.String(240)), sa.Column("professional_title", sa.String(120)),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT")),
        sa.Column("telephone", sa.String(80)), sa.Column("email", sa.String(254)),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        timestamp("created_at"), timestamp("modified_at"), attribution("created_by", False),
        attribution("modified_by", False),
    )
    op.create_index("ix_referring_physicians_organization_id", "referring_physicians", ["organization_id"])
    op.execute("""CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON referring_physicians
                  FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('id', 'created_at', 'created_by')""")
    for table in ("organizations", "referring_physicians"):
        op.execute(f"""CREATE TRIGGER pathodesk_retain_rows BEFORE DELETE ON {table}
                       FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields()""")
        op.execute(f"""CREATE TRIGGER pathodesk_retain_table BEFORE TRUNCATE ON {table}
                       FOR EACH STATEMENT EXECUTE FUNCTION pathodesk_protect_fields()""")
    op.add_column("cases", sa.Column("requesting_physician_id", sa.Uuid(),
                                    sa.ForeignKey("referring_physicians.id", ondelete="RESTRICT")))
    op.add_column("cases", sa.Column("referring_organization_name", sa.String()))
    op.create_index("ix_cases_requesting_physician_id", "cases", ["requesting_physician_id"])
    op.execute("""UPDATE cases c SET referring_organization_name = o.name
                  FROM organizations o WHERE c.organization_id = o.id""")
    op.execute("""UPDATE organizations o SET referral_eligible = true
                  WHERE EXISTS (SELECT 1 FROM cases c WHERE c.organization_id = o.id)""")
    connection = op.get_bind()
    for role, codes in GRANTS.items():
        for code in codes:
            connection.execute(sa.text("""
                INSERT INTO permissions (id, code) VALUES (:id, :code) ON CONFLICT (code) DO NOTHING
            """), {"id": uuid.uuid5(LAB, code), "code": code})
            connection.execute(sa.text("""
                INSERT INTO role_permissions (role_id, permission_id)
                SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
                WHERE r.name = :role AND p.code = :code ON CONFLICT DO NOTHING
            """), {"role": role, "code": code})


def downgrade():
    # Older application versions ignore the retained permission catalogue entries.
    op.drop_index("ix_cases_requesting_physician_id", table_name="cases")
    op.drop_column("cases", "requesting_physician_id")
    op.drop_column("cases", "referring_organization_name")
    op.drop_table("referring_physicians")
    op.execute("DROP TRIGGER pathodesk_retain_rows ON organizations")
    op.execute("DROP TRIGGER pathodesk_retain_table ON organizations")
    for field in ("referral_eligible", "modified_by", "created_by"):
        op.drop_column("organizations", field)
    for field in (*PROFILE, "modified_by", "modified_at"):
        op.drop_column("laboratories", field)
