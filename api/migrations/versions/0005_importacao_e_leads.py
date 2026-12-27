"""importacao e leads"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "contacts",
        sa.Column("consent", sa.String(10), nullable=False, server_default="unknown"),
    )
    op.alter_column("contacts", "consent", server_default=None)
    op.add_column("contacts", sa.Column("consent_at", sa.DateTime(timezone=True)))
    op.add_column("contacts", sa.Column("consent_origin", sa.String(80)))
    op.create_check_constraint(
        "ck_contacts_consent", "contacts", "consent IN ('unknown', 'granted', 'refused')"
    )
    op.create_check_constraint(
        "ck_contacts_consent_known",
        "contacts",
        "(consent = 'unknown') = (consent_at IS NULL)"
        " AND (consent = 'unknown') = (consent_origin IS NULL)",
    )

    op.add_column("opportunities", sa.Column("source", sa.String(80)))
    op.add_column("opportunity_events", sa.Column("request_id", sa.Uuid()))
    op.create_unique_constraint(
        "uq_opportunity_events_request", "opportunity_events", ["organization_id", "request_id"]
    )
    # Vazios quando quem agiu foi uma integração.
    op.alter_column("opportunity_events", "actor_id", nullable=True)
    op.alter_column("tasks", "created_by", nullable=True)

    op.create_table(
        "lead_sources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("pipeline_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("last_received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("window_count", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(
            ["organization_id", "pipeline_id"],
            ["pipelines.organization_id", "pipelines.id"],
            name="fk_lead_sources_pipeline",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_lead_sources_token"),
    )
    op.create_index(
        "uq_lead_sources_name",
        "lead_sources",
        ["organization_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.execute("ALTER TABLE lead_sources ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant ON lead_sources"
        " USING (organization_id IN (SELECT id FROM organizations))"
    )
    # Antes de saber a clínica, a API só enxerga a linha do código que recebeu.
    op.execute(
        "CREATE POLICY token ON lead_sources FOR SELECT USING ("
        "token_hash = NULLIF(current_setting('app.lead_token_hash', true), ''))"
    )
    # Depois, só a clínica dona do código, e apenas enquanto estiver ativa.
    op.execute(
        "CREATE POLICY integration ON organizations FOR SELECT USING ("
        "active AND id = NULLIF(current_setting('app.organization_id', true), '')::uuid)"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON lead_sources TO checkout_app")


def downgrade() -> None:
    raise NotImplementedError("Registros de integrações não têm autor e não cabem na versão antiga")
