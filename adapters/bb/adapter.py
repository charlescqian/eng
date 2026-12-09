"""Read-only BB event-log and CLI adapter.

This is the only module that knows BB's internal SQLite schema. That schema is
not a public interface and can change, so everything else works on the canonical
records from eng.adapters.base. If a query here breaks, fix it here only.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
from pathlib import Path
from urllib.parse import quote

from eng.adapters.base import (
    AgentMessage,
    FileChange,
    Log,
    LogAdapter,
    Prompt,
    SCHEDULED_MARK,
    SchemaChanged,
    Thread,
    Turn,
    drop_copied_fork_history,
    drop_scheduled_threads,
)

REQUIRED_COLUMNS = {
    "events": {"thread_id", "turn_id", "sequence", "type", "item_kind", "data", "created_at"},
    "threads": {"id", "project_id", "provider_id", "title", "parent_thread_id",
                "source_thread_id", "created_at"},
}


def connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"bb database not found at {path}")
    uri = "file:" + quote(str(path.resolve())) + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
        conn.execute("PRAGMA query_only = ON")
        for table, required in REQUIRED_COLUMNS.items():
            present = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
            missing = required - present
            if missing:
                conn.close()
                raise SchemaChanged(
                    f"bb table '{table}' is missing {sorted(missing)}; "
                    f"update adapters/bb/adapter.py before trusting any metric"
                )
        return conn
    except sqlite3.DatabaseError as err:
        raise SchemaChanged(f"bb database at {path} is corrupt or unreadable: {err}") from err


def _text_of(parts) -> str:
    return "\n".join(p.get("text", "") for p in parts or [] if isinstance(p, dict) and p.get("type") == "text")


def read(db_path: str | Path, start_ms: int, end_ms: int) -> Log:
    """Read all threads, prompts, messages, turns, and file changes in [start_ms, end_ms)."""
    conn = connect(db_path)
    try:
        threads = {
            row[0]: Thread(*row)
            for row in conn.execute(
                "SELECT id, project_id, provider_id, COALESCE(title, title_fallback, ''),"
                " parent_thread_id, source_thread_id, created_at FROM threads"
            )
        }
        prompts, messages, changes = [], [], []
        turns: dict[tuple[str, str], Turn] = {}
        rows = conn.execute(
            "SELECT thread_id, turn_id, sequence, type, item_kind, data, created_at FROM events"
            " WHERE created_at >= ? AND created_at < ?"
            " AND (type IN ('client/turn/requested', 'turn/started', 'turn/completed')"
            "   OR (type = 'item/completed' AND item_kind IN ('agentMessage', 'fileChange')))"
            " ORDER BY thread_id, sequence",
            (start_ms, end_ms),
        )
        for thread, turn_id, seq, kind, item_kind, raw, ts in rows:
            try:
                data = json.loads(raw)
            except (TypeError, ValueError) as err:
                raise SchemaChanged(f"corrupt JSON in bb event {thread}#{seq}: {err}") from err
            if kind == "client/turn/requested":
                execution = data.get("execution") or {}
                prompts.append(Prompt(
                    thread, seq, ts, _text_of(data.get("input")),
                    data.get("initiator") or "unknown",
                    execution.get("model") or "",
                    execution.get("reasoningLevel") or "",
                ))
            elif kind in ("turn/started", "turn/completed"):
                if not turn_id:
                    continue
                turn = turns.setdefault((thread, turn_id), Turn(thread, turn_id))
                if kind == "turn/started":
                    turn.started = ts
                else:
                    turn.completed = ts
                    turn.status = data.get("status") or ""
            elif item_kind == "agentMessage":
                messages.append(AgentMessage(thread, seq, ts, turn_id, (data.get("item") or {}).get("text") or ""))
            elif item_kind == "fileChange":
                paths = [c.get("path", "") for c in (data.get("item") or {}).get("changes") or []]
                changes.append(FileChange(thread, seq, ts, [p for p in paths if p]))
        log = Log(threads, prompts, messages, list(turns.values()), changes)
        drop_copied_fork_history(log)
        drop_scheduled_threads(log)
        return log
    except sqlite3.DatabaseError as err:
        raise SchemaChanged(f"failed reading bb database: {err}") from err
    finally:
        conn.close()


def prompt_times(db_path: str | Path, start_ms: int, end_ms: int) -> list[int]:
    """Return timestamps (ms) of user prompts in [start_ms, end_ms)."""
    conn = connect(db_path)
    try:
        rows = conn.execute(
            "SELECT created_at FROM events WHERE type = 'client/turn/requested'"
            " AND created_at >= ? AND created_at < ? AND json_extract(data, '$.initiator') = 'user'"
            " AND instr(data, ?) = 0",
            (start_ms, end_ms, SCHEDULED_MARK),
        )
        return [row[0] for row in rows]
    except sqlite3.DatabaseError as err:
        raise SchemaChanged(f"failed querying prompt_times: {err}") from err
    finally:
        conn.close()


def agents_prompted(db_path: str | Path, start_ms: int, end_ms: int) -> set[str]:
    """Return agent providers prompted by the user in [start_ms, end_ms)."""
    conn = connect(db_path)
    try:
        rows = conn.execute(
            "SELECT DISTINCT t.provider_id FROM events e JOIN threads t ON t.id = e.thread_id"
            " WHERE e.type = 'client/turn/requested' AND e.created_at >= ? AND e.created_at < ?"
            " AND json_extract(e.data, '$.initiator') = 'user' AND instr(e.data, ?) = 0",
            (start_ms, end_ms, SCHEDULED_MARK),
        )
        return {row[0] for row in rows if row[0]}
    except sqlite3.DatabaseError as err:
        raise SchemaChanged(f"failed querying agents_prompted: {err}") from err
    finally:
        conn.close()


def exchange(db_path: str | Path, thread: str, seq: int) -> dict:
    """Return a user prompt at `seq` and the agent's last message before the next user prompt."""
    mine = "type = 'client/turn/requested' AND json_extract(data, '$.initiator') = 'user'"
    conn = connect(db_path)
    try:
        asked = conn.execute(
            f"SELECT data FROM events WHERE thread_id = ? AND sequence = ? AND {mine}",
            (thread, seq),
        ).fetchone()
        if not asked:
            raise LookupError(f"no user prompt at {message_link(thread, seq)}")
        following = conn.execute(
            f"SELECT MIN(sequence) FROM events WHERE thread_id = ? AND sequence > ? AND {mine}",
            (thread, seq),
        ).fetchone()[0]
        answered = conn.execute(
            "SELECT data FROM events WHERE thread_id = ? AND sequence > ? AND sequence < ?"
            " AND type = 'item/completed' AND item_kind = 'agentMessage' ORDER BY sequence DESC LIMIT 1",
            (thread, seq, following if following is not None else 1 << 62),
        ).fetchone()
        return {
            "he": _text_of(json.loads(asked[0]).get("input")),
            "agent": ((json.loads(answered[0]).get("item") or {}).get("text") or "") if answered else "",
        }
    except sqlite3.DatabaseError as err:
        raise SchemaChanged(f"failed querying exchange: {err}") from err
    finally:
        conn.close()


def message_link(thread: str, seq: int) -> str:
    """Return a BB message reference link."""
    return f"@thread:{thread}#msg={seq}"


def run_bb(*args: str) -> str:
    exe = os.environ.get("BB_CLI") or "bb"
    proc = subprocess.run([exe, *args], capture_output=True, text=True, timeout=90)
    if proc.returncode != 0:
        raise RuntimeError(f"bb {' '.join(args)} exited {proc.returncode}: {proc.stderr.strip()[:300]}")
    return proc.stdout


def list_threads() -> tuple[list[dict] | None, list[str]]:
    """Return (threads, warnings) from the bb CLI. threads is None when bb is unavailable."""
    try:
        threads = json.loads(run_bb("thread", "list", "--json"))
        if not isinstance(threads, list):
            raise RuntimeError("bb thread list --json did not return a list")
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as err:
        return None, [f"bb thread data unavailable: {err}"]
    warnings = []
    try:
        total = int(run_bb("thread", "count").strip().split()[-1])
        if total > len(threads):
            warnings.append(f"bb listed {len(threads)} of {total} threads; older threads may be missing from this page")
    except (OSError, RuntimeError, ValueError, IndexError, subprocess.TimeoutExpired) as err:
        warnings.append(f"could not cross-check the thread count: {err}")
    return threads, warnings


class BBAdapter(LogAdapter):
    """LogAdapter backed by a local BB SQLite database and the bb CLI."""

    name = "bb"

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path).expanduser()

    def read(self, start_ms: int, end_ms: int) -> Log:
        return read(self.db_path, start_ms, end_ms)

    def prompt_times(self, start_ms: int, end_ms: int) -> list[int]:
        return prompt_times(self.db_path, start_ms, end_ms)

    def agents_prompted(self, start_ms: int, end_ms: int) -> set[str]:
        return agents_prompted(self.db_path, start_ms, end_ms)

    def exchange(self, thread: str, seq: int) -> dict:
        return exchange(self.db_path, thread, seq)

    def message_link(self, thread: str, seq: int) -> str:
        return message_link(thread, seq)

    def thread_link(self, thread: str) -> str:
        return f"@thread:{thread}"

    def list_threads(self) -> tuple[list[dict] | None, list[str]]:
        return list_threads()

    def thread_status(self, thread: str) -> dict | None:
        exe = os.environ.get("TODO_BB") or os.environ.get("BB_CLI") or "bb"
        try:
            proc = subprocess.run(
                [exe, "thread", "show", thread, "--json"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=10,
            )
            if proc.returncode != 0:
                return None
            return json.loads(proc.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None
