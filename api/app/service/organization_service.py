import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.model import Organization, User
from app.model.errors import ConflictError, NotFoundError
from app.repository.audit_repository import AuditRepository
from app.repository.organization_repository import OrganizationRepository
from app.service.pipeline_service import PipelineService


class OrganizationService:
    def __init__(self, db: Session):
        self.db = db
        self.organizations = OrganizationRepository(db)
        self.audit = AuditRepository(db)

    def list(self) -> list[Organization]:
        return self.organizations.list_visible()

    def get(self, organization_id: uuid.UUID) -> Organization:
        organization = self.organizations.get_visible(organization_id)
        if not organization:
            # Igual para inexistente e sem acesso: não confirma que a clínica existe.
            raise NotFoundError("Clínica não encontrada")
        return organization

    def create(self, actor: User, name: str) -> Organization:
        organization = Organization(id=uuid.uuid4(), name=name, active=True)
        self.db.add(organization)
        self._flush()
        PipelineService(self.db, organization.id).add_defaults()
        return self._save(actor, organization, "organization.created")

    def rename(self, actor: User, organization_id: uuid.UUID, name: str) -> Organization:
        organization = self.get(organization_id)
        organization.name = name
        return self._save(actor, organization, "organization.renamed")

    def set_active(self, actor: User, organization_id: uuid.UUID, active: bool) -> Organization:
        """Desativar corta na hora o acesso de operadores e clientes, sem apagar nada."""
        organization = self.get(organization_id)
        organization.active = active
        action = "organization.activated" if active else "organization.deactivated"
        return self._save(actor, organization, action)

    def _save(self, actor: User, organization: Organization, action: str) -> Organization:
        self._flush()
        self.audit.add(action, actor_id=actor.id, target_id=organization.id)
        self.db.commit()
        return organization

    def _flush(self) -> None:
        try:
            self.db.flush()
        except IntegrityError as error:
            self.db.rollback()
            raise ConflictError("Já existe uma clínica com este nome", "name") from error
