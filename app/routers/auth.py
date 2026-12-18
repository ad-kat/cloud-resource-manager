"""
auth.py — JWT-based authentication

Flow:
  1. POST /auth/register  → create a named service account (name + secret)
  2. POST /auth/token     → exchange credentials for a signed JWT (expires in 1 h)
  3. All protected routes → pass the token as  Authorization: Bearer <token>

Tokens are signed with HS256 using JWT_SECRET_KEY from the environment.
The secret is never stored; only credentials (hashed) live in the database.
"""

import hashlib
import logging
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import get_db

logger = logging.getLogger(__name__)
router = APIRouter()

# ── Config ──────────────────────────────────────────────────────────────────

SECRET_KEY = os.getenv("JWT_SECRET_KEY", "dev-secret-change-me-in-production")
ALGORITHM  = "HS256"
TOKEN_TTL  = timedelta(hours=1)

# master credential for bootstrap / admin — bypasses the DB lookup
# set MASTER_CLIENT_ID + MASTER_CLIENT_SECRET in production
MASTER_CLIENT_ID     = os.getenv("MASTER_CLIENT_ID",     "admin")
MASTER_CLIENT_SECRET = os.getenv("MASTER_CLIENT_SECRET", "dev-master-secret-change-me")

_bearer = HTTPBearer()


# ── Helpers ──────────────────────────────────────────────────────────────────

def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _issue_token(client_id: str, name: str) -> str:
    now     = datetime.now(timezone.utc)
    payload = {
        "sub": client_id,
        "name": name,
        "iat": now,
        "exp": now + TOKEN_TTL,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


# ── FastAPI dependency — use this on any protected route ─────────────────────

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(_bearer)) -> dict:
    """
    Verify the Bearer token and return the decoded payload.
    Usage: def my_route(..., user=Depends(get_current_user))
    """
    exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise exc

    if payload.get("sub") is None:
        raise exc

    return payload


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post(
    "/register",
    status_code=201,
    summary="Create a service account (client_id + client_secret)",
)
def register(name: str, db: Session = Depends(get_db)):
    """
    Creates a named service account.
    Returns a client_id and client_secret — save the secret now, it is never shown again.
    """
    client_id     = f"sa_{uuid.uuid4().hex[:12]}"
    client_secret = secrets.token_urlsafe(40)
    secret_hash   = _hash(client_secret)
    now           = datetime.now(timezone.utc)

    db.execute(
        text("""
            INSERT INTO service_accounts (id, name, secret_hash, is_active, created_at)
            VALUES (:id, :name, :hash, true, :now)
        """),
        {"id": client_id, "name": name, "hash": secret_hash, "now": now},
    )
    db.commit()
    logger.info("Registered service account '%s' (id=%s)", name, client_id)

    return {
        "client_id":     client_id,
        "client_secret": client_secret,
        "warning":       "Save client_secret now — it is never stored in plain text.",
    }


@router.post("/token", summary="Exchange credentials for a JWT")
def issue_token(client_id: str, client_secret: str, db: Session = Depends(get_db)):
    """
    Returns a signed JWT valid for 1 hour.
    Pass it on subsequent requests as:  Authorization: Bearer <token>
    """
    # master credential bypass (useful for bootstrapping and local dev)
    if client_id == MASTER_CLIENT_ID and client_secret == MASTER_CLIENT_SECRET:
        token = _issue_token(client_id, "master")
        return {"access_token": token, "token_type": "bearer", "expires_in": int(TOKEN_TTL.total_seconds())}

    secret_hash = _hash(client_secret)
    from app.database import engine
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT * FROM service_accounts WHERE id = :id AND secret_hash = :h AND is_active = true"),
            {"id": client_id, "h": secret_hash},
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid client_id or client_secret.",
        )

    token = _issue_token(client_id, dict(row._mapping)["name"])
    return {"access_token": token, "token_type": "bearer", "expires_in": int(TOKEN_TTL.total_seconds())}


@router.get("/token/verify", summary="Verify a JWT and return its claims")
def verify_token(user: dict = Depends(get_current_user)):
    """Useful for health-checking a token without hitting a business endpoint."""
    return {"valid": True, "claims": user}


@router.get("/accounts", summary="List service accounts (names only)")
def list_accounts(db: Session = Depends(get_db)):
    rows = db.execute(
        text("SELECT id, name, is_active, created_at FROM service_accounts ORDER BY created_at DESC")
    ).fetchall()
    return {"accounts": [dict(r._mapping) for r in rows]}


@router.delete("/accounts/{client_id}", summary="Revoke a service account")
def revoke_account(client_id: str, db: Session = Depends(get_db)):
    result = db.execute(
        text("UPDATE service_accounts SET is_active = false WHERE id = :id"),
        {"id": client_id},
    )
    db.commit()
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail=f"Account '{client_id}' not found.")
    return {"message": f"Account '{client_id}' revoked.", "client_id": client_id}
