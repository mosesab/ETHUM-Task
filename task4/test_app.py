import time
from concurrent.futures import ThreadPoolExecutor

import httpx
from fastapi.testclient import TestClient

from app import connect, create_app, init_db


def wait_until(condition, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return
        time.sleep(0.01)
    raise AssertionError("Timed out waiting for a background condition")


def test_validation_rejects_bad_bodies(tmp_path):
    transport = httpx.MockTransport(lambda request: httpx.Response(200))
    app = create_app(db_path=str(tmp_path / "events.db"), transport=transport)

    with TestClient(app) as client:
        assert client.post("/events", json={"id": "e1", "payload": {}}).status_code == 422
        assert client.post("/events", json={"id": "e1", "type": "x", "payload": "no"}).status_code == 422
        assert client.post("/events", json={"type": "x", "payload": {}}).status_code == 422


def test_idempotency_sequential_and_concurrent(tmp_path):
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return httpx.Response(200)

    app = create_app(
        db_path=str(tmp_path / "events.db"),
        base_backoff=0.01,
        max_jitter=0,
        transport=httpx.MockTransport(handler),
    )
    body = {"id": "evt_dup", "type": "lead.created", "payload": {"lead": 42}}

    with TestClient(app) as client:
        with ThreadPoolExecutor(max_workers=6) as pool:
            responses = list(pool.map(lambda _: client.post("/events", json=body), range(6)))

        duplicates = [response.json()["duplicate"] for response in responses]
        assert duplicates.count(False) == 1
        assert duplicates.count(True) == 5

        again = client.post("/events", json=body)
        assert again.status_code == 200
        assert again.json()["duplicate"] is True

        wait_until(lambda: client.get("/events/evt_dup").json()["status"] == "delivered")
        assert calls == 1
        assert client.get("/stats").json() == {"pending": 0, "delivered": 1, "failed": 0}


def test_retries_then_succeeds(tmp_path):
    outcomes = iter([500, 503, 200])
    transport = httpx.MockTransport(lambda request: httpx.Response(next(outcomes)))
    app = create_app(
        db_path=str(tmp_path / "events.db"),
        base_backoff=0.01,
        max_jitter=0,
        transport=transport,
    )

    with TestClient(app) as client:
        response = client.post(
            "/events",
            json={"id": "evt_retry", "type": "invoice.paid", "payload": {"amount": 10}},
        )
        assert response.status_code == 202

        wait_until(lambda: client.get("/events/evt_retry").json()["status"] == "delivered")
        event = client.get("/events/evt_retry").json()
        assert event["attempt_count"] == 3
        assert event["last_error"] is None


def test_five_failures_mark_event_failed(tmp_path):
    attempts = 0

    def handler(request):
        nonlocal attempts
        attempts += 1
        return httpx.Response(503)

    app = create_app(
        db_path=str(tmp_path / "events.db"),
        base_backoff=0.01,
        max_jitter=0,
        transport=httpx.MockTransport(handler),
    )

    with TestClient(app) as client:
        client.post("/events", json={"id": "evt_fail", "type": "lead.created", "payload": {}})

        wait_until(lambda: client.get("/events/evt_fail").json()["status"] == "failed")
        event = client.get("/events/evt_fail").json()
        assert attempts == 5
        assert event["attempt_count"] == 5
        assert event["last_error"] == "HTTP 503"
        assert client.get("/stats").json() == {"pending": 0, "delivered": 0, "failed": 1}


def test_restart_resumes_pending_events(tmp_path):
    db_path = str(tmp_path / "events.db")
    init_db(db_path)

    with connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO events
                (id, type, payload, status, attempt_count, last_error, updated_at)
            VALUES
                ('evt_recover', 'lead.created', '{}', 'pending', 2, 'HTTP 500', '2026-01-01')
            """
        )

    transport = httpx.MockTransport(lambda request: httpx.Response(200))
    app = create_app(
        db_path=db_path,
        base_backoff=0.01,
        max_jitter=0,
        transport=transport,
    )

    with TestClient(app) as client:
        wait_until(lambda: client.get("/events/evt_recover").json()["status"] == "delivered")
        assert client.get("/events/evt_recover").json()["attempt_count"] == 3


def insert_failed_event(db_path):
    with connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO events
                (id, type, payload, status, attempt_count, last_error, updated_at)
            VALUES
                ('e1', 't', '{}', 'failed', 5, 'HTTP 503', '2026-01-01')
            """
        )


def test_failed_summary_without_api_key(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    transport = httpx.MockTransport(lambda request: httpx.Response(200))
    app = create_app(db_path=str(tmp_path / "events.db"), transport=transport)

    with TestClient(app) as client:
        empty = client.get("/events/failed/summary")
        assert empty.status_code == 200
        assert empty.json() == {"count": 0, "summary": "No failed events."}

        insert_failed_event(app.state.db_path)

        response = client.get("/events/failed/summary")
        assert response.status_code == 503


def test_failed_summary_uses_gemini(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    def handler(request):
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "All deliveries failed."}]}}]},
        )

    app = create_app(
        db_path=str(tmp_path / "events.db"),
        transport=httpx.MockTransport(handler),
    )

    with TestClient(app) as client:
        insert_failed_event(app.state.db_path)

        response = client.get("/events/failed/summary")
        assert response.status_code == 200
        assert response.json() == {"count": 1, "summary": "All deliveries failed."}
