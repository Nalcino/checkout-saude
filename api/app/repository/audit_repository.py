import uuid
from datetime import datetime

from sqlalchemy import func, select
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

    def has(self, action: str, target_id: uuid.UUID, detail: str) -> bool:
        query = select(AuditLog.id).where(
            AuditLog.action == action, AuditLog.target_id == target_id, AuditLog.detail == detail
        )
        return self.db.scalar(query.limit(1)) is not None

    def count(
        self,
        action: str,
        target_id: uuid.UUID,
        since: datetime,
        *,
        actor_id: uuid.UUID | None = None,
    ) -> int:
        query = select(func.count(AuditLog.id)).where(
            AuditLog.action == action, AuditLog.target_id == target_id, AuditLog.at >= since
        )
        if actor_id:
            query = query.where(AuditLog.actor_id == actor_id)
        return self.db.scalar(query) or 0
