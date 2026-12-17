"""Application errors and their HTTP mapping.

Every error body is {"status": <code>, "message": <text>}. FastAPI's default
validation response is not used because it echoes the caller's input.
"""

import logging

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from payment_terms.log_setup import describe_error, log


class AppError(Exception):
    def __init__(self, http_status: int, code: str, message: str, headers: dict | None = None):
        super().__init__(code)
        self.http_status = http_status
        self.code = code
        self.message = message
        self.headers = headers


def error_response(http_status: int, code: str, message: str, headers: dict | None = None):
    return JSONResponse({"status": code, "message": message}, http_status, headers)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    def handle_app_error(request: Request, exc: AppError):
        return error_response(exc.http_status, exc.code, exc.message, exc.headers)

    @app.exception_handler(HTTPException)
    def handle_http_error(request: Request, exc: HTTPException):
        return error_response(exc.status_code, "http_error", str(exc.detail), exc.headers)

    # Connection loss, timeouts and deadlocks. The transaction rolled back, or its
    # result is unknown; either way resending the same event is safe.
    @app.exception_handler(psycopg.OperationalError)
    def handle_database_unavailable(request: Request, exc: psycopg.OperationalError):
        log(logging.ERROR, "database_unavailable", **describe_error(exc))
        return error_response(
            503,
            "database_unavailable",
            "Temporary database problem. It is safe to send the same request again.",
            {"Retry-After": "2"},
        )
