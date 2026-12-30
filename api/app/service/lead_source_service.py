import uuid
from enum import StrEnum

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import security
from app.database import set_integration
from app.model import LeadSource, User
from app.model.errors import ConflictError, InvalidError, NotFoundError, UnauthenticatedError
from app.repository.audit_repository import AuditRepository
from app.repository.lead_source_repository import LeadSourceRepository, by_token
from app.repository.opportunity_repository import OpportunityRepository
from app.repository.organization_repository import OrganizationRepository
from app.repository.pipeline_repository import PipelineRepository


class Kind(StrEnum):
    CODE = "code"  # site, formulário ou outro sistema
    WHATSAPP = "whatsapp"
    PAGE = "page"  # página do Facebook


class LeadSourceService:
    def __init__(self, db: Session, organization_id: uuid.UUID):
        self.db = db
        self.organization_id = organization_id
        self.sources = LeadSourceRepository(db, organization_id)
        self.opportunities = OpportunityRepository(db, organization_id)
        self.pipelines = PipelineRepository(db, organization_id)
        self.audit = AuditRepository(db)

    def list(self) -> "list[LeadSource]":
        return self.sources.list()

    def owner_ids(self, source: LeadSource) -> "list[uuid.UUID]":
        return [user.id for _owner, user in self.sources.owners(source.id)]

    def create(
        self, actor: User, *, name: str, pipeline_id: uuid.UUID, owner_ids: "list[uuid.UUID]"
    ) -> tuple[LeadSource, str]:
        """Devolve o código em claro uma única vez: o banco guarda só o hash."""
        self._check_pipeline(pipeline_id)
        check_owners(self.opportunities, owner_ids)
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
        self.sources.set_owners(source.id, set(owner_ids))
        return self._save(actor, source, "lead_source.created"), token

    def prepare_whatsapp(
        self, *, name: str, pipeline_id: uuid.UUID, owner_ids: "list[uuid.UUID]"
    ) -> tuple[LeadSource, str]:
        """O número da clínica, com um código novo."""
        token = security.new_token()
        source = self.sources.whatsapp(lock=True) or self._new(name, whatsapp=True)
        self._prepare(source, token, pipeline_id, owner_ids)
        return source, token

    def prepare_page(
        self,
        *,
        name: str,
        page_id: str,
        page_name: str,
        pipeline_id: uuid.UUID,
        owner_ids: "list[uuid.UUID]",
    ) -> LeadSource:
        """A página do Facebook. O código sai do número dela: cada página, uma clínica só."""
        source = self.sources.page(lock=True) or self._new(name)
        source.page_id, source.page_name = page_id, page_name
        in_use = "Esta página já está ligada a outra clínica"
        self._prepare(source, security.page_code(page_id), pipeline_id, owner_ids, in_use=in_use)
        return source

    def _new(self, name: str, *, whatsapp: bool = False) -> LeadSource:
        return LeadSource(
            id=uuid.uuid4(),
            organization_id=self.organization_id,
            name=name,
            window_count=0,
            whatsapp=whatsapp,
        )

    def _prepare(
        self,
        source: LeadSource,
        token: str,
        pipeline_id: uuid.UUID,
        owner_ids: "list[uuid.UUID]",
        *,
        in_use: str = "",
    ) -> None:
        """Cria ou reaproveita. Sem commit: quem chama ainda precisa criar a conexão."""
        with self.db.no_autoflush:
            self._check_pipeline(pipeline_id)
            check_owners(self.opportunities, owner_ids)
        source.pipeline_id, source.active = pipeline_id, True
        source.token_hash = security.digest(token)
        name = source.name
        self.db.add(source)
        try:
            self.db.flush()
        except IntegrityError as error:
            self.db.rollback()
            if in_use and "uq_lead_sources_token" in str(error.orig):
                raise ConflictError(in_use, "page_id") from error
            raise ConflictError(f"Já existe uma integração chamada {name}") from error
        self.sources.set_owners(source.id, set(owner_ids))

    def set_owners(
        self, actor: User, source_id: uuid.UUID, owner_ids: "list[uuid.UUID]"
    ) -> LeadSource:
        """Entre quem os próximos leads são divididos. Os que já entraram não mudam."""
        source = self._get(source_id)
        check_owners(self.opportunities, owner_ids)
        self.sources.set_owners(source.id, set(owner_ids))
        return self._save(actor, source, "lead_source.owners_set")

    def set_active(self, actor: User, source_id: uuid.UUID, active: bool) -> LeadSource:
        source = self._get(source_id, by_code=True)
        if active:
            self._check_pipeline(source.pipeline_id)
        source.active = active
        action = "lead_source.activated" if active else "lead_source.deactivated"
        return self._save(actor, source, action)

    def renew_token(self, actor: User, source_id: uuid.UUID) -> str:
        """O código anterior deixa de valer na hora."""
        source = self._get(source_id, by_code=True)
        token = security.new_token()
        source.token_hash = security.digest(token)
        self._save(actor, source, "lead_source.token_renewed")
        return token

    def _get(self, source_id: uuid.UUID, *, by_code: bool = False) -> LeadSource:
        """by_code deixa de fora o WhatsApp e a Meta: só a conexão deles troca o código."""
        source = self.sources.get_locked(source_id)
        if not source or (by_code and kind_of(source) != Kind.CODE):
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


def check_owners(
    opportunities: OpportunityRepository, owner_ids: list[uuid.UUID]
) -> dict[uuid.UUID, User]:
    """Só operadores ativos da clínica recebem leads. Devolve os da clínica, por id."""
    operators = {user.id: user for user in opportunities.operators()}
    if not operators.keys() >= set(owner_ids):
        raise InvalidError("Escolha operadores ativos desta clínica", "owner_ids")
    return operators


def kind_of(source: LeadSource) -> Kind:
    if source.whatsapp:
        return Kind.WHATSAPP
    return Kind.PAGE if source.page_id else Kind.CODE


def authenticate(db: Session, token: str | None, kind: Kind = Kind.CODE) -> LeadSource:
    """Descobre a integração pelo código e passa a enxergar só a clínica dela.

    O código de um formulário não serve para enviar mensagens, nem o contrário.
    """
    if token:
        token_hash = security.digest(token)
        set_integration(db, token_hash)
        source = by_token(db, token_hash)
        if source and source.active and kind_of(source) == kind:
            set_integration(db, token_hash, source.organization_id)
            if OrganizationRepository(db).get_visible(source.organization_id):
                return source
    # A mesma resposta para código errado, integração desligada e clínica desativada.
    raise UnauthenticatedError("Código de integração inválido")
