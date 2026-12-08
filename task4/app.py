import json
import os
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field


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


def create_app(db_path=None):
    db = db_path or os.getenv("EVENTS_DB_PATH", "events.db")

    @asynccontextmanager
    async def lifespan(app):
        init_db(db)
        app.state.db_path = db
        yield

    app = FastAPI(title="Webhook Ingestion Service", lifespan=lifespan)

    @app.post("/events", status_code=202)
    async def create_event(event: EventIn, response: Response):
        created = insert_event(app.state.db_path, event.id, event.type, event.payload)

        if not created:
            response.status_code = 200
            return {"id": event.id, "duplicate": True}

        return {"id": event.id, "duplicate": False, "status": "pending"}

    @app.get("/events/{event_id}")
    async def read_event(event_id: str):
        event = get_event(app.state.db_path, event_id)
        if event is None:
            raise HTTPException(status_code=404, detail="Event not found")
        return event

    @app.get("/stats")
    async def read_stats():
        return get_stats(app.state.db_path)

    return app


app = create_app()
