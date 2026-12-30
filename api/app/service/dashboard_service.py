import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.orm import Session

from app.model import User
from app.model.errors import InvalidError, NotFoundError
from app.repository.dashboard_repository import (
    DashboardRepository,
    LossRow,
    OperatorRow,
    Period,
    Sales,
    SourceRow,
    Visits,
)
from app.repository.pipeline_repository import PipelineRepository
from app.service.crm_rules import reached_by_stage
from app.service.permissions import STAFF

MAX_PERIOD = timedelta(days=732)


@dataclass(frozen=True)
class StageReach:
    name: str
    won: bool
    leads: int


@dataclass(frozen=True)
class Dashboard:
    leads: int
    previous_leads: int
    attended: int
    first_attendance_seconds: int | None
    sales: Sales
    previous_sales: Sales
    visits: Visits
    funnel: list[StageReach]
    sources: list[SourceRow]
    losses: list[LossRow]
    operators: list[OperatorRow] | None


class DashboardService:
    def __init__(self, db: Session, organization_id: uuid.UUID):
        self.db = db
        self.organization_id = organization_id
        self.pipelines = PipelineRepository(db, organization_id)

    def view(self, actor: User, pipeline_id: uuid.UUID, period: Period) -> Dashboard:
        """Um funil por vez: a mesma pessoa em dois funis contaria como dois leads."""
        if not timedelta(0) < period.end - period.start <= MAX_PERIOD:
            raise InvalidError("Escolha um período de até dois anos", "end")
        if not self.pipelines.get(pipeline_id):
            raise NotFoundError("Funil não encontrado")
        numbers = DashboardRepository(self.db, self.organization_id, pipeline_id)
        before = period.before()
        leads = numbers.leads(period)
        attended, seconds = numbers.attendance(period)
        stages = self.pipelines.stages(pipeline_id)
        reached = reached_by_stage([s.position for s in stages], numbers.furthest(period), leads)
        return Dashboard(
            leads=leads,
            previous_leads=numbers.leads(before),
            attended=attended,
            first_attendance_seconds=seconds,
            sales=numbers.sales(period),
            previous_sales=numbers.sales(before),
            visits=numbers.visits(period),
            funnel=[
                StageReach(stage.name, stage.won, count)
                for stage, count in zip(stages, reached, strict=True)
            ],
            sources=numbers.sources(period),
            losses=numbers.losses(period),
            # Desempenho da equipe é assunto da gestão, não da clínica nem dos colegas.
            operators=numbers.operators(period) if actor.role in STAFF else None,
        )
