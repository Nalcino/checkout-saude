import uuid

from fastapi import APIRouter

from app.controller.deps import ActiveTenant, CurrentUser, Db, Staff, Tenant
from app.controller.schemas import (
    ColumnOut,
    LossReasonEditIn,
    LossReasonIn,
    LossReasonOut,
    OpportunityOut,
    PipelineEditIn,
    PipelineIn,
    PipelineOut,
    StageIn,
    StageOut,
)
from app.model import Pipeline, Stage
from app.service.opportunity_service import OpportunityService
from app.service.pipeline_service import PipelineService, StageSpec

router = APIRouter(prefix="/organizations/{organization_id}", tags=["Funis"])


def _out(pipeline: Pipeline, stages: list[Stage]) -> PipelineOut:
    return PipelineOut(
        id=pipeline.id,
        name=pipeline.name,
        active=pipeline.active,
        stages=[StageOut.model_validate(s) for s in stages],
    )


def _specs(stages: list[StageIn]) -> list[StageSpec]:
    return [StageSpec(**s.model_dump()) for s in stages]


@router.get("/pipelines")
def list_pipelines(organization: Tenant, _user: CurrentUser, db: Db) -> list[PipelineOut]:
    return [_out(*item) for item in PipelineService(db, organization).list()]


@router.post("/pipelines", status_code=201)
def create_pipeline(
    organization: ActiveTenant, body: PipelineIn, user: Staff, db: Db
) -> PipelineOut:
    return _out(*PipelineService(db, organization).create(user, body.name, _specs(body.stages)))


@router.put("/pipelines/{pipeline_id}")
def edit_pipeline(
    organization: ActiveTenant, pipeline_id: uuid.UUID, body: PipelineEditIn, user: Staff, db: Db
) -> PipelineOut:
    result = PipelineService(db, organization).edit(
        user,
        pipeline_id,
        name=body.name,
        active=body.active,
        stages=_specs(body.stages),
        seen=(body.seen.name, _specs(body.seen.stages)) if body.seen else None,
    )
    return _out(*result)


@router.get("/pipelines/{pipeline_id}/board")
def get_board(
    organization: Tenant, pipeline_id: uuid.UUID, _user: CurrentUser, db: Db
) -> list[ColumnOut]:
    return [
        ColumnOut(
            stage=StageOut.model_validate(column.stage),
            count=column.total.count,
            value_cents=column.total.value_cents,
            cards=[OpportunityOut.of(card) for card in column.cards],
        )
        for column in OpportunityService(db, organization).board(pipeline_id)
    ]


@router.get("/loss-reasons")
def list_loss_reasons(organization: Tenant, _user: CurrentUser, db: Db) -> list[LossReasonOut]:
    return [
        LossReasonOut.model_validate(r) for r in PipelineService(db, organization).loss_reasons()
    ]


@router.post("/loss-reasons", status_code=201)
def create_loss_reason(
    organization: ActiveTenant, body: LossReasonIn, user: Staff, db: Db
) -> LossReasonOut:
    service = PipelineService(db, organization)
    return LossReasonOut.model_validate(
        service.save_loss_reason(user, None, name=body.name, active=True)
    )


@router.put("/loss-reasons/{reason_id}")
def edit_loss_reason(
    organization: ActiveTenant, reason_id: uuid.UUID, body: LossReasonEditIn, user: Staff, db: Db
) -> LossReasonOut:
    service = PipelineService(db, organization)
    return LossReasonOut.model_validate(
        service.save_loss_reason(user, reason_id, name=body.name, active=body.active)
    )
