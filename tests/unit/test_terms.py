"""Line matching and answer resolution, including near misses."""

import pytest

from payment_terms.domain.terms import Citation, VisibleDocument, find_terms, resolve


def test_finds_exact_line_among_other_content():
    excerpt = "Intro.\r\nPayment terms: net 30 days.\r\nOutro."
    assert find_terms(excerpt) == [("Payment terms: net 30 days.", 30)]


@pytest.mark.parametrize(
    "line",
    [
        "Payment terms: net 0 days.",
        "Payment terms: net -5 days.",
        "Payment terms: net 030 days.",
        "Payment terms: net 30.5 days.",
        "Payment terms: net 30 days",
        "Payment terms: net 30 days. Subject to review.",
        "Old Payment terms: net 30 days.",
        " Payment terms: net 30 days.",
        "payment terms: net 30 days.",
        "Payment terms: net ٣٠ days.",
        "A review was requested 10 days ago. Payment terms will be confirmed later.",
        "",
    ],
)
def test_near_misses_are_not_terms(line):
    assert find_terms(line) == []


def doc(document_id, *days):
    lines = [f"Payment terms: net {n} days." for n in days]
    return VisibleDocument(document_id, 1, "\n".join(lines))


def test_agreeing_documents_are_all_cited():
    answer = resolve([doc("a", 30), doc("b", 30), doc("c")])
    assert (answer.status, answer.net_days) == ("answered", 30)
    assert answer.citations == [
        Citation("a", 1, "Payment terms: net 30 days."),
        Citation("b", 1, "Payment terms: net 30 days."),
    ]


@pytest.mark.parametrize("documents", [[doc("a", 30), doc("b", 45)], [doc("a", 30, 45)]])
def test_disagreement_has_citations_but_no_value(documents):
    answer = resolve(documents)
    assert (answer.status, answer.net_days) == ("conflicting_evidence", None)
    assert len(answer.citations) == 2


def test_no_documents_is_insufficient():
    answer = resolve([])
    assert (answer.status, answer.net_days, answer.citations) == ("insufficient_evidence", None, [])
