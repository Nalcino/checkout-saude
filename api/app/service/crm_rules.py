"""Regras puras de funis, oportunidades e busca: sem banco e sem HTTP."""

import unicodedata
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Protocol

from app.model.appointment import UPCOMING, AppointmentStatus
from app.model.contact import Consent
from app.model.errors import ConflictError, ForbiddenError
from app.model.opportunity import OpportunityStatus
from app.model.user import Role
from app.service.permissions import STAFF

# Ponto de partida de toda clínica nova: (etapas, a última é a de ganho). Tudo é editável.
DEFAULT_PIPELINES: dict[str, list[str]] = {
    "Novos leads": [
        "Novo lead",
        "Em atendimento",
        "Qualificado",
        "Agendado",
        "Confirmado",
        "Compareceu",
        "Consulta paga",
    ],
    "Propostas e tratamentos": [
        "Avaliação clínica",
        "Proposta apresentada",
        "Follow-up",
        "Proposta aceita",
        "Pagamento confirmado",
    ],
    "Reativação": [
        "Base importada",
        "Contatado",
        "Interesse identificado",
        "Reativado",
        "Agendado",
    ],
}
# Etapas dos funis iniciais que acompanham a agenda.
DEFAULT_APPOINTMENT_STAGES = {
    "Agendado": AppointmentStatus.SCHEDULED,
    "Confirmado": AppointmentStatus.CONFIRMED,
    "Compareceu": AppointmentStatus.ATTENDED,
}
DEFAULT_LOSS_REASONS = ["Preço", "Sem resposta", "Escolheu outra clínica", "Desistiu", "Outro"]


class StageLike(Protocol):
    name: str
    won: bool
    appointment: str | None


def check_can_change(actor_id: uuid.UUID, role: str, owner_id: uuid.UUID | None) -> None:
    """O operador vê o funil inteiro da clínica, mas só mexe no que é dele ou está sem dono."""
    if role in STAFF or (role == Role.OPERATOR and owner_id in (None, actor_id)):
        return
    raise ForbiddenError("Esta oportunidade é de outro operador")


def status_after_move(current: str, to_won_stage: bool) -> OpportunityStatus:
    if current == OpportunityStatus.LOST:
        raise ConflictError("Reabra a oportunidade antes de movê-la")
    return OpportunityStatus.WON if to_won_stage else OpportunityStatus.OPEN


def stages_error(stages: "Sequence[StageLike]") -> str | None:
    """Confere as etapas de um funil, na ordem."""
    names = [stage.name.casefold() for stage in stages]
    if len(set(names)) != len(names):
        return "Há etapas com o mesmo nome"
    if stages[0].won:
        return "A primeira etapa não pode ser de ganho"
    if stages[0].appointment:
        return "A primeira etapa não pode acompanhar a agenda"
    marks = [stage.appointment for stage in stages if stage.appointment]
    if len(set(marks)) != len(marks):
        return "Duas etapas acompanham a mesma situação da agenda"
    return None


def check_transition(current: str, target: str, starts_at: datetime, now: datetime) -> None:
    """Uma consulta só avança. Presença e falta podem ser corrigidas entre si."""
    results = (AppointmentStatus.ATTENDED, AppointmentStatus.MISSED)
    if target in results:
        if current == AppointmentStatus.CANCELED:
            raise ConflictError("Esta consulta foi cancelada")
        if starts_at > now:
            raise ConflictError("A consulta ainda não começou")
    elif current not in UPCOMING:
        raise ConflictError("Esta consulta já foi encerrada")


def stage_for_appointment[S: StageLike](
    stages: Sequence[S], current: S, before: str | None, after: str
) -> S | None:
    """
    Para onde o card vai quando a consulta muda. None quando ele fica onde está.

    Um card que já passou da etapa não volta, a não ser que a consulta volte: remarcada,
    precisa ser confirmada de novo; perdida, sai das etapas de consulta. Uma venda não se desfaz.
    """
    if current not in stages or current.won:
        return None
    here = stages.index(current)
    marks = {s.appointment: i for i, s in enumerate(stages) if s.appointment}
    if after in (AppointmentStatus.MISSED, AppointmentStatus.CANCELED):
        # Quem veio antes e desmarcou o retorno continua onde a primeira consulta o deixou.
        if current.appointment not in UPCOMING and current.appointment != before:
            return None
        first = min(marks.values(), default=0)
        return stages[first - 1] if 0 < first <= here else None
    target = marks.get(after)
    rebooked = after == AppointmentStatus.SCHEDULED and current.appointment in UPCOMING
    if target is None or target == here or (target < here and not rebooked):
        return None
    return stages[target]


# Antes disso, a pessoa ainda pode esquecer; depois, falta tempo para oferecer a vaga a outra.
CONFIRM_BEFORE = timedelta(days=1)


def confirm_at(starts_at: datetime, now: datetime) -> datetime | None:
    """Quando ligar para confirmar. None se foi marcada em cima da hora."""
    due = starts_at - CONFIRM_BEFORE
    return due if due > now else None


def merged_consent(current: str, incoming: str) -> str:
    """Autorização depois de uma planilha ou integração.

    Uma recusa só é desfeita por uma pessoa, na tela: uma planilha antiga não pode liberar
    o contato com quem pediu para não ser procurado.
    """
    if incoming == Consent.UNKNOWN or current == Consent.REFUSED:
        return current
    return incoming


def reached_by_stage(positions: list[int], furthest: dict[int, int], leads: int) -> list[int]:
    """Leads que chegaram a cada etapa ou passaram dela, na ordem do funil.

    Pular uma etapa conta como passar por ela. Todo lead chegou pelo menos à primeira, mesmo
    que a etapa em que ele estava tenha saído do funil.
    """
    reached = [sum(n for at, n in furthest.items() if at >= position) for position in positions]
    return [leads, *reached[1:]] if reached else []


def money(cents: int | None) -> str:
    if cents is None:
        return "a definir"
    whole = f"{cents // 100:,}".replace(",", ".")
    return f"R$ {whole},{cents % 100:02}"


def owner_note(before: str | None, after: str | None) -> str:
    """O nome fica escrito: comissões dependem de saber quem respondia em cada momento."""
    return f"De {before or 'ninguém'} para {after or 'ninguém'}"


def describe_edit(before: tuple[str, int | None], after: tuple[str, int | None]) -> str | None:
    """O que mudou no interesse e no valor, para o histórico. None se nada mudou."""
    lines = []
    if before[0] != after[0]:
        lines.append(f"Interesse: de {before[0]} para {after[0]}")
    if before[1] != after[1]:
        lines.append(f"Valor: de {money(before[1])} para {money(after[1])}")
    return "\n".join(lines) or None


def normalize(value: str) -> str:
    """Sem acento e sem diferença entre maiúsculas: 'José' e 'jose' se encontram."""
    decomposed = unicodedata.normalize("NFD", value.casefold())
    return "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
