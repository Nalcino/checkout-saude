"""Lê os avisos da Evolution. Regras puras: o que não interessa ou não se entende vira None."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.model import MessageKind, MessageStatus

# (tipo, campo com o texto que acompanha)
_KINDS: dict[str, tuple[MessageKind, str]] = {
    "imageMessage": (MessageKind.IMAGE, "caption"),
    "videoMessage": (MessageKind.VIDEO, "caption"),
    "ptvMessage": (MessageKind.VIDEO, "caption"),
    "audioMessage": (MessageKind.AUDIO, "caption"),
    "documentMessage": (MessageKind.DOCUMENT, "caption"),
}
# Não são mensagens novas: reações, edições, votos e controle interno do WhatsApp.
_IGNORED = {
    "reactionMessage",
    "encReactionMessage",
    "protocolMessage",
    "editedMessage",
    "pollUpdateMessage",
    "senderKeyDistributionMessage",
    "messageContextInfo",
}
_STATUSES = {
    "ERROR": MessageStatus.FAILED,
    "SERVER_ACK": MessageStatus.SENT,
    "DELIVERY_ACK": MessageStatus.DELIVERED,
    "READ": MessageStatus.READ,
    "PLAYED": MessageStatus.READ,
}


@dataclass(frozen=True)
class Received:
    external_id: str
    from_clinic: bool
    # Vazio para números do exterior e para quem esconde o telefone.
    phone: str | None
    name: str | None
    kind: MessageKind
    body: str | None
    at: datetime


@dataclass(frozen=True)
class Delivery:
    external_id: str
    status: MessageStatus


def parse(payload: dict[str, Any], now: datetime) -> Received | Delivery | None:
    data = _dict(payload.get("data"))
    if payload.get("event") == "messages.update":
        status = _STATUSES.get(str(data.get("status")))
        external_id = _id(data.get("keyId"))
        if status and external_id and data.get("fromMe") is True:
            return Delivery(external_id, status)
        return None
    if payload.get("event") != "messages.upsert":
        return None

    key = _dict(data.get("key"))
    jid, external_id = str(key.get("remoteJid")), _id(key.get("id"))
    # Grupos, listas, canais e "status" não são conversas com um paciente.
    if not external_id or not jid.endswith(("@s.whatsapp.net", "@lid")):
        return None
    content, message_type = _dict(data.get("message")), data.get("messageType")
    if not content or not isinstance(message_type, str) or message_type in _IGNORED:
        return None
    if message_type == "conversation":
        kind, body = MessageKind.TEXT, content.get("conversation")
    else:
        kind, field = _KINDS.get(message_type, (MessageKind.OTHER, "caption"))
        body = _dict(content.get(message_type)).get(field)
    body = body.strip() if isinstance(body, str) else None
    if kind == MessageKind.TEXT and not body:
        return None
    from_clinic = key.get("fromMe") is True
    return Received(
        external_id=external_id,
        from_clinic=from_clinic,
        phone=brazilian_phone(jid),
        # Nas mensagens da própria clínica, o nome é o dela.
        name=None if from_clinic else _name(data.get("pushName")),
        kind=kind,
        body=body or None,
        at=_when(data.get("messageTimestamp"), now),
    )


def brazilian_phone(jid: str) -> str | None:
    """DDD e número. O WhatsApp ainda usa celulares sem o nono dígito, que é reposto aqui."""
    match = re.fullmatch(r"55([1-9][0-9])([0-9]{8,9})@s\.whatsapp\.net", jid)
    if not match:
        return None
    area, number = match.groups()
    return area + ("9" + number if len(number) == 8 and number[0] in "6789" else number)


def _when(value: Any, now: datetime) -> datetime:
    """A hora do WhatsApp, sem aceitar uma no futuro: ela prenderia a mensagem no fim da lista."""
    try:
        return min(datetime.fromtimestamp(int(value), UTC), now)
    except (TypeError, ValueError, OverflowError, OSError):
        return now


def _name(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    clean = "".join(c for c in value if unicodedata.category(c) not in ("Cc", "Cs", "Zl", "Zp"))
    return clean.strip()[:120].strip() or None


def _id(value: Any) -> str | None:
    return value if isinstance(value, str) and 0 < len(value) <= 100 and "\0" not in value else None


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}
