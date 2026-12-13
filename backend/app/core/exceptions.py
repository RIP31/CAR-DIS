"""Centralised exception handling.

Every error response has the shape ``{"detail": str, "code": str}`` (plus
``errors`` for validation failures). Raw database messages, stack traces and
submitted values are never returned to the client, and submitted values are
never logged (they may contain personal data or passwords).
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("app.errors")

_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    503: "service_unavailable",
}


def _body(status_code: int, detail: str, **extra) -> dict:
    return {"detail": detail, "code": _CODES.get(status_code, "error"), **extra}


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, str) else "Request failed"
    if exc.status_code >= 500:
        logger.error("http_error", extra={"status": exc.status_code, "path": request.url.path, "request_id": _request_id(request)})
    return JSONResponse(
        status_code=exc.status_code,
        content=_body(exc.status_code, detail),
        headers=getattr(exc, "headers", None),
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = []
    for error in exc.errors():
        location = [str(part) for part in error.get("loc", ()) if part != "body"]
        message = str(error.get("msg", "Invalid value")).removeprefix("Value error, ")
        # 'input' and 'ctx' are deliberately omitted: they echo submitted data.
        errors.append({"field": ".".join(location), "message": message, "type": error.get("type")})
    if errors:
        first = errors[0]
        summary = f"{first['field']}: {first['message']}" if first["field"] else first["message"]
    else:
        summary = "Invalid request"
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content=_body(422, summary, errors=errors),
    )


async def integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    logger.warning("integrity_error", extra={"path": request.url.path, "request_id": _request_id(request)})
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content=_body(409, "The request conflicts with existing data."),
    )


async def operational_error_handler(request: Request, exc: OperationalError) -> JSONResponse:
    logger.error("database_unavailable", extra={"path": request.url.path, "request_id": _request_id(request)})
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content=_body(503, "The service is temporarily busy. Please retry shortly."),
        headers={"Retry-After": "2"},
    )


async def sqlalchemy_error_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.exception("database_error", extra={"path": request.url.path, "request_id": _request_id(request)})
    return JSONResponse(status_code=500, content=_body(500, "Internal server error"))


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled_error", extra={"path": request.url.path, "request_id": _request_id(request)})
    return JSONResponse(status_code=500, content=_body(500, "Internal server error"))


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(IntegrityError, integrity_error_handler)
    app.add_exception_handler(OperationalError, operational_error_handler)
    app.add_exception_handler(SQLAlchemyError, sqlalchemy_error_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
