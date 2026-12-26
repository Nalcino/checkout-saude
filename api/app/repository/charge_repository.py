import uuid

from sqlalchemy import Select, false, select, tuple_
from sqlalchemy.orm import Session

from app.model import AuditLog, Charge, Role, User


class ChargeRepository:
    """Toda leitura passa por `_visible_to`: ninguém busca uma cobrança só pelo id."""

    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def _visible_to(user: User) -> Select[tuple[Charge]]:
        query = select(Charge)
        if user.role == Role.PROFESSIONAL:
            return query.where(Charge.professional_id == user.id)
        if user.role == Role.SELLER:
            return query.where(Charge.seller_id == user.id)
        return query.where(false())

    def get(self, user: User, charge_id: uuid.UUID, *, lock: bool = False) -> Charge | None:
        query = self._visible_to(user).where(Charge.id == charge_id)
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        return self.db.scalar(query)

    def list(
        self, user: User, *, status: str | None, before: Charge | None, limit: int
    ) -> list[Charge]:
        query = self._visible_to(user)
        if status:
            query = query.where(Charge.status == status)
        if before:
            query = query.where(
                tuple_(Charge.created_at, Charge.id) < tuple_(before.created_at, before.id)
            )
        return list(
            self.db.scalars(query.order_by(Charge.created_at.desc(), Charge.id.desc()).limit(limit))
        )

    def history(self, charge_id: uuid.UUID) -> "list[AuditLog]":
        return [
            *self.db.scalars(
                select(AuditLog)
                .where(AuditLog.target_id == charge_id, AuditLog.action != "charge.viewed")
                .order_by(AuditLog.id.desc())
            )
        ]
