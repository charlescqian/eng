"""Idempotent first-time setup for the eng kit (`bin/eng init`).

Creates private settings.json, a starter forbidden-terms list, starter Vault
files (Chief of Staff, Domains, Streams, Sources.md, Runtime.md), installs
all skills, and links cross-agent skill directories inside $HOME.
Never overwrites existing user-edited Vault files or settings.json.
"""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

from . import install
from .settings import DEFAULT_PRIVATE, REPO, Settings

AGENT_SKILL_DIRS = {
    "claude-code": "~/.claude/skills",
    "codex": "~/.codex/skills",
    "pi": "~/.pi/agent/skills",
}
AGENT_INSTRUCTION_FILES = {
    "claude-code": "~/.claude/CLAUDE.md",
    "codex": "~/.codex/AGENTS.md",
    "pi": "~/.pi/agent/AGENTS.md",
}

STARTER_AGENTS_MD = """# Agent instructions

## Engineering loop

Before changing code, configuration, or data, load the `eng` skill.
For a system walkthrough, use `eng-map`. Report results with `eng-return`.

## Writing style (ASD-STE100)

Write replies, plans, reports, and documentation in ASD-STE100:
- Use active voice and direct, unambiguous words.
- Keep sentences short (at most 20 words for instructions, 25 words for descriptions).
- Put one instruction or idea in each sentence.
- Keep code identifiers, file paths, commands, and exact technical names unchanged.
"""
RUNTIMES = ("bb", "generic")

STARTER_FORBIDDEN_TERMS = """# Private terms that must never enter a public repository.
# One term per line. Prefix a line with `re:` for a regular expression.
# Replace or add your employer domains, internal tool names, and personal names.
internal-example.invalid
"""

STARTER_COS = """---
lead_session: ""
updated: {today}
---

# Chief of Staff

Top-level peer router, WIP Q&A interface, and vault steward.
Follows the `chief-of-staff` skill. Never edits code repositories directly.

## Domain registry

| Domain | Slug | Status | Note | Lead Session |
|---|---|---|---|---|
| Example | `example` | paused | [[Example]] | — |

## Standing rules

- Cap active escalations at 3 open decisions.
- Never push code, merge pull requests, post externally, or delete threads without explicit approval.

## Inbox

## Log

- {today}: Initialized Chief of Staff vault contract.
"""

STARTER_UNTRACKED = """# Untracked

List one-off session or thread IDs here to exclude them from the unfiled list.
"""

STARTER_SOURCES = """# Sources

Where `eng-journal` and `eng-retro` read and write. Machine-specific, so this file lives in your vault.

| Source | Where | Rule |
|---|---|---|
| Agent activity | Event-log adapter via `run journal collect` (`runtime: "{runtime}"`) | read-only |
| Work tracker | `Work/Domains/*.md`, `Work/Streams/Active/*.md`, `Work/Streams/Past/<YYYY-MM>/*.md`; `Work/Now.md` is generated | read-only |
| Daily notes | `Daily Notes/<YYYY-MM-DD>.md` | written by `run journal write` |
| Weekly and monthly summaries | `Daily Notes/Weekly/<YYYY>-W<nn>.md`, `Daily Notes/Monthly/<YYYY-MM>.md` | create |
| Optional chat agent | Configure `chat_agent` in `settings.json` if you delegate to a chat bot | read-only |

Times in notes use this machine's local clock.
"""


def _parse_agents(raw: str | None) -> list[str]:
    if not raw:
        return list(AGENT_SKILL_DIRS)
    picked = []
    for part in raw.split(","):
        name = part.strip().lower()
        if not name:
            continue
        if name not in AGENT_SKILL_DIRS:
            raise ValueError(f"unknown agent {name!r}; choose from {', '.join(AGENT_SKILL_DIRS)}")
        if name not in picked:
            picked.append(name)
    return picked


def _write_if_missing(path: Path, content: str, created: list[str], skipped: list[str]) -> None:
    if path.exists():
        skipped.append(str(path))
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    created.append(str(path))


def _runtime_doc(runtime: str) -> str:
    source = REPO / "adapters" / ("bb" if runtime == "bb" else "TEMPLATE") / "Runtime.md"
    return source.read_text(encoding="utf-8")


def run(
    runtime: str | None = None,
    agents: str | None = None,
    vault: str | None = None,
    settings_path: str | None = None,
    skills_dir: str | None = None,
    non_interactive: bool = False,
) -> dict:
    """Initialize settings, vault contract, and cross-agent skill links idempotently."""
    if not non_interactive and runtime is None:
        answer = input("Runtime [bb/generic] (default: bb): ").strip().lower()
        runtime = answer or "bb"
    runtime = (runtime or "bb").strip().lower()
    if runtime not in RUNTIMES:
        raise ValueError(f"unknown runtime {runtime!r}; expected one of {', '.join(RUNTIMES)}")

    if not non_interactive and vault is None:
        answer = input("Notes vault path (default: ~/Notes): ").strip()
        vault = answer or "~/Notes"
    vault_raw = vault or "~/Notes"

    if not non_interactive and agents is None:
        answer = input("Agents to link [claude-code,codex,pi] (default: all): ").strip()
        agents = answer or "claude-code,codex,pi"
    agent_list = _parse_agents(agents)

    cfg_path = Path(settings_path or os.environ.get("ENG_SETTINGS") or DEFAULT_PRIVATE).expanduser()
    skills_raw = skills_dir or "~/.agents/skills"
    forbidden_path = cfg_path.parent / "forbidden-terms.txt"
    extra_dirs = [AGENT_SKILL_DIRS[name] for name in agent_list]

    created: list[str] = []
    skipped: list[str] = []

    _write_if_missing(forbidden_path, STARTER_FORBIDDEN_TERMS, created, skipped)

    if cfg_path.exists():
        private = json.loads(cfg_path.read_text(encoding="utf-8"))
        skipped.append(str(cfg_path))
    else:
        vault_expanded = str(Path(vault_raw).expanduser())
        private = {
            "runtime": runtime,
            "vault": vault_expanded,
            "vault_folder": "Engineering",
            "skills_dir": skills_raw,
            "extra_skill_dirs": extra_dirs,
            "forbidden_terms": str(forbidden_path),
            "scratch_paths": [f"/{Path(vault_expanded).name}/"],
        }
        if runtime == "bb":
            private["bb_db"] = "~/.bb/bb.db"
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(json.dumps(private, indent=2) + "\n", encoding="utf-8")
        created.append(str(cfg_path))

    config = json.loads((REPO / "config.json").read_text(encoding="utf-8"))
    settings = Settings(config, private, cfg_path)

    vault_dir = settings.vault
    for rel in ("Work/Domains", "Work/Streams/Active", f"{settings.private.get('vault_folder', 'Engineering')}/Adapters"):
        (vault_dir / rel).mkdir(parents=True, exist_ok=True)

    today = date.today().isoformat()
    adapters_dir = settings.home / "Adapters"
    _write_if_missing(vault_dir / "Work" / "Chief of Staff.md", STARTER_COS.format(today=today), created, skipped)
    _write_if_missing(vault_dir / "Work" / "Untracked.md", STARTER_UNTRACKED, created, skipped)
    _write_if_missing(adapters_dir / "Sources.md", STARTER_SOURCES.format(runtime=settings.runtime), created, skipped)
    _write_if_missing(adapters_dir / "Runtime.md", _runtime_doc(settings.runtime), created, skipped)

    installed = install.apply(settings)

    agents_md = settings.skills_dir.parent / "AGENTS.md"
    _write_if_missing(agents_md, STARTER_AGENTS_MD, created, skipped)
    for name in agent_list:
        link_path = Path(AGENT_INSTRUCTION_FILES[name]).expanduser()
        if link_path.is_symlink() and not link_path.exists():
            link_path.unlink()
        if not link_path.exists() and not link_path.is_symlink():
            link_path.parent.mkdir(parents=True, exist_ok=True)
            link_path.symlink_to(agents_md)
            created.append(str(link_path))
        else:
            skipped.append(str(link_path))

    return {
        "runtime": settings.runtime,
        "settings": str(cfg_path),
        "vault": str(vault_dir),
        "skills_dir": str(settings.skills_dir),
        "agents_md": str(agents_md),
        "extra_skill_dirs": [str(Path(d).expanduser()) for d in settings.private.get("extra_skill_dirs", [])],
        "skills_installed": len(installed),
        "created": created,
        "skipped": skipped,
    }
