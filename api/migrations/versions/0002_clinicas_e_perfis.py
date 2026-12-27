"""clínicas, vínculos e novos perfis"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# Definidas pela API no início de cada transação (app/database.py). Ausentes, nada é visível.
ALL = "current_setting('app.all_organizations', true) = 'on'"
ME = "NULLIF(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    # As cobranças do primeiro escopo saem. A API nunca foi publicada com elas.
    op.drop_table("charges")
    op.drop_table("professional_profiles")

    op.drop_constraint("ck_users_role", "users")
    op.execute(
        "UPDATE users SET role = CASE role WHEN 'admin' THEN 'superadmin'"
        " WHEN 'seller' THEN 'operator' ELSE 'client' END"
    )
    op.create_check_constraint(
        "ck_users_role", "users", "role IN ('superadmin', 'manager', 'operator', 'client')"
    )

    op.create_table(
        "organizations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("uq_organizations_name", "organizations", [sa.text("lower(name)")], unique=True)
    op.create_table(
        "memberships",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column(
            "organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), primary_key=True
        ),
    )
    op.create_index("ix_memberships_organization_id", "memberships", ["organization_id"])

    # Isolamento no próprio banco: uma consulta sem filtro no código não vaza outra clínica.
    # Tabelas futuras com dados de clínica usam:
    #   USING (organization_id IN (SELECT id FROM organizations))
    # A subconsulta passa por estas mesmas políticas.
    op.execute("ALTER TABLE organizations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE memberships ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY staff ON organizations USING ({ALL})")
    op.execute(f"CREATE POLICY staff ON memberships USING ({ALL})")
    op.execute(f"CREATE POLICY own ON memberships FOR SELECT USING (user_id = {ME})")
    op.execute(
        "CREATE POLICY member ON organizations FOR SELECT USING ("
        "active AND EXISTS (SELECT 1 FROM memberships m"
        f" WHERE m.organization_id = organizations.id AND m.user_id = {ME}))"
    )

    op.execute("GRANT SELECT, INSERT, UPDATE ON organizations TO checkout_app")
    op.execute("GRANT SELECT, INSERT, DELETE ON memberships TO checkout_app")


def downgrade() -> None:
    raise NotImplementedError("As tabelas removidas não podem ser recuperadas por downgrade")
