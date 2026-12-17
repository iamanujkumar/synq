"""Wrong company, wrong role, and restricted must look identical to absent."""

import sys

import pytest

from payment_terms.log_setup import logger
from tests.integration.helpers import count_events, upsert

QUESTION = {"supplier": "Kite Bearings", "question": "What are the payment terms?"}


def test_reader_cannot_ingest_and_feed_cannot_ask(api, db):
    for reader in ("alder_operations", "alder_finance"):
        assert api.send(upsert("e1", 1), reader) == (403, "forbidden")
    assert api.post("/answers", "alder_feed", QUESTION).status_code == 403
    assert count_events(db) == 0


@pytest.mark.parametrize("header", [None, "Bearer", "Bearer wrong", "Basic abc"])
@pytest.mark.parametrize("path", ["/events", "/answers"])
def test_bad_credentials_are_401_before_the_body_is_checked(api, path, header):
    headers = {"Authorization": header} if header else {}
    assert api.client.post(path, content=b"{bad", headers=headers).status_code == 401


def test_revoked_credential_stops_working(api, db):
    db.execute("UPDATE credentials SET revoked_at = now()")
    assert api.post("/answers", "alder_finance", QUESTION).status_code == 401


def test_other_company_gets_nothing(api):
    api.send(upsert("e1", 1), "alder_feed")
    assert api.ask(reader="birch_finance")["status"] == "insufficient_evidence"


def test_operations_never_falls_back_to_an_older_visible_revision(api):
    api.send(upsert("e1", 1, days=30))
    api.send(upsert("e2", 2, days=45, visibility="finance"))
    assert api.ask(reader="alder_finance")["net_days"] == 45
    restricted = api.post("/answers", "alder_operations", QUESTION)
    absent = api.post("/answers", "alder_operations", {**QUESTION, "supplier": "Nobody"})
    assert restricted.status_code == absent.status_code == 200
    assert restricted.content == absent.content


def test_operations_is_not_told_about_a_restricted_conflict(api):
    api.send(upsert("e1", 1, days=30, document_id="doc-1"))
    api.send(upsert("e2", 1, days=45, document_id="doc-2", visibility="finance"))
    assert api.ask(reader="alder_finance")["status"] == "conflicting_evidence"
    visible = api.ask(reader="alder_operations")
    assert visible["net_days"] == 30
    assert [c["document_id"] for c in visible["citations"]] == ["doc-1"]


def test_question_matching(api):
    api.send(upsert("e1", 1))
    loud = {**QUESTION, "question": "  WHAT are the payment terms?\n"}
    assert api.post("/answers", "alder_operations", loud).json()["net_days"] == 30
    other = {**QUESTION, "question": "Who signed it?"}
    response = api.post("/answers", "alder_operations", other)
    assert (response.status_code, response.json()["status"]) == (422, "unsupported_question")


def test_logs_hold_no_content_or_tokens(api, capsys):
    logger.handlers[0].setStream(sys.stdout)  # the stream capsys is watching
    api.send(upsert("e1", 1, visibility="finance", excerpt="SECRET-EXCERPT"))
    api.send(upsert("e2", 1, supplier="SECRET-SUPPLIER"))
    api.ask("SECRET-SUPPLIER")
    logs = capsys.readouterr().out
    assert "event_processed" in logs and "revision_conflict" in logs
    assert "SECRET" not in logs
    assert not any(token in logs for token in api.tokens.values())
