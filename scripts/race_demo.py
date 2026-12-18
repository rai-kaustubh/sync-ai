"""Concurrency evidence: fire racing requests at a running service and print statuses + final state.

    python scripts/race_demo.py --base-url http://localhost:8000 --env .env.demo
Uses a unique document id per run (company alder), so it is safe to repeat. Needs alder_feed + alder_finance tokens.
"""
import argparse
import collections
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from replay import load_env


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--env", default=".env.demo")
    ap.add_argument("--revisions", type=int, default=20)
    a = ap.parse_args()
    env = load_env(a.env)
    doc = f"race-{int(time.time())}"
    supplier = f"Race Demo {doc}"
    feed = {"Authorization": f"Bearer {env['TOKEN_ALDER_FEED']}"}
    reader = {"Authorization": f"Bearer {env['TOKEN_ALDER_FINANCE']}"}

    def ev(eid, rev, days):
        return dict(event_id=eid, document_id=doc, revision=rev, operation="upsert", supplier=supplier,
                    visibility="operations", excerpt=f"Payment terms: net {days} days.")
    jobs = []
    for r in range(1, a.revisions + 1):
        jobs += [("A  original", ev(f"{doc}-e{r}", r, r)),
                 ("B  same event_id as A", ev(f"{doc}-e{r}", r, r)),
                 ("C  new id, same content", ev(f"{doc}-d{r}", r, r)),
                 ("D  new id, other content", ev(f"{doc}-x{r}", r, r + 1000))]

    with httpx.Client(base_url=a.base_url, timeout=60, limits=httpx.Limits(max_connections=32)) as c:
        retried = collections.Counter()

        def send(job):
            kind, e = job
            for attempt in range(8):  # a real feed client retries 5xx with the SAME event_id (safe: idempotent)
                try:
                    r = c.post("/events", json=e, headers=feed)
                    code = r.status_code
                except httpx.TransportError:
                    code = 0
                if code and code < 500:
                    body = r.json()
                    return kind, e["revision"], code, body.get("status") or body.get("error")
                retried[code or "transport"] += 1
                time.sleep(0.5 * (attempt + 1))
            return kind, e["revision"], code, "gave up"
        with ThreadPoolExecutor(max_workers=24) as ex:
            res = list(ex.map(send, jobs))
        counts = collections.Counter(f"{k:<38} HTTP {code} {st}" for k, _, code, st in res)
        print(f"{len(jobs)} concurrent requests, {a.revisions} revisions of one document, 24 threads\n")
        for line, n in sorted(counts.items()):
            print(f"{n:>4} x {line}")
        if retried:
            print(f"\nclient retried 5xx/transport failures (same event_id): {dict(retried)}")
        writers = collections.Counter(rev for _, rev, _, st in res if st in ("applied", "stale"))
        double = [r for r, n in writers.items() if n > 1]
        gave_up = sum(1 for *_, st in res if st == "gave up")
        print("\n(Per revision, whichever of A-D arrives first wins; the others must come back retry / duplicate_revision / 409.)")
        print(f"revisions with more than one writer: {len(double)}  ->  {'OK' if not double else 'FAIL ' + str(double)}")
        print(f"requests that never succeeded after retries: {gave_up}")
        ans = c.post("/answers", json={"supplier": supplier, "question": "What are the payment terms?"}, headers=reader).json()
        print("final state via /answers:", ans)
        ok = not double and not gave_up and ans.get("citations") and ans["citations"][0]["revision"] == a.revisions
        print("highest revision kept:", "OK" if ok else "FAIL")
        raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
