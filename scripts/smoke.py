"""Proves that a deployed URL can write to and read from its database.

Publishes a uniquely named document, reads it back as an answer, withdraws it and
checks that the answer is gone. Leaves two event rows and one withdrawn marker.

Run: python scripts/smoke.py --url https://your-app.example
"""

import argparse
import json
import sys
import uuid
from pathlib import Path

import httpx

parser = argparse.ArgumentParser()
parser.add_argument("--url", default="http://localhost:8000")
parser.add_argument("--tokens", default="demo.tokens.json")
args = parser.parse_args()

tokens = json.loads(Path(args.tokens).read_text())
run = uuid.uuid4().hex[:12]
supplier = f"Smoke {run}"
client = httpx.Client(base_url=args.url, timeout=60)


def post(path: str, identity: str, body: dict) -> httpx.Response:
    return client.post(path, json=body, headers={"Authorization": f"Bearer {tokens[identity]}"})


def check(name: str, actual: object, expected: object) -> None:
    ok = actual == expected
    print(f"{'PASS' if ok else 'FAIL'}  {name}: {actual}")
    if not ok:
        sys.exit(f"Expected {expected}")


def ask() -> dict:
    question = {"supplier": supplier, "question": "What are the payment terms?"}
    return post("/answers", "alder_operations", question).json()


document = {"document_id": f"smoke-{run}"}
upsert = {
    **document,
    "event_id": f"smoke-{run}-1",
    "revision": 1,
    "operation": "upsert",
    "supplier": supplier,
    "visibility": "operations",
    "excerpt": "Payment terms: net 21 days.",
}
withdraw = {**document, "event_id": f"smoke-{run}-2", "revision": 2, "operation": "withdraw"}

check("ready", client.get("/readyz").json().get("status"), "ready")
check("reader cannot ingest", post("/events", "alder_operations", upsert).status_code, 403)
check("event stored", post("/events", "alder_feed", upsert).json().get("status"), "applied")
check("answer read back", ask().get("net_days"), 21)
check("withdrawn", post("/events", "alder_feed", withdraw).json().get("status"), "applied")
check("answer gone", ask().get("status"), "insufficient_evidence")
