import uuid
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import security
from app.model import Consent, Contact, User
from app.model.errors import ConflictError, NotFoundError
from app.repository.audit_repository import AuditRepository
from app.repository.contact_repository import ContactRepository
from app.service.crm_rules import merged_consent, normalize

SEARCH_LIMIT = 20


class ContactService:
    def __init__(self, db: Session, organization_id: uuid.UUID):
        self.db = db
        self.organization_id = organization_id
        self.contacts = ContactRepository(db, organization_id)
        self.audit = AuditRepository(db)

    def create(self, actor: User, *, name: str, phone: str | None, email: str | None) -> Contact:
        contact = self.add(name=name, phone=phone, email=email)
        return self._save(actor, contact, "contact.created")

    def add(self, *, name: str, phone: str | None, email: str | None) -> Contact:
        """Só prepara o contato: quem chama grava."""
        contact = Contact(
            id=uuid.uuid4(), organization_id=self.organization_id, consent=Consent.UNKNOWN
        )
        self._fill(contact, name, phone, email)
        self.db.add(contact)
        return contact

    def find(self, *, phone: str | None, email: str | None) -> Contact | None:
        """Pelo telefone. O e-mail só decide sem telefone: famílias costumam dividir o mesmo."""
        if phone:
            found = self.contacts.by_index(phone=self._index("phone", phone))
        else:
            found = self.contacts.by_index(email=self._index("email", (email or "").lower()))
        return found[0] if found else None

    def merge_consent(self, contact: Contact, consent: Consent, origin: str) -> None:
        """Aplica o que veio de fora, sem nunca desfazer uma recusa."""
        result = merged_consent(contact.consent, consent)
        if result != contact.consent:
            self._set_consent(contact, result, origin)

    def set_consent(self, actor: User, contact_id: uuid.UUID, consent: Consent) -> Contact:
        contact = self.contacts.get(contact_id, lock=True)
        if not contact:
            raise NotFoundError("Contato não encontrado")
        self._set_consent(contact, consent, "Registrado na tela")
        return self._save(actor, contact, f"contact.consent_{consent}")

    def edit(
        self,
        actor: User,
        contact_id: uuid.UUID,
        *,
        name: str,
        phone: str | None,
        email: str | None,
    ) -> Contact:
        contact = self.contacts.get(contact_id, lock=True)
        if not contact:
            raise NotFoundError("Contato não encontrado")
        self._fill(contact, name, phone, email)
        return self._save(actor, contact, "contact.edited")

    def view(self, actor: User, contact_id: uuid.UUID) -> Contact:
        contact = self._get(contact_id)
        self._log(actor, "contact.viewed", contact.id)
        return contact

    def list(self, actor: User, *, before: uuid.UUID | None, limit: int) -> "list[Contact]":
        cursor = self._get(before) if before else None
        found = self.contacts.list(before=cursor, limit=limit)
        self._log(actor, "contact.listed", self.organization_id, len(found))
        return found

    def search(
        self, actor: User, *, name: str | None, phone: str | None, email: str | None
    ) -> "list[Contact]":
        if phone:
            found = self.contacts.by_index(phone=self._index("phone", phone))
        elif email:
            found = self.contacts.by_index(email=self._index("email", email.lower()))
        else:
            found = self._search_name(name or "")
        self._log(actor, "contact.searched", self.organization_id, len(found))
        return found

    def _search_name(self, name: str) -> "list[Contact]":
        words = normalize(name).split()
        matches = [
            contact_id
            for contact_id, stored in self.contacts.names()
            if all(word in normalize(stored) for word in words)
        ]
        found = self.contacts.get_many(matches[:SEARCH_LIMIT])
        return sorted(found, key=lambda c: normalize(c.name))

    def _get(self, contact_id: uuid.UUID) -> Contact:
        contact = self.contacts.get(contact_id)
        if not contact:
            raise NotFoundError("Contato não encontrado")
        return contact

    def _index(self, field: str, value: str) -> str:
        return security.search_index(self.organization_id, field, value)

    def _fill(self, contact: Contact, name: str, phone: str | None, email: str | None) -> None:
        email = email.lower() if email else None
        contact.name, contact.phone, contact.email = name, phone, email
        contact.phone_index = self._index("phone", phone) if phone else None
        contact.email_index = self._index("email", email) if email else None

    @staticmethod
    def _set_consent(contact: Contact, consent: str, origin: str) -> None:
        known = consent != Consent.UNKNOWN
        contact.consent = consent
        contact.consent_at = datetime.now(UTC) if known else None
        contact.consent_origin = origin if known else None

    def _save(self, actor: User, contact: Contact, action: str) -> Contact:
        try:
            self.db.flush()
        except IntegrityError as error:
            self.db.rollback()
            raise ConflictError("Já existe um contato com este telefone", "phone") from error
        self._log(actor, action, contact.id)
        return contact

    def _log(self, actor: User, action: str, target: uuid.UUID, count: int | None = None) -> None:
        detail = f"{count} contatos" if count is not None else None
        self.audit.add(action, actor_id=actor.id, target_id=target, detail=detail)
        self.db.commit()
