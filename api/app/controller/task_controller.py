import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.controller.deps import ActiveTenant, Commercial, CurrentUser, Db, Tenant
from app.controller.schemas import PendingTaskOut, TaskDoneIn, TaskEditIn, TaskIn, TaskOut
from app.service.task_service import TaskService

router = APIRouter(prefix="/organizations/{organization_id}", tags=["Tarefas"])


@router.get("/tasks")
def list_pending_tasks(
    organization: Tenant,
    _user: CurrentUser,
    db: Db,
    owner_id: Annotated[
        uuid.UUID | None, Query(description="Só das oportunidades deste responsável")
    ] = None,
    after: Annotated[uuid.UUID | None, Query(description="Último id da página anterior")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> list[PendingTaskOut]:
    found = TaskService(db, organization).pending(owner_id=owner_id, after=after, limit=limit)
    return [PendingTaskOut.of(item) for item in found]


@router.post("/opportunities/{opportunity_id}/tasks", status_code=201)
def create_task(
    organization: ActiveTenant, opportunity_id: uuid.UUID, body: TaskIn, user: Commercial, db: Db
) -> TaskOut:
    task = TaskService(db, organization).create(user, opportunity_id, **body.model_dump())
    return TaskOut.model_validate(task)


@router.put("/tasks/{task_id}")
def edit_task(
    organization: ActiveTenant, task_id: uuid.UUID, body: TaskEditIn, user: Commercial, db: Db
) -> TaskOut:
    task = TaskService(db, organization).edit(user, task_id, **body.model_dump())
    return TaskOut.model_validate(task)


@router.put("/tasks/{task_id}/done")
def set_task_done(
    organization: ActiveTenant, task_id: uuid.UUID, body: TaskDoneIn, user: Commercial, db: Db
) -> TaskOut:
    return TaskOut.model_validate(TaskService(db, organization).set_done(user, task_id, body.done))
