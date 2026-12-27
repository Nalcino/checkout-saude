import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.model import Organization


class OrganizationRepository:
    """Sem filtro por usuário aqui: as políticas do PostgreSQL só devolvem o que ele alcança."""

    def __init__(self, db: Session):
        self.db = db

    def list_visible(self) -> list[Organization]:
        return list(
            self.db.scalars(select(Organization).order_by(Organization.name, Organization.id))
        )

    def get_visible(self, organization_id: uuid.UUID) -> Organization | None:
        return self.db.scalar(select(Organization).where(Organization.id == organization_id))

    def get_many(self, ids: set[uuid.UUID]) -> list[Organization]:
        return list(self.db.scalars(select(Organization).where(Organization.id.in_(ids))))
