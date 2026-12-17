# Operations note

## Connections

| Used by | Variable | Neon connection |
|---|---|---|
| App | `DATABASE_URL` | Pooled |
| Migrations, credential seeding | `DATABASE_URL_DIRECT` | Direct |

The app depends on no session state. Its lock and timeouts last for one transaction, and prepared statements are off. The migration runner holds a session lock, so it needs the direct connection.

## Release

1. Rehearse the migration on a Neon branch: point `DATABASE_URL_DIRECT` at the branch and run `python -m payment_terms.migrate`. Run it twice; the second run must print `Nothing to apply`.
2. Run the same command against the real database.
3. Deploy the new image.
4. Check `/readyz`, then run `python scripts/smoke.py --url <app URL> --tokens <file>`.

## Stop a bad release

Redeploy the previous image. Do not restore the database: that would delete events received since the snapshot.

This works because migrations must only add things the previous version can ignore. Remove a column only in a later release, once no running version uses it. While the service is down, the feed can keep resending: retries are safe.

## Is it healthy?

- `/healthz`: the process is running. Use it for restarts.
- `/readyz`: the database answers and the schema is recent enough. Use it for routing traffic.

`healthz` passing while `readyz` fails means a database or migration problem. Restarting the app will not fix it.

## Repeated errors after a deploy

Logs are JSON, one object per line. Every response has an `X-Request-ID` header that matches `request_id` in the logs.

| Symptom | Likely cause | Action |
|---|---|---|
| `503`, `migrations_pending` | App deployed before migrating | Run the migration |
| `503`, `database_unavailable`, `PoolTimeout` | Database unreachable, or all connections busy | Check Neon status and `DATABASE_URL` |
| Same, with `sqlstate` `55P03` | Waited over 5s for a lock | Look for many events on one document |
| `500`, `unhandled_error` | Bug | Roll back, then use `error_type` and `trace` |
| `401` for everyone | Credentials were rotated, or wrong database | Check which database the tokens were seeded in |
| More `409`s | The feed is sending contradictory data | Give the source team the IDs from the log |

A `409` is not a service failure: the source reused an ID or revision with different content. It is logged but not stored, and needs a correction from the source.

## Help the customer verify an answer

1. Take the document ID, revision and line from the citation.
2. Ask them to open that document at that revision and find the line.
3. If it differs, check what was received:

```sql
SELECT event_id, revision, operation, outcome, received_at
FROM events
WHERE company_id = (SELECT id FROM companies WHERE slug = 'alder') AND document_id = 'terms-01'
ORDER BY received_at;
```

How to explain each result:

- **Answered:** "Every current document you can see that states a term says 30 days. Here is the line."
- **Conflicting evidence:** "Two current documents disagree. We show both and do not guess. Someone needs to confirm which one applies."
- **Insufficient evidence:** "We found no current document available to you that states the term." Do not say whether a restricted document exists.

## Known gaps

- No alerts on error rate or `409`s; someone has to read the logs. **This is the next priority**, because a rejected event can leave an old term in place unnoticed.
- No rate limiting.
- Credential seeding rotates all six demo tokens at once.
- Company isolation depends on the application's queries. Row-level security would add a second layer.
- The app connects as the database owner. A role limited to reading and writing rows would be safer.
- During a database outage, requests wait about 10 seconds before the `503`.

## One decision and one test

**Decision:** lock by document with a transaction-level advisory lock instead of `SELECT ... FOR UPDATE`. A row lock cannot protect a document that has no row yet, which is exactly when two first events can race. It also works through Neon's transaction pooler.

**Test:** `test_simultaneous_new_ids_for_one_revision`. With the lock removed, some requests fail with a `500` from the unique index instead of returning `duplicate_revision`. The index protects the data; the lock gives callers the right answer.
