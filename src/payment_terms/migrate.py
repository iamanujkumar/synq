"""Applies migrations/*.sql in order. Run: python -m payment_terms.migrate

Uses DATABASE_URL_DIRECT: the advisory lock below belongs to a session, which a
transaction-mode pooler does not preserve.
"""

import hashlib
from pathlib import Path

import psycopg

from payment_terms.config import require_env

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
LOCK_ID = 7_201_001  # any constant, shared by every runner


def migration_files() -> list[Path]:
    return sorted(MIGRATIONS_DIR.glob("*.sql"))


def migrate(database_url: str) -> list[str]:
    """Apply pending migrations, each in its own transaction. Return their names."""
    applied_now = []
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (LOCK_ID,))
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version    text PRIMARY KEY,
                checksum   text NOT NULL,
                applied_at timestamptz NOT NULL DEFAULT now()
            )
            """
        )
        known = dict(conn.execute("SELECT version, checksum FROM schema_migrations").fetchall())

        for path in migration_files():
            # read_text turns CRLF into LF, so a Windows checkout hashes the same.
            sql = path.read_text(encoding="utf-8")
            checksum = hashlib.sha256(sql.encode()).hexdigest()
            if path.stem in known:
                if known[path.stem] != checksum:
                    raise RuntimeError(f"{path.name} was edited after it was applied")
                continue
            with conn.transaction():
                conn.execute(sql)
                conn.execute(
                    "INSERT INTO schema_migrations (version, checksum) VALUES (%s, %s)",
                    (path.stem, checksum),
                )
            applied_now.append(path.stem)
    return applied_now


if __name__ == "__main__":
    names = migrate(require_env("DATABASE_URL_DIRECT"))
    print("Applied: " + ", ".join(names) if names else "Nothing to apply")
