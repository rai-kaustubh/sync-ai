"""Tiny migration runner: `python -m app.migrate`.

Applies migrations/NNNN_*.sql in order, each in its own transaction, recording
(version, checksum) in schema_migrations. Uses a session advisory lock so two
runners cannot race, which is why it must use a DIRECT connection.
"""
import hashlib
import sys
from pathlib import Path

import psycopg

from app.config import direct_database_url

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
LOCK_KEY = 727001


def migration_files() -> list[Path]:
    return sorted(MIGRATIONS_DIR.glob("[0-9][0-9][0-9][0-9]_*.sql"))


def run(url: str | None = None) -> list[str]:
    applied_now: list[str] = []
    with psycopg.connect(url or direct_database_url(), autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (LOCK_KEY,))
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                " version text PRIMARY KEY, checksum text NOT NULL,"
                " applied_at timestamptz NOT NULL DEFAULT now())"
            )
            done = dict(conn.execute("SELECT version, checksum FROM schema_migrations").fetchall())
            for path in migration_files():
                sql = path.read_text()
                checksum = hashlib.sha256(sql.encode()).hexdigest()
                if path.name in done:
                    if done[path.name] != checksum:
                        raise RuntimeError(f"{path.name} was modified after being applied")
                    continue
                with conn.transaction():
                    conn.execute(sql)
                    conn.execute(
                        "INSERT INTO schema_migrations (version, checksum) VALUES (%s, %s)",
                        (path.name, checksum),
                    )
                applied_now.append(path.name)
                print(f"applied {path.name}")
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))
    if not applied_now:
        print("nothing to apply")
    return applied_now


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:  # no URL in message
        print(f"migration failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
