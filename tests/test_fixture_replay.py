import json
from pathlib import Path

EVENTS = Path(__file__).resolve().parent.parent / "events.jsonl"

EXPECTED = [  # (HTTP status, status) in file order
    (200, "applied"), (200, "applied"), (200, "applied"), (200, "stale"), (200, "retry"),
    (200, "duplicate_revision"), (200, "applied"), (200, "applied"), (200, "stale"),
    (200, "applied"), (200, "applied"), (409, None),
]


def test_replay_fixture_and_answers(client, auth, ask):
    lines = [json.loads(l) for l in EVENTS.read_text().splitlines() if l.strip()]
    got = []
    for rec in lines:
        r = client.post("/events", json=rec["event"], headers=auth(rec["feed"]))
        got.append((r.status_code, r.json().get("status")))
    assert got == EXPECTED

    # Alder: terms-01 latest is finance rev 3 (45); terms-02 ops (30)
    assert ask("alder_ops")["net_days"] == 30
    assert ask("alder_finance")["status"] == "conflicting_evidence"
    assert ask("birch_ops")["net_days"] == 90 and ask("birch_finance")["net_days"] == 90
    assert ask("alder_finance", "Finch Metals")["status"] == "insufficient_evidence"   # withdrawn
    assert ask("alder_finance", "Cedar Components")["status"] == "insufficient_evidence"
    assert ask("alder_ops", "Wren Plastics")["status"] == "insufficient_evidence"      # finance-only
    assert ask("alder_finance", "Wren Plastics")["net_days"] == 75
