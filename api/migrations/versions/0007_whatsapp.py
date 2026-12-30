"""whatsapp"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "lead_sources",
        sa.Column("whatsapp", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index(
        "uq_lead_sources_whatsapp",
        "lead_sources",
        ["organization_id"],
        unique=True,
        postgresql_where=sa.text("whatsapp"),
    )
    op.create_table(
        "messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.String(100), nullable=False),
        sa.Column("direction", sa.String(3), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("sender_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(10), nullable=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("position", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.CheckConstraint("direction IN ('in', 'out')", name="ck_messages_direction"),
        sa.CheckConstraint(
            "kind IN ('text', 'image', 'audio', 'video', 'document', 'other')",
            name="ck_messages_kind",
        ),
        sa.CheckConstraint(
            "CASE direction WHEN 'in' THEN status IS NULL AND sender_id IS NULL"
            " ELSE coalesce(status, '') IN ('sending', 'sent', 'delivered', 'read', 'failed') END",
            name="ck_messages_status",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contact_id"],
            ["contacts.organization_id", "contacts.id"],
            name="fk_messages_contact",
        ),
        sa.ForeignKeyConstraint(["sender_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "external_id", name="uq_messages_external"),
    )
    op.create_index(
        "ix_messages_conversation", "messages", ["organization_id", "contact_id", "at", "position"]
    )
    op.execute("ALTER TABLE messages ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant ON messages USING (organization_id IN (SELECT id FROM organizations))"
    )
    # Depois de gravada, só a situação da entrega muda: o texto não pode ser reescrito.
    op.execute("GRANT SELECT, INSERT, UPDATE (status) ON messages TO checkout_app")


def downgrade() -> None:
    raise NotImplementedError("As conversas não cabem na versão antiga")
