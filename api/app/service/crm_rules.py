"""Regras puras de funis, oportunidades e busca: sem banco e sem HTTP."""

import unicodedata
import uuid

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
DEFAULT_LOSS_REASONS = ["Preço", "Sem resposta", "Escolheu outra clínica", "Desistiu", "Outro"]


def check_can_change(actor_id: uuid.UUID, role: str, owner_id: uuid.UUID | None) -> None:
    """O operador vê o funil inteiro da clínica, mas só mexe no que é dele ou está sem dono."""
    if role in STAFF or (role == Role.OPERATOR and owner_id in (None, actor_id)):
        return
    raise ForbiddenError("Esta oportunidade é de outro operador")


def status_after_move(current: str, to_won_stage: bool) -> OpportunityStatus:
    if current == OpportunityStatus.LOST:
        raise ConflictError("Reabra a oportunidade antes de movê-la")
    return OpportunityStatus.WON if to_won_stage else OpportunityStatus.OPEN


def stages_error(stages: list[tuple[str, bool]]) -> str | None:
    """Confere as etapas de um funil, na ordem, como pares (nome, é de ganho)."""
    names = [name.casefold() for name, _ in stages]
    if len(set(names)) != len(names):
        return "Há etapas com o mesmo nome"
    if stages[0][1]:
        return "A primeira etapa não pode ser de ganho"
    return None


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
