import uuid

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.model import LeadSource, LeadSourceOwner, Role, User


class LeadSourceRepository:
    def __init__(self, db: Session, organization_id: uuid.UUID):
        self.db = db
        self.organization_id = organization_id
        self._mine = select(LeadSource).where(LeadSource.organization_id == organization_id)

    def list(self) -> "list[LeadSource]":
        """As que enviam leads por código. O WhatsApp e a Meta têm a própria tela."""
        query = self._mine.where(LeadSource.whatsapp.is_(False), LeadSource.page_id.is_(None))
        return [*self.db.scalars(query.order_by(LeadSource.name, LeadSource.id))]

    def whatsapp(self, *, lock: bool = False) -> LeadSource | None:
        return self._one(self._mine.where(LeadSource.whatsapp), lock=lock)

    def page(self, *, lock: bool = False) -> LeadSource | None:
        """A página do Facebook da clínica, mesmo desligada."""
        return self._one(self._mine.where(LeadSource.page_id.is_not(None)), lock=lock)

    def _one(self, query: Select[tuple[LeadSource]], *, lock: bool) -> LeadSource | None:
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        return self.db.scalar(query)

    def get_locked(self, source_id: uuid.UUID) -> LeadSource | None:
        query = self._mine.where(LeadSource.id == source_id).with_for_update()
        return self.db.scalar(query.execution_options(populate_existing=True))

    def feeds(self, pipeline_id: uuid.UUID) -> bool:
        """Há uma integração ativa enviando leads para este funil?"""
        query = self._mine.where(LeadSource.pipeline_id == pipeline_id, LeadSource.active)
        return self.db.scalar(query.limit(1)) is not None

    def owners(self, source_id: uuid.UUID) -> "list[tuple[LeadSourceOwner, User]]":
        """Quem está na fila e pode receber, começando pelo próximo."""
        query = (
            select(LeadSourceOwner, User)
            .join(User, User.id == LeadSourceOwner.user_id)
            .where(
                LeadSourceOwner.organization_id == self.organization_id,
                LeadSourceOwner.source_id == source_id,
                User.role == Role.OPERATOR,
                User.active,
            )
            .order_by(LeadSourceOwner.last_assigned_at.asc().nulls_first(), User.name, User.id)
        )
        return [tuple(row) for row in self.db.execute(query)]

    def set_owners(self, source_id: uuid.UUID, user_ids: set[uuid.UUID]) -> None:
        """Quem já estava na fila mantém a vez."""
        query = select(LeadSourceOwner).where(
            LeadSourceOwner.organization_id == self.organization_id,
            LeadSourceOwner.source_id == source_id,
        )
        current = {owner.user_id: owner for owner in self.db.scalars(query)}
        for user_id in current.keys() - user_ids:
            self.db.delete(current[user_id])
        for user_id in user_ids - current.keys():
            self.db.add(
                LeadSourceOwner(
                    source_id=source_id, user_id=user_id, organization_id=self.organization_id
                )
            )
        self.db.flush()


def by_token(db: Session, token_hash: str) -> LeadSource | None:
    """A única busca sem clínica: é o código que diz de qual clínica se trata."""
    return db.scalar(select(LeadSource).where(LeadSource.token_hash == token_hash))
