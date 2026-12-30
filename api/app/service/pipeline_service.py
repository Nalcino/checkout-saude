import uuid
from dataclasses import dataclass

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.model import LossReason, OpportunityStatus, Pipeline, Stage, User
from app.model.errors import ConflictError, InvalidError, NotFoundError
from app.repository.audit_repository import AuditRepository
from app.repository.lead_source_repository import LeadSourceRepository
from app.repository.pipeline_repository import PipelineRepository
from app.service.crm_rules import (
    DEFAULT_APPOINTMENT_STAGES,
    DEFAULT_LOSS_REASONS,
    DEFAULT_PIPELINES,
    stages_error,
)


@dataclass(frozen=True)
class StageSpec:
    """Etapa como a tela envia. Sem id, é uma etapa nova."""

    name: str
    won: bool
    id: uuid.UUID | None = None
    # Situação da consulta que traz o card para esta etapa.
    appointment: str | None = None


class PipelineService:
    def __init__(self, db: Session, organization_id: uuid.UUID):
        self.db = db
        self.organization_id = organization_id
        self.pipelines = PipelineRepository(db, organization_id)
        self.audit = AuditRepository(db)

    def add_defaults(self) -> None:
        """Funis iniciais de uma clínica nova. Quem chama faz o commit."""
        for position, (name, stages) in enumerate(DEFAULT_PIPELINES.items()):
            specs = [
                StageSpec(
                    stage,
                    won=stage == stages[-1],
                    appointment=DEFAULT_APPOINTMENT_STAGES.get(stage),
                )
                for stage in stages
            ]
            self._add(name, position, specs)
        for name in DEFAULT_LOSS_REASONS:
            self.db.add(LossReason(organization_id=self.organization_id, name=name, active=True))

    def list(self) -> "list[tuple[Pipeline, list[Stage]]]":
        pipelines = self.pipelines.list()
        stages = self.pipelines.stages(*[p.id for p in pipelines])
        return [(p, [s for s in stages if s.pipeline_id == p.id]) for p in pipelines]

    def create(
        self, actor: User, name: str, stages: "list[StageSpec]"
    ) -> "tuple[Pipeline, list[Stage]]":
        self._check(stages)
        if any(stage.id for stage in stages):
            raise InvalidError("Um funil novo só recebe etapas novas", "stages")
        pipeline = self._add(name, self.pipelines.next_position(), stages)
        return self._save(actor, pipeline, "pipeline.created")

    def edit(
        self,
        actor: User,
        pipeline_id: uuid.UUID,
        *,
        name: str,
        active: bool,
        stages: "list[StageSpec]",
        seen: "tuple[str, list[StageSpec]] | None" = None,
    ) -> "tuple[Pipeline, list[Stage]]":
        """Recebe o funil completo, na ordem desejada. Etapa ausente é removida."""
        self._check(stages)
        pipeline = self.pipelines.get_locked(pipeline_id, shared=False)
        if not pipeline:
            raise NotFoundError("Funil não encontrado")
        current = {stage.id: stage for stage in self.pipelines.stages(pipeline.id)}
        now = (
            pipeline.name,
            [StageSpec(s.name, s.won, s.id, s.appointment) for s in current.values()],
        )
        if seen and seen != now:
            raise ConflictError("Outra pessoa alterou este funil. Abra-o de novo antes de salvar")
        kept = [stage.id for stage in stages if stage.id]
        if len(set(kept)) != len(kept) or not set(kept) <= set(current):
            raise InvalidError("Etapa não encontrada neste funil", "stages")

        open_count = self.pipelines.count_by_stage(pipeline.id, OpportunityStatus.OPEN)
        if not active and open_count:
            raise ConflictError("O funil ainda tem oportunidades abertas")
        if not active and LeadSourceRepository(self.db, self.organization_id).feeds(pipeline.id):
            raise ConflictError("Uma integração envia leads para este funil. Desative-a antes")
        for stage_id in set(current) - set(kept):
            if open_count.get(stage_id):
                stage_name = current[stage_id].name
                raise ConflictError(f"Mova antes as oportunidades abertas de “{stage_name}”")
            current[stage_id].active = False

        in_use = self.pipelines.count_by_stage(
            pipeline.id, OpportunityStatus.OPEN, OpportunityStatus.WON
        )
        for position, spec in enumerate(stages):
            if spec.id is None:
                self._add_stage(pipeline.id, position, spec)
                continue
            stage = current[spec.id]
            if stage.won != spec.won and in_use.get(stage.id):
                raise ConflictError(f"“{stage.name}” tem oportunidades e não pode mudar de tipo")
            stage.name, stage.won, stage.position = spec.name, spec.won, position
            stage.appointment = spec.appointment
        pipeline.name, pipeline.active = name, active
        return self._save(actor, pipeline, "pipeline.edited")

    def loss_reasons(self) -> "list[LossReason]":
        return self.pipelines.loss_reasons()

    def save_loss_reason(
        self, actor: User, reason_id: uuid.UUID | None, *, name: str, active: bool
    ) -> LossReason:
        if reason_id is None:
            reason = LossReason(id=uuid.uuid4(), organization_id=self.organization_id)
            self.db.add(reason)
        else:
            found = self.pipelines.loss_reason(reason_id)
            if not found:
                raise NotFoundError("Motivo não encontrado")
            reason = found
        reason.name, reason.active = name, active
        self._flush("Já existe um motivo com este nome")
        self.audit.add("loss_reason.saved", actor_id=actor.id, target_id=reason.id)
        self.db.commit()
        return reason

    @staticmethod
    def _check(stages: "list[StageSpec]") -> None:
        if message := stages_error(stages):
            raise InvalidError(message, "stages")

    def _add(self, name: str, position: int, stages: "list[StageSpec]") -> Pipeline:
        pipeline = Pipeline(
            id=uuid.uuid4(),
            organization_id=self.organization_id,
            name=name,
            position=position,
            active=True,
        )
        self.db.add(pipeline)
        self._flush("Já existe um funil com este nome")
        for index, spec in enumerate(stages):
            self._add_stage(pipeline.id, index, spec)
        return pipeline

    def _add_stage(self, pipeline_id: uuid.UUID, position: int, spec: StageSpec) -> None:
        self.db.add(
            Stage(
                organization_id=self.organization_id,
                pipeline_id=pipeline_id,
                name=spec.name,
                position=position,
                won=spec.won,
                appointment=spec.appointment,
                active=True,
            )
        )

    def _flush(self, conflict: str) -> None:
        try:
            self.db.flush()
        except IntegrityError as error:
            self.db.rollback()
            raise ConflictError(conflict, "name") from error

    def _save(self, actor: User, pipeline: Pipeline, action: str) -> "tuple[Pipeline, list[Stage]]":
        self._flush("Já existe um funil com este nome")
        stages = self.pipelines.stages(pipeline.id)
        self.audit.add(action, actor_id=actor.id, target_id=pipeline.id)
        self.db.commit()
        return pipeline, stages
