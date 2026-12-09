"""Reference LogAdapter implementation for custom or non-BB runtimes.

Copy this directory to build a new adapter (for example, a JSONL transcript
reader for Claude Code, Codex, or Pi). Register it in settings.json with:

    "runtime": "my_package.my_adapter:from_settings"

This template reads a simple JSON event file so you can run the full contract
and end-to-end tests against a plain fixture file.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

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

if TYPE_CHECKING:
    from eng.settings import Settings

REQUIRED_KEYS = {"threads", "prompts", "messages", "turns", "changes"}


class TemplateAdapter(LogAdapter):
    """JSON-file reference implementation of the LogAdapter contract."""

    name = "template"

    def __init__(self, log_path: str | Path) -> None:
        self.log_path = Path(log_path).expanduser()

    def _load_raw(self) -> dict:
        if not self.log_path.is_file():
            raise FileNotFoundError(f"event log not found at {self.log_path}")
        try:
            raw = json.loads(self.log_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as err:
            raise SchemaChanged(f"event log at {self.log_path} is corrupt or unreadable: {err}") from err
        if not isinstance(raw, dict):
            raise SchemaChanged("event log root must be a JSON object")
        missing = REQUIRED_KEYS - set(raw)
        if missing:
            raise SchemaChanged(f"event log is missing required keys: {sorted(missing)}")
        return raw

    def read(self, start_ms: int, end_ms: int) -> Log:
        raw = self._load_raw()
        try:
            threads = {
                t["id"]: Thread(
                    id=str(t["id"]),
                    project=str(t.get("project", "")),
                    provider=str(t.get("provider", "")),
                    title=str(t.get("title", "")),
                    parent=t.get("parent"),
                    source=t.get("source"),
                    created_ms=int(t["created_ms"]),
                )
                for t in raw["threads"]
            }
            prompts = [
                Prompt(
                    thread=str(p["thread"]),
                    seq=int(p["seq"]),
                    ts=int(p["ts"]),
                    text=str(p["text"]),
                    initiator=str(p.get("initiator", "user")),
                    model=str(p.get("model", "")),
                    reasoning=str(p.get("reasoning", "")),
                )
                for p in raw["prompts"]
                if start_ms <= int(p["ts"]) < end_ms
            ]
            messages = [
                AgentMessage(
                    thread=str(m["thread"]),
                    seq=int(m["seq"]),
                    ts=int(m["ts"]),
                    turn=m.get("turn"),
                    text=str(m["text"]),
                )
                for m in raw["messages"]
                if start_ms <= int(m["ts"]) < end_ms
            ]
            turns = [
                Turn(
                    thread=str(t["thread"]),
                    turn=str(t["turn"]),
                    started=t.get("started"),
                    completed=t.get("completed"),
                    status=str(t.get("status", "")),
                )
                for t in raw["turns"]
                if start_ms <= int(t.get("started") or t.get("completed") or 0) < end_ms
            ]
            changes = [
                FileChange(
                    thread=str(c["thread"]),
                    seq=int(c["seq"]),
                    ts=int(c["ts"]),
                    paths=[str(p) for p in c.get("paths") or [] if p],
                )
                for c in raw["changes"]
                if start_ms <= int(c["ts"]) < end_ms
            ]
        except (KeyError, TypeError, ValueError) as err:
            raise SchemaChanged(f"invalid record shape in {self.log_path}: {err}") from err

        log = Log(threads, prompts, messages, turns, changes)
        drop_copied_fork_history(log)
        drop_scheduled_threads(log)
        return log

    def prompt_times(self, start_ms: int, end_ms: int) -> list[int]:
        log = self.read(start_ms, end_ms)
        return [
            p.ts
            for p in log.prompts
            if p.initiator == "user" and SCHEDULED_MARK not in p.text
        ]

    def agents_prompted(self, start_ms: int, end_ms: int) -> set[str]:
        log = self.read(start_ms, end_ms)
        return {
            log.threads[p.thread].provider
            for p in log.prompts
            if p.initiator == "user"
            and SCHEDULED_MARK not in p.text
            and p.thread in log.threads
            and log.threads[p.thread].provider
        }

    def exchange(self, thread: str, seq: int) -> dict:
        raw = self._load_raw()
        prompts = sorted(
            [p for p in raw["prompts"] if p.get("thread") == thread and p.get("initiator", "user") == "user"],
            key=lambda p: int(p["seq"]),
        )
        asked = next((p for p in prompts if int(p["seq"]) == seq), None)
        if asked is None:
            raise LookupError(f"no user prompt at {self.message_link(thread, seq)}")
        next_seqs = [int(p["seq"]) for p in prompts if int(p["seq"]) > seq]
        limit = min(next_seqs) if next_seqs else 1 << 62
        replies = sorted(
            [m for m in raw["messages"] if m.get("thread") == thread and seq < int(m["seq"]) < limit],
            key=lambda m: int(m["seq"]),
        )
        return {
            "he": str(asked.get("text", "")),
            "agent": str(replies[-1].get("text", "")) if replies else "",
        }


def from_settings(settings: Settings) -> TemplateAdapter:
    """Factory entry point for settings.json runtime strings (`module:from_settings`)."""
    log_path = settings.private.get("event_log")
    if not log_path:
        raise SchemaChanged(f'"event_log" is not set in {settings.private_path}')
    return TemplateAdapter(log_path)
