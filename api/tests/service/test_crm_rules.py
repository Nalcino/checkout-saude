import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.model.errors import ConflictError, ForbiddenError
from app.service.crm_rules import (
    DEFAULT_PIPELINES,
    check_can_change,
    check_transition,
    confirm_at,
    describe_edit,
    normalize,
    stage_for_appointment,
    stages_error,
    status_after_move,
)
from app.service.pipeline_service import StageSpec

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
    assert stages_error([StageSpec("Novo", False), StageSpec("Pago", True)]) is None
    assert stages_error([StageSpec("Novo", False), StageSpec("NOVO", False)])
    assert stages_error([StageSpec("Pago", True)])
    for stages in DEFAULT_PIPELINES.values():
        assert stages_error([StageSpec(s, s == stages[-1]) for s in stages]) is None


def test_normalize():
    assert normalize("José ÂNGELO") == "jose angelo"


def test_edit_is_described_for_the_history():
    assert describe_edit(("Implante", 5), ("Implante", 5)) is None
    assert describe_edit(("Implante", None), ("Canal", 0)) == (
        "Interesse: de Implante para Canal\nValor: de a definir para R$ 0,00"
    )
    assert describe_edit(("x", 5), ("x", None)) == "Valor: de R$ 0,05 para a definir"


def test_two_stages_cannot_follow_the_same_appointment_state():
    booked = StageSpec("Agendado", False, appointment="scheduled")
    other = StageSpec("Marcado", False, appointment="scheduled")
    assert stages_error([StageSpec("Novo", False), booked]) is None
    assert stages_error([StageSpec("Novo", False), booked, other])
    assert stages_error([booked])


STAGES = [
    StageSpec("Novo", False),
    StageSpec("Qualificado", False),
    StageSpec("Agendado", False, appointment="scheduled"),
    StageSpec("Confirmado", False, appointment="confirmed"),
    StageSpec("Compareceu", False, appointment="attended"),
    StageSpec("Pago", True),
]


@pytest.mark.parametrize(
    ("current", "before", "after", "expected"),
    [
        (0, None, "scheduled", 2),
        (2, "scheduled", "confirmed", 3),
        (3, "confirmed", "attended", 4),
        (3, "confirmed", "scheduled", 2),  # remarcada: precisa confirmar de novo
        (3, "confirmed", "missed", 1),
        (2, "scheduled", "canceled", 1),
        (4, "attended", "missed", 1),  # correção
        (1, "missed", "attended", 4),  # correção
        (4, None, "scheduled", None),  # retorno: o avanço do card fica
        (4, "scheduled", "canceled", None),
        (0, "scheduled", "canceled", None),  # alguém já tinha voltado o card
        (5, None, "scheduled", None),
        (5, "confirmed", "missed", None),  # uma venda não se desfaz sozinha
    ],
)
def test_the_card_follows_the_appointment(current, before, after, expected):
    found = stage_for_appointment(STAGES, STAGES[current], before, after)
    assert found is (None if expected is None else STAGES[expected])


def test_a_pipeline_without_appointment_stages_does_not_move():
    plain = [StageSpec("Novo", False), StageSpec("Pago", True)]
    for after in ("scheduled", "confirmed", "attended", "missed", "canceled"):
        assert stage_for_appointment(plain, plain[0], "scheduled", after) is None


NOW = datetime(2027, 1, 4, 12, tzinfo=UTC)


@pytest.mark.parametrize(
    ("current", "target", "hours", "allowed"),
    [
        ("scheduled", "confirmed", 5, True),
        ("scheduled", "attended", -1, True),
        ("missed", "attended", -1, True),
        ("attended", "missed", -1, True),
        ("scheduled", "missed", 5, False),
        ("missed", "confirmed", -1, False),
        ("attended", "canceled", -1, False),
        ("canceled", "attended", -1, False),
        ("canceled", "confirmed", 5, False),
    ],
)
def test_appointment_transitions(current, target, hours, allowed):
    start = NOW + timedelta(hours=hours)
    if allowed:
        check_transition(current, target, start, NOW)
    else:
        with pytest.raises(ConflictError):
            check_transition(current, target, start, NOW)


def test_confirmation_is_asked_the_day_before():
    assert confirm_at(NOW + timedelta(days=3), NOW) == NOW + timedelta(days=2)
    assert confirm_at(NOW + timedelta(hours=20), NOW) is None
