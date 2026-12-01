"""Opt-in lifecycle acceptance and latency measurements on a dedicated Maritime pilot."""
import argparse
import json
import math
import re
import shutil
import statistics
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def cli(*args, timeout=120):
    exe = shutil.which("maritime")
    prefix = [exe] if exe else [shutil.which("npx.cmd") or shutil.which("npx"), "--yes", "--package", "maritime-cli", "maritime"]
    if not prefix[0]:
        raise RuntimeError("Install maritime-cli or npm.")
    result = subprocess.run([*prefix, *args, "--json"], capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"Maritime {args[0]} exited {result.returncode}")
    return json.loads(result.stdout)


def wait_sleep(agent):
    cli("sleep", agent)
    for _ in range(30):
        status = cli("status", agent)
        if any(str(status.get(k, "")).lower() in {"sleeping", "asleep", "suspended"} for k in ("state","status","lifecycleState")):
            return
        time.sleep(2)
    raise RuntimeError("Sleep state was not confirmed")


def stats(rows):
    values = sorted(x["seconds"] for x in rows if x.get("ok"))
    return {"requests": len(rows), "succeeded": len(values), "failures": len(rows)-len(values),
            "median_seconds": statistics.median(values) if values else None,
            "p95_seconds": values[math.ceil(.95*len(values))-1] if values else None}


def run(args):
    thread = "lifecycle-" + uuid4().hex
    value = uuid4().hex
    path = thread + ".txt"
    report = {"agent": args.agent, "started_utc": datetime.now(timezone.utc).isoformat(),
              "model": args.model, "samples": [], "checks": {}, "vm_wake_seconds": None}
    def save():
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    def chat(text, conversation):
        def turn(message):
            return cli("chat", args.agent, message, "--conversation-id", conversation)["response"].strip()
        reply = turn(text)
        pending = re.fullmatch(r"Job ([0-9a-f-]{36}) is continuing\. Send /status \1 to check it\.", reply)
        if pending:
            job = pending.group(1)
            deadline = time.monotonic() + 200
            while time.monotonic() < deadline:
                time.sleep(2)
                reply = turn("/status " + job)
                if reply not in (f"Job {job}: {s}." for s in ("queued", "retrying", "running")):
                    return reply
            raise RuntimeError("Job did not finish within pilot observation window")
        return reply
    def check(label, passed):
        report["checks"][label] = passed
        save()
        if not passed:
            raise RuntimeError(label)
    try:
        initial = cli("status", args.agent)
        report["agent_id"] = initial.get("id") or initial.get("agent_id")
        check("agent_identity_available", bool(report["agent_id"]))
        chat(f"Remember the voyage code {value}. Write only that code into {path}.", thread)
        def persistence(stage):
            check(stage+"_memory", value in chat("Return only my voyage code from conversation memory.", thread))
            check(stage+"_file", value in chat(f"Read {path} using the file tool. Return its contents.", uuid4().hex))
        persistence("awake")
        check("independent_history", value not in chat("Without tools, what voyage code did I give you?", uuid4().hex))
        for _ in range(args.samples):
            for mode in ("awake", "sleep"):
                row = {"mode": mode, "ok": False}
                try:
                    if mode == "sleep":
                        wait_sleep(args.agent)
                    started = time.monotonic()
                    row["ok"] = chat("Reply with exactly READY.", uuid4().hex) == "READY"
                    row["seconds"] = round(time.monotonic()-started, 3)
                except (RuntimeError, KeyError, ValueError, subprocess.TimeoutExpired) as exc:
                    row["error_type"] = type(exc).__name__
                report["samples"].append(row)
                save()
        check("awake_and_sleep_probes", all(x["ok"] for x in report["samples"]))
        persistence("after_wake")
        if args.redeploy:
            cli("deploy", args.agent, "--source", "github", "--repo", args.repo, "--branch", args.branch,
                "--wait", timeout=900)
            final = cli("status", args.agent)
            check("same_agent", (final.get("id") or final.get("agent_id")) == report["agent_id"])
            persistence("after_redeploy")
    finally:
        report["summary"] = {m: stats([x for x in report["samples"] if x["mode"] == m]) for m in ("awake","sleep")}
        save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent", required=True, help="Dedicated private pilot to suspend")
    parser.add_argument("--model", required=True, help="Configured model label for the report")
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--redeploy", action="store_true")
    parser.add_argument("--repo", default="https://github.com/avi-sh712/SidekickAgent")
    parser.add_argument("--branch", default="feat/maritime-integration")
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("--samples must be positive")
    if args.output.exists():
        parser.error("Choose a new results file")
    run(args)
