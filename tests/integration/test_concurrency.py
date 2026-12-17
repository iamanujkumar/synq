"""Races, using simultaneous HTTP requests and separate Postgres connections."""

import random
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from tests.integration.helpers import count_events, stored_document, upsert


def send_together(api, events):
    """Release every request at the same moment."""
    barrier = threading.Barrier(len(events))

    def send(event):
        barrier.wait()
        return api.send(event)

    with ThreadPoolExecutor(len(events)) as executor:
        return list(executor.map(send, events))


def test_simultaneous_copies_apply_once(live_api, db):
    results = send_together(live_api, [upsert("e1", 1)] * 12)
    assert Counter(results) == {(201, "applied"): 1, (200, "retry"): 11}
    assert count_events(db) == 1


def test_simultaneous_new_ids_for_one_revision(live_api, db):
    results = send_together(live_api, [upsert(f"e{n}", 1) for n in range(12)])
    assert Counter(results) == {(201, "applied"): 1, (200, "duplicate_revision"): 11}


def test_simultaneous_different_contents_for_one_revision(live_api, db):
    events = [upsert(f"e{n}", 1, days=n + 1) for n in range(12)]
    results = send_together(live_api, events)
    assert Counter(results) == {(201, "applied"): 1, (409, "revision_conflict"): 11}
    winner = results.index((201, "applied"))
    assert stored_document(db) == (1, False, events[winner]["excerpt"])


def test_highest_revision_wins_in_any_order(live_api, db):
    for round_number in range(5):
        name = f"doc-{round_number}"
        events = [upsert(f"{name}-{r}", r, days=r, document_id=name) for r in range(1, 13)]
        random.shuffle(events)
        results = send_together(live_api, events)
        assert {status for _, status in results} <= {"applied", "stale"}
        assert stored_document(db, name)[0] == 12


def wait_until_a_request_is_blocked(db):
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        waiting = db.execute(
            "SELECT count(*) FROM pg_stat_activity "
            "WHERE datname = current_database() AND wait_event_type = 'Lock'"
        ).fetchone()[0]
        if waiting:
            return
        time.sleep(0.02)
    raise AssertionError("the request never waited for the other transaction")


@pytest.mark.parametrize(
    ("first_commits", "expected"),
    [(True, (409, "event_id_conflict")), (False, (201, "applied"))],
)
def test_same_event_id_on_two_documents(live_api, db, database_url, first_commits, expected):
    """Not random: holds one transaction open so the request must wait for it."""
    with psycopg.connect(database_url) as first, ThreadPoolExecutor(1) as executor:
        first.execute(
            "INSERT INTO events (company_id, event_id, document_id, revision, operation, outcome) "
            "SELECT id, 'shared', 'doc-other', 1, 'withdraw', 'applied' "
            "FROM companies WHERE slug = 'alder'"
        )
        second = executor.submit(live_api.send, upsert("shared", 1))
        wait_until_a_request_is_blocked(db)
        if first_commits:
            first.commit()
        else:
            first.rollback()
        assert second.result(10) == expected
    assert (stored_document(db) is None) == first_commits
