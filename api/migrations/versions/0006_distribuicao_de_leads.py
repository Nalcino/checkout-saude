"""distribuicao de leads"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_lead_sources_organization_id", "lead_sources", ["organization_id", "id"]
    )
    op.create_table(
        "lead_source_owners",
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("last_assigned_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_id"],
            ["lead_sources.organization_id", "lead_sources.id"],
            name="fk_lead_source_owners_source",
        ),
        # Quem perde o acesso à clínica sai da fila junto.
        sa.ForeignKeyConstraint(
            ["user_id", "organization_id"],
            ["memberships.user_id", "memberships.organization_id"],
            name="fk_lead_source_owners_membership",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("source_id", "user_id"),
    )
    op.create_index(
        "ix_lead_source_owners_membership", "lead_source_owners", ["user_id", "organization_id"]
    )
    op.execute("ALTER TABLE lead_source_owners ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant ON lead_source_owners"
        " USING (organization_id IN (SELECT id FROM organizations))"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON lead_source_owners TO checkout_app")


def downgrade() -> None:
    op.drop_table("lead_source_owners")
    op.drop_constraint("uq_lead_sources_organization_id", "lead_sources")
