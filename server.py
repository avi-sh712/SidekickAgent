import asyncio
import os
from hmac import compare_digest
from typing import Literal
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from jobs import Jobs
from notifications import Outbox
from sidekick import Sidekick


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    conversation_id: str = Field(min_length=1)
    source: str = "api"


def create_app(open_agent=None, timeout_seconds=25):
    @asynccontextmanager
    async def lifespan(app):
        async with (open_agent() if open_agent else Sidekick.open(hosted=True)) as agent:
            data = Path(os.getenv("DATA_DIR", "data"))
            jobs = Jobs(data, agent)
            app.state.jobs = jobs
            try:
                app.state.outbox = Outbox(data)
                app.state.outbox.recover()
                yield
            finally:
                await jobs.close()

    app = FastAPI(lifespan=lifespan)

    def lookup(job_id, conversation):
        row = app.state.jobs.get(job_id, conversation)
        if not row:
            raise HTTPException(404, "Unknown job for this conversation.")
        if row["status"] == "completed":
            notices = app.state.outbox.list(job_id)
            if any(n["status"] in ("pending", "sending", "uncertain") for n in notices):
                row.update(status="awaiting_approval", response=f"Job {job_id} is awaiting owner review.")
        return row

    def require_owner(authorization):
        token = os.getenv("SIDEKICK_APPROVAL_TOKEN")
        if not token or not compare_digest((authorization or "").encode(), f"Bearer {token}".encode()):
            raise HTTPException(403, "Owner approval credential required.")

    @app.get("/jobs/{job_id}/notifications")
    async def proposals(job_id: str, authorization: str | None = Header(None)):
        require_owner(authorization)
        return app.state.outbox.list(job_id)

    @app.post("/jobs/{job_id}/notifications/{notice}/{decision}")
    async def decide(job_id: str, notice: str, decision: Literal["approve","reject","confirm-delivered","abandon"],
                     conversation_id: str, authorization: str | None = Header(None)):
        require_owner(authorization)
        if lookup(job_id, conversation_id)["status"] != "awaiting_approval":
            raise HTTPException(409, "This job is not awaiting a decision.")
        if notice not in {n["id"] for n in app.state.outbox.list(job_id)}:
            raise HTTPException(404, "Unknown notification.")
        try:
            return await app.state.outbox.decide(notice, decision)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None

    def submit(body, key):
        try:
            return app.state.jobs.submit(body.conversation_id, body.message, key)
        except ValueError as error:
            raise HTTPException(409, str(error)) from None

    @app.get("/health")
    async def health():
        return {"status": "healthy"}

    @app.get("/schedules")
    async def schedules():
        return ([{"id": "sidekick-queue", "cron": "*/5 * * * *", "tz": "UTC", "enabled": True}]
                if app.state.jobs.pending() else [])

    @app.post("/jobs", status_code=202)
    async def enqueue(body: ChatRequest, idempotency_key: str | None = Header(None)):
        return lookup(submit(body, idempotency_key), body.conversation_id)

    @app.get("/jobs/{job_id}")
    async def status(job_id: str, conversation_id: str):
        return lookup(job_id, conversation_id)

    @app.delete("/jobs/{job_id}")
    async def cancel(job_id: str, conversation_id: str):
        lookup(job_id, conversation_id)
        if not app.state.jobs.cancel(job_id, conversation_id):
            raise HTTPException(409, "Only queued jobs can be cancelled.")
        return lookup(job_id, conversation_id)

    @app.post("/chat")
    async def chat(body: ChatRequest, idempotency_key: str | None = Header(None)):
        if body.message.startswith("/status "):
            row = lookup(body.message[8:].strip(), body.conversation_id)
            return {"response": row["response"] or f"Job {row['id']}: {row['status']}."}
        job_id = submit(body, idempotency_key)
        try:
            async with asyncio.timeout(timeout_seconds):
                while True:
                    row = lookup(job_id, body.conversation_id)
                    if row["response"] is not None:
                        return {"response": row["response"]}
                    if row["status"] in ("failed", "cancelled"):
                        raise HTTPException(502, f"Job {job_id}: {row['status']}.")
                    await asyncio.sleep(0.025)
        except TimeoutError:
            return {"response": f"Job {job_id} is continuing. Send /status {job_id} to check it."}

    return app


app = create_app()
