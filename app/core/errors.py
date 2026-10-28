import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.models.ledger import ImmutableEntryError, LedgerError

logger = logging.getLogger("ledgerforge")

CODES = {
    401: "UNAUTHENTICATED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
}


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str, details: list | None = None):
        self.status, self.code, self.message, self.details = status, code, message, details or []


def not_found(what: str) -> AppError:
    return AppError(404, "NOT_FOUND", f"{what} not found")


def conflict(message: str) -> AppError:
    return AppError(409, "CONFLICT", message)


def invalid(field: str, issue: str) -> AppError:
    return AppError(422, "VALIDATION_ERROR", "Validation failed", [{"field": field, "issue": issue}])


def _body(request: Request, status: int, code: str, message: str, details: list | None = None):
    rid = getattr(request.state, "request_id", str(uuid.uuid4()))
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, "details": details or [], "request_id": rid}},
    )


def register(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_id_and_log(request: Request, call_next):
        request.state.request_id = str(uuid.uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        logger.info("%s %s -> %s", request.method, request.url.path, response.status_code)
        return response

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        return _body(request, exc.status, exc.code, exc.message, exc.details)

    @app.exception_handler(ImmutableEntryError)
    async def immutable_error(request: Request, exc: ImmutableEntryError):
        return _body(request, 409, "CONFLICT", str(exc))

    @app.exception_handler(LedgerError)
    async def ledger_error(request: Request, exc: LedgerError):
        return _body(request, 422, "VALIDATION_ERROR", str(exc))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        details = [
            {"field": ".".join(str(p) for p in e["loc"] if p not in ("body", "query", "path")), "issue": e["msg"]}
            for e in exc.errors()
        ]
        return _body(request, 422, "VALIDATION_ERROR", "Validation failed", details)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        code = CODES.get(exc.status_code, "INTERNAL_ERROR")
        return _body(request, exc.status_code, code, str(exc.detail))

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        logger.exception("Unhandled error")
        return _body(request, 500, "INTERNAL_ERROR", "Internal server error")
