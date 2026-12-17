"""Bearer token -> Identity. The only place company scope comes from."""

from typing import Annotated

from fastapi import Depends, Request

from payment_terms.db import credentials_repo
from payment_terms.db.credentials_repo import Identity
from payment_terms.db.pool import transaction
from payment_terms.errors import AppError


def authenticate(request: Request) -> Identity:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    identity = None
    if scheme.lower() == "bearer" and token.strip():
        with transaction(request.app.state.pool) as conn:
            identity = credentials_repo.find_identity(conn, token.strip())
    if identity is None:
        raise AppError(
            401,
            "unauthenticated",
            "A valid bearer token is required.",
            {"WWW-Authenticate": "Bearer"},
        )
    request.state.identity = identity  # for the request log
    return identity


def require_role(*roles: str):
    def check(identity: Annotated[Identity, Depends(authenticate)]) -> Identity:
        if identity.role not in roles:
            raise AppError(403, "forbidden", "This credential cannot use this endpoint.")
        return identity

    return check


FeedIdentity = Annotated[Identity, Depends(require_role("feed"))]
ReaderIdentity = Annotated[Identity, Depends(require_role("operations", "finance"))]
