import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.orm import Session

from app.model import (
    UPCOMING,
    Appointment,
    AppointmentStatus,
    LossReason,
    Opportunity,
    OpportunityEvent,
    OpportunityStatus,
    Stage,
    User,
)

# Sinais de que uma pessoa trabalhou o lead. Criar, editar ou distribuir não é atender.
ATTENDED = (
    "moved",
    "won",
    "lost",
    "note",
    "task_done",
    "appt_scheduled",
    "appt_changed",
    "appt_confirmed",
)

_WON = Opportunity.status == OpportunityStatus.WON
_VALUE = func.coalesce(func.sum(Opportunity.value_cents).filter(_WON), 0)


@dataclass(frozen=True)
class Period:
    """Inclui o início e exclui o fim."""

    start: datetime
    end: datetime

    def before(self) -> "Period":
        """O período imediatamente anterior, com a mesma duração."""
        return Period(self.start - (self.end - self.start), self.start)


@dataclass(frozen=True)
class Sales:
    count: int
    value_cents: int
    with_value: int


@dataclass(frozen=True)
class Visits:
    """Consultas cujo horário caiu no período."""

    attended: int
    missed: int
    unrecorded: int


@dataclass(frozen=True)
class SourceRow:
    name: str | None
    leads: int
    won: int
    value_cents: int


@dataclass(frozen=True)
class LossRow:
    reason: str
    count: int


@dataclass(frozen=True)
class OperatorRow:
    name: str | None
    open: int
    won: int
    value_cents: int


class DashboardRepository:
    """Só totais: nenhum dado pessoal é lido nem decifrado."""

    def __init__(self, db: Session, organization_id: uuid.UUID, pipeline_id: uuid.UUID):
        self.db = db
        self._here = and_(
            Opportunity.organization_id == organization_id,
            Opportunity.pipeline_id == pipeline_id,
        )

    def _created(self, period: Period) -> ColumnElement[bool]:
        at = Opportunity.created_at
        return and_(self._here, at >= period.start, at < period.end)

    def _closed(self, period: Period) -> ColumnElement[bool]:
        at = Opportunity.closed_at
        return and_(self._here, at >= period.start, at < period.end)

    def leads(self, period: Period) -> int:
        query = select(func.count()).select_from(Opportunity).where(self._created(period))
        return self.db.scalar(query) or 0

    def sales(self, period: Period) -> Sales:
        query = select(
            func.count(),
            func.coalesce(func.sum(Opportunity.value_cents), 0),
            func.count(Opportunity.value_cents),
        ).where(self._closed(period), _WON)
        count, value, with_value = self.db.execute(query).one()
        return Sales(count, int(value), with_value)

    def visits(self, period: Period) -> Visits:
        status = Appointment.status
        query = (
            select(
                func.count().filter(status == AppointmentStatus.ATTENDED),
                func.count().filter(status == AppointmentStatus.MISSED),
                func.count().filter(status.in_(UPCOMING), Appointment.ends_at <= func.now()),
            )
            .select_from(Appointment)
            .join(Opportunity, Opportunity.id == Appointment.opportunity_id)
            .where(
                self._here,
                Appointment.starts_at >= period.start,
                Appointment.starts_at < period.end,
            )
        )
        return Visits(*self.db.execute(query).one())

    def sources(self, period: Period) -> list[SourceRow]:
        """Leads que entraram no período e o que já virou venda entre eles."""
        leads = func.count()
        query = (
            select(Opportunity.source, leads, func.count().filter(_WON), _VALUE)
            .where(self._created(period))
            .group_by(Opportunity.source)
            .order_by(leads.desc(), Opportunity.source)
        )
        return [SourceRow(r[0], r[1], r[2], int(r[3])) for r in self.db.execute(query)]

    def furthest(self, period: Period) -> dict[int, int]:
        """Quantos leads do período têm cada posição como a mais distante que alcançaram.

        Voltar um card não apaga o avanço. A exceção é a venda: se ela foi desfeita, não conta.
        """
        position = func.max(Stage.position)
        reached = (
            select(position.label("position"))
            .select_from(Opportunity)
            .join(OpportunityEvent, OpportunityEvent.opportunity_id == Opportunity.id)
            .join(Stage, Stage.id == OpportunityEvent.to_stage_id)
            .where(self._created(period), Stage.active, or_(Stage.won.is_(False), _WON))
            .group_by(Opportunity.id)
            .subquery()
        )
        query = select(reached.c.position, func.count()).group_by(reached.c.position)
        return {row[0]: row[1] for row in self.db.execute(query)}

    def attendance(self, period: Period) -> tuple[int, int | None]:
        """Leads do período já atendidos e a mediana de segundos até o primeiro atendimento."""
        first = (
            select(func.min(OpportunityEvent.at) - Opportunity.created_at)
            .join(OpportunityEvent, OpportunityEvent.opportunity_id == Opportunity.id)
            .where(
                self._created(period),
                OpportunityEvent.actor_id.is_not(None),
                OpportunityEvent.kind.in_(ATTENDED),
            )
            .group_by(Opportunity.id)
            .subquery()
        )
        seconds = func.extract("epoch", first.c[0])
        query = select(func.count(), func.percentile_cont(0.5).within_group(seconds))
        count, median = self.db.execute(query.select_from(first)).one()
        return count, None if median is None else round(median)

    def losses(self, period: Period) -> list[LossRow]:
        count = func.count()
        query = (
            select(LossReason.name, count)
            .join(Opportunity, Opportunity.loss_reason_id == LossReason.id)
            .where(self._closed(period), Opportunity.status == OpportunityStatus.LOST)
            .group_by(LossReason.id)
            .order_by(count.desc(), LossReason.name)
        )
        return [LossRow(*row) for row in self.db.execute(query)]

    def operators(self, period: Period) -> list[OperatorRow]:
        """Abertas hoje e vendas do período, pelo responsável atual de cada oportunidade."""
        is_open = Opportunity.status == OpportunityStatus.OPEN
        sold = and_(self._closed(period), _WON)
        won = func.count().filter(sold)
        value = func.coalesce(func.sum(Opportunity.value_cents).filter(sold), 0)
        query = (
            select(User.name, func.count().filter(is_open), won, value)
            .select_from(Opportunity)
            .outerjoin(User, User.id == Opportunity.owner_id)
            .where(self._here, or_(is_open, sold))
            .group_by(User.id)
            .order_by(value.desc(), won.desc(), User.name)
        )
        return [OperatorRow(r[0], r[1], r[2], int(r[3])) for r in self.db.execute(query)]
