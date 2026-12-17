import logging
from contextlib import asynccontextmanager

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import answers as answers_mod
from app.auth import Principal, feed_principal, reader_principal
from app.db import close_pool, get_pool, open_pool
from app.ingest import Conflict, ingest
from app.migrate import migration_files
from app.schemas import AnswerRequest, Event

log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_: FastAPI):
    open_pool()
    yield
    close_pool()


app = FastAPI(title="Document feed", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def _validation(_: Request, exc: RequestValidationError):
    # Never echo the input back: it may contain document text or secrets.
    errors = [{"loc": [str(x) for x in e["loc"]], "msg": e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"error": "invalid_request", "details": errors})


@app.exception_handler(psycopg.Error)
async def _db_error(_: Request, exc: psycopg.Error):
    log.error("database error: %s", type(exc).__name__)
    return JSONResponse(status_code=503, content={"error": "database_unavailable", "retry": True})


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    """Ready = DB reachable and every migration shipped in this image is applied."""
    try:
        with get_pool().connection() as conn:
            applied = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
            n_cred = conn.execute("SELECT count(*) FROM credentials").fetchone()[0]
    except psycopg.Error as exc:
        log.error("readiness failed: %s", type(exc).__name__)
        return JSONResponse(status_code=503, content={"ready": False, "reason": "database_unreachable"})
    expected = {p.name for p in migration_files()}
    if expected - applied:
        return JSONResponse(status_code=503, content={"ready": False, "reason": "migrations_pending"})
    return {"ready": True, "migrations": len(applied), "credentials": n_cred}


@app.post("/events")
def post_events(event: Event, p: Principal = Depends(feed_principal)):
    # model_dump drops nothing: extras are forbidden and unset optionals are excluded, so the
    # dict equals the caller's JSON object. Key order is irrelevant (hashes sort keys).
    payload = event.model_dump(exclude_unset=True)
    try:
        with get_pool().connection() as conn:  # one transaction: commit on exit, rollback on error
            result = ingest(conn, p.company, payload)
    except Conflict as c:
        return JSONResponse(status_code=409, content={"error": c.code, "detail": c.detail})
    log.info("event company=%s event_id=%s status=%s", p.company, payload["event_id"], result["status"])
    return result


@app.post("/answers")
def post_answers(req: AnswerRequest, p: Principal = Depends(reader_principal)):
    if answers_mod.normalize_question(req.question) != answers_mod.SUPPORTED_QUESTION:
        raise HTTPException(422, "unsupported question; only 'What are the payment terms?' is supported")
    with get_pool().connection() as conn:
        return answers_mod.answer(conn, p.company, p.role, req.supplier)
