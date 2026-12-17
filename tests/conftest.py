import os
import sys
from pathlib import Path

import psycopg
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

TEST_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://sync:sync@localhost:5432/sync_test")
_dbname = psycopg.conninfo.conninfo_to_dict(TEST_URL).get("dbname", "")
if "test" not in _dbname:
    raise RuntimeError("TEST_DATABASE_URL must point at a database whose name contains 'test' (it is wiped)")
os.environ["DATABASE_URL"] = TEST_URL
os.environ["DATABASE_URL_DIRECT"] = TEST_URL

from fastapi.testclient import TestClient  # noqa: E402

from app import migrate  # noqa: E402
from app.main import app  # noqa: E402
from seed_credentials import seed  # noqa: E402


@pytest.fixture(scope="session")
def tokens():
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    migrate.run(TEST_URL)
    with psycopg.connect(TEST_URL) as conn:
        return seed(conn)


@pytest.fixture(scope="session")
def client(tokens):
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def clean(tokens):
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        conn.execute("TRUNCATE events, document_revisions, documents")


@pytest.fixture
def auth(tokens):
    return lambda identity: {"Authorization": f"Bearer {tokens[identity]}"}


@pytest.fixture
def post(client, auth):
    def _post(feed, **event):
        return client.post("/events", json=event, headers=auth(feed))
    return _post


@pytest.fixture
def ask(client, auth):
    def _ask(who, supplier="Kite Bearings", question="What are the payment terms?"):
        r = client.post("/answers", json={"supplier": supplier, "question": question}, headers=auth(who))
        assert r.status_code == 200, r.text
        return r.json()
    return _ask


def upsert(event_id, doc, rev, excerpt, supplier="Kite Bearings", visibility="operations"):
    return dict(event_id=event_id, document_id=doc, revision=rev, operation="upsert",
                supplier=supplier, visibility=visibility, excerpt=excerpt)


def withdraw(event_id, doc, rev):
    return dict(event_id=event_id, document_id=doc, revision=rev, operation="withdraw")


def terms(n):
    return f"Payment terms: net {n} days."
