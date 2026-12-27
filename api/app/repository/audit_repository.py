import uuid

from sqlalchemy.orm import Session

from app.model import AuditLog


class AuditRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(
        self,
        action: str,
        *,
        actor_id: uuid.UUID | None,
        target_id: uuid.UUID | None = None,
        detail: str | None = None,
    ) -> None:
        self.db.add(AuditLog(action=action, actor_id=actor_id, target_id=target_id, detail=detail))
