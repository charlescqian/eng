"""Append-only records in the vault, one JSON object per line.

Records are the system's own measurements: skipped learning steps, predictions,
verifier verdicts, journal runs, research candidates. Notes are for reading;
these files are for counting.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime

from .settings import Settings


def _file(settings: Settings, kind: str):
    return settings.home / "Records" / f"{kind}.jsonl"


def append(settings: Settings, kind: str, record: dict) -> dict:
    record = {"at": datetime.now().isoformat(timespec="seconds"), **record}
    path = _file(settings, kind)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def read(settings: Settings, kind: str) -> list[dict]:
    path = _file(settings, kind)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def short_id(*parts: str) -> str:
    return hashlib.sha1("\n".join(parts).encode()).hexdigest()[:8]
