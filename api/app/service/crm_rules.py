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


def normalize(value: str) -> str:
    """Sem acento e sem diferença entre maiúsculas: 'José' e 'jose' se encontram."""
    decomposed = unicodedata.normalize("NFD", value.casefold())
    return "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
