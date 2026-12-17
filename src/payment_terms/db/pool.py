"""Connection pool and transaction helper, safe with Neon's transaction-mode pooler.

That pooler may use a different server connection for each transaction, so nothing
may rely on session state: server-side prepared statements are off, and timeouts
use SET LOCAL, which ends with the transaction.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from psycopg import Connection
from psycopg_pool import ConnectionPool

TRANSACTION_TIMEOUTS = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '10s';
SET LOCAL idle_in_transaction_session_timeout = '15s'
"""


def create_pool(database_url: str) -> ConnectionPool:
    return ConnectionPool(
        database_url,
        min_size=1,
        max_size=10,
        timeout=10,
        kwargs={"prepare_threshold": None, "connect_timeout": 10},
        # Neon suspends when idle, so test a connection before handing it out.
        check=ConnectionPool.check_connection,
        open=False,
    )


@contextmanager
def transaction(pool: ConnectionPool) -> Iterator[Connection]:
    """Commit if the block succeeds, roll back everything if it raises."""
    with pool.connection() as conn, conn.transaction():
        conn.execute(TRANSACTION_TIMEOUTS)
        yield conn
