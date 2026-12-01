import asyncio
from contextlib import asynccontextmanager

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

import sidekick
from server import create_app
from sidekick import EvaluatorOutput


class OfflineWorker:
    async def ainvoke(self, messages):
        latest = messages[-1]
        if isinstance(latest, ToolMessage):
            return AIMessage("The file was written.")
        if latest.content == "write":
            return AIMessage("", tool_calls=[{"name": "write_file", "id": "call-1",
                                              "args": {"file_path": "demo.txt", "text": "persistent"}}])
        if latest.content == "too many tools":
            return AIMessage("", tool_calls=[
                {"name": "write_file", "id": f"call-{i}", "args": {"file_path": "never.txt", "text": "x"}}
                for i in range(11)
            ])
        if latest.content == "recall":
            seen = any(isinstance(m, HumanMessage) and m.content == "remember indigo" for m in messages)
            return AIMessage("indigo" if seen else "unknown")
        return AIMessage(str(latest.content))


class OfflineReviewer:
    def __init__(self):
        self.reviews = []

    async def ainvoke(self, messages):
        transcript = messages[-1].content
        self.reviews.append(transcript)
        return EvaluatorOutput(feedback="reviewed", user_input_needed=False, claimed_files=[],
                               success_criteria_met="keep revising" not in transcript)


@pytest.fixture
def offline(tmp_path, monkeypatch):
    reviewer = OfflineReviewer()

    class OfflineModel:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            return OfflineWorker()

        def with_structured_output(self, schema):
            return reviewer

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.setattr(sidekick, "ChatOpenAI", OfflineModel)
    return tmp_path, reviewer


def chat(client, message, conversation_id="alpha", **extra):
    response = client.post("/chat", json={"message": message, "conversation_id": conversation_id,
                                          "source": "cli", **extra})
    assert response.status_code == 200, response.text
    return response.json()["response"]


def test_restart_recall_and_files(offline):
    directory, reviewer = offline
    with TestClient(create_app()) as first:
        assert first.get("/health").json() == {"status": "healthy"}
        assert chat(first, "remember indigo", context={"token": "TURN_ONLY_SECRET"}) == "remember indigo"
        assert chat(first, "write") == "The file was written."
        assert "tool write_file" in reviewer.reviews[-1]
    with TestClient(create_app()) as restarted:
        assert chat(restarted, "recall") == "indigo"
        assert chat(restarted, "recall", "beta") == "unknown"
    assert (directory / "workspace" / "demo.txt").read_text() == "persistent"
    assert all("TURN_ONLY_SECRET" not in review for review in reviewer.reviews)
    assert b"TURN_ONLY_SECRET" not in (directory / "checkpoints.sqlite").read_bytes()


def test_request_validation_and_budgets(offline):
    directory, reviewer = offline
    with TestClient(create_app()) as client:
        assert client.post("/chat", json={"message": "hi"}).status_code == 422
        assert client.post("/chat", json={"message": "", "conversation_id": "id"}).status_code == 422
        assert "Verification stopped" in chat(client, "keep revising")
        assert len(reviewer.reviews) == 4
        assert "tool-call limit" in chat(client, "too many tools", "beta")
        assert not (directory / "workspace" / "never.txt").exists()


def test_timeout_returns_durable_job(tmp_path, monkeypatch):
    import time
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    class SlowAgent:
        async def run(self, message, conversation_id, *, job_id):
            if message == "slow":
                await asyncio.sleep(1)
            return {"response": "ok", "evaluation": "", "status": "completed"}

    @asynccontextmanager
    async def open_agent():
        yield SlowAgent()

    with TestClient(create_app(open_agent, timeout_seconds=0.05)) as client:
        response = client.post("/chat", json={"message": "slow", "conversation_id": "id"})
        assert response.status_code == 200
        job = response.json()["response"].split()[1]
        for _ in range(80):
            row = client.get(f"/jobs/{job}", params={"conversation_id": "id"}).json()
            if row["status"] == "completed":
                break
            time.sleep(0.025)
        assert row["response"] == "ok"
        assert chat(client, "fast") == "ok"
