# ETHUM Dev Intern Technical Assessment

Four tasks, one folder each. Tasks 1 and 2 are algorithms, task 3 is a CSV
pipeline, and task 4 is a small webhook service.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Python 3.11+.

## Layout

```text
task1/solution.py          word reconstruction
task1/test_solution.py     12 tests
task2/rate_limiter.py      sliding window rate limiter
task2/test_rate_limiter.py 10 tests
task3/pipeline.py          contact cleaning CLI
task3/contacts.csv         sample input
task3/test_pipeline.py     7 tests
task4/app.py               FastAPI webhook service
task4/test_app.py          6 tests
```

---

## Task 1: Rebuild the Word

```bash
pytest task1/test_solution.py -v
```

Each rule is a directed edge. Because every letter appears once in the word,
a letter can have at most one follower and at most one letter before it. The
solution stores those two maps, rejects conflicting or duplicate-with-different
edges, finds the single letter with nothing before it, and walks the chain.
If the walk does not visit every letter, the rules describe a cycle or more
than one word, so the answer is `IMPOSSIBLE`.

Time is **O(n)** (one pass over the rules, then at most 26 steps). Extra space
is **O(1)** because there are at most 26 letters.

---

## Task 2: API Rate Limiter

```bash
pytest task2/test_rate_limiter.py -v
```

`rejected` keeps a deque of accepted timestamps. Before each request it drops
timestamps that are outside `(t - W, t]`, accepts when the deque has fewer than
`N` entries, and records the index otherwise. Rejected requests are never added,
so they do not count. `rejected_per_client` does the same with one deque per
client id. Every timestamp is added and removed at most once, so the total time
is **O(n)**.

**Multiple servers:** put each client's accepted timestamps in a Redis sorted
set keyed by client id. A small Lua script removes entries `<= t - W`, checks the
count against `N`, and adds the new timestamp, all in one atomic step. Every
server then shares the same limit without race conditions.

---

## Task 3: Messy Contact Data Pipeline

```bash
cd task3
python pipeline.py contacts.csv
pytest test_pipeline.py -v
```

This writes `clean.csv` and `rejected.csv` in the current directory. Rows with a
missing/invalid email or an invalid date go to `rejected.csv` with a reason.
The email check is plain string logic (exactly one `@`, non-empty parts, a dot in
the domain) instead of a regex, and the date check is a strict `YYYY-MM-DD`
parse. Rows are grouped by email, sorted oldest first, and a newer non-empty
value overwrites the old one; an empty newer field keeps the older value. A
broken row is rejected and the file keeps going.

**5 GB file:** do not hold every contact in memory. Stream the input, write
rejections immediately, and hash-partition valid rows into a few temporary shard
files by email. Each shard can then be sorted and merged on its own, using
bounded memory (or SQLite/DuckDB on disk).

---

## Task 4: Webhook Ingestion Service

```bash
cd task4
python app.py
```

The service starts on `http://127.0.0.1:8000`.

The SQLite file defaults to `events.db`; override it with `EVENTS_DB_PATH`.
The forward target defaults to `https://httpbin.org/status/200,500,503`; override
it with `FORWARD_URL`.

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/events` | Accept an event and return immediately |
| GET | `/events/{id}` | Status, attempt count and last error |
| GET | `/stats` | Counts by `pending`, `delivered`, `failed` |
| GET | `/events/failed/summary` | Optional plain-English failure summary |

```bash
curl -X POST http://127.0.0.1:8000/events \
  -H "Content-Type: application/json" \
  -d '{"id":"evt_123","type":"lead.created","payload":{"email":"a@b.com"}}'

curl http://127.0.0.1:8000/events/evt_123
curl http://127.0.0.1:8000/stats
```

Bad bodies get a 422 from the request model. The `id` is the SQLite primary key,
so `INSERT ... ON CONFLICT DO NOTHING` makes duplicate requests safe, including
two at the same time; the caller gets `"duplicate": true`. Accepted events are
forwarded by an asyncio background task, so POST does not wait. A failed forward
is retried up to 5 times with exponential backoff and jitter, then marked
`failed`. On startup the service scans pending rows and resumes them.

The summary endpoint uses Gemini's free tier. Export a key before starting the
server (it is never stored in the repo):

```bash
export GEMINI_API_KEY="your_key_here"
```

```bash
pytest task4/test_app.py -v
```

**Before production:**

1. Move storage to PostgreSQL and retries to a durable queue or broker. In-process
   asyncio tasks are lost on a crash and cannot be shared by several servers.
2. Add authentication (webhook signatures or API keys), ingress rate limits,
   outbound timeouts/circuit breakers, and a dead-letter queue with alerting.
3. Add structured logs with correlation ids, metrics for latency and failure
   rate, `/healthz` and `/readyz` checks, and database migrations.
