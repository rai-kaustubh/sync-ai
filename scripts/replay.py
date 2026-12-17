"""Replay events.jsonl in file order, one request per line, using each line's feed credential.
Continues past expected errors (e.g. the intentional 409). Then runs sample questions.

    python scripts/replay.py --base-url http://localhost:8000 [--env .env.demo] [--file events.jsonl]
"""
import argparse
import json
from pathlib import Path

import httpx


def load_env(path: str) -> dict[str, str]:
    out = {}
    for line in Path(path).read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--env", default=".env.demo")
    ap.add_argument("--file", default="events.jsonl")
    ap.add_argument("--no-answers", action="store_true")
    args = ap.parse_args()
    env = load_env(args.env)
    tok = lambda identity: {"Authorization": f"Bearer {env[f'TOKEN_{identity.upper()}']}"}  # noqa: E731

    with httpx.Client(base_url=args.base_url, timeout=30) as c:
        for n, line in enumerate(Path(args.file).read_text().splitlines(), 1):
            if not line.strip():
                continue
            rec = json.loads(line)
            r = c.post("/events", json=rec["event"], headers=tok(rec["feed"]))
            e = rec["event"]
            print(f"{n:>2} {rec['feed']:<10} {e['event_id']} {e['document_id']} r{e['revision']} "
                  f"-> {r.status_code} {r.text.strip()}")
        if args.no_answers:
            return
        print("\nanswers:")
        for who in ("alder_ops", "alder_finance", "birch_ops", "birch_finance"):
            for supplier in ("Kite Bearings", "Finch Metals", "Cedar Components", "Wren Plastics"):
                r = c.post("/answers", json={"supplier": supplier, "question": "What are the payment terms?"},
                           headers=tok(who))
                print(f"{who:<14} {supplier:<17} -> {r.status_code} {json.dumps(r.json())}")


if __name__ == "__main__":
    main()
