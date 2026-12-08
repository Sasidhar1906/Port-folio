"""Portfolio backend.

A small FastAPI service that does three things:

* ``POST /api/contact``  – validates and stores messages from the contact form (SQLite)
* ``GET  /api/stats``    – live Codeforces / LeetCode numbers, cached in memory
* ``GET  /``             – serves the static site, so one process runs everything

Configuration is read from environment variables (see ``.env.example``).
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

log = logging.getLogger("portfolio")

BACKEND_DIR = Path(__file__).resolve().parent.parent
SITE_DIR = BACKEND_DIR.parent

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    email      TEXT NOT NULL,
    message    TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


# --------------------------------------------------------------------------- #
# Models
# --------------------------------------------------------------------------- #
class ContactIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: str = Field(max_length=120)
    message: str = Field(min_length=10, max_length=2000)
    website: str = Field(default="", max_length=200)  # honeypot, must stay empty

    @field_validator("name", "email", "message", mode="before")
    @classmethod
    def _strip(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        if not EMAIL_RE.match(v):
            raise ValueError("invalid email address")
        return v


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
class RateLimiter:
    """Sliding-window limiter, per key, in memory (single process)."""

    def __init__(self, limit: int, window_seconds: int) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True


async def fetch_codeforces(client: httpx.AsyncClient, handle: str) -> dict[str, Any]:
    r = await client.get("https://codeforces.com/api/user.info", params={"handles": handle})
    r.raise_for_status()
    user = r.json()["result"][0]
    return {
        "rating": user.get("rating"),
        "max_rating": user.get("maxRating"),
        "rank": user.get("rank"),
    }


LEETCODE_QUERY = """
query ($u: String!) {
  userContestRanking(username: $u) { rating }
  matchedUser(username: $u) { submitStats { acSubmissionNum { difficulty count } } }
}
"""


async def fetch_leetcode(client: httpx.AsyncClient, handle: str) -> dict[str, Any]:
    r = await client.post(
        "https://leetcode.com/graphql",
        json={"query": LEETCODE_QUERY, "variables": {"u": handle}},
        headers={"Referer": "https://leetcode.com"},
    )
    r.raise_for_status()
    data = r.json()["data"]
    ranking = data.get("userContestRanking") or {}
    solved = None
    for row in ((data.get("matchedUser") or {}).get("submitStats") or {}).get("acSubmissionNum") or []:
        if row.get("difficulty") == "All":
            solved = row.get("count")
    rating = ranking.get("rating")
    return {"rating": round(rating) if rating is not None else None, "solved": solved}


# --------------------------------------------------------------------------- #
# App factory
# --------------------------------------------------------------------------- #
def create_app() -> FastAPI:
    db_path = Path(os.getenv("PORTFOLIO_DB", BACKEND_DIR / "data" / "portfolio.db"))
    admin_token = os.getenv("ADMIN_TOKEN", "")
    origins = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
    cf_handle = os.getenv("CODEFORCES_HANDLE", "Sasidhar1906")
    lc_handle = os.getenv("LEETCODE_HANDLE", "sasidhar1906")
    stats_ttl = int(os.getenv("STATS_TTL_SECONDS", "1800"))
    limiter = RateLimiter(int(os.getenv("CONTACT_RATE_LIMIT", "5")), 3600)

    db_path.parent.mkdir(parents=True, exist_ok=True)

    def db() -> sqlite3.Connection:
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        return conn

    with closing(db()) as conn, conn:
        conn.executescript(SCHEMA)

    app = FastAPI(title="Portfolio API", version="1.0.0", docs_url="/api/docs", redoc_url=None,
                  openapi_url="/api/openapi.json")

    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type"],
        )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        return response

    # ------------------------------ API ------------------------------ #
    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/contact", status_code=201)
    def contact(payload: ContactIn, request: Request) -> dict[str, bool]:
        # Bots fill every field. Pretend it worked and store nothing.
        if payload.website:
            return {"ok": True}

        client_ip = request.client.host if request.client else "unknown"
        if not limiter.allow(client_ip):
            raise HTTPException(status_code=429, detail="Too many messages. Please try again later.")

        with closing(db()) as conn, conn:
            conn.execute(
                "INSERT INTO messages (name, email, message, created_at) VALUES (?, ?, ?, ?)",
                (payload.name, payload.email, payload.message, datetime.now(timezone.utc).isoformat()),
            )
        return {"ok": True}

    @app.get("/api/messages")
    def messages(x_admin_token: str = Header(default="")) -> list[dict[str, Any]]:
        """Inbox for the site owner. Disabled unless ADMIN_TOKEN is set."""
        if not admin_token:
            raise HTTPException(status_code=404, detail="Not found")
        if not secrets.compare_digest(x_admin_token.encode(), admin_token.encode()):
            raise HTTPException(status_code=401, detail="Invalid admin token")
        with closing(db()) as conn:
            rows = conn.execute(
                "SELECT id, name, email, message, created_at FROM messages ORDER BY id DESC LIMIT 200"
            ).fetchall()
        return [dict(r) for r in rows]

    cache: dict[str, Any] = {"data": None, "expires": 0.0}
    cache_lock = asyncio.Lock()

    @app.get("/api/stats")
    async def stats() -> dict[str, Any]:
        """Live competitive-programming numbers. A failed source comes back as null."""
        async with cache_lock:
            if cache["data"] is not None and time.monotonic() < cache["expires"]:
                return {**cache["data"], "cached": True}

            async with httpx.AsyncClient(timeout=8, headers={"User-Agent": "portfolio-stats/1.0"}) as client:
                cf, lc = await asyncio.gather(
                    fetch_codeforces(client, cf_handle),
                    fetch_leetcode(client, lc_handle),
                    return_exceptions=True,
                )
            for name, result in (("codeforces", cf), ("leetcode", lc)):
                if isinstance(result, BaseException):
                    log.warning("stats: %s lookup failed: %r", name, result)

            previous = cache["data"] or {}
            data = {
                # keep the last good value when a source is temporarily down
                "codeforces": previous.get("codeforces") if isinstance(cf, BaseException) else cf,
                "leetcode": previous.get("leetcode") if isinstance(lc, BaseException) else lc,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
            }
            failed = isinstance(cf, BaseException) or isinstance(lc, BaseException)
            cache["data"] = data
            cache["expires"] = time.monotonic() + (60 if failed else stats_ttl)
            return {**data, "cached": False}

    # --------------------------- static site --------------------------- #
    # Only index.html and /assets are exposed — never the backend folder.
    if (SITE_DIR / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=SITE_DIR / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(SITE_DIR / "index.html")

    return app


app = create_app()
