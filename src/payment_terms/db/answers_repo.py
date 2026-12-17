"""SQL for reading current documents.

Company, role visibility and withdrawal are filtered here, so rows the reader may
not see never reach Python.
"""

from psycopg import Connection
from psycopg.rows import class_row

from payment_terms.domain.terms import VisibleDocument


def find_visible_documents(
    conn: Connection, company_id: int, supplier_key: str, visibilities: list[str]
) -> list[VisibleDocument]:
    with conn.cursor(row_factory=class_row(VisibleDocument)) as cur:
        return cur.execute(
            """
            SELECT document_id, revision, excerpt FROM documents
            WHERE company_id = %s AND supplier_key = %s
              AND NOT withdrawn AND visibility = ANY(%s)
            ORDER BY document_id
            """,
            (company_id, supplier_key, visibilities),
        ).fetchall()
