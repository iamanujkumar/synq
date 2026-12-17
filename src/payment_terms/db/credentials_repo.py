"""Credential lookup by token hash. Raw tokens are never stored."""

import hashlib
from dataclasses import dataclass

from psycopg import Connection
from psycopg.rows import class_row


@dataclass(frozen=True)
class Identity:
    company_id: int
    company: str
    role: str


def hash_token(token: str) -> str:
    # A fast hash is fine: tokens are long and random, unlike passwords.
    return hashlib.sha256(token.encode()).hexdigest()


def find_identity(conn: Connection, token: str) -> Identity | None:
    with conn.cursor(row_factory=class_row(Identity)) as cur:
        return cur.execute(
            """
            SELECT c.company_id, co.slug AS company, c.role
            FROM credentials c JOIN companies co ON co.id = c.company_id
            WHERE c.token_hash = %s AND c.revoked_at IS NULL
            """,
            (hash_token(token),),
        ).fetchone()
