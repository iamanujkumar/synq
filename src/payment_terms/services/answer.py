"""Answer one question: read the visible current documents, then resolve them."""

from psycopg_pool import ConnectionPool

from payment_terms.db import answers_repo
from payment_terms.db.pool import transaction
from payment_terms.domain.suppliers import supplier_key
from payment_terms.domain.terms import Answer, resolve

SUPPORTED_QUESTION = "what are the payment terms?"

VISIBLE_TO_ROLE = {
    "operations": ["operations"],
    "finance": ["operations", "finance"],
}


def is_supported(question: str) -> bool:
    return question.strip().casefold() == SUPPORTED_QUESTION


def answer_question(pool: ConnectionPool, company_id: int, role: str, supplier: str) -> Answer:
    with transaction(pool) as conn:
        documents = answers_repo.find_visible_documents(
            conn, company_id, supplier_key(supplier), VISIBLE_TO_ROLE[role]
        )
    return resolve(documents)
