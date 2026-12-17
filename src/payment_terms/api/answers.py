"""POST /answers, for operations and finance readers."""

from dataclasses import asdict

from fastapi import APIRouter, Request

from payment_terms.api.auth import ReaderIdentity
from payment_terms.api.schemas import QUESTION, JsonBody, validate
from payment_terms.errors import AppError
from payment_terms.services.answer import answer_question, is_supported

router = APIRouter()


@router.post("/answers")
def post_answer(request: Request, identity: ReaderIdentity, payload: JsonBody) -> dict:
    asked = validate(QUESTION, payload)
    if not is_supported(asked.question):
        raise AppError(
            422, "unsupported_question", 'Only "What are the payment terms?" is supported.'
        )
    answer = answer_question(
        request.app.state.pool, identity.company_id, identity.role, asked.supplier
    )
    return asdict(answer)
