"""Traduz os erros de validação. O valor recebido nunca é repetido: pode ter dado pessoal."""

from collections.abc import Sequence
from typing import Any

MESSAGES = {
    "missing": "é obrigatório",
    "extra_forbidden": "não é um campo aceito",
    "string_too_long": "é longo demais",
    "string_too_short": "é curto demais",
    "too_long": "é longo demais",
    "too_short": "é curto demais",
    "json_invalid": "o corpo não é um JSON válido",
}


def message_of(item: Any) -> str:
    if item["type"] == "value_error" and type(item.get("ctx", {}).get("error")) is ValueError:
        return str(item["ctx"]["error"])
    return MESSAGES.get(item["type"], "valor inválido")


def row_message(errors: Sequence[Any]) -> str:
    """Uma frase para a linha da planilha, com o nome da coluna."""
    labels = {
        "name": "Nome",
        "phone": "Telefone",
        "email": "E-mail",
        "title": "Interesse",
        "value_cents": "Valor",
    }
    first = errors[0]
    label = labels.get(str(first["loc"][0])) if first["loc"] else None
    message = message_of(first)
    return f"{label}: {message}" if label else message[:1].upper() + message[1:]
