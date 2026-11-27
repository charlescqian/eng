"""Read-only access to the bb event log.

This is the only module that knows bb's internal SQLite schema. That schema is
not a public interface and can change, so everything else works on the plain
records returned here. If a query in this file breaks, fix it here and nowhere
else.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

REQUIRED_COLUMNS = {
    "events": {"thread_id", "turn_id", "sequence", "type", "item_kind", "data", "created_at"},
    "threads": {"id", "project_id", "provider_id", "title", "parent_thread_id",
                "source_thread_id", "created_at"},
}


# bb logs a prompt sent by a schedule exactly like one he typed. Every scheduled
# prompt carries this phrase, so its thread stays out of his journal and metrics.
SCHEDULED_MARK = "nobody at the keyboard"


class SchemaChanged(RuntimeError):
    """The event log no longer has the shape this adapter was written for."""


@dataclass
class Thread:
    id: str
    project: str
    provider: str
    title: str
    parent: str | None      # spawned by this thread
    source: str | None      # forked from this thread
    created_ms: int


@dataclass
class Prompt:
    thread: str
    seq: int
    ts: int                 # milliseconds since the epoch
    text: str
    initiator: str          # "user", "agent" or "system"
    model: str = ""
    reasoning: str = ""


@dataclass
class AgentMessage:
    thread: str
    seq: int
    ts: int
    turn: str | None
    text: str


@dataclass
class Turn:
    thread: str
    turn: str
    started: int | None = None
    completed: int | None = None
    status: str = ""


@dataclass
class FileChange:
    thread: str
    seq: int
    ts: int
    paths: list[str] = field(default_factory=list)


@dataclass
class Log:
    threads: dict[str, Thread]
    prompts: list[Prompt]
    messages: list[AgentMessage]
    turns: list[Turn]
    changes: list[FileChange]


def connect(db_path: str | Path) -> sqlite3.Connection:
    uri = "file:" + quote(str(Path(db_path).expanduser().resolve())) + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.execute("PRAGMA query_only = ON")
    for table, required in REQUIRED_COLUMNS.items():
        present = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        missing = required - present
        if missing:
            raise SchemaChanged(
                f"bb table '{table}' is missing {sorted(missing)}; update eng/bb.py before trusting any metric"
            )
    return conn


def _text_of(parts) -> str:
    return "\n".join(p.get("text", "") for p in parts or [] if isinstance(p, dict) and p.get("type") == "text")


def read(db_path: str | Path, start_ms: int, end_ms: int) -> Log:
    """Everything the metrics, journal and retro need for [start_ms, end_ms)."""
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
            data = json.loads(raw)
            if kind == "client/turn/requested":
                execution = data.get("execution") or {}
                prompts.append(Prompt(thread, seq, ts, _text_of(data.get("input")),
                                      data.get("initiator") or "unknown",
                                      execution.get("model") or "", execution.get("reasoningLevel") or ""))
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
        _drop_copied_fork_history(log)
        _drop_scheduled_threads(log)
        return log
    finally:
        conn.close()


def _drop_scheduled_threads(log: Log) -> None:
    """Work a schedule asked for is not work he asked for."""
    scheduled = {p.thread for p in log.prompts if SCHEDULED_MARK in p.text}
    if scheduled:
        log.prompts = [p for p in log.prompts if p.thread not in scheduled]
        log.messages = [m for m in log.messages if m.thread not in scheduled]
        log.changes = [c for c in log.changes if c.thread not in scheduled]
        log.turns = [t for t in log.turns if t.thread not in scheduled]


def _drop_copied_fork_history(log: Log) -> None:
    """A fork starts with a copy of its source's events, original timestamps included.

    Counting those copies would double every prompt and reply made before the
    fork, so keep only what happened in the fork after it was created.
    """
    born = {t.id: t.created_ms for t in log.threads.values() if t.source}

    def own(thread: str, ts: int | None) -> bool:
        return thread not in born or (ts is not None and ts >= born[thread])

    log.prompts = [p for p in log.prompts if own(p.thread, p.ts)]
    log.messages = [m for m in log.messages if own(m.thread, m.ts)]
    log.changes = [c for c in log.changes if own(c.thread, c.ts)]
    log.turns = [t for t in log.turns if own(t.thread, t.started or t.completed)]


def prompt_times(db_path: str | Path, start_ms: int, end_ms: int) -> list[int]:
    """Times of his own prompts in [start_ms, end_ms). Cheap enough to run on
    every status check, unlike `read`."""
    conn = connect(db_path)
    try:
        rows = conn.execute(
            "SELECT created_at FROM events WHERE type = 'client/turn/requested'"
            " AND created_at >= ? AND created_at < ? AND json_extract(data, '$.initiator') = 'user'"
            " AND instr(data, ?) = 0",
            (start_ms, end_ms, SCHEDULED_MARK),
        )
        return [row[0] for row in rows]
    finally:
        conn.close()


def agents_prompted(db_path: str | Path, start_ms: int, end_ms: int) -> set[str]:
    """The agents he prompted in [start_ms, end_ms)."""
    conn = connect(db_path)
    try:
        rows = conn.execute(
            "SELECT DISTINCT t.provider_id FROM events e JOIN threads t ON t.id = e.thread_id"
            " WHERE e.type = 'client/turn/requested' AND e.created_at >= ? AND e.created_at < ?"
            " AND json_extract(e.data, '$.initiator') = 'user' AND instr(e.data, ?) = 0",
            (start_ms, end_ms, SCHEDULED_MARK),
        )
        return {row[0] for row in rows if row[0]}
    finally:
        conn.close()


def exchange(db_path: str | Path, thread: str, seq: int) -> dict:
    """His prompt at `seq` and the agent's last message before his next prompt, in full."""
    mine = "type = 'client/turn/requested' AND json_extract(data, '$.initiator') = 'user'"
    conn = connect(db_path)
    try:
        asked = conn.execute(f"SELECT data FROM events WHERE thread_id = ? AND sequence = ? AND {mine}",
                             (thread, seq)).fetchone()
        if not asked:
            raise LookupError(f"no prompt of his at {message_link(thread, seq)}")
        following = conn.execute(f"SELECT MIN(sequence) FROM events WHERE thread_id = ? AND sequence > ? AND {mine}",
                                 (thread, seq)).fetchone()[0]
        answered = conn.execute(
            "SELECT data FROM events WHERE thread_id = ? AND sequence > ? AND sequence < ?"
            " AND type = 'item/completed' AND item_kind = 'agentMessage' ORDER BY sequence DESC LIMIT 1",
            (thread, seq, following if following is not None else 1 << 62)).fetchone()
        return {"he": _text_of(json.loads(asked[0]).get("input")),
                "agent": ((json.loads(answered[0]).get("item") or {}).get("text") or "") if answered else ""}
    finally:
        conn.close()


def message_link(thread: str, seq: int) -> str:
    """A reference bb renders as a link to one message."""
    return f"@thread:{thread}#msg={seq}"
