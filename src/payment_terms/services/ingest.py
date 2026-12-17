"""Ingest one event in ONE transaction: lock, read, decide, write, commit.

This is the core of the system. docs/DESIGN.md section 4 explains each step.
"""

from psycopg_pool import ConnectionPool

from payment_terms.db import events_repo
from payment_terms.db.pool import transaction
from payment_terms.domain.events import (
    RECORDED,
    Event,
    Outcome,
    decide,
    decide_reused_event_id,
)
from payment_terms.domain.suppliers import supplier_key


def ingest_event(pool: ConnectionPool, company_id: int, event: Event) -> Outcome:
    with transaction(pool) as conn:
        # 1. From here, no other event for this document can run until we finish.
        events_repo.lock_document(conn, company_id, event.document_id)

        # 2-4. Read what is already known, then let the pure rules decide.
        outcome = decide(
            event,
            same_event_id=events_repo.find_by_event_id(conn, company_id, event.event_id),
            same_revision=events_repo.find_original_revision(
                conn, company_id, event.document_id, event.revision
            ),
            current_revision=events_repo.get_current_revision(conn, company_id, event.document_id),
        )
        if outcome not in RECORDED:
            return outcome

        # 5. The lock covers one document, but an event ID is unique per company.
        #    The primary key catches the same ID used on another document right now.
        if not events_repo.insert_event(conn, company_id, event, outcome):
            recorded = events_repo.find_by_event_id(conn, company_id, event.event_id)
            return decide_reused_event_id(event, recorded)

        # 6. Same transaction as the event, so both are saved or neither is.
        if outcome is Outcome.APPLIED:
            key = supplier_key(event.supplier) if event.supplier is not None else None
            events_repo.save_document(conn, company_id, event, key)

    # 7. Leaving the block committed. Only now may the caller be told it worked.
    return outcome
