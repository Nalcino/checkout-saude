"""contatos funis e oportunidades"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TABLES = [
    "contacts",
    "pipelines",
    "stages",
    "loss_reasons",
    "opportunities",
    "opportunity_events",
]


def upgrade() -> None:
    op.create_table(
        "contacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("phone", sa.Text(), nullable=True),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("phone_index", sa.String(length=64), nullable=True),
        sa.Column("email_index", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("num_nonnulls(phone, email) >= 1", name="ck_contacts_reachable"),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "id", name="uq_contacts_organization_id"),
        sa.UniqueConstraint("organization_id", "phone_index", name="uq_contacts_phone"),
    )
    op.create_index(
        "ix_contacts_created", "contacts", ["organization_id", "created_at", "id"], unique=False
    )
    op.create_index(
        "ix_contacts_email", "contacts", ["organization_id", "email_index"], unique=False
    )
    op.create_table(
        "loss_reasons",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "id", name="uq_loss_reasons_organization_id"),
    )
    op.create_index(
        "uq_loss_reasons_name",
        "loss_reasons",
        ["organization_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.create_table(
        "pipelines",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "id", name="uq_pipelines_organization_id"),
    )
    op.create_index(
        "uq_pipelines_name",
        "pipelines",
        ["organization_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.create_table(
        "stages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("pipeline_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("won", sa.Boolean(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "pipeline_id"],
            ["pipelines.organization_id", "pipelines.id"],
            name="fk_stages_pipeline",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "pipeline_id", "id", name="uq_stages_pipeline"),
    )
    op.create_table(
        "opportunities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("pipeline_id", sa.Uuid(), nullable=False),
        sa.Column("stage_id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("value_cents", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("loss_reason_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("stage_changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'lost') = (loss_reason_id IS NOT NULL)", name="ck_opportunities_loss"
        ),
        sa.CheckConstraint(
            "(status = 'open') = (closed_at IS NULL)", name="ck_opportunities_closed"
        ),
        sa.CheckConstraint("status IN ('open', 'won', 'lost')", name="ck_opportunities_status"),
        sa.CheckConstraint("value_cents >= 0", name="ck_opportunities_value"),
        sa.ForeignKeyConstraint(
            ["organization_id", "contact_id"],
            ["contacts.organization_id", "contacts.id"],
            name="fk_opportunities_contact",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "loss_reason_id"],
            ["loss_reasons.organization_id", "loss_reasons.id"],
            name="fk_opportunities_loss_reason",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "pipeline_id", "stage_id"],
            ["stages.organization_id", "stages.pipeline_id", "stages.id"],
            name="fk_opportunities_stage",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "id", name="uq_opportunities_organization_id"),
        sa.UniqueConstraint("organization_id", "request_id", name="uq_opportunities_request"),
    )
    op.create_index(
        "ix_opportunities_board",
        "opportunities",
        ["stage_id", "status", "stage_changed_at", "id"],
        unique=False,
    )
    op.create_index(
        "ix_opportunities_contact", "opportunities", ["organization_id", "contact_id"], unique=False
    )
    op.create_index(
        "ix_opportunities_created",
        "opportunities",
        ["organization_id", "created_at", "id"],
        unique=False,
    )
    op.create_table(
        "opportunity_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("opportunity_id", sa.Uuid(), nullable=False),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("from_stage_id", sa.Uuid(), nullable=True),
        sa.Column("to_stage_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["from_stage_id"],
            ["stages.id"],
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "opportunity_id"],
            ["opportunities.organization_id", "opportunities.id"],
            name="fk_opportunity_events_opportunity",
        ),
        sa.ForeignKeyConstraint(
            ["to_stage_id"],
            ["stages.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_opportunity_events_opportunity",
        "opportunity_events",
        ["opportunity_id", "id"],
        unique=False,
    )

    # Mesma regra para todas: só as clínicas que o usuário alcança (políticas da 0002).
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant ON {table}"
            " USING (organization_id IN (SELECT id FROM organizations))"
        )
        op.execute(f"GRANT SELECT, INSERT ON {table} TO checkout_app")
        if table != "opportunity_events":  # o histórico só cresce
            op.execute(f"GRANT UPDATE ON {table} TO checkout_app")


def downgrade() -> None:
    op.drop_index("ix_opportunity_events_opportunity", table_name="opportunity_events")
    op.drop_table("opportunity_events")
    op.drop_index("ix_opportunities_created", table_name="opportunities")
    op.drop_index("ix_opportunities_contact", table_name="opportunities")
    op.drop_index("ix_opportunities_board", table_name="opportunities")
    op.drop_table("opportunities")
    op.drop_table("stages")
    op.drop_index("uq_pipelines_name", table_name="pipelines")
    op.drop_table("pipelines")
    op.drop_index("uq_loss_reasons_name", table_name="loss_reasons")
    op.drop_table("loss_reasons")
    op.drop_index("ix_contacts_email", table_name="contacts")
    op.drop_index("ix_contacts_created", table_name="contacts")
    op.drop_table("contacts")
