import hashlib
from dataclasses import dataclass

from fastapi import Header, HTTPException

from app.db import get_pool


@dataclass(frozen=True)
class Principal:
    identity: str
    company: str
    role: str  # feed | operations | finance


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _authenticate(authorization: str | None) -> Principal:
    scheme, _, token = (authorization or "").partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "missing bearer token", headers={"WWW-Authenticate": "Bearer"})
    with get_pool().connection() as conn:
        row = conn.execute(
            "SELECT identity, company, role FROM credentials WHERE token_hash = %s",
            (hash_token(token),),
        ).fetchone()
    if row is None:
        raise HTTPException(401, "invalid token", headers={"WWW-Authenticate": "Bearer"})
    return Principal(*row)


def feed_principal(authorization: str | None = Header(default=None)) -> Principal:
    p = _authenticate(authorization)
    if p.role != "feed":
        raise HTTPException(403, "feed credential required")
    return p


def reader_principal(authorization: str | None = Header(default=None)) -> Principal:
    p = _authenticate(authorization)
    if p.role not in ("operations", "finance"):
        raise HTTPException(403, "reader credential required")
    return p
