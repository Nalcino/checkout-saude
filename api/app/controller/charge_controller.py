import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.controller.deps import Db, Participant, Professional, Seller
from app.controller.schemas import (
    ChargeData,
    ChargeDetailOut,
    ChargeIn,
    ChargeOut,
    ChargeSummaryOut,
    DecisionIn,
    DiscountIn,
    HistoryOut,
)
from app.model import ChargeStatus
from app.service.charge_service import ChargeService

router = APIRouter(prefix="/charges", tags=["Cobranças"])


@router.get("")
def list_charges(
    user: Participant,
    db: Db,
    status: ChargeStatus | None = None,
    before: Annotated[uuid.UUID | None, Query(description="Último id da página anterior")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[ChargeSummaryOut]:
    charges = ChargeService(db).list(user, status=status, before=before, limit=limit)
    return [ChargeSummaryOut.of(c) for c in charges]


@router.post("", status_code=201)
def create_charge(body: ChargeIn, user: Professional, db: Db) -> ChargeOut:
    charge = ChargeService(db).create(user, body.request_id, body.to_model())
    return ChargeOut.for_user(charge, user)


@router.get("/{charge_id}")
def get_charge(charge_id: uuid.UUID, user: Participant, db: Db) -> ChargeDetailOut:
    charge, history = ChargeService(db).view(user, charge_id)
    return ChargeDetailOut(
        charge=ChargeOut.for_user(charge, user),
        history=[HistoryOut.model_validate(h) for h in history],
    )


@router.put("/{charge_id}")
def edit_charge(charge_id: uuid.UUID, body: ChargeData, user: Professional, db: Db) -> ChargeOut:
    return ChargeOut.for_user(ChargeService(db).edit(user, charge_id, body.to_model()), user)


@router.post("/{charge_id}/cancel")
def cancel_charge(charge_id: uuid.UUID, user: Professional, db: Db) -> ChargeOut:
    return ChargeOut.for_user(ChargeService(db).move(user, charge_id, "cancel"), user)


@router.post("/{charge_id}/contact")
def contact_patient(charge_id: uuid.UUID, user: Seller, db: Db) -> ChargeOut:
    return ChargeOut.for_user(ChargeService(db).move(user, charge_id, "contact"), user)


@router.post("/{charge_id}/refuse")
def refuse_charge(charge_id: uuid.UUID, user: Seller, db: Db) -> ChargeOut:
    return ChargeOut.for_user(ChargeService(db).move(user, charge_id, "refuse"), user)


@router.post("/{charge_id}/reopen")
def reopen_charge(charge_id: uuid.UUID, user: Seller, db: Db) -> ChargeOut:
    return ChargeOut.for_user(ChargeService(db).move(user, charge_id, "reopen"), user)


@router.put("/{charge_id}/discount")
def set_discount(charge_id: uuid.UUID, body: DiscountIn, user: Seller, db: Db) -> ChargeOut:
    charge = ChargeService(db).set_discount(user, charge_id, body.discount_bps)
    return ChargeOut.for_user(charge, user)


@router.post("/{charge_id}/discount-request")
def request_discount(charge_id: uuid.UUID, body: DiscountIn, user: Seller, db: Db) -> ChargeOut:
    charge = ChargeService(db).request_discount(user, charge_id, body.discount_bps)
    return ChargeOut.for_user(charge, user)


@router.post("/{charge_id}/discount-decision")
def decide_discount(
    charge_id: uuid.UUID, body: DecisionIn, user: Professional, db: Db
) -> ChargeOut:
    charge = ChargeService(db).decide_discount(
        user, charge_id, discount_bps=body.discount_bps, approve=body.approve
    )
    return ChargeOut.for_user(charge, user)
