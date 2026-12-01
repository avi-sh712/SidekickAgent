"""Exercise the real HTTP entry point and OpenAI client with a loopback model fixture."""
import json
import os
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

import httpx


MARKER_TEXT = "Sidekick replacement test file"


def model_reply(request):
    if "response_format" in request:
        review = {"feedback": "checked", "success_criteria_met": True, "user_input_needed": False, "claimed_files":[]}
        return {"role": "assistant", "content": json.dumps(review)}

    messages = request["messages"]
    latest = messages[-1]
    if latest["role"] == "tool":
        return {"role": "assistant", "content": latest["content"]}
    tools = {
        "write marker": ("write_file", {"file_path": "marker.txt", "text": MARKER_TEXT}),
        "read marker": ("read_file", {"file_path": "marker.txt"}),
        "append marker": ("write_file", {"file_path": "marker.txt", "text": MARKER_TEXT, "append": True}),
    }
    if latest["content"] in tools:
        name, arguments = tools[latest["content"]]
        return {"role": "assistant", "content": None, "tool_calls": [{
            "id": "call_" + uuid4().hex, "type": "function",
            "function": {"name": name, "arguments": json.dumps(arguments)},
        }]}
    remembered = any(m["role"] == "user" and m["content"] == "remember amber" for m in messages)
    return {"role": "assistant", "content": "amber" if remembered else "unknown"}


class ModelEndpoint(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if (getattr(self.server, "pause", False) and request["messages"][-1]["role"] == "tool"):
            self.server.written.set()
            self.server.release.wait(25)
        reply = model_reply(request)
        payload = json.dumps({
            "id": "chatcmpl-local", "object": "chat.completion", "created": 1, "model": "offline",
            "choices": [{"index": 0, "message": reply,
                         "finish_reason": "tool_calls" if "tool_calls" in reply else "stop"}],
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # The crash test deliberately kills the client mid-request.


@contextmanager
def shared_storage(tmp_path):
    if not os.getenv("SIDEKICK_TEST_IMAGE"):
        yield tmp_path
        return
    name = f"sidekick-test-data-{uuid4().hex}"
    subprocess.run(["docker", "volume", "create", name], check=True)
    try:
        yield name
    finally:
        subprocess.run(["docker", "volume", "rm", name], check=True)


@contextmanager
def start_sidekick(data_dir, base_url):
    with socket.socket() as port_probe:
        port_probe.bind(("127.0.0.1", 0))
        port = port_probe.getsockname()[1]
    env = dict(os.environ, DATA_DIR=str(data_dir), PORT=str(port), OPENAI_API_KEY="offline",
               OPENAI_BASE_URL=base_url, LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false")
    image = os.getenv("SIDEKICK_TEST_IMAGE")
    name = f"sidekick-test-{uuid4().hex}"
    if image:
        # The Linux CI runner uses host networking to reach the loopback model server.
        command = ["docker", "run", "--rm", "--name", name, "--network", "host",
                   "-v", f"{data_dir}:/data", "-e", "DATA_DIR=/data",
                   "-e", "PORT", "-e", "OPENAI_API_KEY", "-e", "OPENAI_BASE_URL", image]
    else:
        command = [sys.executable, "start.py"]
    started = time.monotonic()
    proc = subprocess.Popen(command, cwd=Path(__file__).resolve().parents[1], env=env)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=15, trust_env=False) as client:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                assert proc.poll() is None, "Sidekick exited before serving health"
                try:
                    if client.get("/health").is_success:
                        print(f"Sidekick healthy on port {port} after {time.monotonic() - started:.2f}s", flush=True)
                        break
                except httpx.ConnectError:
                    pass
                time.sleep(0.2)
            else:
                raise AssertionError("Sidekick startup timed out")
            yield client, name
    finally:
        if image:
            subprocess.run(["docker", "rm", "-f", name], check=False)
        elif proc.poll() is None:
            proc.kill()
        proc.wait(timeout=15)


def test_chat_survives_process_replacement(tmp_path):
    def send(client, message, conversation):
        result = client.post("/chat", json={"message": message, "source": "cli", "conversation_id": conversation})
        result.raise_for_status()
        return result.json()

    with shared_storage(tmp_path) as storage, ThreadingHTTPServer(("127.0.0.1", 0), ModelEndpoint) as provider:
        thread = threading.Thread(target=provider.serve_forever, daemon=True)
        thread.start()
        base_url = f"http://127.0.0.1:{provider.server_port}/v1"
        try:
            with start_sidekick(storage, base_url) as (first, _):
                assert send(first, "remember amber", "demo") == {"response": "amber"}
                send(first, "write marker", "demo")
            with start_sidekick(storage, base_url) as (second, name):
                assert send(second, "recall", "demo") == {"response": "amber"}
                assert send(second, "recall", "other") == {"response": "unknown"}
                assert send(second, "read marker", "other") == {"response": MARKER_TEXT}
                if os.getenv("SIDEKICK_TEST_IMAGE"):
                    contents = subprocess.check_output(["docker", "exec", name, "cat", "/data/workspace/marker.txt"])
                else:
                    contents = (storage / "workspace" / "marker.txt").read_bytes()
                assert contents == MARKER_TEXT.encode()
        finally:
            provider.shutdown()
            thread.join()


def test_crash_after_write_resumes_same_job(tmp_path):
    with shared_storage(tmp_path) as storage, ThreadingHTTPServer(("127.0.0.1", 0), ModelEndpoint) as provider:
        provider.pause = True
        provider.written = threading.Event()
        provider.release = threading.Event()
        thread = threading.Thread(target=provider.serve_forever, daemon=True)
        thread.start()
        base_url = f"http://127.0.0.1:{provider.server_port}/v1"
        body = {"message": "append marker", "conversation_id": "crash-demo"}
        headers = {"Idempotency-Key": "write-once"}
        try:
            with start_sidekick(storage, base_url) as (first, _):
                result = first.post("/jobs", json=body, headers=headers)
                assert result.status_code == 202
                job = result.json()["id"]
                print(f"DEMO  Queued job {job}", flush=True)
                assert provider.written.wait(12), "worker never reached the post-write checkpoint"
                assert first.get("/schedules").json()
                print("DEMO  The append finished. Killing the worker before its next model response.", flush=True)
            provider.pause = False
            provider.release.set()
            with start_sidekick(storage, base_url) as (second, _):
                assert second.post("/jobs", json=body, headers=headers).json()["id"] == job
                print("DEMO  Replacement started. Repeated submission returned the original job ID.", flush=True)
                for _ in range(100):
                    row = second.get(f"/jobs/{job}", params={"conversation_id": "crash-demo"}).json()
                    if row["status"] == "completed":
                        break
                    time.sleep(.1)
                assert row["status"] == "completed" and row["attempts"] == 2, row
                print(f"DEMO  Job status: {row['status']}. Attempts: {row['attempts']}.", flush=True)
                read = second.post("/chat", json={"message": "read marker", "conversation_id": "reader"})
                assert read.json()["response"] == MARKER_TEXT
                print(f"DEMO  Independent file read: {read.json()['response']!r} (one copy).", flush=True)
                assert second.get("/schedules").json() == []
                print("DEMO  Queue drained. Scheduled wake removed.", flush=True)
        finally:
            provider.release.set()
            provider.shutdown()
            thread.join()
