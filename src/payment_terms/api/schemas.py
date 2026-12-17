"""Strict request models, plus the JSON body reader they use.

The body is parsed here, not by FastAPI, so that authentication runs first,
duplicate JSON keys are rejected and errors never echo the caller's input.
"""

import json
from typing import Annotated, Any, Literal

from fastapi import Depends, Request
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from payment_terms.errors import AppError

MAX_BODY_BYTES = 64 * 1024
MAX_BIGINT = 2**63 - 1


def _encodable(value: str) -> str:
    if "\x00" in value:
        raise ValueError("must not contain NUL")
    value.encode("utf-8")  # raises ValueError for unpaired surrogates
    return value


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    return _encodable(value)


# Limits keep index entries within Postgres's size limit.
Name = Annotated[str, Field(max_length=200), AfterValidator(_not_blank)]
Excerpt = Annotated[str, Field(max_length=4000), AfterValidator(_encodable)]
Revision = Annotated[int, Field(ge=1, le=MAX_BIGINT)]


class StrictModel(BaseModel):
    # strict: no "1", 1.0 or true for an integer. forbid: no unknown fields.
    model_config = ConfigDict(strict=True, extra="forbid")


class UpsertEvent(StrictModel):
    event_id: Name
    document_id: Name
    revision: Revision
    operation: Literal["upsert"]
    supplier: Name
    visibility: Literal["operations", "finance"]
    excerpt: Excerpt


class WithdrawEvent(StrictModel):
    event_id: Name
    document_id: Name
    revision: Revision
    operation: Literal["withdraw"]


class Question(StrictModel):
    supplier: Name
    question: Annotated[str, Field(max_length=1000)]


EVENT = TypeAdapter(Annotated[UpsertEvent | WithdrawEvent, Field(discriminator="operation")])
QUESTION = TypeAdapter(Question)
KNOWN_FIELDS = {*UpsertEvent.model_fields, *Question.model_fields}


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


async def read_json(request: Request) -> Any:
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise AppError(413, "body_too_large", f"The limit is {MAX_BODY_BYTES} bytes.")
    try:
        return json.loads(body.decode("utf-8"), object_pairs_hook=_reject_duplicate_keys)
    except (ValueError, RecursionError):
        raise AppError(
            400, "invalid_json", "The body must be valid JSON without duplicate keys."
        ) from None


JsonBody = Annotated[Any, Depends(read_json)]


def validate(adapter: TypeAdapter, payload: Any) -> Any:
    try:
        return adapter.validate_python(payload)
    except ValidationError as exc:
        # Name only fields we know; an unknown name is the caller's own text.
        fields = sorted({p for e in exc.errors() for p in e["loc"] if p in KNOWN_FIELDS})
        detail = f" Check: {', '.join(fields)}." if fields else ""
        raise AppError(
            422, "invalid_request", f"Missing, unknown or invalid fields.{detail}"
        ) from None
