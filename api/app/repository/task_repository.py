import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from app.model import Contact, Opportunity, OpportunityStatus, Task, User


@dataclass(frozen=True)
class PendingTask:
    """Tarefa com o que a lista mostra da oportunidade."""

    task: Task
    contact_id: uuid.UUID
    pipeline_id: uuid.UUID
    contact_name: str
    owner_name: str | None


class TaskRepository:
    def __init__(self, db: Session, organization_id: uuid.UUID):
        self.db = db
        self.organization_id = organization_id

    def get(self, task_id: uuid.UUID, *, fresh: bool = False) -> Task | None:
        return self.db.scalar(
            select(Task)
            .where(Task.organization_id == self.organization_id, Task.id == task_id)
            .execution_options(populate_existing=fresh)
        )

    def has_automatic(self, opportunity_id: uuid.UUID, until: datetime) -> bool:
        """Já há um aviso de integração que vence até lá? O remarcado para depois não conta."""
        query = select(Task.id).where(
            Task.organization_id == self.organization_id,
            Task.opportunity_id == opportunity_id,
            Task.created_by.is_(None),
            Task.done_at.is_(None),
            Task.due_at <= until,
        )
        return self.db.scalar(query.limit(1)) is not None

    def automatic(self, opportunity_id: uuid.UUID) -> list[Task]:
        """Avisos pendentes criados por uma integração."""
        return [t for t in self.of_opportunity(opportunity_id) if not t.created_by]

    def of_opportunity(self, opportunity_id: uuid.UUID) -> list[Task]:
        """As pendentes. As concluídas aparecem no histórico."""
        query = (
            select(Task)
            .where(
                Task.organization_id == self.organization_id,
                Task.opportunity_id == opportunity_id,
                Task.done_at.is_(None),
            )
            .order_by(Task.due_at, Task.id)
        )
        return [*self.db.scalars(query)]

    def pending(
        self, *, owner_id: uuid.UUID | None, after: Task | None, limit: int
    ) -> list[PendingTask]:
        """Das mais atrasadas às mais distantes. As de oportunidades perdidas ficam de fora."""
        query = (
            select(Task, Opportunity.contact_id, Opportunity.pipeline_id, Contact.name, User.name)
            .join(Opportunity, Opportunity.id == Task.opportunity_id)
            .join(Contact, Contact.id == Opportunity.contact_id)
            .outerjoin(User, User.id == Opportunity.owner_id)
            .where(
                Task.organization_id == self.organization_id,
                Task.done_at.is_(None),
                Opportunity.status != OpportunityStatus.LOST,
            )
        )
        if owner_id:
            query = query.where(Opportunity.owner_id == owner_id)
        if after:
            query = query.where(tuple_(Task.due_at, Task.id) > tuple_(after.due_at, after.id))
        query = query.order_by(Task.due_at, Task.id).limit(limit)
        return [PendingTask(*row) for row in self.db.execute(query)]
