"""POST /events, for feed credentials only."""

import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from payment_terms.api.auth import FeedIdentity
from payment_terms.api.schemas import EVENT, JsonBody, validate
from payment_terms.domain.events import Event, Outcome
from payment_terms.log_setup import log
from payment_terms.services.ingest import ingest_event

router = APIRouter()

HTTP_STATUS = {
    Outcome.APPLIED: 201,
    Outcome.STALE: 200,
    Outcome.RETRY: 200,
    Outcome.DUPLICATE_REVISION: 200,
    Outcome.EVENT_ID_CONFLICT: 409,
    Outcome.REVISION_CONFLICT: 409,
}


@router.post("/events")
def post_event(request: Request, identity: FeedIdentity, payload: JsonBody) -> JSONResponse:
    event = Event(**validate(EVENT, payload).model_dump())
    outcome = ingest_event(request.app.state.pool, identity.company_id, event)

    http_status = HTTP_STATUS[outcome]
    ids = {
        "event_id": event.event_id,
        "document_id": event.document_id,
        "revision": event.revision,
    }
    log(
        logging.WARNING if http_status == 409 else logging.INFO,
        "event_processed",
        company=identity.company,
        outcome=outcome.value,
        **ids,
    )
    return JSONResponse({"status": outcome.value, **ids}, http_status)
