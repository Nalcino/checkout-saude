import uuid

import pytest

from app.model.errors import ConflictError, ForbiddenError
from app.service.crm_rules import (
    DEFAULT_PIPELINES,
    check_can_change,
    describe_edit,
    normalize,
    stages_error,
    status_after_move,
)

ME, OTHER = uuid.uuid4(), uuid.uuid4()


@pytest.mark.parametrize(
    ("role", "owner", "allowed"),
    [
        ("manager", OTHER, True),
        ("superadmin", OTHER, True),
        ("operator", ME, True),
        ("operator", None, True),
        ("operator", OTHER, False),
        ("client", None, False),
        ("client", ME, False),
    ],
)
def test_who_can_change_an_opportunity(role, owner, allowed):
    if allowed:
        check_can_change(ME, role, owner)
    else:
        with pytest.raises(ForbiddenError):
            check_can_change(ME, role, owner)


def test_status_follows_the_stage():
    assert status_after_move("open", True) == "won"
    assert status_after_move("won", False) == "open"
    with pytest.raises(ConflictError):
        status_after_move("lost", False)


def test_stage_rules():
    assert stages_error([("Novo", False), ("Pago", True)]) is None
    assert stages_error([("Novo", False), ("NOVO", False)])
    assert stages_error([("Pago", True)])
    for stages in DEFAULT_PIPELINES.values():
        assert stages_error([(s, s == stages[-1]) for s in stages]) is None


def test_normalize():
    assert normalize("José ÂNGELO") == "jose angelo"


def test_edit_is_described_for_the_history():
    assert describe_edit(("Implante", 5), ("Implante", 5)) is None
    assert describe_edit(("Implante", None), ("Canal", 0)) == (
        "Interesse: de Implante para Canal\nValor: de a definir para R$ 0,00"
    )
    assert describe_edit(("x", 5), ("x", None)) == "Valor: de R$ 0,05 para a definir"
