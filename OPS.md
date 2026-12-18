# Operations note

**Readiness.** `GET /readyz` returns 200 only if the DB answers and every migration in the image is applied
(503 `migrations_pending` / `database_unreachable` otherwise). `scripts/smoke.py` adds an authenticated `/answers` round trip.

**Repeated errors after a deploy.** Check in this order: (1) `/readyz` - pending migration or bad `DATABASE_URL`;
(2) status mix in logs (`event company= event_id= status=`): a wall of `401` = token/credential table mismatch (seeded the
wrong DB?), `403` = a reader token on the feed, `422` = upstream schema change (look at `details` locations, which never
echo values), `503` = DB/pooler; (3) `409` is a data problem (upstream reused an event_id or revision with different
content), not a service fault - report the event_id to the feed owner. Look up one event: `SELECT * FROM events WHERE company=.. AND event_id=..`.

**Helping a customer verify an answer.** Every answer carries citations: document id, revision and the exact line. Ask
them to open that document at that revision and find the line. If they expect a different number: check the document's
latest revision (a newer revision may have replaced it, or withdrawn it), its visibility (Finance-only evidence is not
shown to Operations, and the response is deliberately identical to "no such supplier"), and whether two documents disagree
(`conflicting_evidence` lists both rather than picking one).

**Latency / 502s.** Keep the app in the same region as the Neon project (both Singapore here). A cross-region app turned a ~0.2 s request into 2-3 s and
caused proxy 502s under load; 502 is safe to retry with the same `event_id`. Check Render Settings > Region vs `neon projects get` first.

**Known gaps.** No rate limiting or token expiry/rotation endpoint (rotation = rerun seeding with `--rotate`); event/revision
history is never pruned; supplier matching is exact after trim+casefold (no fuzzy/Unicode normalization); question
support is the single literal question; no metrics/tracing; the test suite runs only against local
Postgres, not Neon; Render free plan sleeps when idle and migrations run at container start (no separate pre-deploy step).

**Next priority.** Per-credential audit log of answers (who asked, which citations) plus token rotation, then metrics on
status counts.

**Decision + test.** Decision: dedup by `event_id` and by `(document, revision)` are checked under two ordered advisory locks,
and `document_revisions` records *every* revision seen (even stale ones). That is what lets a conflicting stale revision
return 409. Test that would catch a mistake there: `test_concurrent_requests_preserve_dedup_and_highest_revision` - removing
the locks makes it fail (two writers for one revision), and `test_retry_duplicate_and_conflicts` fails if stale revisions are
not remembered.

**To verify personally before the live round.** Walk one `/events` request through `app/ingest.py`; run the concurrency
test with and without the locks; confirm no secrets in `git log`/logs; re-run the Neon branch rehearsal yourself (`neon checkout <name> --create`).
