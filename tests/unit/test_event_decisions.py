"""Every outcome in domain.events, without a database."""

from dataclasses import replace

import pytest

from payment_terms.domain.events import Event, Outcome, decide

EVENT = Event("evt-1", "doc-1", 2, "upsert", "Kite", "operations", "Payment terms: net 30 days.")
OTHER_ID = replace(EVENT, event_id="evt-2")


@pytest.mark.parametrize(
    ("current", "expected"),
    [(None, Outcome.APPLIED), (1, Outcome.APPLIED), (3, Outcome.STALE)],
)
def test_new_revision_is_compared_with_current(current, expected):
    assert decide(EVENT, None, None, current) is expected


def test_identical_event_is_retry_not_duplicate_revision():
    assert decide(EVENT, EVENT, EVENT, 2) is Outcome.RETRY


@pytest.mark.parametrize(
    "change",
    [{"document_id": "doc-2"}, {"revision": 9}, {"excerpt": "x"}, {"visibility": "finance"}],
)
def test_reused_event_id_with_any_change_conflicts(change):
    assert decide(replace(EVENT, **change), EVENT, None, 2) is Outcome.EVENT_ID_CONFLICT


@pytest.mark.parametrize("current", [2, 5])
def test_same_revision_is_checked_even_when_stale(current):
    assert decide(OTHER_ID, None, EVENT, current) is Outcome.DUPLICATE_REVISION
    changed = replace(OTHER_ID, excerpt="Payment terms: net 31 days.")
    assert decide(changed, None, EVENT, current) is Outcome.REVISION_CONFLICT


def test_withdraw_and_upsert_at_same_revision_conflict():
    withdraw = Event("evt-2", "doc-1", 2, "withdraw")
    assert decide(withdraw, None, EVENT, 2) is Outcome.REVISION_CONFLICT
