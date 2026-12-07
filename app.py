import hashlib
import os
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

DATABASE = Path(os.environ.get("TASKNEST_DB", "data/tasknest.db"))
LIMITS = {"Free": 3, "Pro": 10}
TENANTS = [
    ("A", "Library", "Free", "tasknest-library-demo"),
    ("B", "Research Institute", "Pro", "tasknest-institute-demo"),
]
Status = Literal["active", "closed"]
bearer = HTTPBearer(auto_error=False)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@contextmanager
def database(*, write=False):
    conn = sqlite3.connect(DATABASE, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        if write:
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@asynccontextmanager
async def lifespan(app):
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with database(write=True) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tenants (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, plan TEXT NOT NULL,
                token_digest TEXT NOT NULL UNIQUE
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenants(id),
                title TEXT NOT NULL, description TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('active', 'closed'))
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS requests_tenant_status
            ON requests (tenant_id, status)
        """)
        conn.executemany(
            "INSERT INTO tenants VALUES (?, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
            [(key, name, plan, token_digest(token)) for key, name, plan, token in TENANTS],
        )
    yield


app = FastAPI(title="TaskNest", lifespan=lifespan)


class NewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)


class StatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Status


def authenticated_tenant(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if credentials is not None:
        with database() as conn:
            tenant = conn.execute(
                "SELECT id, plan FROM tenants WHERE token_digest = ?",
                (token_digest(credentials.credentials),),
            ).fetchone()
        if tenant is not None:
            return tenant
    raise HTTPException(401, "A valid bearer token is required.", {"WWW-Authenticate": "Bearer"})


def owned_request(conn, tenant_id, request_id):
    row = conn.execute(
        "SELECT id, title, description, status FROM requests WHERE tenant_id = ? AND id = ?",
        (tenant_id, request_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Request not found.")
    return dict(row)


def require_slot(conn, tenant):
    plan = tenant["plan"]
    limit = LIMITS[plan]
    active = conn.execute(
        "SELECT COUNT(*) FROM requests WHERE tenant_id = ? AND status = 'active'",
        (tenant["id"],),
    ).fetchone()[0]
    if active >= limit:
        raise HTTPException(403, f"{plan} plan allows at most {limit} active requests. Close an active request first.")


@app.post("/requests", status_code=201)
def create_request(body: NewRequest, tenant=Depends(authenticated_tenant)):
    with database(write=True) as conn:
        require_slot(conn, tenant)
        result = conn.execute(
            "INSERT INTO requests (tenant_id, title, description, status) VALUES (?, ?, ?, 'active')",
            (tenant["id"], body.title, body.description),
        )
        return owned_request(conn, tenant["id"], result.lastrowid)


@app.get("/requests")
def list_requests(tenant=Depends(authenticated_tenant)):
    with database() as conn:
        rows = conn.execute(
            "SELECT id, title, description, status FROM requests WHERE tenant_id = ? ORDER BY id",
            (tenant["id"],),
        ).fetchall()
        return [dict(row) for row in rows]


@app.get("/requests/{request_id}")
def get_request(request_id: int, tenant=Depends(authenticated_tenant)):
    with database() as conn:
        return owned_request(conn, tenant["id"], request_id)


@app.patch("/requests/{request_id}/status")
def update_status(request_id: int, body: StatusUpdate, tenant=Depends(authenticated_tenant)):
    with database(write=True) as conn:
        current = owned_request(conn, tenant["id"], request_id)
        if current["status"] == body.status:
            return current
        if body.status == "active":
            require_slot(conn, tenant)
        conn.execute(
            "UPDATE requests SET status = ? WHERE tenant_id = ? AND id = ?",
            (body.status, tenant["id"], request_id),
        )
        return owned_request(conn, tenant["id"], request_id)
