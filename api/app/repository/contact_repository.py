import uuid

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from app.model import Contact


class ContactRepository:
    """O filtro por clínica aqui se soma às políticas do PostgreSQL."""

    def __init__(self, db: Session, organization_id: uuid.UUID):
        self.db = db
        self._mine = select(Contact).where(Contact.organization_id == organization_id)
        self._organization_id = organization_id

    def get(self, contact_id: uuid.UUID, *, lock: bool = False) -> Contact | None:
        query = self._mine.where(Contact.id == contact_id)
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        return self.db.scalar(query)

    def list(self, *, before: Contact | None, limit: int) -> "list[Contact]":
        query = self._mine
        if before:
            query = query.where(
                tuple_(Contact.created_at, Contact.id) < tuple_(before.created_at, before.id)
            )
        query = query.order_by(Contact.created_at.desc(), Contact.id.desc()).limit(limit)
        return [*self.db.scalars(query)]

    def by_index(self, *, phone: str | None = None, email: str | None = None) -> "list[Contact]":
        if phone:
            return [*self.db.scalars(self._mine.where(Contact.phone_index == phone))]
        query = self._mine.where(Contact.email_index == email).order_by(Contact.created_at)
        return [*self.db.scalars(query.limit(20))]

    def names(self) -> "list[tuple[uuid.UUID, str]]":
        """Nomes decifrados: o banco não consegue procurar trechos de um texto cifrado."""
        query = select(Contact.id, Contact.name).where(
            Contact.organization_id == self._organization_id
        )
        return [(row.id, row.name) for row in self.db.execute(query)]

    def get_many(self, ids: "list[uuid.UUID]") -> "list[Contact]":
        return [*self.db.scalars(self._mine.where(Contact.id.in_(ids)))]
