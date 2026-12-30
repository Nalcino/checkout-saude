"""Conversa com a Meta (Facebook e Instagram). É o único módulo que conhece o formato dela."""

import hashlib
import hmac
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

from app.config import Settings
from app.model.errors import UnavailableError

OFFLINE = "A Meta não respondeu. Tente de novo em instantes"
REFUSED = "A Meta recusou o acesso a esta página. Confira as permissões no Gerenciador de Negócios"
LEAD_FIELDS = "id,created_time,form_id,campaign_name,ad_name,field_data,custom_disclaimer_responses"
MAX_PAGES = 200


class RefusedError(UnavailableError):
    """A Meta respondeu, mas não autoriza: chave vencida, página sem acesso ou lead apagado."""


@dataclass(frozen=True)
class Page:
    id: str
    name: str


@dataclass(frozen=True)
class Notice:
    """Aviso de lead novo. A Meta manda só os números, sem os dados da pessoa."""

    page_id: str
    lead_id: str


@dataclass(frozen=True)
class MetaLead:
    id: str
    at: datetime
    form: str | None
    campaign: str | None
    ad: str | None
    answers: dict[str, str] = field(repr=False)
    # Caixas de autorização que a pessoa marcou ou deixou em branco.
    checks: dict[str, bool] = field(repr=False)


def is_signed(secret: str, body: bytes, header: str | None) -> bool:
    """Só a Meta e nós conhecemos o segredo: sem isto, qualquer um criaria leads."""
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"sha256={expected}".encode(), (header or "").encode())


def parse(body: bytes) -> list[Notice]:
    """O que não é um lead novo, ou não se entende, fica de fora."""
    try:
        payload = _dict(json.loads(body))
    except (ValueError, RecursionError):
        return []
    if payload.get("object") != "page":
        return []
    found: dict[Notice, None] = {}
    for entry in _list(payload.get("entry")):
        for change in _list(_dict(entry).get("changes")):
            value = _dict(_dict(change).get("value"))
            page_id, lead_id = _id(value.get("page_id")), _id(value.get("leadgen_id"))
            if _dict(change).get("field") == "leadgen" and page_id and lead_id:
                found[Notice(page_id, lead_id)] = None
    return [*found]


class Meta:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self._app_id = settings.meta_app_id
        self._secret = settings.meta_app_secret.get_secret_value()
        self._token = settings.meta_token.get_secret_value()
        self._http = httpx.Client(
            base_url=settings.meta_url,
            timeout=httpx.Timeout(10, connect=3),
            transport=transport,
            trust_env=False,
        )

    def pages(self) -> list[Page]:
        """As páginas que as clínicas compartilharam com a ANX."""
        rows = self._all("/me/accounts", self._token, fields="id,name")
        found = [Page(i, _text(r.get("name")) or i) for r in rows if (i := _id(r.get("id")))]
        return sorted(found, key=lambda p: (p.name.lower(), p.id))

    def subscribe(self, page_id: str) -> None:
        """Pede à Meta para avisar dos leads desta página."""
        path, token = f"/{page_id}/subscribed_apps", self._page_token(page_id)
        self._call("POST", path, token, subscribed_fields="leadgen")

    def unsubscribe(self, page_id: str) -> None:
        self._call("DELETE", f"/{page_id}/subscribed_apps", self._page_token(page_id))

    def is_subscribed(self, page_id: str) -> bool:
        apps = self._all(f"/{page_id}/subscribed_apps", self._page_token(page_id))
        return any(
            str(app.get("id")) == self._app_id and "leadgen" in _list(app.get("subscribed_fields"))
            for app in apps
        )

    def lead(self, notice: Notice) -> MetaLead:
        token = self._page_token(notice.page_id)
        lead = self._lead(self._call("GET", f"/{notice.lead_id}", token, fields=LEAD_FIELDS))
        form_id = _id(lead[1])
        form = self._call("GET", f"/{form_id}", token, fields="name") if form_id else {}
        return self._named(lead[0], _text(form.get("name")))

    def recent(self, page_id: str, since: datetime) -> Iterator[MetaLead]:
        """Todos os leads da página desde então, formulário por formulário."""
        token = self._page_token(page_id)
        newer = {
            "field": "time_created",
            "operator": "GREATER_THAN",
            "value": int(since.timestamp()),
        }
        for form in self._all(f"/{page_id}/leadgen_forms", token, fields="id,name"):
            if form_id := _id(form.get("id")):
                rows = self._all(
                    f"/{form_id}/leads", token, fields=LEAD_FIELDS, filtering=json.dumps([newer])
                )
                for row in rows:
                    yield self._named(self._lead(row)[0], _text(form.get("name")))

    def _page_token(self, page_id: str) -> str:
        """Obtida a cada uso, para não guardar mais uma chave: ela dá acesso à página."""
        token = self._call("GET", f"/{page_id}", self._token, fields="access_token")
        if value := _text(token.get("access_token")):
            return value
        raise RefusedError(REFUSED)

    def _all(self, path: str, token: str, **params: str) -> Iterator[dict[str, Any]]:
        """Segue pelo cursor. O endereço pronto que a Meta devolve traz a chave e não é usado."""
        for _ in range(MAX_PAGES):
            page = self._call("GET", path, token, limit="100", **params)
            yield from map(_dict, _list(page.get("data")))
            paging = _dict(page.get("paging"))
            after = _text(_dict(paging.get("cursors")).get("after"))
            if not paging.get("next") or not after:
                return
            params["after"] = after

    def _call(self, method: str, path: str, token: str, **params: str) -> dict[str, Any]:
        # A prova impede usar uma chave vazada sem o segredo do aplicativo.
        proof = hmac.new(self._secret.encode(), token.encode(), hashlib.sha256).hexdigest()
        # "from None": o erro original pode trazer dados do lead para o log.
        try:
            response = self._http.request(
                method,
                path,
                params=params | {"appsecret_proof": proof},
                # No cabeçalho, e não no endereço, para a chave não parar em logs.
                headers={"Authorization": f"Bearer {token}"},
            )
            body = _dict(response.json())
        except (httpx.HTTPError, ValueError):
            raise UnavailableError(OFFLINE) from None
        error = _dict(body.get("error"))
        if 400 <= response.status_code < 500 and not error.get("is_transient"):
            # 4, 17, 32 e 613: chamadas demais em pouco tempo. Passa sozinho.
            limited = response.status_code == 429 or error.get("code") in (4, 17, 32, 613)
            raise UnavailableError(OFFLINE) if limited else RefusedError(REFUSED)
        if not response.is_success or error:
            raise UnavailableError(OFFLINE)
        return body

    @staticmethod
    def _lead(row: dict[str, Any]) -> tuple[MetaLead, Any]:
        answers = {}
        for item in map(_dict, _list(row.get("field_data"))):
            values = [text for v in _list(item.get("values")) if (text := _text(v))]
            if (name := _text(item.get("name"))) and values:
                answers[name] = ", ".join(values)
        checks = {
            key: str(item.get("is_checked")).lower() in ("1", "true")
            for item in map(_dict, _list(row.get("custom_disclaimer_responses")))
            if (key := _text(item.get("checkbox_key")))
        }
        lead_id = _id(row.get("id"))
        if not lead_id:
            raise UnavailableError(OFFLINE)
        lead = MetaLead(
            id=lead_id,
            at=_time(row.get("created_time")),
            form=None,
            campaign=_text(row.get("campaign_name")),
            ad=_text(row.get("ad_name")),
            answers=answers,
            checks=checks,
        )
        return lead, row.get("form_id")

    @staticmethod
    def _named(lead: MetaLead, form: str | None) -> MetaLead:
        return MetaLead(**(vars(lead) | {"form": form}))


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _id(value: Any) -> str | None:
    """Só números: o valor entra no endereço das chamadas."""
    text = str(value)
    return text if re.fullmatch(r"[0-9]{1,30}", text) else None


def _text(value: Any) -> str | None:
    """Sem caracteres de controle, que o banco recusaria."""
    text = "".join(c if c.isprintable() else " " for c in value) if isinstance(value, str) else ""
    return text.strip() or None


def _time(value: Any) -> datetime:
    try:
        at = datetime.fromisoformat(str(value))
    except ValueError:
        return datetime.now(UTC)
    return at if at.tzinfo else at.replace(tzinfo=UTC)
