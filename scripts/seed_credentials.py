"""Generate demo credentials: 2 feeds + 4 readers. Stores only token hashes in the DB and writes
the plaintext tokens ONCE to a gitignored file (default .env.demo, mode 0600).

    python scripts/seed_credentials.py            # refuses if the file exists
    python scripts/seed_credentials.py --rotate   # replaces all credentials
"""
import argparse
import os
import secrets
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.auth import hash_token  # noqa: E402
from app.config import direct_database_url  # noqa: E402

IDENTITIES = [
    ("alder_feed", "alder", "feed"),
    ("birch_feed", "birch", "feed"),
    ("alder_ops", "alder", "operations"),
    ("alder_finance", "alder", "finance"),
    ("birch_ops", "birch", "operations"),
    ("birch_finance", "birch", "finance"),
]


def seed(conn: psycopg.Connection) -> dict[str, str]:
    tokens = {}
    with conn.transaction():
        conn.execute("DELETE FROM credentials")
        for company in sorted({c for _, c, _ in IDENTITIES}):
            conn.execute("INSERT INTO companies (id) VALUES (%s) ON CONFLICT DO NOTHING", (company,))
        for identity, company, role in IDENTITIES:
            token = secrets.token_urlsafe(32)
            conn.execute(
                "INSERT INTO credentials (token_hash, identity, company, role) VALUES (%s, %s, %s, %s)",
                (hash_token(token), identity, company, role),
            )
            tokens[identity] = token
    return tokens


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=".env.demo")
    ap.add_argument("--rotate", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)
    if out.exists() and not args.rotate:
        sys.exit(f"{out} exists; use --rotate to replace all credentials")
    with psycopg.connect(direct_database_url()) as conn:
        tokens = seed(conn)
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        for identity, token in tokens.items():
            f.write(f"TOKEN_{identity.upper()}={token}\n")
    print(f"wrote {len(tokens)} credentials to {out} (hashes stored in DB; tokens not shown)")


if __name__ == "__main__":
    main()
