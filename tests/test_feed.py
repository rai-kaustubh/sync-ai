import json
from concurrent.futures import ThreadPoolExecutor

import psycopg
from conftest import TEST_URL, terms, upsert, withdraw


def state(doc="d1", company="alder"):
    with psycopg.connect(TEST_URL) as conn:
        return conn.execute(
            "SELECT revision, operation, excerpt FROM documents WHERE company=%s AND document_id=%s",
            (company, doc),
        ).fetchone()


def test_withdraw_then_stale_upsert_does_not_resurrect(post, ask):
    assert post("alder_feed", **upsert("e1", "d1", 1, terms(30))).json() == {"status": "applied"}
    r = post("alder_feed", **withdraw("e2", "d1", 5))
    assert (r.status_code, r.json()["status"]) == (200, "applied")
    r = post("alder_feed", **upsert("e3", "d1", 4, terms(99)))
    assert (r.status_code, r.json()["status"]) == (200, "stale")
    assert state() == (5, "withdraw", None)
    assert ask("alder_finance")["status"] == "insufficient_evidence"
    # a later, higher upsert restores it
    assert post("alder_feed", **upsert("e4", "d1", 6, terms(60))).json()["status"] == "applied"
    assert ask("alder_finance")["net_days"] == 60


def test_retry_duplicate_and_conflicts(post):
    ev = upsert("e1", "d1", 2, terms(30))
    assert post("alder_feed", **ev).json()["status"] == "applied"
    # retry: same content, different key order, no re-application
    reordered = dict(reversed(list(ev.items())))
    r = post("alder_feed", **reordered)
    assert (r.status_code, r.json()["status"]) == (200, "retry")
    # same event_id, changed content
    assert post("alder_feed", **{**ev, "excerpt": terms(31)}).status_code == 409
    # new id, same doc+revision+business fields
    assert post("alder_feed", **{**ev, "event_id": "e2"}).json()["status"] == "duplicate_revision"
    # new id, same doc+revision, different business fields
    assert post("alder_feed", **{**ev, "event_id": "e3", "excerpt": terms(99)}).status_code == 409
    # ...even when that revision is already stale
    assert post("alder_feed", **upsert("e4", "d1", 3, terms(45))).json()["status"] == "applied"
    assert post("alder_feed", **upsert("e5", "d1", 2, terms(77))).status_code == 409
    # a retry of a stale/duplicate event is a retry too
    assert post("alder_feed", **{**ev, "event_id": "e2"}).json()["status"] == "retry"
    assert state()[0] == 3 and "45" in state()[2]


def test_malformed_input_changes_nothing(post, client, auth):
    bad = [
        {**upsert("e1", "d1", 0, terms(30))},
        {**upsert("e1", "d1", True, terms(30))},
        {**upsert("e1", "d1", 1.0, terms(30))},
        {**upsert("", "d1", 1, terms(30))},
        {**upsert("e1", "d1", 1, terms(30), visibility="public")},
        {**upsert("e1", "d1", 1, terms(30)), "company": "birch"},
        {**withdraw("e1", "d1", 1), "supplier": "Kite Bearings"},
        {k: v for k, v in upsert("e1", "d1", 1, terms(30)).items() if k != "excerpt"},
        {**upsert("e1", "d1", 1, "a\x00b")},
    ]
    for ev in bad:
        r = post("alder_feed", **ev)
        assert 400 <= r.status_code < 500, ev
    r = client.post("/events", content=b"[1,2]", headers={**auth("alder_feed"), "content-type": "application/json"})
    assert r.status_code == 422
    assert state() is None


def test_auth_and_isolation(client, post, ask, auth):
    ev = upsert("e1", "d1", 1, terms(30))
    assert client.post("/events", json=ev).status_code == 401
    assert client.post("/events", json=ev, headers={"Authorization": "Bearer nope"}).status_code == 401
    for reader in ("alder_ops", "alder_finance"):  # readers cannot ingest
        assert client.post("/events", json=ev, headers=auth(reader)).status_code == 403
    assert state() is None
    assert client.post("/answers", json={"supplier": "x", "question": "q"}, headers=auth("alder_feed")).status_code == 403

    # Same supplier name and document id in two companies
    post("alder_feed", **upsert("e1", "d1", 1, terms(30)))
    post("birch_feed", **upsert("e1", "d1", 1, terms(90)))
    assert ask("alder_ops")["net_days"] == 30
    assert ask("birch_ops")["net_days"] == 90
    assert state("d1", "alder")[0] == state("d1", "birch")[0] == 1


def test_role_visibility_and_no_fallback(post, ask):
    post("alder_feed", **upsert("e1", "d1", 1, terms(30)))
    post("alder_feed", **upsert("e2", "d1", 2, terms(45), visibility="finance"))
    ops, fin = ask("alder_ops"), ask("alder_finance")
    # ops must not fall back to revision 1 of the doc whose latest revision is finance-only
    assert ops == {"status": "insufficient_evidence", "net_days": None, "citations": []}
    assert fin["net_days"] == 45 and fin["citations"][0]["revision"] == 2
    # absent supplier looks identical to inaccessible evidence
    assert ask("alder_ops", supplier="Nobody Ltd") == ops


def test_answer_rules(post, ask, client, auth):
    post("alder_feed", **upsert("e1", "d1", 1, "x\nPayment terms: net 30 days.\ny"))
    post("alder_feed", **upsert("e2", "d2", 1, "Payment terms: net 30 days.", supplier="  KITE bearings "))
    post("alder_feed", **upsert("e3", "d3", 1, "payment terms: net 30 days.\nPayment terms: net 0 days.\n"
                                 "Payment terms: net 030 days.\n Payment terms: net 30 days.\n"
                                 "Payment terms will be net 5 days."))
    a = ask("alder_ops", supplier="  kite BEARINGS ", question="  WHAT are the payment TERMS?  ")
    assert a["status"] == "answered" and a["net_days"] == 30
    assert {c["document_id"] for c in a["citations"]} == {"d1", "d2"}
    assert all(c["line"] == "Payment terms: net 30 days." for c in a["citations"])
    post("alder_feed", **upsert("e4", "d4", 1, terms(31)))
    c = ask("alder_ops")
    assert c["status"] == "conflicting_evidence" and c["net_days"] is None and len(c["citations"]) == 3
    r = client.post("/answers", json={"supplier": "Kite Bearings", "question": "Who is cheapest?"},
                    headers=auth("alder_ops"))
    assert 400 <= r.status_code < 500


def test_concurrent_requests_preserve_dedup_and_highest_revision(client, auth):
    """Real concurrency: many threads, each on its own pooled Postgres connection."""
    n = 24
    jobs = []
    for rev in range(1, n + 1):
        jobs.append(upsert(f"ev-{rev}", "race", rev, terms(rev)))
        jobs.append(upsert(f"ev-{rev}", "race", rev, terms(rev)))                 # concurrent retry
        jobs.append(upsert(f"dup-{rev}", "race", rev, terms(rev)))                # duplicate revision
        jobs.append(upsert(f"bad-{rev}", "race", rev, terms(rev + 1000)))         # conflicting revision
    # same event_id, different content, racing each other
    jobs += [upsert("same-id", "other", 1, terms(5)), upsert("same-id", "other", 1, terms(6))]

    def send(ev):
        r = client.post("/events", json=ev, headers=auth("alder_feed"))
        return ev["event_id"], r.status_code, r.json().get("status")

    with ThreadPoolExecutor(max_workers=16) as ex:
        results = list(ex.map(send, jobs))

    by_id = {}
    for eid, code, status in results:
        by_id.setdefault(eid, []).append((code, status))
    # Exactly one writer per revision; the racing copies are retries or 409s, never a second "applied".
    for rev in range(1, n + 1):
        outcomes = by_id[f"ev-{rev}"] + by_id[f"dup-{rev}"] + by_id[f"bad-{rev}"]
        assert sum(1 for _, s in outcomes if s in ("applied", "stale")) == 1, (rev, outcomes)
        assert all(code in (200, 409) for code, _ in outcomes)
    assert sorted(c for c, _ in by_id["same-id"]) == [200, 409]

    rev, op, excerpt = state("race")
    assert rev == n and excerpt == terms(n)
    with psycopg.connect(TEST_URL) as conn:
        assert conn.execute("SELECT count(*) FROM document_revisions WHERE document_id='race'").fetchone()[0] == n
        print("final:", json.dumps({"revision": rev, "statuses": sorted({s for v in by_id.values() for _, s in v if s})}))
