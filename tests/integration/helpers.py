"""Builders for test events, and direct looks at the stored rows."""


def upsert(event_id, revision, days=30, document_id="doc-1", **changes):
    return {
        "event_id": event_id,
        "document_id": document_id,
        "revision": revision,
        "operation": "upsert",
        "supplier": "Kite Bearings",
        "visibility": "operations",
        "excerpt": f"Schedule.\nPayment terms: net {days} days.",
        **changes,
    }


def withdraw(event_id, revision, document_id="doc-1"):
    return {
        "event_id": event_id,
        "document_id": document_id,
        "revision": revision,
        "operation": "withdraw",
    }


def stored_document(db, document_id="doc-1"):
    """Return (revision, withdrawn, excerpt)."""
    return db.execute(
        "SELECT revision, withdrawn, excerpt FROM documents WHERE document_id = %s", (document_id,)
    ).fetchone()


def count_events(db):
    return db.execute("SELECT count(*) FROM events").fetchone()[0]
