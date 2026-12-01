"""Replay-safe workspace writes with independently checkable file receipts."""
import hashlib
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Annotated

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import InjectedToolCallId, tool


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_tool(workspace: Path):
    root = workspace.resolve()
    journal = root.parent / "files.sqlite"
    with closing(sqlite3.connect(journal)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS writes (
            run TEXT, call TEXT, path TEXT, before TEXT, after TEXT,
            request_hash TEXT, PRIMARY KEY(run,call))""")

    @tool("write_file", response_format="content_and_artifact")
    async def write_file(file_path: str, text: str, config: RunnableConfig,
                         tool_call_id: Annotated[str, InjectedToolCallId], append: bool = False):
        """Write UTF-8 text under the workspace and return a verified file receipt."""
        target = (root / file_path).resolve()
        if not target.is_relative_to(root) or target == root:
            return "Write rejected: outside workspace.", None
        run = config["configurable"]["sidekick_run"]
        with closing(sqlite3.connect(journal)) as db:
            original = target.read_bytes() if target.is_file() else None
            before = digest(original) if original is not None else None
            data = ((original or b"") if append else b"") + text.encode()
            request_hash = digest(bytes([append]) + text.encode())
            receipt = db.execute("SELECT path,before,after,request_hash FROM writes WHERE run=? AND call=?",
                                 (run, tool_call_id)).fetchone()
            if receipt:
                path, expected, after, previous_request = receipt
                if path != str(target) or previous_request != request_hash or before not in (expected, after):
                    return "Write stopped: file changed after the interrupted operation.", None
            else:
                after = digest(data)
                with db:
                    db.execute("INSERT INTO writes VALUES(?,?,?,?,?,?)",
                               (run, tool_call_id, str(target), before, after, request_hash))
            if before != after:
                if digest(data) != after:
                    return "Write stopped: replay content differs.", None
                target.parent.mkdir(parents=True, exist_ok=True)
                staging = root.parent / "staging"
                staging.mkdir(exist_ok=True)
                tmp = staging / digest((run+"\x00"+tool_call_id).encode())
                try:
                    with tmp.open("wb") as temp:
                        temp.write(data)
                        temp.flush()
                        os.fsync(temp.fileno())
                    os.replace(tmp, target)
                finally:
                    tmp.unlink(missing_ok=True)
            if digest(target.read_bytes()) != after:
                return "Write failed readback.", None
            relative = target.relative_to(root).as_posix()
            return f"Verified file {relative}", {"path": relative, "sha256": after}

    return write_file


def verified(workspace, receipt):
    path = (workspace / receipt["path"]).resolve()
    try:
        return path.is_relative_to(workspace.resolve()) and path.is_file() and digest(path.read_bytes()) == receipt["sha256"]
    except OSError:
        return False
