"""Replays the supplied fixture: every status, the final state and every answer."""

import json
from pathlib import Path

FIXTURE = Path(__file__).parents[2] / "fixtures" / "events.jsonl"

EXPECTED = [
    (201, "applied"),
    (201, "applied"),
    (201, "applied"),
    (200, "stale"),
    (200, "retry"),
    (200, "duplicate_revision"),
    (201, "applied"),
    (201, "applied"),
    (200, "stale"),
    (201, "applied"),
    (201, "applied"),
    (409, "revision_conflict"),
]

# reader, supplier, status, net_days, cited (document, revision)
ANSWERS = [
    ("alder_operations", "Kite Bearings", "answered", 30, [("terms-02", 1)]),
    (
        "alder_finance",
        "Kite Bearings",
        "conflicting_evidence",
        None,
        [("terms-01", 3), ("terms-02", 1)],
    ),
    ("birch_operations", "Kite Bearings", "answered", 90, [("terms-01", 1)]),
    ("birch_finance", "Kite Bearings", "answered", 90, [("terms-01", 1)]),
    ("alder_finance", "Wren Plastics", "answered", 75, [("terms-05", 2)]),
    ("alder_operations", "Wren Plastics", "insufficient_evidence", None, []),
    ("alder_finance", "Finch Metals", "insufficient_evidence", None, []),
    ("alder_finance", "Cedar Components", "insufficient_evidence", None, []),
    ("birch_finance", "Wren Plastics", "insufficient_evidence", None, []),
]


def test_replay_state_and_answers(api, db):
    rows = [json.loads(line) for line in FIXTURE.read_text(encoding="utf-8").splitlines()]
    assert [api.send(row["event"], row["feed"]) for row in rows] == EXPECTED

    state = db.execute(
        "SELECT c.slug, document_id, revision, withdrawn FROM documents "
        "JOIN companies c ON c.id = company_id ORDER BY 1, 2"
    ).fetchall()
    assert state == [
        ("alder", "terms-01", 3, False),
        ("alder", "terms-02", 1, False),
        ("alder", "terms-03", 4, True),
        ("alder", "terms-04", 1, False),
        ("alder", "terms-05", 2, False),
        ("birch", "terms-01", 1, False),
    ]
    for reader, supplier, status, net_days, cited in ANSWERS:
        answer = api.ask(supplier, reader)
        assert (answer["status"], answer["net_days"]) == (status, net_days), (reader, supplier)
        assert [(c["document_id"], c["revision"]) for c in answer["citations"]] == cited

    # A second replay changes nothing: every recorded event is now a retry.
    again = [api.send(row["event"], row["feed"]) for row in rows]
    assert again == [(200, "retry")] * 11 + [(409, "revision_conflict")]
