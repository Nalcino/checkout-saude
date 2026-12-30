"""Conversa com a Evolution API. É o único módulo que conhece o formato dela."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import httpx

from app.config import Settings
from app.model.errors import InvalidError, UnavailableError

OFFLINE = "O WhatsApp não respondeu. Tente de novo em instantes"


class ConnectionState(StrEnum):
    OFF = "off"  # não configurado neste servidor
    DISCONNECTED = "disconnected"
    WAITING = "waiting"  # falta ler o QR code
    CONNECTED = "connected"
    UNLICENSED = "unlicensed"
    UNAVAILABLE = "unavailable"


class UnlicensedError(UnavailableError):
    pass


class UncertainError(UnavailableError):
    """A resposta não chegou: a mensagem pode ter sido enviada ou não."""


@dataclass(frozen=True)
class Connection:
    state: ConnectionState
    phone: str | None = None


class Evolution:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self._events_url = settings.whatsapp_events_url
        self._http = httpx.Client(
            base_url=settings.evolution_url,
            headers={"apikey": settings.evolution_key.get_secret_value()},
            timeout=httpx.Timeout(20, connect=3),
            transport=transport,
            trust_env=False,
        )

    def state(self, instance: str, timeout: float = 20) -> ConnectionState:
        path = f"/instance/connectionState/{instance}"
        response = self._call("GET", path, timeout=timeout)
        if response.status_code == 404:
            return ConnectionState.DISCONNECTED
        state = _dict(_json(self._ok(response)).get("instance")).get("state")
        if state == "open":
            return ConnectionState.CONNECTED
        return ConnectionState.WAITING if state == "connecting" else ConnectionState.DISCONNECTED

    def connection(self, instance: str) -> Connection:
        state = self.state(instance)
        if state != ConnectionState.CONNECTED:
            return Connection(state)
        found = self._call("GET", "/instance/fetchInstances", params={"instanceName": instance})
        details = self._ok(found).json()
        owner = _dict(details[0]).get("ownerJid") if isinstance(details, list) and details else None
        return Connection(ConnectionState.CONNECTED, str(owner).split("@")[0] if owner else None)

    def create(self, instance: str, token: str) -> None:
        """Começa do zero: uma conexão antiga entregaria mensagens com o código anterior."""
        self.remove(instance)
        body = {
            "instanceName": instance,
            "integration": "WHATSAPP-BAILEYS",
            "qrcode": False,
            # Só conversas individuais e novas. Ligações, grupos e o histórico ficam de fora.
            "groupsIgnore": True,
            "syncFullHistory": False,
            "readMessages": False,
            "alwaysOnline": False,
            "webhook": {
                "enabled": True,
                "url": self._events_url,
                "headers": {"Authorization": f"Bearer {token}"},
                "byEvents": False,
                "base64": False,
                "events": ["MESSAGES_UPSERT", "MESSAGES_UPDATE"],
            },
        }
        self._ok(self._call("POST", "/instance/create", json=body))

    def qr_code(self, instance: str) -> str | None:
        """Imagem para ler no celular. Vazia enquanto é gerada ou se já está conectado."""
        response = self._call("GET", f"/instance/connect/{instance}")
        if response.status_code == 404:
            return None
        image = _json(self._ok(response)).get("base64")
        valid = isinstance(image, str) and image.startswith("data:image/png;base64,")
        return image if valid else None

    def remove(self, instance: str) -> None:
        response = self._call("DELETE", f"/instance/delete/{instance}")
        if response.status_code != 404:
            self._ok(response)

    def send(self, instance: str, *, phone: str, text: str, message_id: str) -> None:
        body = {
            "number": f"55{phone}",
            "text": text,
            "messageId": message_id,
            # A prévia faria a Evolution abrir qualquer endereço escrito na mensagem.
            "linkPreview": False,
        }
        response = self._call("POST", f"/message/sendText/{instance}", json=body)
        if response.status_code == 400 and '"exists":false' in response.text:
            raise InvalidError("Este telefone não tem WhatsApp")
        if response.status_code == 404:
            raise UnavailableError("O WhatsApp da clínica está desconectado")
        self._ok(response)

    def _call(self, method: str, path: str, **options: Any) -> httpx.Response:
        # "from None": o erro original pode trazer a conversa ou o telefone para o log.
        try:
            response = self._http.request(method, path, **options)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            raise UnavailableError(OFFLINE) from None
        except httpx.HTTPError:
            raise UncertainError(OFFLINE) from None
        if response.status_code == 503 and "LICENSE_REQUIRED" in response.text:
            raise UnlicensedError("A Evolution API ainda precisa ser ativada")
        return response

    @staticmethod
    def _ok(response: httpx.Response) -> httpx.Response:
        if response.is_error:
            raise UnavailableError(OFFLINE)
        return response


def _json(response: httpx.Response) -> dict[str, Any]:
    return _dict(response.json())


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}
