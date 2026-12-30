"""agenda"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Permite comparar o profissional na mesma restrição que compara o horário.
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.create_table(
        "professionals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "id", name="uq_professionals_organization_id"),
    )
    op.create_index(
        "uq_professionals_name",
        "professionals",
        ["organization_id", sa.text("lower(name)")],
        unique=True,
    )
    op.create_table(
        "appointments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("opportunity_id", sa.Uuid(), nullable=False),
        sa.Column("professional_id", sa.Uuid(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "status IN ('scheduled', 'confirmed', 'attended', 'missed', 'canceled')",
            name="ck_appointments_status",
        ),
        sa.CheckConstraint("ends_at > starts_at", name="ck_appointments_period"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["organization_id", "opportunity_id"],
            ["opportunities.organization_id", "opportunities.id"],
            name="fk_appointments_opportunity",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "professional_id"],
            ["professionals.organization_id", "professionals.id"],
            name="fk_appointments_professional",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "id", name="uq_appointments_organization_id"),
        sa.UniqueConstraint("organization_id", "request_id", name="uq_appointments_request"),
    )
    op.execute(
        "ALTER TABLE appointments ADD CONSTRAINT ex_appointments_professional"
        " EXCLUDE USING gist (professional_id WITH =, tstzrange(starts_at, ends_at) WITH &&)"
        " WHERE (status IN ('scheduled', 'confirmed', 'attended'))"
    )
    op.create_index(
        "uq_appointments_upcoming",
        "appointments",
        ["opportunity_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('scheduled', 'confirmed')"),
    )
    op.create_index("ix_appointments_opportunity", "appointments", ["opportunity_id", "starts_at"])
    op.create_index(
        "ix_appointments_agenda", "appointments", ["organization_id", "starts_at", "id"]
    )
    for table in ("professionals", "appointments"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant ON {table}"
            " USING (organization_id IN (SELECT id FROM organizations))"
        )
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO checkout_app")

    op.add_column("tasks", sa.Column("appointment_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_tasks_appointment",
        "tasks",
        "appointments",
        ["organization_id", "appointment_id"],
        ["organization_id", "id"],
    )
    op.add_column(
        "opportunity_events",
        sa.Column("appointment_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("stages", sa.Column("appointment", sa.String(10), nullable=True))
    op.create_check_constraint(
        "ck_stages_appointment", "stages", "appointment IN ('scheduled', 'confirmed', 'attended')"
    )
    # As clínicas que já existem começam com as etapas padrão ligadas à agenda.
    op.execute(
        "UPDATE stages SET appointment = CASE lower(name) WHEN 'agendado' THEN 'scheduled'"
        " WHEN 'confirmado' THEN 'confirmed' ELSE 'attended' END"
        " WHERE active AND position > 0 AND lower(name) IN ('agendado', 'confirmado', 'compareceu')"
    )


def downgrade() -> None:
    op.drop_constraint("ck_stages_appointment", "stages", type_="check")
    op.drop_column("stages", "appointment")
    op.drop_column("opportunity_events", "appointment_at")
    op.drop_constraint("fk_tasks_appointment", "tasks", type_="foreignkey")
    op.drop_column("tasks", "appointment_id")
    op.drop_table("appointments")
    op.drop_table("professionals")
    op.execute("DROP EXTENSION btree_gist")
