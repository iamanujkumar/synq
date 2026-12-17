"""Decides the outcome of an event. Pure rules: no HTTP and no database."""

from dataclasses import dataclass
from enum import StrEnum


@dataclass(frozen=True)
class Event:
    event_id: str
    document_id: str
    revision: int
    operation: str
    supplier: str | None = None
    visibility: str | None = None
    excerpt: str | None = None

    @property
    def business_fields(self) -> tuple:
        return (self.operation, self.supplier, self.visibility, self.excerpt)


class Outcome(StrEnum):
    APPLIED = "applied"
    STALE = "stale"
    RETRY = "retry"
    DUPLICATE_REVISION = "duplicate_revision"
    EVENT_ID_CONFLICT = "event_id_conflict"
    REVISION_CONFLICT = "revision_conflict"


# Outcomes that add a row to the events table.
RECORDED = {Outcome.APPLIED, Outcome.STALE, Outcome.DUPLICATE_REVISION}


def decide_reused_event_id(event: Event, recorded: Event) -> Outcome:
    """The event ID is already recorded: a true retry, or an ID reused by mistake."""
    return Outcome.RETRY if event == recorded else Outcome.EVENT_ID_CONFLICT


def decide(
    event: Event,
    same_event_id: Event | None,
    same_revision: Event | None,
    current_revision: int | None,
) -> Outcome:
    """Order matters: a retry also matches same_revision, so check the ID first."""
    if same_event_id is not None:
        return decide_reused_event_id(event, same_event_id)

    if same_revision is not None:
        if event.business_fields == same_revision.business_fields:
            return Outcome.DUPLICATE_REVISION
        return Outcome.REVISION_CONFLICT

    if current_revision is None or event.revision > current_revision:
        return Outcome.APPLIED
    return Outcome.STALE
