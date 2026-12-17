"""Ingest rules through the API, checked against what Postgres really stored."""

import json

import psycopg
import pytest

from payment_terms.db import events_repo
from tests.integration.helpers import count_events, stored_document, upsert, withdraw


def test_withdrawal_blocks_late_update_until_higher_upsert(api, db):
    assert api.send(upsert("e1", 1)) == (201, "applied")
    assert api.send(withdraw("e2", 3)) == (201, "applied")
    assert api.send(upsert("e3", 2, days=60)) == (200, "stale")
    assert stored_document(db) == (3, True, None)
    assert api.ask()["status"] == "insufficient_evidence"

    assert api.send(upsert("e4", 4, days=45)) == (201, "applied")
    assert api.ask()["net_days"] == 45


def test_withdrawal_can_arrive_first(api, db):
    assert api.send(withdraw("e1", 2)) == (201, "applied")
    assert api.send(upsert("e2", 1)) == (200, "stale")
    assert stored_document(db) == (2, True, None)


def test_retries_and_conflicts(api, db):
    event = upsert("e1", 2)
    assert api.send(event) == (201, "applied")
    assert api.send(dict(reversed(event.items()))) == (200, "retry")  # key order
    assert api.send({**event, "supplier": "Other"}) == (409, "event_id_conflict")
    assert api.send(upsert("e2", 2)) == (200, "duplicate_revision")
    assert api.send(upsert("e2", 2)) == (200, "retry")
    assert api.send(upsert("e3", 2, days=31)) == (409, "revision_conflict")
    assert api.send(upsert("e3", 2, days=31)) == (409, "revision_conflict")
    assert count_events(db) == 2
    assert stored_document(db)[0] == 2


def test_conflict_on_a_stale_revision(api):
    api.send(upsert("e1", 5))
    assert api.send(upsert("e2", 2)) == (200, "stale")
    assert api.send(upsert("e3", 2, days=99)) == (409, "revision_conflict")
    assert api.ask()["net_days"] == 30


def test_same_ids_in_two_companies_are_independent(api):
    assert api.send(upsert("e1", 1, days=30), "alder_feed") == (201, "applied")
    assert api.send(upsert("e1", 1, days=90), "birch_feed") == (201, "applied")
    assert api.ask(reader="alder_operations")["net_days"] == 30
    assert api.ask(reader="birch_operations")["net_days"] == 90


def test_supplier_change_moves_the_document(api):
    api.send(upsert("e1", 1))
    api.send(upsert("e2", 2, supplier="Finch Metals"))
    assert api.ask("Kite Bearings")["status"] == "insufficient_evidence"
    assert api.ask("  finch METALS ")["net_days"] == 30


def test_database_error_between_writes_rolls_back_and_can_be_retried(api, db, monkeypatch):
    def fail(*args):
        raise psycopg.OperationalError("connection lost")

    with monkeypatch.context() as patch:
        patch.setattr(events_repo, "save_document", fail)  # the event is already inserted
        assert api.send(upsert("e1", 1)) == (503, "database_unavailable")
    assert count_events(db) == 0
    assert stored_document(db) is None

    assert api.send(upsert("e1", 1)) == (201, "applied")


def without(key):
    event = upsert("e1", 1)
    del event[key]
    return event


@pytest.mark.parametrize(
    "event",
    [
        *[without(key) for key in upsert("e1", 1)],
        *[upsert("e1", r) for r in (0, -1, True, 1.0, "1", None, 2**63)],
        upsert("", 1),
        upsert("   ", 1),
        upsert("e1", 1, visibility="public"),
        upsert("e1", 1, operation="delete"),
        upsert("e1", 1, company="birch"),
        upsert("e1", 1, excerpt="bad \x00 byte"),
        upsert("e1", 1, supplier="bad \ud800 surrogate"),
        {**withdraw("e1", 1), "supplier": None},
        [],
        None,
    ],
)
def test_invalid_event_is_422_and_stores_nothing(api, db, event):
    body = json.dumps(event)  # escapes the surrogate, as a real client could
    headers = {"Authorization": f"Bearer {api.tokens['alder_feed']}"}
    response = api.client.post("/events", content=body, headers=headers)
    assert response.status_code == 422
    assert count_events(db) == 0


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (b"{not json", 400),
        (b"", 400),
        (b"\xff\xfe", 400),
        (b'{"revision": 1, "revision": 2}', 400),
        (b"[" * 60_000, 400),
        (b" " * 70_000, 413),
    ],
    ids=["malformed", "empty", "not-utf8", "duplicate-key", "deeply-nested", "too-large"],
)
def test_unreadable_body(api, db, body, expected):
    headers = {"Authorization": f"Bearer {api.tokens['alder_feed']}"}
    assert api.client.post("/events", content=body, headers=headers).status_code == expected
    assert count_events(db) == 0
