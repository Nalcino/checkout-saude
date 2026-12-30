import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, and_, func, or_, select, tuple_
from sqlalchemy.orm import Session, aliased

from app.model import (
    UPCOMING,
    Appointment,
    Contact,
    Membership,
    Opportunity,
    OpportunityEvent,
    OpportunityStatus,
    Role,
    Stage,
    Task,
    User,
)
from app.model.task import REPLY_SLA

BOARD_STATUSES = (OpportunityStatus.OPEN, OpportunityStatus.WON)


@dataclass(frozen=True)
class Card:
    """Oportunidade com os nomes que a tela mostra."""

    opportunity: Opportunity
    contact_name: str
    owner_name: str | None
    next_task: Task | None
    appointment_at: datetime | None


@dataclass(frozen=True)
class StageTotal:
    count: int
    value_cents: int


@dataclass(frozen=True)
class EventRow:
    at: datetime
    kind: str
    actor_name: str | None
    from_stage: str | None
    to_stage: str | None
    note: str | None
    appointment_at: datetime | None


class OpportunityRepository:
    def __init__(self, db: Session, organization_id: uuid.UUID):
        self.db = db
        self.organization_id = organization_id

    def _cards(self) -> Select:
        # Quem espera resposta vem antes até de uma tarefa mais atrasada.
        waiting = Task.created_by.is_(None) & (Task.due_at <= func.now() + REPLY_SLA)
        next_task = (
            select(Task.id)
            .where(Task.opportunity_id == Opportunity.id, Task.done_at.is_(None))
            .order_by(waiting.desc(), Task.due_at, Task.id)
            .limit(1)
            .correlate(Opportunity)
            .scalar_subquery()
        )
        return (
            select(Opportunity, Contact.name, User.name, Task, Appointment.starts_at)
            .join(Contact, Contact.id == Opportunity.contact_id)
            .outerjoin(User, User.id == Opportunity.owner_id)
            .outerjoin(Task, Task.id == next_task)
            # No máximo uma: o banco não aceita duas por acontecer.
            .outerjoin(
                Appointment,
                and_(
                    Appointment.opportunity_id == Opportunity.id, Appointment.status.in_(UPCOMING)
                ),
            )
            .where(Opportunity.organization_id == self.organization_id)
        )

    def _run(self, query: Select) -> "list[Card]":
        return [Card(*row) for row in self.db.execute(query)]

    def get_locked(self, opportunity_id: uuid.UUID) -> Opportunity | None:
        return self.db.scalar(
            select(Opportunity)
            .where(
                Opportunity.organization_id == self.organization_id,
                Opportunity.id == opportunity_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    def card(self, opportunity_id: uuid.UUID) -> Card | None:
        return next(iter(self._run(self._cards().where(Opportunity.id == opportunity_id))), None)

    def list(
        self, filters: "dict[str, object]", *, before: Opportunity | None, limit: int
    ) -> "list[Card]":
        query = self._cards()
        for column, value in filters.items():
            if value is not None:
                query = query.where(getattr(Opportunity, column) == value)
        if before:
            query = query.where(
                tuple_(Opportunity.created_at, Opportunity.id)
                < tuple_(before.created_at, before.id)
            )
        query = query.order_by(Opportunity.created_at.desc(), Opportunity.id.desc())
        return self._run(query.limit(limit))

    def board_cards(self, pipeline_id: uuid.UUID, per_stage: int) -> "list[Card]":
        """Os cards mais recentes de cada etapa, em uma única consulta."""
        rank = func.row_number().over(
            partition_by=Opportunity.stage_id,
            order_by=(Opportunity.stage_changed_at.desc(), Opportunity.id.desc()),
        )
        ranked = (
            select(Opportunity.id, rank.label("rank"))
            .where(
                Opportunity.organization_id == self.organization_id,
                Opportunity.pipeline_id == pipeline_id,
                Opportunity.status.in_(BOARD_STATUSES),
            )
            .subquery()
        )
        return self._run(
            self._cards()
            .join(ranked, ranked.c.id == Opportunity.id)
            .where(ranked.c.rank <= per_stage)
            .order_by(Opportunity.stage_changed_at.desc(), Opportunity.id.desc())
        )

    def board_totals(self, pipeline_id: uuid.UUID) -> "dict[uuid.UUID, StageTotal]":
        query = (
            select(
                Opportunity.stage_id,
                func.count(),
                func.coalesce(func.sum(Opportunity.value_cents), 0),
            )
            .where(
                Opportunity.organization_id == self.organization_id,
                Opportunity.pipeline_id == pipeline_id,
                Opportunity.status.in_(BOARD_STATUSES),
            )
            .group_by(Opportunity.stage_id)
        )
        return {row[0]: StageTotal(row[1], int(row[2])) for row in self.db.execute(query)}

    def open_of(self, contact_id: uuid.UUID, pipeline_id: uuid.UUID) -> Opportunity | None:
        query = select(Opportunity).where(
            Opportunity.organization_id == self.organization_id,
            Opportunity.contact_id == contact_id,
            Opportunity.pipeline_id == pipeline_id,
            Opportunity.status == OpportunityStatus.OPEN,
        )
        return self.db.scalar(query.order_by(Opportunity.created_at.desc()).limit(1))

    def in_progress(self, contact_id: uuid.UUID, won_since: datetime) -> Opportunity | None:
        """A que recebe uma mensagem nova: a aberta mais recente ou uma ganha há pouco."""
        query = select(Opportunity).where(
            Opportunity.organization_id == self.organization_id,
            Opportunity.contact_id == contact_id,
            or_(
                Opportunity.status == OpportunityStatus.OPEN,
                and_(
                    Opportunity.status == OpportunityStatus.WON, Opportunity.closed_at >= won_since
                ),
            ),
        )
        still_open = Opportunity.status == OpportunityStatus.OPEN
        return self.db.scalar(
            query.order_by(still_open.desc(), Opportunity.created_at.desc()).limit(1)
        )

    def was_recorded(self, request_id: uuid.UUID) -> bool:
        query = select(OpportunityEvent.id).where(
            OpportunityEvent.organization_id == self.organization_id,
            OpportunityEvent.request_id == request_id,
        )
        return self.db.scalar(query) is not None

    def events(self, opportunity_id: uuid.UUID) -> "list[EventRow]":
        origin, target = aliased(Stage), aliased(Stage)
        query = (
            select(
                OpportunityEvent.at,
                OpportunityEvent.kind,
                User.name,
                origin.name,
                target.name,
                OpportunityEvent.note,
                OpportunityEvent.appointment_at,
            )
            .outerjoin(User, User.id == OpportunityEvent.actor_id)
            .outerjoin(origin, origin.id == OpportunityEvent.from_stage_id)
            .outerjoin(target, target.id == OpportunityEvent.to_stage_id)
            .where(
                OpportunityEvent.organization_id == self.organization_id,
                OpportunityEvent.opportunity_id == opportunity_id,
            )
            .order_by(OpportunityEvent.id.desc())
        )
        return [EventRow(*row) for row in self.db.execute(query)]

    def operators(self) -> "list[User]":
        """Quem pode ser responsável: operadores ativos vinculados à clínica."""
        query = (
            select(User)
            .join(Membership, Membership.user_id == User.id)
            .where(
                Membership.organization_id == self.organization_id,
                User.role == Role.OPERATOR,
                User.active,
            )
            .order_by(User.name, User.id)
        )
        return [*self.db.scalars(query)]
