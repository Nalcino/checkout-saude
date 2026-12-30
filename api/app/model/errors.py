"""Erros de negócio. O controller os traduz para HTTP."""


class AppError(Exception):
    status = 400

    def __init__(self, message: str, field: str | None = None):
        super().__init__(message)
        self.message = message
        self.field = field


class InvalidError(AppError):
    status = 400


class UnauthenticatedError(AppError):
    status = 401


class ForbiddenError(AppError):
    status = 403


class NotFoundError(AppError):
    status = 404


class ConflictError(AppError):
    status = 409


class UnavailableError(AppError):
    """Um serviço externo não respondeu ou recusou o pedido."""

    status = 503


class TooManyAttemptsError(AppError):
    status = 429
