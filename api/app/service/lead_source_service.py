import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import security
from app.database import set_integration
from app.model import LeadSource, User
from app.model.errors import ConflictError, InvalidError, NotFoundError, UnauthenticatedError
from app.repository.audit_repository import AuditRepository
from app.repository.lead_source_repository import LeadSourceRepository, by_token
from app.repository.organization_repository import OrganizationRepository
from app.repository.pipeline_repository import PipelineRepository


class LeadSourceService:
    def __init__(self, db: Session, organization_id: uuid.UUID):
        self.db = db
        self.organization_id = organization_id
        self.sources = LeadSourceRepository(db, organization_id)
        self.pipelines = PipelineRepository(db, organization_id)
        self.audit = AuditRepository(db)

    def list(self) -> "list[LeadSource]":
        return self.sources.list()

    def create(self, actor: User, *, name: str, pipeline_id: uuid.UUID) -> tuple[LeadSource, str]:
        """Devolve o código em claro uma única vez: o banco guarda só o hash."""
        self._check_pipeline(pipeline_id)
        token = security.new_token()
        source = LeadSource(
            id=uuid.uuid4(),
            organization_id=self.organization_id,
            pipeline_id=pipeline_id,
            name=name,
            token_hash=security.digest(token),
            active=True,
            window_count=0,
        )
        self.db.add(source)
        try:
            self.db.flush()
        except IntegrityError as error:
            self.db.rollback()
            raise ConflictError("Já existe uma integração com este nome", "name") from error
        return self._save(actor, source, "lead_source.created"), token

    def set_active(self, actor: User, source_id: uuid.UUID, active: bool) -> LeadSource:
        source = self._get(source_id)
        if active:
            self._check_pipeline(source.pipeline_id)
        source.active = active
        action = "lead_source.activated" if active else "lead_source.deactivated"
        return self._save(actor, source, action)

    def renew_token(self, actor: User, source_id: uuid.UUID) -> str:
        """O código anterior deixa de valer na hora."""
        source = self._get(source_id)
        token = security.new_token()
        source.token_hash = security.digest(token)
        self._save(actor, source, "lead_source.token_renewed")
        return token

    def _get(self, source_id: uuid.UUID) -> LeadSource:
        source = self.sources.get_locked(source_id)
        if not source:
            raise NotFoundError("Integração não encontrada")
        return source

    def _check_pipeline(self, pipeline_id: uuid.UUID) -> None:
        # A trava impede desativar o funil neste mesmo instante.
        pipeline = self.pipelines.get_locked(pipeline_id, shared=True)
        if not pipeline or not pipeline.active:
            raise InvalidError("Funil não encontrado ou desativado", "pipeline_id")

    def _save(self, actor: User, source: LeadSource, action: str) -> LeadSource:
        self.audit.add(action, actor_id=actor.id, target_id=source.id)
        self.db.commit()
        return source


def authenticate(db: Session, token: str | None) -> LeadSource:
    """Descobre a integração pelo código e passa a enxergar só a clínica dela."""
    if token:
        token_hash = security.digest(token)
        set_integration(db, token_hash)
        source = by_token(db, token_hash)
        if source and source.active:
            set_integration(db, token_hash, source.organization_id)
            if OrganizationRepository(db).get_visible(source.organization_id):
                return source
    # A mesma resposta para código errado, integração desligada e clínica desativada.
    raise UnauthenticatedError("Código de integração inválido")
