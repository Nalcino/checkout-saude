from datetime import UTC, datetime

import pytest

from app.gateway.evolution_events import Delivery, brazilian_phone, parse
from app.model import MessageKind, MessageStatus
from app.service.whatsapp_rules import blocked_reason, next_status

NOW = datetime(2026, 12, 30, tzinfo=UTC)


def upsert(message=None, kind="conversation", jid="5511955550143@s.whatsapp.net", **data):
    key = {"id": "ABC", "remoteJid": jid, "fromMe": False}
    content = {"conversation": "Oi"} if message is None else message
    body = {"key": key, "message": content, "messageType": kind, "messageTimestamp": 1_700_000_000}
    return {"event": "messages.upsert", "data": body | data}


@pytest.mark.parametrize(
    ("jid", "phone"),
    [
        ("5511955550143@s.whatsapp.net", "11955550143"),
        ("553188887777@s.whatsapp.net", "31988887777"),  # celular sem o nono dígito
        ("551133334444@s.whatsapp.net", "1133334444"),  # fixo
        ("13055551234@s.whatsapp.net", None),  # exterior
        ("123456789012345@lid", None),  # telefone escondido
    ],
)
def test_phone_of_a_whatsapp_address(jid, phone):
    assert brazilian_phone(jid) == phone


@pytest.mark.parametrize(
    ("message", "kind", "expected"),
    [
        ({"conversation": " Oi "}, "conversation", (MessageKind.TEXT, "Oi")),
        ({"imageMessage": {"caption": "RX"}}, "imageMessage", (MessageKind.IMAGE, "RX")),
        ({"audioMessage": {}}, "audioMessage", (MessageKind.AUDIO, None)),
        ({"locationMessage": {}}, "locationMessage", (MessageKind.OTHER, None)),
    ],
)
def test_messages_are_understood(message, kind, expected):
    event = parse(upsert(message, kind, pushName=" José\n"), NOW)
    assert (event.kind, event.body) == expected
    assert event.name == "José"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"event": "messages.upsert", "data": None},
        {"event": "connection.update", "data": {"state": "open"}},
        upsert(jid="120363000000000000@g.us"),
        upsert(jid="status@broadcast"),
        upsert({"reactionMessage": {}}, "reactionMessage"),
        upsert({"conversation": "  "}),
        upsert({}),
        upsert(key={"id": "x" * 101, "remoteJid": "5511955550143@s.whatsapp.net"}),
        {"event": "messages.update", "data": {"keyId": "A", "fromMe": False, "status": "READ"}},
    ],
)
def test_the_rest_is_ignored(payload):
    assert parse(payload, NOW) is None


@pytest.mark.parametrize("when", [None, "x", 10**30, 4_000_000_000])
def test_a_strange_time_becomes_now(when):
    assert parse(upsert(messageTimestamp=when), NOW).at == NOW


def test_delivery_is_understood():
    data = {"keyId": "A", "fromMe": True, "status": "DELIVERY_ACK"}
    assert parse({"event": "messages.update", "data": data}, NOW) == Delivery(
        "A", MessageStatus.DELIVERED
    )


@pytest.mark.parametrize(
    ("current", "incoming", "result"),
    [
        ("sending", "sent", "sent"),
        ("read", "delivered", "read"),
        ("failed", "delivered", "delivered"),
        ("sent", "failed", "failed"),
        ("delivered", "failed", "delivered"),
    ],
)
def test_status_only_advances(current, incoming, result):
    assert next_status(current, MessageStatus(incoming)) == result


@pytest.mark.parametrize(
    ("changes", "allowed"),
    [
        ({"consent": "granted"}, True),
        ({"wrote": True}, True),
        ({}, False),  # nunca escreveu nem autorizou
        ({"consent": "refused", "wrote": True}, False),
        ({"consent": "granted", "connected": False}, False),
        ({"consent": "granted", "phone": None}, False),
        ({"consent": "granted", "lost": True}, False),
    ],
)
def test_who_can_be_written_to(changes, allowed):
    base = {"connected": True, "phone": "1", "consent": "unknown", "wrote": False, "lost": False}
    assert (blocked_reason(**base | changes) is None) == allowed
