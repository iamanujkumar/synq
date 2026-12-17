"""Each test gets a migrated, empty, REAL Postgres database. Start it with:
docker compose up -d db

These tests drop all data, so they refuse any database that is not local and
named *_test. They ignore .env on purpose.
"""

import os
import threading
import time

import httpx
import psycopg
import pytest
import uvicorn
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from payment_terms.main import create_app
from payment_terms.migrate import migrate
from scripts.seed_credentials import seed

TEST_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://postgres:local@127.0.0.1:54329/payment_terms_test"
)


@pytest.fixture(scope="session")
def database_url():
    info = conninfo_to_dict(TEST_URL)
    name = info["dbname"]
    if info.get("host") not in ("127.0.0.1", "localhost") or not name.endswith("_test"):
        pytest.exit("Refusing to run: TEST_DATABASE_URL must be local and end in _test", 1)
    admin_url = make_conninfo(TEST_URL, dbname="postgres")
    with psycopg.connect(admin_url, autocommit=True, connect_timeout=5) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        conn.execute(f'CREATE DATABASE "{name}"')
    migrate(TEST_URL)
    return TEST_URL


@pytest.fixture
def db(database_url):
    """A separate connection, for checking what is really stored."""
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute("TRUNCATE companies, credentials, events, documents RESTART IDENTITY")
        yield conn


@pytest.fixture
def tokens(db, database_url):
    return seed(database_url)


class Api:
    def __init__(self, client, tokens):
        self.client, self.tokens = client, tokens

    def post(self, path, identity, body):
        headers = {"Authorization": f"Bearer {self.tokens[identity]}"}
        return self.client.post(path, json=body, headers=headers)

    def send(self, event, feed="alder_feed"):
        """Return (HTTP status, machine-readable status)."""
        response = self.post("/events", feed, event)
        return response.status_code, response.json()["status"]

    def ask(self, supplier="Kite Bearings", reader="alder_operations"):
        question = {"supplier": supplier, "question": "What are the payment terms?"}
        response = self.post("/answers", reader, question)
        assert response.status_code == 200
        return response.json()


@pytest.fixture
def api(tokens, database_url):
    with TestClient(create_app(database_url)) as client:
        yield Api(client, tokens)


@pytest.fixture
def live_api(tokens, database_url):
    """The app on a real port, so simultaneous requests use separate connections."""
    config = uvicorn.Config(create_app(database_url), port=0, log_level="error", access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "server did not start"
        time.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30) as client:
        yield Api(client, tokens)
    server.should_exit = True
    thread.join(10)
