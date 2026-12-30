"""prazo de resposta"""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Uma resposta pelo celular da clínica conclui o aviso, e não há usuário nela.
    op.drop_constraint("ck_tasks_done", "tasks", type_="check")
    op.create_check_constraint("ck_tasks_done", "tasks", "done_at IS NOT NULL OR done_by IS NULL")


def downgrade() -> None:
    op.drop_constraint("ck_tasks_done", "tasks", type_="check")
    # NOT VALID: mantém as que já foram concluídas pelo celular.
    op.execute(
        "ALTER TABLE tasks ADD CONSTRAINT ck_tasks_done "
        "CHECK ((done_at IS NULL) = (done_by IS NULL)) NOT VALID"
    )
