import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from app.config import get_settings
from app.controller import (
    appointment_controller,
    auth_controller,
    contact_controller,
    dashboard_controller,
    google_controller,
    intake_controller,
    meta_controller,
    opportunity_controller,
    organization_controller,
    pipeline_controller,
    task_controller,
    user_controller,
    whatsapp_controller,
)
from app.controller.deps import Db
from app.controller.errors import message_of
from app.controller.middleware import SecurityMiddleware
from app.model.errors import AppError

logger = logging.getLogger("app")


def error_response(status: int, errors: list[dict]) -> JSONResponse:
    return JSONResponse({"errors": errors}, status)


def handle_app_error(_request: Request, error: AppError) -> JSONResponse:
    return error_response(error.status, [{"field": error.field, "message": error.message}])


def handle_validation(_request: Request, error: RequestValidationError) -> JSONResponse:
    # O padrão do FastAPI devolve o valor recebido, o que exporia senhas e dados do paciente.
    errors = []
    for item in error.errors():
        errors.append(
            {"field": ".".join(map(str, item["loc"][1:])) or None, "message": message_of(item)}
        )
    return error_response(400, errors)


def handle_http(_request: Request, error: HTTPException) -> JSONResponse:
    message = {404: "Rota não encontrada", 405: "Método não permitido"}.get(
        error.status_code, "Requisição inválida"
    )
    return error_response(error.status_code, [{"field": None, "message": message}])


def handle_unexpected(_request: Request, _error: Exception) -> JSONResponse:
    return error_response(500, [{"field": None, "message": "Erro interno. Tente novamente"}])


def create_app() -> FastAPI:
    settings = get_settings()
    # Em produção, a documentação interativa fica desligada.
    docs = {"docs_url": None, "redoc_url": None, "openapi_url": None}
    app = FastAPI(title="CRM para clínicas", **(docs if settings.is_production else {}))
    app.add_middleware(SecurityMiddleware, production=settings.is_production)
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(RequestValidationError, handle_validation)
    app.add_exception_handler(HTTPException, handle_http)
    app.add_exception_handler(Exception, handle_unexpected)
    app.include_router(auth_controller.router)
    app.include_router(organization_controller.router)
    app.include_router(user_controller.router)
    app.include_router(contact_controller.router)
    app.include_router(pipeline_controller.router)
    app.include_router(opportunity_controller.router)
    app.include_router(task_controller.router)
    app.include_router(appointment_controller.router)
    app.include_router(google_controller.router)
    app.include_router(intake_controller.router)
    app.include_router(whatsapp_controller.router)
    app.include_router(meta_controller.router)
    app.include_router(dashboard_controller.router)

    @app.get("/health", tags=["Operação"])
    def health(db: Db) -> JSONResponse:
        try:
            db.execute(text("SELECT 1"))
        except SQLAlchemyError:
            logger.exception("Banco inacessível")
            return JSONResponse({"status": "indisponível"}, 503)
        return JSONResponse({"status": "ok"})

    return app
