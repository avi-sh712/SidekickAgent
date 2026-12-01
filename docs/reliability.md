# Running and verifying the private Sidekick pilot

## Deployment

Use one private agent per owner. Each conversation has its own graph history, while all conversations of that owner share a workspace. The HTTP API assumes a trusted private front door. Keep the service private. Run a single Uvicorn worker with a persistent local filesystem at `DATA_DIR=/data`.

With an enabled Maritime account and model credits, deploy the integration branch using the official CLI. An account without CLI installation can prefix a command with `npx --yes --package maritime-cli`. Review the returned agent ID and build status, then send a chat. The custom-agent proxy option provisions per-agent model credentials. The environment panel also accepts a provider key supplied by the owner. [Maritime LLM](https://maritime.sh/docs/llm) · [CLI reference](https://maritime.sh/docs/cli)

```powershell
maritime agents create --name sidekick-pilot --github-repo https://github.com/avi-sh712/SidekickAgent --branch feat/maritime-integration --use-maritime-llm
maritime status sidekick-pilot --json
maritime chat sidekick-pilot "Answer with READY." --conversation-id pilot-smoke
```

## Durable execution

All API chat turns enter a SQLite FIFO. A fast turn returns its usual answer. After 25 seconds the response contains a job ID and a chat command to retrieve the result. For immediate acknowledgement, call `POST /jobs` with the same JSON body as chat. Supply an `Idempotency-Key` on any submission that a client may repeat. Reusing a key with a different message in the same conversation returns HTTP 409.

```powershell
$root = 'http://127.0.0.1:8080'
$body = @{message='Write a short report to report.txt'; conversation_id='demo'} | ConvertTo-Json
$job = Invoke-RestMethod -Method Post "$root/jobs" -ContentType application/json -Body $body -Headers @{'Idempotency-Key'='report-001'}
Invoke-RestMethod "$root/jobs/$($job.id)?conversation_id=demo"
```

Use `/status JOB_ID` through Maritime chat with the original conversation ID. The HTTP API supports cancelling a queued job with `DELETE /jobs/{id}?conversation_id=...`. A job can end in completed, needs_input, limit_reached, failed or cancelled. Notification review adds awaiting_approval to the status returned to the caller.

The worker holds an exclusive SQLite transaction in a separate ownership database. The OS releases it on process death. A second worker cannot claim the same volume, and an idle or suspended worker retains ownership. This replaces a clock-based lease for the single-VM design. On startup, interrupted jobs return to the head of the queue. Each attempt has a 180-second deadline and the worker permits up to three attempts. Synchronous LangGraph checkpoints carry the job ID, so retries can resume a tool step or recover an already-finished result. Model calls can still incur repeat usage after an interrupted network request.

The writer records an intent and expected file digest before an atomic replacement. Replaying the same tool call checks the existing content before acting. A conflicting edit stops that write. Evaluation reads actual file bytes and checks the latest receipts against the claimed paths. Identification of claims in natural language still depends on the reviewer model. While work is pending, `GET /schedules` advertises a five-minute UTC wake. Verify registration and wake delivery during a live pilot. [Maritime scheduled triggers](https://maritime.sh/docs/triggers)

## Owner-controlled tools

Set `SIDEKICK_BROWSER_HOSTS` to a comma-separated set of exact public HTTPS host names. The hosted reader verifies the address and TLS name, accepts HTML up to 1 MiB, and renders it in an offline Chromium context with scripts disabled. It rejects redirects. Each read owns a fresh browser and gets one fresh launch if rendering disconnects. Local Gradio still supports its separate interactive browsing option.

Set `SIDEKICK_APPROVAL_TOKEN`, `PUSHOVER_TOKEN` and `PUSHOVER_USER` to enable notification proposals. The model can only draft a proposal. As owner, use a Bearer approval token to list the exact messages at `GET /jobs/{job}/notifications`. Submit a decision to `POST /jobs/{job}/notifications/{notice}/{decision}?conversation_id=...`. Approve and reject are valid while pending. An uncertain delivery supports confirm-delivered or abandon after checking the provider. Automatic retries never resend an uncertain notification.

## Measurements and demo

Run `uv run --locked python -m pytest -q` for the local suite. CI also runs both replacement tests against the production image with disposable named volumes and tests real Chromium after forced disconnection. The crash test blocks the model immediately after a successful append, kills the container, retries with the original request key and reads the final file from a separate conversation.

To measure a dedicated live pilot, run the following from the repository root. The harness sleeps the specified pilot and optionally redeploys its configured branch, then checks both memory and file persistence. It records sample counts, failures, median and nearest-rank p95 for identical awake and sleep-to-response prompts. The output file retains partial results after a failed check. Pure VM wake latency requires platform lifecycle timestamps and is left unset until measured.

```powershell
uv run --locked python benchmarks/maritime_lifecycle.py --agent sidekick-pilot --model gpt-4o-mini --samples 3 --redeploy --output pilot-results.json
```

Uvicorn emits JSON event payloads for jobs, tools, model calls and evaluations. Aggregate attempt duration, final statuses, token counts where available, and retry counts from those events. Sidekick omits prompts, file contents, provider credentials and private tool results from its application events. Store checkpoint and job databases as private owner data.

## Engineering feedback

The [recorded Docker recovery demo](recovery-demo.cast) contains the timestamped milestones from an actual container crash test. Play it with `asciinema play docs/recovery-demo.cast` or open it as newline-delimited JSON. The interrupted job completed on its second attempt with one copy of the appended text. The offline Chromium test closed the first browser and verified the retried read succeeded in the second. The browser-enabled image occupied 1,086,414,848 bytes of unpacked root filesystem in WSL2. The original smaller image measurement in the implementation plan predates Chromium.

* The CLI's billing status distinguishes a successful login from permission to start compute. It returned `blockedReason=card_required` for this pilot before account activation.
* A lost response can leave the client uncertain about accepted work. A client-supplied idempotency key and a durable status lookup let clients reconcile requests they submit directly.
* The callback deadline and the VM lifecycle are independent. Persisting work before replying handles the first. A registered wake plus a restart test is needed to demonstrate the second.
* The local recordings measure Docker/container behavior. A live Maritime run is needed to attribute any differences to the platform.
