"""Runtime adapter registry and loader.

Selects the event-log adapter from settings.private.get("runtime", "bb").
Defaults to "bb" so existing settings.json files keep working unchanged.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import TYPE_CHECKING

from .base import (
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
    from ..settings import Settings

_REGISTRY: dict[str, Callable[[Settings], LogAdapter]] = {}


class GenericAdapter(LogAdapter):
    """No-op event-log adapter for runtimes without an automated transcript reader."""

    name = "generic"

    def read(self, start_ms: int, end_ms: int) -> Log:
        return Log({}, [], [], [], [])

    def prompt_times(self, start_ms: int, end_ms: int) -> list[int]:
        return []

    def agents_prompted(self, start_ms: int, end_ms: int) -> set[str]:
        return set()

    def exchange(self, thread: str, seq: int) -> dict:
        raise LookupError("no event log adapter is configured for runtime 'generic'")


def register(name: str, factory: Callable[[Settings], LogAdapter]) -> None:
    """Register a custom runtime adapter factory."""
    _REGISTRY[name.strip().lower()] = factory


def unregister(name: str) -> None:
    """Remove a registered runtime adapter factory if present."""
    _REGISTRY.pop(name.strip().lower(), None)


def _load_bb(settings: Settings) -> LogAdapter:
    from adapters.bb.adapter import BBAdapter

    return BBAdapter(settings.bb_db)


def for_settings(settings: Settings) -> LogAdapter:
    """Return the configured LogAdapter for `settings`. Fails closed on unknown runtimes."""
    runtime = (settings.private.get("runtime") or "bb").strip().lower()
    if runtime in _REGISTRY:
        return _REGISTRY[runtime](settings)
    if runtime == "bb":
        return _load_bb(settings)
    if runtime == "generic":
        return GenericAdapter()
    if ":" in runtime:
        raw = str(settings.private.get("runtime", "")).strip()
        module_name, attr_name = raw.split(":", 1)
        module = importlib.import_module(module_name)
        factory = getattr(module, attr_name)
        return factory(settings)
    raise ValueError(f"unknown runtime adapter: {runtime!r}")


load_adapter = for_settings

__all__ = [
    "AgentMessage",
    "FileChange",
    "GenericAdapter",
    "Log",
    "LogAdapter",
    "Prompt",
    "SCHEDULED_MARK",
    "SchemaChanged",
    "Thread",
    "Turn",
    "drop_copied_fork_history",
    "drop_scheduled_threads",
    "for_settings",
    "load_adapter",
    "register",
    "unregister",
]
