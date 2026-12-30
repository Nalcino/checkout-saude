import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.model import Direction, Message, User


class MessageRepository:
    def __init__(self, db: Session, organization_id: uuid.UUID):
        self.db = db
        self._mine = select(Message).where(Message.organization_id == organization_id)

    def by_external(self, external_id: str) -> Message | None:
        """Trava a mensagem: o envio e o aviso de entrega podem chegar juntos."""
        query = self._mine.where(Message.external_id == external_id).with_for_update()
        return self.db.scalar(query.execution_options(populate_existing=True))

    def latest(self, contact_id: uuid.UUID, limit: int) -> list[tuple[Message, str | None]]:
        """As mais recentes, da mais antiga para a mais nova, com o nome de quem enviou."""
        query = (
            self._mine.add_columns(User.name)
            .outerjoin(User, User.id == Message.sender_id)
            .where(Message.contact_id == contact_id)
            .order_by(Message.at.desc(), Message.position.desc())
            .limit(limit)
        )
        return [tuple(row) for row in reversed(self.db.execute(query).all())]

    def any(self, contact_id: uuid.UUID) -> bool:
        query = self._mine.where(Message.contact_id == contact_id)
        return self.db.scalar(query.limit(1)) is not None

    def wrote(self, contact_id: uuid.UUID) -> bool:
        """Esta pessoa já escreveu para a clínica?"""
        query = self._mine.where(
            Message.contact_id == contact_id, Message.direction == Direction.IN
        )
        return self.db.scalar(query.limit(1)) is not None

    def sent_since(self, start: datetime) -> int:
        mine = self._mine.where(Message.sender_id.is_not(None), Message.at >= start).subquery()
        return self.db.scalar(select(func.count()).select_from(mine)) or 0
