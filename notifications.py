"""Owner-reviewed notification outbox. The model can create proposals only."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Annotated
from uuid import uuid4

import httpx
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import InjectedToolCallId, tool


class Outbox:
    def __init__(self, data: Path):
        self.path = data / "notifications.sqlite"
        with closing(self.connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS notices (
                id TEXT PRIMARY KEY, job TEXT, call TEXT, message TEXT, status TEXT,
                UNIQUE(job,call))""")

    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def recover(self):
        with closing(self.connect()) as db, db:
            db.execute("UPDATE notices SET status='uncertain' WHERE status='sending'")

    def list(self, job):
        with closing(self.connect()) as db:
            return [dict(r) for r in db.execute("SELECT id,message,status FROM notices WHERE job=?", (job,))]

    def tool(self):
        @tool
        async def propose_notification(message: str, config: RunnableConfig,
                                       tool_call_id: Annotated[str, InjectedToolCallId]) -> str:
            """Request owner approval of an exact push notification. This only prepares a draft."""
            job = config["configurable"]["sidekick_run"]
            with closing(self.connect()) as db, db:
                db.execute("INSERT OR IGNORE INTO notices VALUES(?,?,?,?,'pending')",
                           (str(uuid4()), job, tool_call_id, message))
                row = db.execute("SELECT id FROM notices WHERE job=? AND call=?", (job, tool_call_id)).fetchone()
            return f"Notification {row['id']} recorded for owner review."
        return propose_notification

    async def decide(self, notice, decision):
        with closing(self.connect()) as db, db:
            row = db.execute("SELECT * FROM notices WHERE id=?", (notice,)).fetchone()
            if not row:
                raise KeyError(notice)
            old = row["status"]
            transitions = {("pending", "reject"): "rejected", ("pending", "approve"): "sending",
                           ("uncertain", "confirm-delivered"): "sent", ("uncertain", "abandon"): "rejected"}
            target = transitions.get((old, decision))
            if not target:
                raise ValueError("Decision incompatible with current delivery state.")
            db.execute("UPDATE notices SET status=? WHERE id=? AND status=?", (target, notice, old))
        if target == "sending":
            # After recording intent, an HTTP timeout or process death has ambiguous delivery.
            target = "uncertain"
            try:
                async with httpx.AsyncClient(timeout=8) as client:
                    res = await client.post("https://api.pushover.net/1/messages.json",
                                            data={"token": os.environ["PUSHOVER_TOKEN"],
                                                  "user": os.environ["PUSHOVER_USER"], "message": row["message"]})
                    if res.is_success and res.json().get("status") == 1:
                        target = "sent"
            except (httpx.HTTPError, ValueError):
                pass  # The owner can reconcile uncertain delivery with the provider.
            finally:
                with closing(self.connect()) as db, db:
                    db.execute("UPDATE notices SET status=? WHERE id=?", (target, notice))
        return {"id": notice, "status": target}


def enabled():
    return all(os.getenv(k) for k in ("SIDEKICK_APPROVAL_TOKEN", "PUSHOVER_TOKEN", "PUSHOVER_USER"))
