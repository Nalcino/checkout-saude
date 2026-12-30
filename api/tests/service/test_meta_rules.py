from datetime import UTC, datetime

import pytest

from app.gateway.meta import MetaLead
from app.model.contact import Consent
from app.service.meta_rules import to_lead


def lead(answers, checks=None, **changes):
    base = {"form": "Clareamento", "campaign": None, "ad": None}
    return to_lead(
        MetaLead(
            id="1", at=datetime.now(UTC), answers=answers, checks=checks or {}, **base | changes
        )
    )


def test_the_form_becomes_a_lead():
    found = lead(
        {
            "full_name": "José Lima",
            "phone_number": "+55 (11) 95555-0143",
            "email": "jose@exemplo.com",
            "melhor_horário?": "À tarde",
        },
        campaign="Verão",
        ad="Vídeo 1",
    )
    assert (found.name, found.phone, found.email) == (
        "José Lima",
        "11955550143",
        "jose@exemplo.com",
    )
    assert found.title == "Clareamento"
    assert found.message == "Campanha: Verão\nAnúncio: Vídeo 1\nMelhor horário?: À tarde"
    assert found.consent == Consent.UNKNOWN


def test_a_foreign_phone_is_kept_in_the_note():
    found = lead({"first_name": "Ana", "last_name": "Reis", "email": "a@exemplo.com"})
    assert (found.name, found.message) == ("Ana Reis", None)
    found = lead({"phone_number": "+351 912 345 678", "email": "a@exemplo.com"})
    assert (found.name, found.phone) == ("Nome não informado", None)
    assert found.message == "Phone number: +351 912 345 678"


@pytest.mark.parametrize(
    "answers",
    [
        {},
        {"full_name": "José"},
        {"phone_number": "+351 912 345 678"},
        {"phone_number": "<test lead: dummy data for phone_number>", "email": "<test lead>"},
    ],
)
def test_without_a_way_to_reach_the_person_there_is_no_lead(answers):
    assert lead(answers) is None


@pytest.mark.parametrize(
    ("answers", "checks", "expected"),
    [
        ({}, {}, Consent.UNKNOWN),
        ({}, {"autorizo_contato": True}, Consent.GRANTED),
        ({}, {"autorizo_contato": False}, Consent.UNKNOWN),
        ({}, {"aceito_os_termos": True}, Consent.UNKNOWN),
        ({}, {"não_autorizo_contato": True}, Consent.UNKNOWN),
        ({"você_autoriza_contato_pelo_whatsapp?": "Sim, pode"}, {}, Consent.GRANTED),
        ({"você_autoriza_contato_pelo_whatsapp?": "Não"}, {}, Consent.REFUSED),
        ({"autoriza_contato?": "Não"}, {"autorizo_contato": True}, Consent.REFUSED),
        ({"autoriza_contato?": "Talvez"}, {}, Consent.UNKNOWN),
    ],
)
def test_consent_requires_an_explicit_answer(answers, checks, expected):
    assert lead({"email": "a@exemplo.com"} | answers, checks).consent == expected
