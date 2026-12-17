# Payment terms service

Answers "What are the payment terms?" for a supplier, citing the exact line in the source document. It refuses to choose when evidence is missing or contradictory.

- [docs/DESIGN.md](docs/DESIGN.md): structure, transaction, edge cases and trade-offs
- [docs/OPERATIONS.md](docs/OPERATIONS.md): release, rollback, diagnosis and known gaps

## Live demo

<https://synq-95s5.onrender.com>, a container on Render backed by Neon. Demo tokens are shared privately.

```bash
curl -s https://synq-95s5.onrender.com/readyz
.venv/Scripts/python scripts/smoke.py --url https://synq-95s5.onrender.com --tokens demo.tokens.json
```

The free instance sleeps when idle, so the first request can be slow. If the demo is offline, the steps below run the same image locally.

Recorded output is in [docs/evidence/](docs/evidence/): the migration rehearsal on a disposable Neon database, the first fixture replay into Neon, every reader's answers, and the live smoke check.

## Run locally

Needs Docker and Python 3.12. Commands are for a POSIX shell such as Git Bash; on macOS or Linux use `.venv/bin/python`.

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python -m pip install --no-deps -e .

docker compose up -d --build        # Postgres, migrations, then the app on port 8000

export DATABASE_URL_DIRECT=postgresql://postgres:local@127.0.0.1:54329/payment_terms
.venv/Scripts/python scripts/seed_credentials.py --out local.tokens.json
.venv/Scripts/python scripts/replay.py --tokens local.tokens.json
.venv/Scripts/python scripts/smoke.py --tokens local.tokens.json
```

Set `DATABASE_URL_DIRECT` as shown. Without it, the seed script uses the value in `.env`, which may be your Neon database.

The replay prints one status per line. The `409` on line 12 is expected. For a clean run, start with a fresh database: `docker compose down -v`, then repeat from `docker compose up`.

## Ask a question

```bash
TOKEN=...   # alder_finance from local.tokens.json
curl -s http://localhost:8000/answers \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"supplier":"Kite Bearings","question":"What are the payment terms?"}'
```

```json
{"status":"conflicting_evidence","net_days":null,"citations":[
  {"document_id":"terms-01","revision":3,"line":"Payment terms: net 45 days."},
  {"document_id":"terms-02","revision":1,"line":"Payment terms: net 30 days."}]}
```

## Test

```bash
docker compose up -d db
.venv/Scripts/python -m pytest
```

Integration tests use real Postgres and drop their data, so they only accept a local database whose name ends in `_test`. `tests/integration/test_concurrency.py` sends simultaneous HTTP requests to a running server and uses separate database connections.

## Secrets

Copy `.env.example` to `.env` for local use; on a host, set environment variables. `.env` and `*.tokens.json` are gitignored and excluded from the image. The database stores only token hashes.
