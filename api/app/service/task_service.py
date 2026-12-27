import uuid
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.model import Opportunity, OpportunityStatus, Task, User
from app.model.errors import ConflictError, NotFoundError
from app.repository.task_repository import PendingTask, TaskRepository
from app.service.opportunity_service import OpportunityService


class TaskService:
    """Tarefas seguem as permissões da oportunidade e deixam rastro no histórico dela."""

    def __init__(self, db: Session, organization_id: uuid.UUID):
        self.db = db
        self.organization_id = organization_id
        self.tasks = TaskRepository(db, organization_id)
        self.opportunities = OpportunityService(db, organization_id)

    def pending(
        self, *, owner_id: uuid.UUID | None, after: uuid.UUID | None, limit: int
    ) -> list[PendingTask]:
        cursor = self._get(after) if after else None
        return self.tasks.pending(owner_id=owner_id, after=cursor, limit=limit)

    def create(
        self,
        actor: User,
        opportunity_id: uuid.UUID,
        *,
        request_id: uuid.UUID,
        title: str,
        due_at: datetime,
    ) -> Task:
        opportunity = self._change(actor, opportunity_id)
        task = Task(
            id=uuid.uuid4(),
            request_id=request_id,
            organization_id=self.organization_id,
            opportunity_id=opportunity_id,
            title=title,
            due_at=due_at,
            created_at=datetime.now(UTC),
            created_by=actor.id,
        )
        self.db.add(task)
        try:
            self.db.flush()
        except IntegrityError as error:
            self.db.rollback()
            raise ConflictError("Esta tarefa já foi enviada", "request_id") from error
        self.opportunities.save(actor, opportunity, "task_created", note=title)
        return task

    def edit(self, actor: User, task_id: uuid.UUID, *, title: str, due_at: datetime) -> Task:
        task, opportunity = self._locked(actor, task_id)
        if task.done_at:
            raise ConflictError("Esta tarefa já foi concluída")
        task.title, task.due_at = title, due_at
        self.opportunities.save(actor, opportunity, "task_edited", note=title)
        return task

    def set_done(self, actor: User, task_id: uuid.UUID, done: bool) -> Task:
        task, opportunity = self._locked(actor, task_id)
        if done == (task.done_at is not None):
            return task  # clique repetido, ou outra pessoa fez o mesmo antes
        task.done_at = datetime.now(UTC) if done else None
        task.done_by = actor.id if done else None
        kind = "task_done" if done else "task_undone"
        self.opportunities.save(actor, opportunity, kind, note=task.title)
        return task

    def _get(self, task_id: uuid.UUID, *, fresh: bool = False) -> Task:
        task = self.tasks.get(task_id, fresh=fresh)
        if not task:
            raise NotFoundError("Tarefa não encontrada")
        return task

    def _locked(self, actor: User, task_id: uuid.UUID) -> tuple[Task, Opportunity]:
        # A trava é a da oportunidade: a tarefa é relida depois dela.
        opportunity = self._change(actor, self._get(task_id).opportunity_id)
        return self._get(task_id, fresh=True), opportunity

    def _change(self, actor: User, opportunity_id: uuid.UUID) -> Opportunity:
        opportunity = self.opportunities.locked(actor, opportunity_id)
        if opportunity.status == OpportunityStatus.LOST:
            raise ConflictError("Reabra a oportunidade antes de mexer nas tarefas")
        return opportunity
