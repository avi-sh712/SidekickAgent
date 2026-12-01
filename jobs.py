"""Durable FIFO for a private, single-worker Sidekick deployment."""
import asyncio
import json
import logging
import sqlite3
import time
from contextlib import closing, suppress
from pathlib import Path
from uuid import uuid4


def event(event_type, **fields):
    logging.getLogger("uvicorn.error").info(json.dumps({"event": event_type, **fields}))


class Jobs:
    max_attempts = 3

    def __init__(self, data: Path, agent):
        data.mkdir(parents=True, exist_ok=True)
        self.path = data / "jobs.sqlite"
        self.agent = agent
        self.wake = asyncio.Event()
        # A separate SQLite file provides a cross-process lock released by the OS
        # after a crash. No live worker can lose ownership during VM suspension.
        self.owner = sqlite3.connect(data / "worker-lock.sqlite", timeout=0)
        try:
            self.owner.execute("BEGIN EXCLUSIVE")
            with closing(self.connect()) as db, db:
                db.execute("""CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, conversation TEXT NOT NULL, message TEXT NOT NULL,
                    request_key TEXT, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                    response TEXT, UNIQUE(conversation, request_key))""")
                db.execute("""UPDATE jobs SET status=CASE WHEN attempts>=? THEN 'failed'
                              ELSE 'retrying' END WHERE status='running'""", (self.max_attempts,))
        except BaseException:
            self.owner.close()
            raise
        self.task = asyncio.create_task(self.work())

    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    async def close(self):
        self.task.cancel()
        try:
            with suppress(asyncio.CancelledError):
                await self.task
        finally:
            self.owner.close()

    def submit(self, conversation, message, key):
        with closing(self.connect()) as db, db:
            row = db.execute("SELECT id,message FROM jobs WHERE conversation=? AND request_key=?",
                             (conversation, key)).fetchone()
            if row:
                if row["message"] != message:
                    raise ValueError("Idempotency key already used for a different message")
                return row["id"]
            job_id = str(uuid4())
            db.execute("INSERT INTO jobs(id,conversation,message,request_key,status) VALUES(?,?,?,?,'queued')",
                       (job_id, conversation, message, key))
        self.wake.set()
        return job_id

    def get(self, job_id, conversation):
        with closing(self.connect()) as db:
            row = db.execute("SELECT id,status,attempts,response FROM jobs WHERE id=? AND conversation=?",
                             (job_id, conversation)).fetchone()
            return dict(row) if row else None

    def pending(self):
        with closing(self.connect()) as db:
            return bool(db.execute("SELECT 1 FROM jobs WHERE status IN ('queued','running','retrying') LIMIT 1").fetchone())

    def cancel(self, job_id, conversation):
        with closing(self.connect()) as db, db:
            return db.execute("UPDATE jobs SET status='cancelled' WHERE id=? AND conversation=? AND status='queued'",
                              (job_id, conversation)).rowcount == 1

    def claim(self):
        with closing(self.connect()) as db, db:
            row = db.execute("SELECT * FROM jobs WHERE status IN ('queued','retrying') ORDER BY rowid LIMIT 1").fetchone()
            if row:
                db.execute("UPDATE jobs SET attempts=attempts+1,status='running' WHERE id=?", (row["id"],))
            return row

    async def work(self):
        while True:
            self.wake.clear()
            row = self.claim()
            if not row:
                await self.wake.wait()
                continue
            started = time.monotonic()
            attempt = row["attempts"] + 1
            response = None
            try:
                async with asyncio.timeout(180):
                    result = await self.agent.run(row["message"], row["conversation"], job_id=row["id"])
                status = result["status"]
                response = result["response"]
                if status == "limit_reached" and result["evaluation"]:
                    response = f"Verification stopped: {result['evaluation']}\n\nLast answer: {response}"
            except Exception as error:
                code = getattr(error, "status_code", None)
                transient = code is None or code >= 500 or code in (408, 409, 429)
                status = "retrying" if transient and attempt < self.max_attempts else "failed"
                event("job_error", job_id=row["id"], error_type=type(error).__name__, attempt=attempt)
            with closing(self.connect()) as db, db:
                db.execute("UPDATE jobs SET status=?,response=? WHERE id=?", (status, response, row["id"]))
            event("job_attempt", job_id=row["id"], status=status, attempt=attempt,
                  duration_ms=round((time.monotonic()-started)*1000))
            if status == "retrying":
                await asyncio.sleep(attempt)
