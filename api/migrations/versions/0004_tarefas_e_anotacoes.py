"""tarefas e anotacoes"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tasks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("opportunity_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("done_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint("(done_at IS NULL) = (done_by IS NULL)", name="ck_tasks_done"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["done_by"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["organization_id", "opportunity_id"],
            ["opportunities.organization_id", "opportunities.id"],
            name="fk_tasks_opportunity",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "request_id", name="uq_tasks_request"),
    )
    op.create_index("ix_tasks_opportunity", "tasks", ["opportunity_id", "due_at", "id"])
    op.create_index(
        "ix_tasks_pending",
        "tasks",
        ["organization_id", "due_at", "id"],
        postgresql_where=sa.text("done_at IS NULL"),
    )
    op.execute("ALTER TABLE tasks ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant ON tasks USING (organization_id IN (SELECT id FROM organizations))"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON tasks TO checkout_app")
    # Texto da anotação ou da tarefa, cifrado pela aplicação.
    op.add_column("opportunity_events", sa.Column("note", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("opportunity_events", "note")
    op.drop_table("tasks")
