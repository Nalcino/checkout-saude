import os

from alembic import context
from sqlalchemy import create_engine

from app.model import Base

# As migrations usam o dono do banco; a API usa outro usuário, com menos permissões.
engine = create_engine(os.environ["MIGRATION_DATABASE_URL"], hide_parameters=True)

with engine.connect() as connection:
    context.configure(
        connection=connection, target_metadata=Base.metadata, compare_server_default=True
    )
    with context.begin_transaction():
        context.run_migrations()
