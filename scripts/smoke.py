"""Smoke check against a deployed service. Proves the app can reach and read the database.

    python scripts/smoke.py --base-url https://... [--env .env.demo]
Exit code 0 only if /readyz is ready and an authenticated /answers call round-trips the DB.
"""
import argparse
import sys

import httpx

from replay import load_env  # noqa: E402  (same directory)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--env", default=".env.demo")
    args = ap.parse_args()
    env = load_env(args.env)
    with httpx.Client(base_url=args.base_url, timeout=30) as c:
        r = c.get("/readyz")
        print("readyz", r.status_code, r.text.strip())
        ok = r.status_code == 200 and r.json().get("ready") is True
        r = c.post("/answers", json={"supplier": "Kite Bearings", "question": "What are the payment terms?"},
                   headers={"Authorization": f"Bearer {env['TOKEN_ALDER_FINANCE']}"})
        print("answers", r.status_code, r.text.strip())
        ok = ok and r.status_code == 200 and "status" in r.json()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
