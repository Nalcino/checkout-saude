"""Do formulário da Meta para um lead do CRM. Regras puras: sem banco e sem HTTP."""

import re

from pydantic import EmailStr, TypeAdapter, ValidationError

from app.gateway.meta import MetaLead
from app.model.contact import Consent
from app.service.crm_rules import normalize
from app.service.intake_service import Lead

_NAME = ("full_name", "nome_completo", "nome")
_PHONE = ("phone_number", "whatsapp_number", "telefone", "celular", "whatsapp")
_EMAIL = ("email", "e-mail")
_PARTS = ("first_name", "last_name")
_EMAIL_TYPE = TypeAdapter(EmailStr)


def to_lead(source: MetaLead) -> Lead | None:
    """None quando não há telefone nem e-mail utilizável: não existe como falar com a pessoa."""
    answers = {normalize(name): value for name, value in source.answers.items()}
    phones = [answers[key] for key in _PHONE if key in answers]
    phone = next((found for text in phones if (found := _phone(text))), None)
    email = next((found for key in _EMAIL if (found := _email(answers.get(key)))), None)
    if not phone and not email:
        return None
    parts = " ".join(answers[key] for key in _PARTS if key in answers)
    name = next((answers[key] for key in _NAME if key in answers), parts)
    return Lead(
        name=name[:120].strip() or "Nome não informado",
        phone=phone,
        email=email,
        title=source.form[:120].strip() if source.form else None,
        message=_note(source, phone) or None,
        consent=_consent(source),
    )


def _note(source: MetaLead, phone: str | None) -> str:
    """De onde veio e o que mais a pessoa respondeu."""
    lines = []
    if source.campaign:
        lines.append(f"Campanha: {source.campaign}")
    if source.ad:
        lines.append(f"Anúncio: {source.ad}")
    for name, value in source.answers.items():
        key = normalize(name)
        # Um telefone do exterior não entra no cadastro, mas também não se perde.
        unused = key in _PHONE and not phone
        if unused or key not in (*_NAME, *_PHONE, *_EMAIL, *_PARTS):
            lines.append(f"{name.replace('_', ' ').strip().capitalize()}: {value}")
    return "\n".join(lines)[:2000].strip()


def _consent(source: MetaLead) -> Consent:
    """
    Preencher o formulário não basta: vale a pergunta ou a caixa cujo nome diz autorizar o
    contato. A caixa em branco não é uma recusa.
    """
    said = Consent.UNKNOWN
    for name, value in source.answers.items():
        if _asks_consent(name):
            first = re.split(r"\W", normalize(value), maxsplit=1)[0]
            if first == "nao":
                return Consent.REFUSED
            if first == "sim":
                said = Consent.GRANTED
    if any(checked and _asks_consent(key) for key, checked in source.checks.items()):
        said = Consent.GRANTED
    return said


def _asks_consent(name: str) -> bool:
    text = normalize(name)
    return "autoriz" in text and "contat" in text and "nao" not in re.split(r"[\W_]", text)


def _phone(text: str) -> str | None:
    digits = re.sub(r"[\s()+.\-]", "", text)
    if re.fullmatch(r"55[0-9]{10,11}", digits):
        digits = digits[2:]
    elif text.strip().startswith("+"):
        return None  # de outro país
    return digits if re.fullmatch(r"[1-9][0-9]{9,10}", digits) else None


def _email(text: str | None) -> str | None:
    try:
        return _EMAIL_TYPE.validate_python(text)
    except ValidationError:
        return None
