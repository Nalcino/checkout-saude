"""Regras puras das conversas: sem banco e sem HTTP."""

from app.model.contact import Consent
from app.model.message import MessageStatus

# Uma falha pode ser desmentida por uma entrega. O contrário só vale antes da entrega.
_ORDER = [
    MessageStatus.SENDING,
    MessageStatus.FAILED,
    MessageStatus.SENT,
    MessageStatus.DELIVERED,
    MessageStatus.READ,
]


def next_status(current: str, incoming: MessageStatus) -> str:
    """Os avisos chegam fora de ordem: uma mensagem lida não volta a ser só entregue."""
    if incoming == MessageStatus.FAILED:
        early = (MessageStatus.SENDING, MessageStatus.SENT)
        return incoming if current in early else current
    return max(MessageStatus(current), incoming, key=_ORDER.index)


def blocked_reason(
    *, connected: bool, phone: str | None, consent: str, wrote: bool, lost: bool
) -> str | None:
    """Por que não se pode escrever para este contato. None se pode."""
    if consent == Consent.REFUSED:
        return "Esta pessoa pediu para não ser contatada"
    if not connected:
        return "O WhatsApp desta clínica não está conectado"
    if not phone:
        return "Este contato não tem telefone"
    if lost:
        return "Reabra a oportunidade para escrever"
    # Escrever para quem nunca procurou a clínica exige autorização registrada.
    if consent != Consent.GRANTED and not wrote:
        return "Registre a autorização de contato antes de iniciar a conversa"
    return None


def phone_variants(phone: str) -> list[str]:
    """O contato pode ter sido cadastrado sem o nono dígito."""
    return [phone, phone[:2] + phone[3:]] if len(phone) == 11 and phone[2] == "9" else [phone]
