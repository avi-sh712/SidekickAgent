from time import monotonic
from langchain_core.callbacks import AsyncCallbackHandler
from jobs import event


class RunEvents(AsyncCallbackHandler):
    """Record only allowlisted metadata from model and tool callbacks."""
    def __init__(self, job):
        self.job = job
        self.started = {}

    async def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs):
        self.started[run_id] = ("model", "chat", monotonic())

    async def on_tool_start(self, serialized, input_str, *, run_id, **kwargs):
        self.started[run_id] = ("tool", serialized.get("name", "tool"), monotonic())

    def finish(self, run_id, status, **fields):
        item = self.started.pop(run_id, None)
        if item:
            kind, name, start = item
            event(kind, job_id=self.job, name=name, status=status,
                  duration_ms=round((monotonic()-start)*1000), **fields)

    async def on_llm_end(self, response, *, run_id, **kwargs):
        message = getattr(response.generations[0][0], "message", None)
        usage = getattr(message, "usage_metadata", None) or {}
        self.finish(run_id, "ok", tokens=usage.get("total_tokens"))

    async def on_tool_end(self, output, *, run_id, **kwargs):
        self.finish(run_id, getattr(output, "status", "ok"))

    async def on_llm_error(self, error, *, run_id, **kwargs):
        self.finish(run_id, "error", error_type=type(error).__name__)

    async def on_tool_error(self, error, *, run_id, **kwargs):
        self.finish(run_id, "error", error_type=type(error).__name__)
