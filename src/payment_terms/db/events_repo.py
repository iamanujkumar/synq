"""SQL for locking and for the events and documents tables. Never commits."""

from psycopg import Connection
from psycopg.rows import class_row

from payment_terms.domain.events import Event, Outcome

EVENT_COLUMNS = "event_id, document_id, revision, operation, supplier, visibility, excerpt"


def lock_document(conn: Connection, company_id: int, document_id: str) -> None:
    """Make events for one document run one at a time, until commit or rollback.

    Unlike SELECT ... FOR UPDATE, this also works before the document has a row.
    """
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s, %s))", (document_id, company_id)
    )


def find_by_event_id(conn: Connection, company_id: int, event_id: str) -> Event | None:
    with conn.cursor(row_factory=class_row(Event)) as cur:
        return cur.execute(
            f"SELECT {EVENT_COLUMNS} FROM events WHERE company_id = %s AND event_id = %s",
            (company_id, event_id),
        ).fetchone()


def find_original_revision(
    conn: Connection, company_id: int, document_id: str, revision: int
) -> Event | None:
    with conn.cursor(row_factory=class_row(Event)) as cur:
        return cur.execute(
            f"""
            SELECT {EVENT_COLUMNS} FROM events
            WHERE company_id = %s AND document_id = %s AND revision = %s
              AND outcome <> 'duplicate_revision'
            """,
            (company_id, document_id, revision),
        ).fetchone()


def get_current_revision(conn: Connection, company_id: int, document_id: str) -> int | None:
    row = conn.execute(
        "SELECT revision FROM documents WHERE company_id = %s AND document_id = %s",
        (company_id, document_id),
    ).fetchone()
    return row[0] if row else None


def insert_event(conn: Connection, company_id: int, event: Event, outcome: Outcome) -> bool:
    """Return False if this event ID was recorded by someone else first.

    If another open transaction holds the same ID, Postgres waits here for it to finish.
    """
    cur = conn.execute(
        f"""
        INSERT INTO events (company_id, {EVENT_COLUMNS}, outcome)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (company_id, event_id) DO NOTHING
        """,
        (
            company_id,
            event.event_id,
            event.document_id,
            event.revision,
            event.operation,
            event.supplier,
            event.visibility,
            event.excerpt,
            outcome.value,
        ),
    )
    return cur.rowcount == 1


def save_document(
    conn: Connection, company_id: int, event: Event, supplier_key: str | None
) -> None:
    """Replace the current state. A withdrawal clears the content but keeps the row."""
    cur = conn.execute(
        """
        INSERT INTO documents (company_id, document_id, revision, withdrawn,
                               supplier, supplier_key, visibility, excerpt)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (company_id, document_id) DO UPDATE SET
            revision = EXCLUDED.revision,
            withdrawn = EXCLUDED.withdrawn,
            supplier = EXCLUDED.supplier,
            supplier_key = EXCLUDED.supplier_key,
            visibility = EXCLUDED.visibility,
            excerpt = EXCLUDED.excerpt,
            updated_at = now()
        WHERE documents.revision < EXCLUDED.revision
        """,
        (
            company_id,
            event.document_id,
            event.revision,
            event.operation == "withdraw",
            event.supplier,
            supplier_key,
            event.visibility,
            event.excerpt,
        ),
    )
    if cur.rowcount != 1:
        # Cannot happen while the lock is held. Raise so the event rolls back too.
        raise RuntimeError("document already has this revision or a newer one")
