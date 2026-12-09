"""Where things live.

`config.json` in this repository holds behaviour that is safe to publish:
toggles, budgets, ranking parameters. Everything that names a real place on a
machine (the vault, the event log, the forbidden-terms list) lives in a private
settings file outside the repository, found through `ENG_SETTINGS`.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_PRIVATE = "~/.config/eng/settings.json"


class NotConfigured(RuntimeError):
    """A private setting this command needs is missing."""


@dataclass
class Settings:
    config: dict
    private: dict
    private_path: Path

    def _path(self, key: str) -> Path:
        value = self.private.get(key)
        if not value:
            raise NotConfigured(f'"{key}" is not set in {self.private_path}')
        return Path(value).expanduser()

    @property
    def runtime(self) -> str:
        return (self.private.get("runtime") or "bb").strip().lower()

    @property
    def vault(self) -> Path:
        return self._path("vault")

    @property
    def home(self) -> Path:
        """The folder in the vault that this system writes to."""
        return self.vault / self.private.get("vault_folder", "Engineering")

    @property
    def bb_db(self) -> Path:
        return self._path("bb_db")

    @property
    def forbidden_terms(self) -> Path:
        return self._path("forbidden_terms")

    @property
    def skills_dir(self) -> Path:
        return self._path("skills_dir")

    @property
    def chat_agent(self) -> dict | None:
        value = self.private.get("chat_agent")
        return value if isinstance(value, dict) and value.get("note") else None

    @property
    def todo_config(self) -> dict:
        base = dict(self.config.get("todo") or {})
        override = self.private.get("todo")
        if isinstance(override, dict):
            base.update(override)
        return base

    @property
    def scratch(self) -> list[str]:
        return list(self.config["metrics"]["scratch_paths"]) + list(self.private.get("scratch_paths", []))


def load() -> Settings:
    config = json.loads((REPO / "config.json").read_text())
    private_path = Path(os.environ.get("ENG_SETTINGS", DEFAULT_PRIVATE)).expanduser()
    private = json.loads(private_path.read_text()) if private_path.exists() else {}
    return Settings(config, private, private_path)
