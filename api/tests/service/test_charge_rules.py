import pytest

from app.model.errors import ConflictError
from app.service.charge_rules import discount_limit, next_status, percent_of, split


def test_split_uses_discounted_price():
    parts = split(1_000_000, 1500, 500, 200)
    assert (parts.price, parts.commission, parts.platform_fee) == (850_000, 42_500, 17_000)
    assert parts.professional_net == 790_500


def test_percent_rounds_half_cent_up():
    assert percent_of(101, 5000) == 51
    assert percent_of(100, 333) == 3


@pytest.mark.parametrize("amount", [100, 101, 333, 99_999, 10_000_000_000])
@pytest.mark.parametrize("bps", [(0, 0), (333, 667), (5000, 5000)])
def test_split_never_creates_or_loses_cents(amount, bps):
    parts = split(amount, 1234, *bps)
    assert parts.commission + parts.platform_fee + parts.professional_net == parts.price
    assert min(parts.commission, parts.platform_fee, parts.professional_net) >= 0


def test_approved_discount_raises_the_limit_but_never_lowers_it():
    assert discount_limit(1000, None) == 1000
    assert discount_limit(1000, 1500) == 1500
    assert discount_limit(1000, 500) == 1000


def test_transitions():
    assert next_status("contact", "new") == "contacted"
    assert next_status("edit", "contacted") == "contacted"
    for action, status in [("contact", "contacted"), ("cancel", "cancelled"), ("reopen", "new")]:
        with pytest.raises(ConflictError):
            next_status(action, status)
