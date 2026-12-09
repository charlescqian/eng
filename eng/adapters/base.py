"""Canonical event-log contract for all runtime adapters.

Core modules (journal, metrics, retro, track) depend only on these plain
dataclasses and the LogAdapter interface. Runtime-specific storage (such as
BB's SQLite database or JSONL transcripts) lives behind an adapter.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


# Every scheduled automation prompt carries this phrase so scheduled runs stay
# out of personal journals and delegation metrics.
SCHEDULED_MARK = "nobody at the keyboard"


class SchemaChanged(RuntimeError):
    """The event log is unreadable, corrupt, or no longer matches the expected schema."""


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


def drop_scheduled_threads(log: Log) -> None:
    """Remove scheduled automation threads from a collected log."""
    scheduled = {p.thread for p in log.prompts if SCHEDULED_MARK in p.text}
    if scheduled:
        log.prompts = [p for p in log.prompts if p.thread not in scheduled]
        log.messages = [m for m in log.messages if m.thread not in scheduled]
        log.changes = [c for c in log.changes if c.thread not in scheduled]
        log.turns = [t for t in log.turns if t.thread not in scheduled]


def drop_copied_fork_history(log: Log) -> None:
    """Keep only events that occurred in a forked thread after the fork was created."""
    born = {t.id: t.created_ms for t in log.threads.values() if t.source}

    def own(thread: str, ts: int | None) -> bool:
        return thread not in born or (ts is not None and ts >= born[thread])

    log.prompts = [p for p in log.prompts if own(p.thread, p.ts)]
    log.messages = [m for m in log.messages if own(m.thread, m.ts)]
    log.changes = [c for c in log.changes if own(c.thread, c.ts)]
    log.turns = [t for t in log.turns if own(t.thread, t.started or t.completed)]


class LogAdapter(ABC):
    """Read-only interface every runtime event-log adapter implements."""

    name: str = "base"

    @abstractmethod
    def read(self, start_ms: int, end_ms: int) -> Log:
        """Return all threads, prompts, messages, turns, and file changes in [start_ms, end_ms)."""

    @abstractmethod
    def prompt_times(self, start_ms: int, end_ms: int) -> list[int]:
        """Return timestamps (ms) of user prompts in [start_ms, end_ms)."""

    @abstractmethod
    def agents_prompted(self, start_ms: int, end_ms: int) -> set[str]:
        """Return provider names prompted by the user in [start_ms, end_ms)."""

    @abstractmethod
    def exchange(self, thread: str, seq: int) -> dict:
        """Return {"he": prompt_text, "agent": reply_text} for one prompt sequence."""

    def message_link(self, thread: str, seq: int) -> str:
        """Return a stable reference to one message in a thread."""
        return f"{thread}#{seq}"

    def thread_link(self, thread: str) -> str:
        """Return a stable reference to a thread."""
        return thread

    def list_threads(self) -> tuple[list[dict] | None, list[str]]:
        """Return (threads_list_or_None, warnings) for work-tracker sync."""
        return None, []

    def thread_status(self, thread: str) -> dict | None:
        """Return raw live status for one thread, or None when unsupported."""
        return None
