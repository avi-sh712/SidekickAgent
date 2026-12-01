import asyncio
import json
import logging
from contextlib import asynccontextmanager
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from artifacts import write_tool, verified
from hosted_browser import fetch_html
from notifications import Outbox
from server import create_app
from sidekick import EvaluatorOutput
from test_maritime import offline, OfflineReviewer, OfflineWorker
from telemetry import RunEvents


def invoke_tool(tool, name, args, run="job", call="one"):
    return asyncio.run(tool.ainvoke({"type": "tool_call", "id": call, "name": name, "args": args},
                                    config={"configurable": {"sidekick_run": run}}))


def test_write_replay_and_evidence(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    writer = write_tool(root)
    args = {"file_path": "notes", "text": "once", "append": True}
    receipt = invoke_tool(writer, "write_file", args).artifact
    assert invoke_tool(writer, "write_file", args).artifact == receipt
    assert (root / "notes").read_text() == "once"
    assert verified(root, receipt)
    (root / "notes").write_text("changed")
    assert not verified(root, receipt)
    assert not invoke_tool(writer, "write_file", args).artifact


def test_reviewer_cannot_accept_missing_file(offline, monkeypatch):
    async def claim(self, messages):
        return AIMessage("I wrote missing.txt.")

    async def accept(self, messages):
        return EvaluatorOutput(claimed_files=["missing.txt"], feedback="done", success_criteria_met=True,
                               user_input_needed=False)

    monkeypatch.setattr(OfflineWorker, "ainvoke", claim)
    monkeypatch.setattr(OfflineReviewer, "ainvoke", accept)
    with TestClient(create_app()) as client:
        res = client.post("/chat", json={"message": "save", "conversation_id": "demo"})
        assert "lacks verified" in res.json()["response"]


def test_owner_approvals(offline, monkeypatch):
    monkeypatch.setenv("SIDEKICK_APPROVAL_TOKEN", "test-owner")
    monkeypatch.setenv("PUSHOVER_TOKEN", "test-provider")
    monkeypatch.setenv("PUSHOVER_USER", "test-target")

    async def propose(self, messages):
        if messages[-1].type == "tool":
            return AIMessage("Prepared the draft.")
        return AIMessage("", tool_calls=[{"name": "propose_notification", "id": "n1", "args": {"message": "ready"}}])
    monkeypatch.setattr(OfflineWorker, "ainvoke", propose)
    with TestClient(create_app()) as client:
        body = {"message": "notify", "conversation_id": "owner"}
        key = {"Idempotency-Key": "notify-once"}
        job = client.post("/jobs", json=body, headers=key).json()["id"]
        assert job in client.post("/chat", json=body, headers=key).json()["response"]
        base = f"/jobs/{job}/notifications"
        assert client.get(base).status_code == 403
        auth = {"Authorization": "Bearer test-owner"}
        notices = client.get(base, headers=auth).json()
        assert len(notices) == 1
        url = f"{base}/{notices[0]['id']}/"
        params = {"conversation_id": "owner"}
        with patch("notifications.httpx.AsyncClient.post", side_effect=httpx.ReadTimeout("test")) as send:
            assert client.post(url+"approve", headers=auth, params=params).json()["status"] == "uncertain"
            assert client.post(url+"approve", headers=auth, params=params).status_code == 409
            assert client.post(url+"confirm-delivered", headers=auth, params=params).json()["status"] == "sent"
            assert send.call_count == 1
        assert client.get(f"/jobs/{job}", params=params).json()["status"] == "completed"


def test_queue_conflicts_cancel_and_retry(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    class Agent:
        async def run(self, message, conversation_id, *, job_id):
            if message == "slow":
                await asyncio.sleep(0.2)
            if message == "failure":
                raise TimeoutError()
            return {"response": "ok", "evaluation": "", "status": "completed"}

    @asynccontextmanager
    async def open_agent():
        yield Agent()

    with TestClient(create_app(open_agent)) as client:
        params = {"conversation_id": "owner"}
        headers = {"Idempotency-Key": "same"}
        client.post("/jobs", json={**params, "message": "slow"})
        body = {**params, "message": "queued"}
        job = client.post("/jobs", json=body, headers=headers).json()["id"]
        assert client.post("/jobs", json={**params, "message": "different"}, headers=headers).status_code == 409
        assert client.get(f"/jobs/{job}", params={"conversation_id":"other"}).status_code == 404
        assert client.delete(f"/jobs/{job}", params=params).json()["status"] == "cancelled"
        failed = {**params, "message": "failure"}
        result = client.post("/jobs", json=failed, headers={"Idempotency-Key":"fails"}).json()
        assert client.post("/chat", json=failed, headers={"Idempotency-Key":"fails"}).status_code == 502
        assert client.get(f"/jobs/{result['id']}", params=params).json()["attempts"] == 3


def test_browser_policy_before_connect():
    with pytest.raises(ValueError):
        fetch_html("https://unlisted.example/", {"allowed.example"})
    with patch("hosted_browser.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 443))]):
        with pytest.raises(ValueError):
            fetch_html("https://allowed.example/", {"allowed.example"})


def test_callback_log_omits_private_tool_input_and_output(caplog):
    events = RunEvents("test-job")
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        asyncio.run(events.on_tool_start({"name":"read_file"}, "private-input", run_id="call"))
        asyncio.run(events.on_tool_end("private-output", run_id="call"))
    record = json.loads(caplog.records[-1].message)
    assert record["event"] == "tool" and record["name"] == "read_file"
    assert record["duration_ms"] >= 0 and "private-" not in caplog.text
