"""meta lead ads"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("lead_sources", sa.Column("page_id", sa.String(30), nullable=True))
    op.add_column("lead_sources", sa.Column("page_name", sa.String(200), nullable=True))
    op.create_index(
        "uq_lead_sources_page",
        "lead_sources",
        ["organization_id"],
        unique=True,
        postgresql_where=sa.text("page_id IS NOT NULL"),
    )
    op.create_check_constraint(
        "ck_lead_sources_kind", "lead_sources", "NOT whatsapp OR page_id IS NULL"
    )


def downgrade() -> None:
    op.drop_constraint("ck_lead_sources_kind", "lead_sources", type_="check")
    op.drop_index("uq_lead_sources_page", "lead_sources")
    op.drop_column("lead_sources", "page_name")
    op.drop_column("lead_sources", "page_id")
