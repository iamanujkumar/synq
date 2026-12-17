"""Builds the app: pool, routes, error handlers and the request log."""

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from payment_terms.api import answers, events, health
from payment_terms.config import log_level, require_env
from payment_terms.db.pool import create_pool
from payment_terms.errors import error_response, register_error_handlers
from payment_terms.log_setup import describe_error, log, request_id_var, setup_logging


def create_app(database_url: str | None = None) -> FastAPI:
    setup_logging(log_level())
    pool = create_pool(database_url or require_env("DATABASE_URL"))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Does not wait: if the database is down, /readyz says so and we keep trying.
        pool.open(wait=False)
        yield
        pool.close()

    app = FastAPI(title="Payment terms", lifespan=lifespan)
    app.state.pool = pool
    register_error_handlers(app)
    for module in (events, answers, health):
        app.include_router(module.router)

    @app.middleware("http")
    async def log_request(request: Request, call_next):
        request_id = uuid.uuid4().hex
        request_id_var.set(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            log(logging.ERROR, "unhandled_error", **describe_error(exc))
            response = error_response(500, "internal_error", "Unexpected error.")
        identity = getattr(request.state, "identity", None)
        log(
            logging.INFO,
            "request",
            method=request.method,
            path=request.url.path,
            http_status=response.status_code,
            duration_ms=round((time.perf_counter() - started) * 1000),
            company=identity.company if identity else None,
            role=identity.role if identity else None,
        )
        response.headers["X-Request-ID"] = request_id
        return response

    return app
