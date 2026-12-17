import re

from psycopg import Connection

SUPPORTED_QUESTION = "what are the payment terms?"
TERMS_LINE = re.compile(r"Payment terms: net ([1-9][0-9]*) days\.")

ALLOWED_VISIBILITY = {
    "operations": ("operations",),
    "finance": ("operations", "finance"),
}


def normalize_question(q: str) -> str:
    return q.strip().casefold()


def supporting_lines(excerpt: str) -> list[tuple[int, str]]:
    out = []
    for line in excerpt.split("\n"):
        line = line.removesuffix("\r")
        m = TERMS_LINE.fullmatch(line)
        if m:
            try:
                out.append((int(m.group(1)), line))
            except ValueError:  # absurdly long digit string
                continue
    return out


def answer(conn: Connection, company: str, role: str, supplier: str) -> dict:
    # Only each document's *latest* revision is ever read; withdrawn rows and rows the role
    # may not see are filtered out here, with no fallback to older revisions.
    rows = conn.execute(
        "SELECT document_id, revision, excerpt FROM documents"
        " WHERE company = %s AND supplier_key = %s AND operation = 'upsert'"
        " AND visibility = ANY(%s) ORDER BY document_id",
        (company, supplier.strip().casefold(), list(ALLOWED_VISIBILITY[role])),
    ).fetchall()

    citations, values = [], set()
    for document_id, revision, excerpt in rows:
        for n, line in supporting_lines(excerpt):
            values.add(n)
            citations.append({"document_id": document_id, "revision": revision, "line": line})

    if not values:
        return {"status": "insufficient_evidence", "net_days": None, "citations": []}
    if len(values) > 1:
        return {"status": "conflicting_evidence", "net_days": None, "citations": citations}
    return {"status": "answered", "net_days": values.pop(), "citations": citations}
