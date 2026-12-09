"""Backward-compatible re-export wrapper for the BB runtime adapter.

All BB SQLite queries now live in adapters/bb/adapter.py and canonical record
types live in eng/adapters/base.py. Core modules import eng.adapters instead.
"""

from __future__ import annotations

from adapters.bb.adapter import (
    BBAdapter,
    REQUIRED_COLUMNS,
    agents_prompted,
    connect,
    exchange,
    list_threads,
    message_link,
    prompt_times,
    read,
    run_bb,
)
from eng.adapters.base import (
    AgentMessage,
    FileChange,
    Log,
    Prompt,
    SCHEDULED_MARK,
    SchemaChanged,
    Thread,
    Turn,
)

__all__ = [
    "AgentMessage",
    "BBAdapter",
    "FileChange",
    "Log",
    "Prompt",
    "REQUIRED_COLUMNS",
    "SCHEDULED_MARK",
    "SchemaChanged",
    "Thread",
    "Turn",
    "agents_prompted",
    "connect",
    "exchange",
    "list_threads",
    "message_link",
    "prompt_times",
    "read",
    "run_bb",
]
