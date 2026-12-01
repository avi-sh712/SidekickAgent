# Sidekick × Maritime implementation plan

## First milestone

Run one two-turn conversation through the same HTTP interface locally and in a container. Stop the service, start a fresh instance using the same storage and recover the conversation. Repeat with a different conversation ID and verify it starts with independent history. This exercises the integration boundary the rest of the project depends on.

## Repository assessment

Baseline inspected at `3ec7d3b` on `main`. The original worker, tool node and structured evaluator already form a useful LangGraph. Keep that graph and the Gradio interface.

| Baseline finding | Consequence | Branch change or next action |
| --- | --- | --- |
| The project and version file select Python 3.14, while Docker starts from 3.11 and uses a floating uv image. | Local and container runs can select different interpreters. The baseline installed locally and emitted a Python 3.14 compatibility warning. | Align on 3.12 and use one uv lockfile. Separate UI and browser extras from the API image. |
| Importing the module initializes Serper. Startup also launches visible Chromium. | Reproduced an import failure without a Serper key, before a chat could start. | Register search only with a key. Headless browsing is available as a local Gradio option. |
| The graph generates an instance UUID, uses MemorySaver, and returns Gradio rows by indexing the last two messages. | Recreating the agent loses the thread. Tool or evaluator changes can return the wrong message. | Give both frontends a shared async run method with named result fields. Key SQLite checkpoints by conversation ID. |
| The evaluator omits tool messages and accepts the worker's claims about files. | A claimed write can receive a passing review without evidence. | Pass current-turn tool results to the reviewer and cap execution. Add deterministic artifact checks before relying on reviews for completion guarantees. |
| The tool list includes an unrestricted Python REPL and unconditional Pushover. Gmail is an unused import. | A model can execute with the application's privileges or send a notification without approval. | Omit REPL and outbound notifications from the MVP. Restore notifications behind approval and deduplication. |
| Docker starts Gradio on 7860. The repository already contains FastAPI, Uvicorn, a lockfile and a basic .dockerignore. | A working Gradio page cannot receive Maritime chat traffic. | Start the API on the injected port. Extend the existing build exclusions. |

## Architecture and ownership

Maritime chat → FastAPI → Sidekick.run → worker ↔ tools → evaluator → response. The evaluator can request a revision. Local Gradio calls the same run method. Each deployment serves one trusted owner with one active API turn and one Uvicorn worker. Conversation IDs select model history. Files belong to the owner and are shared across that owner's conversations.

The agent owns checkpoints, artifacts, tool permissions, retry decisions and job records. The platform owns VM lifecycle, routing and persistent storage. In the container, `DATA_DIR=/data`. The SQLite file is `/data/checkpoints.sqlite` and files go in `/data/workspace`. The optional per-turn Maritime context is ignored. The HTTP budget is 25 seconds including queue time, leaving margin for the platform's 30-second deadline. Slow turns now return a durable job ID. The recovery worker resumes from synchronous checkpoints and verifies filesystem writes on disk.

Maritime documents its port, chat payload, deadline and volume lifecycle in the [custom container guide](https://maritime.sh/docs/frameworks/custom).

## Start locally

Run from the root of the cloned repository in PowerShell. The tests use a deterministic local model and temporary storage.

```powershell
uv sync --locked
uv run --locked python -m pytest -q
```

For an interactive model-backed turn, set `OPENAI_API_KEY` in your environment or in a local `.env` copied from `.env.example`. Serper is optional. Start the API in one terminal.

```powershell
uv run --locked python start.py
```

In another PowerShell terminal, send two requests with the same conversation ID. Stop the server with Ctrl+C and restart it between requests to exercise persistence.

```powershell
Invoke-RestMethod http://127.0.0.1:8080/health
function Send-SidekickChat($message, $id) {
    $body = @{message=$message; conversation_id=$id; source='cli'} | ConvertTo-Json
    Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8080/chat -ContentType application/json -Body $body
}
Send-SidekickChat 'Remember that my vessel is called Indigo.' 'demo-1'
Send-SidekickChat 'What is my vessel called?' 'demo-1'
Send-SidekickChat 'What is my vessel called?' 'demo-2'
```

For the local UI, run `uv run --locked --extra ui python app.py`. To use a browser in the local UI, install Chromium with `uv run --locked --extra ui --extra browser playwright install chromium`, set `SIDEKICK_LOCAL_BROWSER=1`, and include both extras when launching Gradio. Each UI turn opens and closes its own browser. The hosted API exposes workspace files, Wikipedia and optional search.

## Delivery sequence

Indicative estimate for one developer is 8–12 engineering days including live validation. The gates below determine when to move on.

| Order | Work | Acceptance gate |
| --- | --- | --- |
| 1 · Local foundation | Align the runtime, share the agent interface, add the HTTP adapter and SQLite, bound the evaluation loop and make tools optional. | Local tests pass with no external model, including two fresh server processes, file persistence, independent history, retry exhaustion and timeout handling. |
| 2 · Container parity | Build the branch image. Exercise a non-default port, replace the container with one using the same volume, and measure uncompressed image size. | Both endpoints pass inside Docker. Thread history and a written file survive container replacement. Measure cold startup and compare image size with the documented root-disk budget. |
| 3 · Maritime pilot | Deploy the tested revision to one private agent. Set the model credential through the platform. Test awake, sleep, wake and redeploy with the same agent ID. | Capture CLI and application evidence of chat recall and file persistence. Recheck the actual deployed revision and model configuration. |
| 4 · Recovery and tools | Add a SQLite job table, a worker with an expiring lease, attempt limits, and a status lookup. Give each side effect an idempotency key and a durable outcome. Verify written artifacts independently. Add browser egress restrictions and reconnection before hosted browsing. | A slow request receives a job ID within the deadline. Killing a worker after a write yields one final artifact. An ambiguous external delivery pauses for human review. A scheduled wake resumes queued work. |
| 5 · Reliability kit and handoff | Add structured run/tool events, opt-in live lifecycle tests and a benchmark harness. Record a short demo, deployment guide and engineering feedback with reproducible evidence. | Publish sample counts, failure rates, median and p95 end-to-end times for identical awake and sleeping prompts. Report VM wake time separately from model and network latency using lifecycle logs. |

### Reproduce the container replacement test

On 1 December 2026, the Linux/amd64 image passed the replacement test in Ubuntu WSL2. The first container remembered `amber` and wrote `marker.txt`. After force-removing that container, the test started a new one with the same named volume mounted at `/data`. The original conversation recalled `amber`, a new conversation returned `unknown`, and the file tool read the original marker from the new conversation. An independent `docker exec ... cat` confirmed the exact bytes. All five chat requests and both health checks returned HTTP 200.

The two containers served their first successful health checks after 3.24 s and 3.23 s on ports 60729 and 52867. Both starts used the locally cached image and a deterministic model endpoint on loopback. The unpacked root filesystem occupied 369,737,728 bytes (353 MiB), below Maritime's documented approximate 2 GB root disk. These observations measure local container startup and disk usage. [Maritime container guide](https://maritime.sh/docs/frameworks/custom)

From PowerShell in the repository root on this workstation, repeat the offline check with the Docker engine and test runner installed in Ubuntu:

```powershell
wsl -d Ubuntu -u root -- docker build -t sidekick-maritime:test .
wsl -d Ubuntu -u root -- env SIDEKICK_TEST_IMAGE=sidekick-maritime:test PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -m pytest -p no:cacheprovider -q -s tests/test_process_restart.py
```

Each run creates and removes its own disposable containers and volume. The CI workflow runs the same test on Linux.

On a machine with Docker, build the image and run it with a named volume and a model key configured in the local `.env`.

```powershell
docker build -t sidekick-maritime .
docker image inspect sidekick-maritime --format '{{.Size}}'
docker run --rm --name sidekick-demo -p 127.0.0.1:9091:9091 -e PORT=9091 --env-file .env -e DATA_DIR=/data -v sidekick-data:/data sidekick-maritime
```

Use the HTTP examples above on port 9091. Ask the agent to write a marker file and check its actual contents with `docker exec sidekick-demo cat /data/workspace/marker.txt`. Stop the container, repeat the same run command, then check the file and recall the vessel. The Linux CI workflow also builds the image and runs an offline two-container chat test using the same storage.

### Pilot and release

Once the container gate passes, publish the tested revision and use a repo deployment pointing at that revision or a versioned image. Creating from a repo URL can pick up its default branch. Confirm the branch or image in the build logs. Configure the model credential in Maritime and let the platform supply `PORT`. Use `maritime chat` with a stable `--conversation-id`, then `maritime sleep`, chat again and inspect `maritime logs`. Repeat the persistence checks after redeployment to the same agent. The [CLI reference](https://maritime.sh/docs/cli) describes the commands and authentication.

Before more than one owner uses the service, bind identity to an authenticated workspace or provision one VM per owner. For queued work, persist the incoming job before acknowledging it. Claim jobs transactionally, and record irreversible actions before retry decisions. Expose job status by ID. Use a Maritime wake trigger for pending work while the VM sleeps. Keep model input, private tool output and per-message context out of logs.

## Evidence to date

The four Windows tests passed, and the Docker replacement test passed separately in Ubuntu WSL2. A deterministic model drove the real LangGraph, FastAPI, OpenAI client, Uvicorn and SQLite. In-process tests also exercised evaluator and tool limits, validation and timeout release. The original container results above describe the first milestone. The [reliability guide](reliability.md) covers the subsequent job worker, hosted browser, approval flow and live pilot harness.
