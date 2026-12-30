import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.model.base import Base, EncryptedText


class Direction(StrEnum):
    IN = "in"
    OUT = "out"


class MessageKind(StrEnum):
    """O arquivo em si não é guardado: a tela só avisa que ele existe."""

    TEXT = "text"
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"
    DOCUMENT = "document"
    OTHER = "other"


class MessageStatus(StrEnum):
    """Situação do que a clínica enviou, na ordem em que avança."""

    SENDING = "sending"
    SENT = "sent"
    DELIVERED = "delivered"
    READ = "read"
    FAILED = "failed"


class Message(Base):
    """Mensagem de WhatsApp. A conversa é do contato e aparece em todas as oportunidades dele."""

    __tablename__ = "messages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "contact_id"],
            ["contacts.organization_id", "contacts.id"],
            name="fk_messages_contact",
        ),
        # A Evolution repete avisos, e o que a tela envia também volta por ela.
        UniqueConstraint("organization_id", "external_id", name="uq_messages_external"),
        CheckConstraint("direction IN ('in', 'out')", name="ck_messages_direction"),
        CheckConstraint(
            "kind IN ('text', 'image', 'audio', 'video', 'document', 'other')",
            name="ck_messages_kind",
        ),
        CheckConstraint(
            "CASE direction WHEN 'in' THEN status IS NULL AND sender_id IS NULL"
            " ELSE coalesce(status, '') IN ('sending', 'sent', 'delivered', 'read', 'failed') END",
            name="ck_messages_status",
        ),
        Index("ix_messages_conversation", "organization_id", "contact_id", "at", "position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID]
    contact_id: Mapped[uuid.UUID]
    external_id: Mapped[str] = mapped_column(String(100))
    direction: Mapped[str] = mapped_column(String(3))
    kind: Mapped[str] = mapped_column(String(10))
    # Cifrado: é a conversa de uma pessoa com a clínica.
    body: Mapped[str | None] = mapped_column(EncryptedText)
    # Vazio no que a clínica enviou direto pelo celular.
    sender_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str | None] = mapped_column(String(10))
    # Em segundos, como o WhatsApp informa. A ordem de chegada desempata.
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    position: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
