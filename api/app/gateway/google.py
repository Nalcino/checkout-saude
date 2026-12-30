"""Conversa com o Google Agenda. É o único módulo que conhece o formato dele."""

import base64
import hashlib
import threading
import time
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urlencode

import httpx

from app.config import Settings
from app.model.errors import InvalidError, UnavailableError
from app.security import digest

OFFLINE = "O Google não respondeu. Tente de novo em instantes"
REFUSED = "O Google não aceita mais esta autorização"
_SCOPE = "https://www.googleapis.com/auth/calendar."
# O mínimo: ver ocupado ou livre, listar as agendas e mexer só na que o CRM criar.
SCOPES = tuple(_SCOPE + s for s in ("freebusy", "calendarlist.readonly", "app.created"))
TIMEZONE = "America/Sao_Paulo"
CACHE_SECONDS = 45
MAX_CACHED = 1000
MAX_PAGES = 10


class RefusedError(UnavailableError):
    """O Google respondeu, mas não autoriza mais: só a pessoa resolve, conectando de novo."""


@dataclass(frozen=True)
class Calendar:
    id: str
    name: str
    primary: bool


@dataclass(frozen=True)
class Period:
    start: datetime
    end: datetime


@dataclass(frozen=True)
class Event:
    id: str
    summary: str = field(repr=False)
    description: str = field(repr=False)
    period: Period


class Google:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self._client_id = settings.google_client_id
        self._secret = settings.google_client_secret.get_secret_value()
        self._auth_url = settings.google_auth_url
        self._oauth_url = settings.google_oauth_url
        self._api_url = settings.google_api_url
        self._redirect = f"{settings.public_url}/conectar-agenda/retorno"
        self._http = httpx.Client(
            timeout=httpx.Timeout(6, connect=3), transport=transport, trust_env=False
        )
        self._lock = threading.Lock()
        # Só na memória: chaves de uma hora e horários ocupados por alguns segundos.
        self._tokens: dict[str, tuple[float, str]] = {}
        self._busy: dict[tuple[str, str, Period], tuple[float, list[Period]]] = {}

    # Autorização

    def consent_url(self, state: str, verifier: str) -> str:
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        return f"{self._auth_url}?" + urlencode(
            {
                "client_id": self._client_id,
                "redirect_uri": self._redirect,
                "response_type": "code",
                "scope": " ".join(SCOPES),
                "state": state,
                "code_challenge": challenge.rstrip(b"=").decode(),
                "code_challenge_method": "S256",
                # Sem estes dois, a autorização acabaria em uma hora.
                "access_type": "offline",
                "prompt": "consent select_account",
            }
        )

    def exchange(self, code: str, verifier: str) -> str:
        """Troca o código da volta pela autorização permanente."""
        body = self._oauth(
            "/token",
            grant_type="authorization_code",
            code=code,
            code_verifier=verifier,
            redirect_uri=self._redirect,
        )
        refresh = body.get("refresh_token")
        if not isinstance(refresh, str) or not refresh:
            raise RefusedError(REFUSED)
        # A pessoa pode desmarcar permissões na tela do Google.
        if not set(SCOPES) <= set(str(body.get("scope")).split()):
            self.revoke(refresh)
            raise InvalidError("Para conectar, marque todas as permissões na tela do Google")
        return refresh

    def revoke(self, refresh: str) -> None:
        with self._lock:
            self._tokens.pop(digest(refresh), None)
        with suppress(RefusedError):  # já não valia
            self._post("/revoke", {"token": refresh})

    # Agendas

    def calendars(self, refresh: str) -> list[Calendar]:
        found: list[Calendar] = []
        params: dict[str, str] = {"maxResults": "250"}
        for _ in range(MAX_PAGES):
            page = self._call(refresh, "GET", "/users/me/calendarList", params=params)
            for row in map(_dict, _list(page.get("items"))):
                if calendar_id := _text(row.get("id")):
                    name = _text(row.get("summaryOverride")) or _text(row.get("summary"))
                    found.append(
                        Calendar(calendar_id, name or calendar_id, row.get("primary") is True)
                    )
            if not (after := _text(page.get("nextPageToken"))):
                break
            params["pageToken"] = after
        return sorted(found, key=lambda c: (not c.primary, c.name.lower(), c.id))

    def has_calendar(self, refresh: str, calendar_id: str) -> bool:
        found = self._call(refresh, "GET", f"/calendars/{_path(calendar_id)}", missing=(403, 404))
        return bool(found.get("id"))

    def create_calendar(self, refresh: str, name: str) -> str:
        body = {"summary": name, "timeZone": TIMEZONE}
        if created := _text(self._call(refresh, "POST", "/calendars", json=body).get("id")):
            return created
        raise UnavailableError(OFFLINE)

    def busy(
        self, refresh: str, calendar_id: str, period: Period, *, cached: bool = False
    ) -> list[Period]:
        """Só os horários. O Google não informa os títulos com esta permissão."""
        key = (digest(refresh), calendar_id, period)
        now = time.monotonic()
        if cached:
            with self._lock:
                if (hit := self._busy.get(key)) and hit[0] > now:
                    return hit[1]
        body = self._call(
            refresh,
            "POST",
            "/freeBusy",
            json={
                "timeMin": _stamp(period.start),
                "timeMax": _stamp(period.end),
                "items": [{"id": calendar_id}],
            },
        )
        found = _dict(_dict(body.get("calendars")).get(calendar_id))
        if errors := _list(found.get("errors")):
            gone = any(_dict(e).get("reason") == "notFound" for e in errors)
            raise RefusedError(REFUSED) if gone else UnavailableError(OFFLINE)
        if "busy" not in found:
            # Tratar uma resposta estranha como "livre" causaria dois pacientes no mesmo horário.
            raise UnavailableError(OFFLINE)
        periods = [_period(_dict(row)) for row in _list(found["busy"])]
        with self._lock:
            if len(self._busy) >= MAX_CACHED:
                self._busy.clear()
            self._busy[key] = (now + CACHE_SECONDS, periods)
        return periods

    # Consultas

    def save_event(self, refresh: str, calendar_id: str, event: Event) -> None:
        """Repetir não duplica: o código do evento é sempre o mesmo."""
        path = f"/calendars/{_path(calendar_id)}/events"
        body = {
            "id": event.id,
            "status": "confirmed",
            "summary": event.summary,
            "description": event.description,
            "start": {"dateTime": _stamp(event.period.start)},
            "end": {"dateTime": _stamp(event.period.end)},
        }
        if not self._call(refresh, "PUT", f"{path}/{event.id}", json=body, missing=(404,)):
            self._call(refresh, "POST", path, json=body)

    def delete_event(self, refresh: str, calendar_id: str, event_id: str) -> None:
        path = f"/calendars/{_path(calendar_id)}/events/{event_id}"
        self._call(refresh, "DELETE", path, missing=(404, 410))

    # Chamadas

    def _access(self, refresh: str) -> str:
        key, now = digest(refresh), time.monotonic()
        with self._lock:
            if (hit := self._tokens.get(key)) and hit[0] > now:
                return hit[1]
        body = self._oauth("/token", grant_type="refresh_token", refresh_token=refresh)
        token, seconds = body.get("access_token"), body.get("expires_in")
        if not isinstance(token, str) or not token or not isinstance(seconds, int):
            raise UnavailableError(OFFLINE)
        with self._lock:
            if len(self._tokens) >= MAX_CACHED:
                self._tokens.clear()
            self._tokens[key] = (now + seconds - 120, token)
        return token

    def _oauth(self, path: str, **data: str) -> dict[str, Any]:
        credentials = {"client_id": self._client_id, "client_secret": self._secret}
        return self._post(path, data | credentials)

    def _post(self, path: str, data: dict[str, str]) -> dict[str, Any]:
        """Segredos no corpo, nunca no endereço."""
        try:
            response = self._http.post(self._oauth_url + path, data=data)
            body = _dict(response.json()) if response.content else {}
        except (httpx.HTTPError, ValueError):
            raise UnavailableError(OFFLINE) from None
        if response.is_success:
            return body
        # Um segredo errado nosso (invalid_client) não pode parecer culpa do profissional.
        if body.get("error") in ("invalid_grant", "invalid_token"):
            raise RefusedError(REFUSED)
        raise UnavailableError(OFFLINE)

    def _call(
        self, refresh: str, method: str, path: str, *, missing: tuple[int, ...] = (), **options: Any
    ) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self._access(refresh)}"}
        # "from None": o erro original pode trazer dados da agenda para o log.
        try:
            response = self._http.request(method, self._api_url + path, headers=headers, **options)
            body = _dict(response.json()) if response.content else {}
        except (httpx.HTTPError, ValueError):
            raise UnavailableError(OFFLINE) from None
        if response.is_success:
            return body
        reasons = {_dict(e).get("reason") for e in _list(_dict(body.get("error")).get("errors"))}
        limited = response.status_code == 429 or any("ateLimit" in str(r) for r in reasons)
        # accessNotConfigured: falta ligar a API no projeto da ANX. Não é culpa do profissional.
        if limited or reasons & {"quotaExceeded", "accessNotConfigured"}:
            raise UnavailableError(OFFLINE)
        if response.status_code in missing:
            return {}
        if response.status_code == 401:
            with self._lock:
                self._tokens.pop(digest(refresh), None)
        if response.status_code in (401, 403, 404):
            raise RefusedError(REFUSED)
        raise UnavailableError(OFFLINE)


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _text(value: Any) -> str | None:
    """Sem caracteres de controle, que o banco recusaria."""
    text = "".join(c if c.isprintable() else " " for c in value) if isinstance(value, str) else ""
    return text.strip()[:500] or None


def _path(value: str) -> str:
    return quote(value, safe="")


def _stamp(at: datetime) -> str:
    return at.astimezone(UTC).isoformat()


def _period(row: dict[str, Any]) -> Period:
    try:
        start, end = (datetime.fromisoformat(str(row.get(k))) for k in ("start", "end"))
    except ValueError:
        raise UnavailableError(OFFLINE) from None
    if not start.tzinfo or not end.tzinfo:
        raise UnavailableError(OFFLINE)
    return Period(start, end)
