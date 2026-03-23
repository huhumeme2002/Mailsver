#!/usr/bin/env python3
"""
FastAPI mail inbox API.

Endpoints:
  GET    /api/mail/inbox?to=...&wait=30&search=keyword
  DELETE /api/mail/inbox?to=...
  GET    /health
"""
import asyncio
import json
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Query, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from config import API_HOST, API_PORT, API_TOKEN, MAX_AGE_MINUTES
from database import init_db, fetch_latest, delete_by_recipient, cleanup_old


# --- Startup / shutdown ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    # Start background cleanup task
    task = asyncio.create_task(periodic_cleanup())
    yield
    task.cancel()


async def periodic_cleanup():
    """Delete old emails every 5 minutes."""
    while True:
        try:
            count = cleanup_old(MAX_AGE_MINUTES)
            if count > 0:
                print(f"[cleanup] Deleted {count} emails older than {MAX_AGE_MINUTES}m")
        except Exception as e:
            print(f"[cleanup] Error: {e}")
        await asyncio.sleep(300)  # every 5 minutes


app = FastAPI(title="Mail Inbox API", lifespan=lifespan)


# --- Auth middleware ---
@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    # Skip auth for health check
    if request.url.path == "/health":
        return await call_next(request)

    if API_TOKEN:
        token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        if not token:
            token = request.query_params.get("token", "")
        if token != API_TOKEN:
            return JSONResponse(status_code=401, content={"error": "unauthorized"})

    return await call_next(request)


# --- Endpoints ---

@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/api/mail/inbox")
async def get_inbox(
    to: str = Query(..., description="Recipient email address"),
    wait: int = Query(0, ge=0, le=120, description="Long-poll timeout in seconds"),
    search: str = Query(None, description="Search keyword in body/subject"),
):
    """
    Fetch the latest email for a recipient.
    If wait > 0, long-polls until an email arrives or timeout.
    """
    if not to or "@" not in to:
        raise HTTPException(400, "Invalid 'to' parameter — must be an email address")

    recipient = to.lower().strip()

    if wait > 0:
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            result = fetch_latest(recipient, search)
            if result:
                return format_email(result)
            await asyncio.sleep(1)
        # Timeout — return 204 No Content
        return JSONResponse(status_code=204, content=None)
    else:
        result = fetch_latest(recipient, search)
        if result:
            return format_email(result)
        return JSONResponse(status_code=204, content=None)


@app.delete("/api/mail/inbox")
async def delete_inbox(
    to: str = Query(..., description="Recipient email address"),
):
    """Delete all emails for a recipient."""
    if not to or "@" not in to:
        raise HTTPException(400, "Invalid 'to' parameter")

    count = delete_by_recipient(to.lower().strip())
    return {"deleted": count, "recipient": to}


def format_email(row: dict) -> dict:
    """Format a database row into API response."""
    links = []
    try:
        links = json.loads(row.get("links", "[]"))
    except (json.JSONDecodeError, TypeError):
        pass

    return {
        "from": row["sender"],
        "to": row["recipient"],
        "subject": row["subject"],
        "body": row["body_text"],
        "html": row["body_html"],
        "links": links,
        "received_at": row["received_at"],
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=API_HOST, port=API_PORT)
