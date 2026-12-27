import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.model import LossReason, Opportunity, OpportunityStatus, Pipeline, Stage


class PipelineRepository:
    def __init__(self, db: Session, organization_id: uuid.UUID):
        self.db = db
        self.organization_id = organization_id

    def list(self) -> "list[Pipeline]":
        query = select(Pipeline).where(Pipeline.organization_id == self.organization_id)
        return [*self.db.scalars(query.order_by(Pipeline.position, Pipeline.id))]

    def get(self, pipeline_id: uuid.UUID) -> Pipeline | None:
        return self.db.scalar(self._one(pipeline_id))

    def get_locked(self, pipeline_id: uuid.UUID, *, shared: bool) -> Pipeline | None:
        """Editar o funil trava sozinho; mover cards divide a trava entre si.

        Assim ninguém move um card para uma etapa no instante em que ela é removida.
        """
        query = self._one(pipeline_id).with_for_update(read=shared)
        return self.db.scalar(query.execution_options(populate_existing=True))

    def stages(self, *pipeline_ids: uuid.UUID) -> "list[Stage]":
        query = select(Stage).where(
            Stage.organization_id == self.organization_id,
            Stage.pipeline_id.in_(pipeline_ids),
            Stage.active,
        )
        return [
            *self.db.scalars(
                query.order_by(Stage.position).execution_options(populate_existing=True)
            )
        ]

    def next_position(self) -> int:
        query = select(func.coalesce(func.max(Pipeline.position) + 1, 0)).where(
            Pipeline.organization_id == self.organization_id
        )
        return self.db.scalar(query) or 0

    def count_by_stage(
        self, pipeline_id: uuid.UUID, *statuses: OpportunityStatus
    ) -> "dict[uuid.UUID, int]":
        query = (
            select(Opportunity.stage_id, func.count())
            .where(
                Opportunity.organization_id == self.organization_id,
                Opportunity.pipeline_id == pipeline_id,
                Opportunity.status.in_(statuses),
            )
            .group_by(Opportunity.stage_id)
        )
        return {row[0]: row[1] for row in self.db.execute(query)}

    def loss_reasons(self) -> "list[LossReason]":
        query = select(LossReason).where(LossReason.organization_id == self.organization_id)
        return [*self.db.scalars(query.order_by(func.lower(LossReason.name)))]

    def loss_reason(self, reason_id: uuid.UUID) -> LossReason | None:
        return self.db.scalar(
            select(LossReason).where(
                LossReason.organization_id == self.organization_id, LossReason.id == reason_id
            )
        )

    def _one(self, pipeline_id: uuid.UUID):
        return select(Pipeline).where(
            Pipeline.organization_id == self.organization_id, Pipeline.id == pipeline_id
        )
