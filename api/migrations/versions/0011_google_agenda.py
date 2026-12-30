"""google agenda"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

RECEIVED = "NULLIF(current_setting('app.lead_token_hash', true), '')"


def upgrade() -> None:
    op.create_table(
        "google_links",
        sa.Column("professional_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("link_hash", sa.String(64), nullable=True),
        sa.Column("link_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("state_hash", sa.String(64), nullable=True),
        sa.Column("state_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verifier", sa.Text(), nullable=True),
        sa.Column("refresh_token", sa.Text(), nullable=True),
        sa.Column("calendar_id", sa.Text(), nullable=True),
        sa.Column("calendar_name", sa.Text(), nullable=True),
        sa.Column("target_id", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "status IN ('waiting', 'connected', 'broken', 'off')", name="ck_google_links_status"
        ),
        sa.CheckConstraint(
            "status <> 'connected' OR (refresh_token IS NOT NULL"
            " AND calendar_id IS NOT NULL AND target_id IS NOT NULL)",
            name="ck_google_links_connected",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(
            ["organization_id", "professional_id"],
            ["professionals.organization_id", "professionals.id"],
            name="fk_google_links_professional",
        ),
        sa.PrimaryKeyConstraint("professional_id"),
        sa.UniqueConstraint("link_hash"),
        sa.UniqueConstraint("state_hash"),
    )
    op.create_table(
        "google_events",
        sa.Column("appointment_id", sa.Uuid(), nullable=False),
        sa.Column("professional_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(
            ["organization_id", "appointment_id"],
            ["appointments.organization_id", "appointments.id"],
            name="fk_google_events_appointment",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "professional_id"],
            ["professionals.organization_id", "professionals.id"],
            name="fk_google_events_professional",
        ),
        sa.PrimaryKeyConstraint("appointment_id", "professional_id"),
    )
    for table in ("google_links", "google_events"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant ON {table}"
            " USING (organization_id IN (SELECT id FROM organizations))"
        )
    # Quem abre o link não tem conta: antes de saber a clínica, só enxerga a linha do código dele.
    op.execute(
        "CREATE POLICY token ON google_links FOR SELECT"
        f" USING (link_hash = {RECEIVED} OR state_hash = {RECEIVED})"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON google_links TO checkout_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON google_events TO checkout_app")


def downgrade() -> None:
    op.drop_table("google_events")
    op.drop_table("google_links")
