"""Regras puras da cobrança: sem banco e sem HTTP."""

from dataclasses import dataclass

from app.model.charge import ChargeStatus
from app.model.errors import ConflictError

BPS = 10_000

# Ação -> (status em que é permitida, status seguinte; None mantém o atual).
TRANSITIONS: dict[str, tuple[frozenset[ChargeStatus], ChargeStatus | None]] = {
    "contact": (frozenset({ChargeStatus.NEW}), ChargeStatus.CONTACTED),
    "refuse": (frozenset({ChargeStatus.CONTACTED}), ChargeStatus.REFUSED),
    "reopen": (frozenset({ChargeStatus.REFUSED}), ChargeStatus.CONTACTED),
    "cancel": (frozenset({ChargeStatus.NEW, ChargeStatus.CONTACTED}), ChargeStatus.CANCELLED),
    "edit": (frozenset({ChargeStatus.NEW, ChargeStatus.CONTACTED}), None),
    "negotiate": (frozenset({ChargeStatus.NEW, ChargeStatus.CONTACTED}), None),
}


def next_status(action: str, current: str) -> str:
    allowed, target = TRANSITIONS[action]
    if current not in allowed:
        raise ConflictError("A cobrança não permite esta ação no status atual")
    return target or current


def discount_limit(max_bps: int, approved_bps: int | None) -> int:
    return max(max_bps, approved_bps or 0)


def percent_of(cents: int, bps: int) -> int:
    """Percentual em centavos, arredondando meio centavo para cima. Sem float."""
    return (cents * bps + BPS // 2) // BPS


@dataclass(frozen=True)
class Split:
    price: int
    commission: int
    platform_fee: int
    professional_net: int


def split(amount: int, discount_bps: int, commission_bps: int, platform_fee_bps: int) -> Split:
    """Divide o valor antes da taxa do meio de pagamento, que depende do gateway."""
    price = percent_of(amount, BPS - discount_bps)
    commission = percent_of(price, commission_bps)
    # O min cobre o arredondamento quando os dois percentuais somam 100%.
    platform_fee = min(percent_of(price, platform_fee_bps), price - commission)
    return Split(price, commission, platform_fee, price - commission - platform_fee)
