# Design

## 1. What the system does

A procurement user asks for a supplier's payment terms and gets an answer with the exact source line. The service must refuse to pick an answer when the evidence is missing or contradictory.

```mermaid
flowchart LR
    Feed[Company feed] -->|POST /events| API
    Reader[Operations / Finance reader] -->|POST /answers| API
    subgraph Service
      API[api: auth + validation] --> SVC[services: transaction]
      SVC --> DOM[domain: pure rules]
      SVC --> DB[db: SQL]
    end
    DB -->|pooled connection| PG[(Neon Postgres)]
    MIG[migrate.py] -->|direct connection| PG
```

It is one service and one database. A queue or cache would add ways to serve old data, and this volume does not need them.

## 2. Where things live

| Path | Responsibility |
|---|---|
| `src/payment_terms/api/` | HTTP: authentication, validation, response shape |
| `src/payment_terms/services/` | Use cases; each owns its transaction |
| `src/payment_terms/domain/` | Business rules as pure functions |
| `src/payment_terms/db/` | All application SQL and the connection pool |
| `src/payment_terms/migrate.py` | Migration runner |
| `migrations/` | Numbered SQL files, never edited after being applied |
| `scripts/` | Seed credentials, replay the fixture, smoke check |
| `tests/unit/`, `tests/integration/` | Rules without a DB; behaviour on real Postgres |
| `docs/` | This design and the operations note |

Calls go one way: `api -> services -> domain` and `services -> db`. `domain` imports neither of the others. The one exception is `api/auth.py`, which looks up credentials through `db`.

## 3. Data model

| Table | Key columns | Purpose |
|---|---|---|
| `companies` | `id`, `slug` | Tenants: Alder and Birch |
| `credentials` | `token_hash`, `company_id`, `role`, `revoked_at` | Role is `feed`, `operations` or `finance` |
| `events` | PK `(company_id, event_id)`, all event fields, `outcome`, `received_at` | Append-only history of accepted events |
| `documents` | PK `(company_id, document_id)`, `revision`, `withdrawn`, `supplier`, `supplier_key`, `visibility`, `excerpt` | Current state: one row per document |
| `schema_migrations` | `version`, `checksum` | Which migrations ran |

- `company_id` is in every key, so the same document ID in two companies cannot collide.
- A unique index on `events (company_id, document_id, revision)`, excluding rows with outcome `duplicate_revision`, lets only one version of a revision be recorded as original.
- A withdrawal keeps its `documents` row with `withdrawn = true`. That row is the marker that blocks late events.
- `supplier_key` is the trimmed, case-folded supplier name used for matching. The original name is kept unchanged.
- `documents` holds only the latest revision, so answering cannot fall back to an older one.

## 4. Life of one event

Authentication and validation happen first. Then, in one transaction:

1. **Lock** `(company, document)` with `pg_advisory_xact_lock`. Events for one document now run one at a time, even if the document has no row yet.
2. **Check the event ID.** Already recorded with the same fields: `retry`. Different fields: `409`.
3. **Check the revision.** Already recorded for this document with the same business fields: `duplicate_revision`. Different: `409`, even if that revision is stale.
4. **Compare with the current document.** Higher revision, or no document yet: `applied`. Lower: `stale`.
5. **Insert the event** with `ON CONFLICT (company_id, event_id) DO NOTHING`. If nothing was inserted, another request used this event ID at the same moment for a different document; re-read it and answer as in step 2.
6. **Update the document**, only if `applied`.
7. **Commit**, then respond. Any error rolls back everything.

The order of steps 2 and 3 matters: a true retry must be reported as `retry`, not `duplicate_revision`.

If the connection drops during commit, the caller does not know the result. Resending is safe: it returns `retry` if the commit succeeded and processes normally if it did not.

**Why not only `SELECT ... FOR UPDATE`?** It cannot lock a row that does not exist, so two first events for a new document could race. Unrelated documents that share a lock hash only wait briefly; results stay correct.

## 5. Life of one answer

1. The token gives the company and role.
2. The question must be "What are the payment terms?", ignoring case and surrounding whitespace. Otherwise `422 unsupported_question`.
3. One `SELECT` returns current documents matching the company, supplier and allowed visibilities that are not withdrawn. One statement sees one consistent snapshot.
4. Each line must fully match `Payment terms: net N days.`
5. No lines: `insufficient_evidence`. One distinct value: `answered`. Several: `conflicting_evidence`, with citations and no chosen value.

An absent supplier and a restricted one return identical responses.

## 6. HTTP contract

`POST /events`

| Result | HTTP | `status` |
|---|---|---|
| New current revision | 201 | `applied` |
| Older than current | 200 | `stale` |
| Same event resent | 200 | `retry` |
| New ID, same revision and content | 200 | `duplicate_revision` |
| Reused event ID, changed content | 409 | `event_id_conflict` |
| Same revision, different content | 409 | `revision_conflict` |

`POST /answers` returns `200` for all three answer statuses:

```json
{"status": "answered", "net_days": 30,
 "citations": [{"document_id": "terms-02", "revision": 1, "line": "Payment terms: net 30 days."}]}
```

`net_days` is `null` unless the status is `answered`.

Shared errors: `400` invalid JSON, `401` bad token, `403` wrong role, `413` body too large, `422` invalid fields, `503` database unavailable (safe to retry).

## 7. Edge cases

| Case | Behaviour | Handled in |
|---|---|---|
| Late event after a withdrawal | `stale`; document stays withdrawn | `domain/events.py` |
| Higher upsert after a withdrawal | Document is restored | `domain/events.py` |
| Withdrawal is the first event seen | Marker row is created | `services/ingest.py` |
| Same event ID in two companies | Independent | `events` primary key |
| Two simultaneous copies of one event | One `applied`, one `retry` | Lock |
| Same event ID on two documents at once | One recorded, one `409` | `events` primary key |
| Database fails between the two writes | Both roll back | Transaction |
| `409` event | Not stored; document unchanged; sending it again gives `409` again | `services/ingest.py` |
| Latest revision is Finance-only | Operations sees no evidence from that document | `db/answers_repo.py` |
| Restricted document disagrees | Operations is not told that a conflict exists | `db/answers_repo.py` |
| Supplier changes in a new revision | Document counts only for the new supplier | `documents` table |
| Two different terms in one document | `conflicting_evidence` | `domain/terms.py` |
| `net 0 days`, `net -5 days`, missing full stop, extra text | Not a supporting line | `domain/terms.py` |
| Revision sent as `true`, `1.0`, `"1"` or too large for the DB | `422` | `api/schemas.py` |
| Withdraw that includes `supplier`, even as `null` | `422` | `api/schemas.py` |
| NUL or invalid Unicode in a string | `422`, not a DB error | `api/schemas.py` |
| Reader posts events, or feed asks questions | `403` | `api/auth.py` |

### Interpretations of the brief

- The term line is case-sensitive and must match the whole line. Windows line endings are accepted.
- Event comparison is exact: a supplier name with different case or spacing counts as changed content.
- Rejected events are logged by ID but not stored.
- Numbers with a leading zero, such as `net 030 days`, are not accepted as a term.
- Names and IDs are limited to 200 characters, excerpts to 4,000 and bodies to 64 KB. Longer input is rejected, never cut.

## 8. Expected fixture result

On a fresh database, in file order:

| Line | Feed | Event | Expected |
|---|---|---|---|
| 1 | Alder | evt-001 | `applied` |
| 2 | Birch | evt-001 | `applied` |
| 3 | Alder | evt-002 | `applied` |
| 4 | Alder | evt-003 | `stale` |
| 5 | Alder | evt-002 | `retry` |
| 6 | Alder | evt-004 | `duplicate_revision` |
| 7 | Alder | evt-005 | `applied` |
| 8 | Alder | evt-006 | `applied` (withdrawal) |
| 9 | Alder | evt-007 | `stale` |
| 10 | Alder | evt-008 | `applied` |
| 11 | Alder | evt-009 | `applied` |
| 12 | Alder | evt-010 | `409 revision_conflict` |

| Supplier | Reader | Expected answer |
|---|---|---|
| Kite Bearings | Alder operations | 30, citing `terms-02` |
| Kite Bearings | Alder finance | Conflict: 45 (`terms-01`) and 30 (`terms-02`) |
| Kite Bearings | Birch, either role | 90, citing `terms-01` |
| Wren Plastics | Alder finance | 75, citing `terms-05` |
| Wren Plastics | Alder operations | Insufficient evidence |
| Finch Metals, Cedar Components | Alder, either role | Insufficient evidence |

## 9. Deployment

- **Connections:** the app uses Neon's pooled connection; migrations use the direct one. The app depends on no session state: the lock and timeouts last for one transaction, and prepared statements are off.
- **Release order:** migrate, deploy, check `/readyz`, run the smoke check. The app never migrates itself at startup.
- **Bad release:** redeploy the previous image and leave the database alone. Migrations only add things the old code can ignore, so rollback loses no events. Restoring an old database snapshot would lose them.
- **Secrets:** environment variables on the host and a gitignored `.env` locally. The database stores only token hashes.

## 10. Decisions and trade-offs

| Choice | Why | Cost |
|---|---|---|
| FastAPI with synchronous handlers | Each request reads top to bottom and is easy to debug | Less throughput than async |
| psycopg and plain SQL, no ORM | Locks and transactions stay visible | SQL is written by hand |
| Separate `events` and `documents` | History for diagnosis, fast current reads | Two writes, so they must share a transaction |
| Visibility filtered in SQL | Restricted text never enters the app for that reader | The rule lives in a query and needs isolation tests |
| Small custom migration runner | Short enough to explain fully | Fewer features than Alembic |

Known gaps: no rate limiting, no self-service credential rotation, no row-level security as a second isolation layer.
