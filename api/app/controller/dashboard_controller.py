import uuid

from fastapi import APIRouter

from app.controller.deps import CurrentUser, Db, Tenant
from app.controller.schemas import DashboardOut, DueAt
from app.repository.dashboard_repository import Period
from app.service.dashboard_service import DashboardService

router = APIRouter(prefix="/organizations/{organization_id}", tags=["Indicadores"])


@router.get("/pipelines/{pipeline_id}/dashboard")
def get_dashboard(
    organization: Tenant,
    pipeline_id: uuid.UUID,
    start: DueAt,
    end: DueAt,
    user: CurrentUser,
    db: Db,
) -> DashboardOut:
    """Inclui o início e exclui o fim. Compara com o período anterior de mesma duração."""
    found = DashboardService(db, organization).view(user, pipeline_id, Period(start, end))
    return DashboardOut.model_validate(found)
