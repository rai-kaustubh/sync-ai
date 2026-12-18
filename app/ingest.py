import hashlib
import json
import struct

from psycopg import Connection

from app.schemas import BUSINESS_FIELDS


class Conflict(Exception):
    def __init__(self, code: str, detail: str):
        self.code, self.detail = code, detail


def _canonical(obj: dict) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def payload_hash(event: dict) -> bytes:
    return hashlib.sha256(_canonical(event)).digest()


def business_hash(event: dict) -> bytes:
    return hashlib.sha256(_canonical({k: event[k] for k in BUSINESS_FIELDS if k in event})).digest()


def _lock(conn: Connection, *parts: str) -> None:
    """Transaction-scoped advisory lock keyed by a 64-bit hash (safe under PgBouncer)."""
    digest = hashlib.sha256("\x1f".join(parts).encode()).digest()
    key = struct.unpack(">q", digest[:8])[0]
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (key,))


def ingest(conn: Connection, company: str, event: dict) -> dict:
    """Apply one validated event. Caller owns the transaction (commit/rollback).

    Locks are always taken in the same order (document, then event id), so they cannot deadlock.
    """
    doc_id, rev, event_id = event["document_id"], event["revision"], event["event_id"]
    _lock(conn, company, "doc", doc_id)
    _lock(conn, company, "event", event_id)

    p_hash = payload_hash(event)
    
    # check events table if this event exists for the company (for retries)
    row = conn.execute(
        "SELECT payload_hash, status FROM events WHERE company = %s AND event_id = %s",
        (company, event_id),
    ).fetchone()
    if row is not None: 
        if bytes(row[0]) != p_hash:
            raise Conflict("event_id_conflict", "event_id was already used with different contents")
        return {"status": "retry", "original_status": row[1]}

    # check for diff event_id with same contents/ diff contents (for duplicate_revision and revision_conflict)
    b_hash = business_hash(event) # BUSINESS_FIELDS = ("operation", "supplier", "visibility", "excerpt")
    row = conn.execute(
        "SELECT business_hash FROM document_revisions"
        " WHERE company = %s AND document_id = %s AND revision = %s",
        (company, doc_id, rev),
    ).fetchone()
    if row is not None:
        if bytes(row[0]) != b_hash:
            raise Conflict("revision_conflict", "this document revision already exists with different contents")
        status = "duplicate_revision"
    else:
        conn.execute(
            "INSERT INTO document_revisions (company, document_id, revision, business_hash, event_id)"
            " VALUES (%s, %s, %s, %s, %s)",
            (company, doc_id, rev, b_hash, event_id),
        )
        current = conn.execute(
            "SELECT revision FROM documents WHERE company = %s AND document_id = %s",
            (company, doc_id),
        ).fetchone()
        if current is not None and current[0] > rev:
            status = "stale"
        else:
            supplier = event.get("supplier")
            conn.execute(
                "INSERT INTO documents (company, document_id, revision, operation, supplier,"
                " supplier_key, visibility, excerpt) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (company, document_id) DO UPDATE SET revision = EXCLUDED.revision,"
                " operation = EXCLUDED.operation, supplier = EXCLUDED.supplier,"
                " supplier_key = EXCLUDED.supplier_key, visibility = EXCLUDED.visibility,"
                " excerpt = EXCLUDED.excerpt, updated_at = now()",
                (
                    company, doc_id, rev, event["operation"], supplier,
                    supplier.strip().casefold() if supplier is not None else None,
                    event.get("visibility"), event.get("excerpt"),
                ),
            )
            status = "applied"

    conn.execute(
        "INSERT INTO events (company, event_id, payload_hash, document_id, revision, status)"
        " VALUES (%s, %s, %s, %s, %s, %s)",
        (company, event_id, p_hash, doc_id, rev, status),
    )
    return {"status": status}
