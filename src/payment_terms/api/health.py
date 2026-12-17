"""GET /healthz: the process is alive. GET /readyz: it can do useful work."""

from fastapi import APIRouter, Request

from payment_terms.db.pool import transaction
from payment_terms.errors import AppError
from payment_terms.migrate import migration_files

router = APIRouter()


@router.get("/healthz")
def healthz() -> dict:
    return {"status": "alive"}


@router.get("/readyz")
def readyz(request: Request) -> dict:
    """Needs the database and every migration this build knows about.

    Extra, newer migrations are fine: that is the state after an app rollback.
    """
    with transaction(request.app.state.pool) as conn:
        exists = conn.execute("SELECT to_regclass('schema_migrations') IS NOT NULL").fetchone()[0]
        rows = conn.execute("SELECT version FROM schema_migrations").fetchall() if exists else []
    missing = {path.stem for path in migration_files()} - {row[0] for row in rows}
    if missing:
        raise AppError(503, "migrations_pending", "The database schema is behind this build.")
    return {"status": "ready"}
