import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.model import AuditLog, Charge, ChargeStatus, User
from app.model.errors import ConflictError, InvalidError, NotFoundError
from app.repository.audit_repository import AuditRepository
from app.repository.charge_repository import ChargeRepository
from app.repository.user_repository import UserRepository
from app.service.charge_rules import discount_limit, next_status


class ChargeService:
    """O perfil é conferido na rota; a posse da cobrança, sempre no repositório."""

    def __init__(self, db: Session):
        self.db = db
        self.charges = ChargeRepository(db)
        self.users = UserRepository(db)
        self.audit = AuditRepository(db)

    def create(self, professional: User, request_id: uuid.UUID, data: dict[str, Any]) -> Charge:
        profile = professional.profile
        seller = self.users.get(profile.seller_id) if profile else None
        if not profile or not seller or not seller.active:
            raise ConflictError("Nenhum seller ativo atende a sua conta. Fale com o suporte")
        charge = Charge(
            id=uuid.uuid4(),
            request_id=request_id,
            professional_id=professional.id,
            seller_id=seller.id,
            status=ChargeStatus.NEW,
            consent_at=datetime.now(UTC),
            commission_bps=profile.commission_bps,
            platform_fee_bps=profile.platform_fee_bps,
            **data,
        )
        self.db.add(charge)
        try:
            self.db.flush()
        except IntegrityError as error:
            self.db.rollback()
            raise ConflictError("Esta cobrança já foi enviada", "request_id") from error
        self.audit.add("charge.created", actor_id=professional.id, target_id=charge.id)
        self.db.commit()
        return charge

    def list(
        self, user: User, *, status: str | None, before: uuid.UUID | None, limit: int
    ) -> "list[Charge]":
        cursor = self._get(user, before) if before else None
        charges = self.charges.list(user, status=status, before=cursor, limit=limit)
        self.audit.add("charge.listed", actor_id=user.id, detail=f"{len(charges)} itens")
        self.db.commit()
        return charges

    def view(self, user: User, charge_id: uuid.UUID) -> "tuple[Charge, list[AuditLog]]":
        charge = self._get(user, charge_id)
        history = self.charges.history(charge.id)
        self.audit.add("charge.viewed", actor_id=user.id, target_id=charge.id)
        self.db.commit()
        return charge, history

    def edit(self, professional: User, charge_id: uuid.UUID, data: dict[str, Any]) -> Charge:
        charge = self._get(professional, charge_id, lock=True)
        next_status("edit", charge.status)
        for field, value in data.items():
            setattr(charge, field, value)
        # Uma aprovação vale para o valor em que foi dada, não para o novo.
        charge.requested_discount_bps = None
        charge.approved_discount_bps = None
        charge.discount_bps = min(charge.discount_bps, charge.max_discount_bps)
        return self._save(professional, charge, "edited")

    def move(self, user: User, charge_id: uuid.UUID, action: str) -> Charge:
        charge = self._get(user, charge_id, lock=True)
        charge.status = next_status(action, charge.status)
        if action in ("cancel", "refuse"):
            charge.requested_discount_bps = None
        done = {
            "contact": "contacted",
            "refuse": "refused",
            "reopen": "reopened",
            "cancel": "cancelled",
        }
        return self._save(user, charge, done[action])

    def set_discount(self, seller: User, charge_id: uuid.UUID, bps: int) -> Charge:
        charge = self._get(seller, charge_id, lock=True)
        next_status("negotiate", charge.status)
        if bps > discount_limit(charge.max_discount_bps, charge.approved_discount_bps):
            raise InvalidError("Desconto acima do limite. Peça aprovação", "discount_bps")
        charge.discount_bps = bps
        return self._save(seller, charge, "discount_set", bps)

    def request_discount(self, seller: User, charge_id: uuid.UUID, bps: int) -> Charge:
        charge = self._get(seller, charge_id, lock=True)
        next_status("negotiate", charge.status)
        if charge.requested_discount_bps is not None:
            raise ConflictError("Já existe um pedido aguardando resposta")
        if bps <= discount_limit(charge.max_discount_bps, charge.approved_discount_bps):
            raise InvalidError("Este desconto já está dentro do limite", "discount_bps")
        charge.requested_discount_bps = bps
        return self._save(seller, charge, "discount_requested", bps)

    def decide_discount(
        self, professional: User, charge_id: uuid.UUID, *, discount_bps: int, approve: bool
    ) -> Charge:
        charge = self._get(professional, charge_id, lock=True)
        next_status("negotiate", charge.status)
        # Conferir o percentual impede aprovar um pedido diferente do que estava na tela.
        if charge.requested_discount_bps != discount_bps:
            raise ConflictError("O pedido mudou ou já foi respondido. Atualize a página")
        charge.requested_discount_bps = None
        if approve:
            charge.approved_discount_bps = discount_bps
        action = "discount_approved" if approve else "discount_denied"
        return self._save(professional, charge, action, discount_bps)

    def _get(self, user: User, charge_id: uuid.UUID, *, lock: bool = False) -> Charge:
        charge = self.charges.get(user, charge_id, lock=lock)
        if not charge:
            # Igual para inexistente e de outra pessoa: não confirma que o id existe.
            raise NotFoundError("Cobrança não encontrada")
        return charge

    def _save(self, user: User, charge: Charge, action: str, bps: int | None = None) -> Charge:
        detail = f"{bps} bps" if bps is not None else None
        self.audit.add(f"charge.{action}", actor_id=user.id, target_id=charge.id, detail=detail)
        self.db.commit()
        return charge
