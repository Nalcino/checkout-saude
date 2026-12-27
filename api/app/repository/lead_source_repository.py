import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.model import LeadSource


class LeadSourceRepository:
    def __init__(self, db: Session, organization_id: uuid.UUID):
        self.db = db
        self._mine = select(LeadSource).where(LeadSource.organization_id == organization_id)

    def list(self) -> "list[LeadSource]":
        return [*self.db.scalars(self._mine.order_by(LeadSource.name, LeadSource.id))]

    def get_locked(self, source_id: uuid.UUID) -> LeadSource | None:
        query = self._mine.where(LeadSource.id == source_id).with_for_update()
        return self.db.scalar(query.execution_options(populate_existing=True))

    def feeds(self, pipeline_id: uuid.UUID) -> bool:
        """Há uma integração ativa enviando leads para este funil?"""
        query = self._mine.where(LeadSource.pipeline_id == pipeline_id, LeadSource.active)
        return self.db.scalar(query.limit(1)) is not None


def by_token(db: Session, token_hash: str) -> LeadSource | None:
    """A única busca sem clínica: é o código que diz de qual clínica se trata."""
    return db.scalar(select(LeadSource).where(LeadSource.token_hash == token_hash))
