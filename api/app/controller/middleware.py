from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_BODY = 64 * 1024
# Um aviso do WhatsApp traz a miniatura da imagem, e um da Meta, até mil leads.
LARGER_BODIES = {"/whatsapp/events": 1024 * 1024, "/meta/events": 1024 * 1024}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# Chamada por sistemas externos com código ou assinatura, e não com o cookie: não há CSRF.
EXTERNAL_PATHS = {"/leads", "/whatsapp/events", "/meta/events"}


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"errors": [{"field": None, "message": message}]}, status)


class SecurityMiddleware:
    """Proteção contra CSRF, limite de corpo e cabeçalhos de segurança."""

    def __init__(self, app: ASGIApp, production: bool):
        self.app = app
        self.production = production

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def secure_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
                if self.production:
                    headers["Content-Security-Policy"] = "default-src 'none'"
                    headers["Strict-Transport-Security"] = "max-age=31536000"
            await send(message)

        if scope["method"] not in SAFE_METHODS:
            # Outro site não consegue enviar este cabeçalho: a API não libera CORS.
            external = scope["path"] in EXTERNAL_PATHS
            if not external and Headers(scope=scope).get("x-requested-with") != "checkout":
                response = _error(403, "Requisição recusada: falta o cabeçalho X-Requested-With")
                await response(scope, receive, secure_send)
                return
            body = await self._read(receive, LARGER_BODIES.get(scope["path"], MAX_BODY))
            if body is None:
                await _error(413, "Corpo maior que o permitido")(scope, receive, secure_send)
                return
            receive = self._replay(body, receive)
        await self.app(scope, receive, secure_send)

    @staticmethod
    async def _read(receive: Receive, limit: int) -> bytes | None:
        body = bytearray()
        while True:
            message = await receive()
            body += message.get("body", b"")
            if len(body) > limit:
                return None
            if message["type"] == "http.disconnect" or not message.get("more_body"):
                return bytes(body)

    @staticmethod
    def _replay(body: bytes, receive: Receive) -> Receive:
        sent = False

        async def replay() -> Message:
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        return replay
