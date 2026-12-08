import asyncio
import json
import os
import random
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

DEFAULT_FORWARD_URL = "https://httpbin.org/status/200,500,503"
MAX_ATTEMPTS = 5


class EventIn(BaseModel):
    id: str = Field(min_length=1)
    type: str = Field(min_length=1)
    payload: dict[str, Any]


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect(db_path):
    """Open a connection, commit on success, always close it."""
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 10000")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path):
    with connect(db_path) as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY,
                type TEXT NOT NULL,
                payload TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                attempt_count INTEGER NOT NULL DEFAULT 0,
                last_error TEXT,
                updated_at TEXT NOT NULL
            )
            """
        )


def insert_event(db_path, event_id, event_type, payload):
    with connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO events (id, type, payload, status, attempt_count, updated_at)
            VALUES (?, ?, ?, 'pending', 0, ?)
            ON CONFLICT(id) DO NOTHING
            """,
            (event_id, event_type, json.dumps(payload), now()),
        )
        return cursor.rowcount == 1


def get_event(db_path, event_id):
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM events WHERE id = ?", (event_id,)
        ).fetchone()

    if row is None:
        return None

    event = dict(row)
    event["payload"] = json.loads(event["payload"])
    return event


def get_stats(db_path):
    counts = {"pending": 0, "delivered": 0, "failed": 0}

    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT status, COUNT(*) AS total FROM events GROUP BY status"
        ).fetchall()

    for row in rows:
        counts[row["status"]] = row["total"]

    return counts


def update_event(db_path, event_id, status, attempt_count, last_error):
    with connect(db_path) as conn:
        conn.execute(
            """
            UPDATE events
            SET status = ?, attempt_count = ?, last_error = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, attempt_count, last_error, now(), event_id),
        )


def recent_failures(db_path, limit=20):
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, type, attempt_count, last_error, updated_at
            FROM events
            WHERE status = 'failed'
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    return [dict(row) for row in rows]


def pending_event_ids(db_path):
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT id FROM events WHERE status = 'pending' ORDER BY updated_at"
        ).fetchall()

    return [row["id"] for row in rows]


async def deliver_event(app, event_id):
    """Forward one event, retrying with exponential backoff and jitter."""
    event = await asyncio.to_thread(get_event, app.state.db_path, event_id)
    if event is None or event["status"] != "pending":
        return

    body = {"id": event["id"], "type": event["type"], "payload": event["payload"]}
    last_error = event["last_error"]

    first_attempt = event["attempt_count"] + 1
    for attempt in range(first_attempt, app.state.max_attempts + 1):
        try:
            response = await app.state.http.post(app.state.forward_url, json=body)

            if response.is_success:
                await asyncio.to_thread(
                    update_event,
                    app.state.db_path,
                    event_id,
                    "delivered",
                    attempt,
                    None,
                )
                return

            last_error = f"HTTP {response.status_code}"

        except httpx.HTTPError as error:
            last_error = f"{type(error).__name__}: {error}"

        if attempt < app.state.max_attempts:
            await asyncio.to_thread(
                update_event,
                app.state.db_path,
                event_id,
                "pending",
                attempt,
                last_error,
            )
            delay = app.state.base_backoff * (2 ** (attempt - 1))
            jitter = random.uniform(0, app.state.max_jitter)
            await asyncio.sleep(delay + jitter)

    await asyncio.to_thread(
        update_event,
        app.state.db_path,
        event_id,
        "failed",
        app.state.max_attempts,
        last_error,
    )


def schedule_event(app, event_id):
    task = asyncio.create_task(deliver_event(app, event_id))
    app.state.tasks.add(task)
    task.add_done_callback(app.state.tasks.discard)


def create_app(
    db_path=None,
    forward_url=None,
    max_attempts=MAX_ATTEMPTS,
    base_backoff=0.5,
    max_jitter=0.3,
    transport=None,
):
    db = db_path or os.getenv("EVENTS_DB_PATH", "events.db")
    url = forward_url or os.getenv("FORWARD_URL", DEFAULT_FORWARD_URL)

    @asynccontextmanager
    async def lifespan(app):
        init_db(db)
        app.state.db_path = db
        app.state.forward_url = url
        app.state.max_attempts = max_attempts
        app.state.base_backoff = base_backoff
        app.state.max_jitter = max_jitter
        app.state.tasks = set()
        app.state.http = httpx.AsyncClient(timeout=10, transport=transport)

        for event_id in await asyncio.to_thread(pending_event_ids, db):
            schedule_event(app, event_id)

        yield

        tasks = list(app.state.tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await app.state.http.aclose()

    app = FastAPI(title="Webhook Ingestion Service", lifespan=lifespan)

    @app.post("/events", status_code=202)
    async def create_event(event: EventIn, response: Response):
        created = await asyncio.to_thread(
            insert_event, app.state.db_path, event.id, event.type, event.payload
        )

        if not created:
            response.status_code = 200
            return {"id": event.id, "duplicate": True}

        # Reply immediately; forwarding happens in the background.
        schedule_event(app, event.id)
        return {"id": event.id, "duplicate": False, "status": "pending"}

    @app.get("/events/failed/summary")
    async def failed_summary():
        failures = await asyncio.to_thread(recent_failures, app.state.db_path)
        if not failures:
            return {"count": 0, "summary": "No failed events."}

        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise HTTPException(
                status_code=503,
                detail="Set GROQ_API_KEY to use the failure summary.",
            )

        response = await app.state.http.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": "llama-3.1-8b-instant",
                "messages": [
                    {
                        "role": "user",
                        "content": "Summarize these webhook failures in plain English:\n"
                        + json.dumps(failures),
                    }
                ],
            },
        )
        response.raise_for_status()
        summary = response.json()["choices"][0]["message"]["content"]

        return {"count": len(failures), "summary": summary}

    @app.get("/events/{event_id}")
    async def read_event(event_id: str):
        event = await asyncio.to_thread(get_event, app.state.db_path, event_id)
        if event is None:
            raise HTTPException(status_code=404, detail="Event not found")
        return event

    @app.get("/stats")
    async def read_stats():
        return await asyncio.to_thread(get_stats, app.state.db_path)

    return app


app = create_app()
