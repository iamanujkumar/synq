"""Replays the fixture in file order and prints the status of every line.

Sends only the inner event, with the matching feed token. Continues past a 409.

Run: python scripts/replay.py --url http://localhost:8000
"""

import argparse
import json
import sys
from pathlib import Path

import httpx

parser = argparse.ArgumentParser()
parser.add_argument("--url", default="http://localhost:8000")
parser.add_argument("--tokens", default="demo.tokens.json")
parser.add_argument("--file", default="fixtures/events.jsonl")
args = parser.parse_args()

tokens = json.loads(Path(args.tokens).read_text())
failed = False

with httpx.Client(base_url=args.url, timeout=60) as client:
    lines = Path(args.file).read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, start=1):
        wrapper = json.loads(line)
        feed, event = wrapper["feed"], wrapper["event"]
        headers = {"Authorization": f"Bearer {tokens[feed]}"}
        response = client.post("/events", json=event, headers=headers)
        status = response.json().get("status")
        print(f"{number:>3}  {feed:<11} {event['event_id']}  {response.status_code}  {status}")
        failed |= not (response.is_success or response.status_code == 409)

sys.exit("Some events failed for an unexpected reason" if failed else 0)
