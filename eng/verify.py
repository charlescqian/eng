"""Build the verifier's prompt from the brief and the change, and nothing else.

An agent handed a conclusion tends to confirm it. The isolation is therefore
structural: this function takes a brief and a diff, keeps only the brief's
goal, tier, assumptions and checks, and has no parameter through which the
implementer's account of its own work could arrive.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from .settings import REPO

KEPT_SECTIONS = ("goal", "tier", "assumptions", "checks", "pre-flight")
PHASES = {
    "precheck": "No code has been written yet. Do not design or implement anything.",
    "after": "The change is finished. You did not write it and have not been told how it works.",
}


def _sections(brief: str, wanted: tuple[str, ...]) -> str:
    kept: list[str] = []
    keep_level: int | None = None
    in_fence = False
    for line in brief.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            if keep_level is not None:
                kept.append(line)
            continue
        heading = None if in_fence else re.match(r"^(#{1,6})\s+(.*)$", line)
        if heading:
            level = len(heading.group(1))
            title = heading.group(2).strip().lower()
            if keep_level is not None and level > keep_level:
                kept.append(line)
                continue
            if title.startswith(wanted):
                keep_level = level
                kept.append(line)
            else:
                keep_level = None
        elif keep_level is not None:
            kept.append(line)
    return "\n".join(kept).strip()


def brief_for_verifier(brief: str) -> str:
    """Only the sections a verifier needs. Anything else in the brief (plans,
    notes, discussion) is dropped."""
    return _sections(brief, KEPT_SECTIONS)


def brief_for_challenger(brief: str) -> str:
    """Goal and assumptions only. A challenger who reads the plan's argument
    tends to accept it."""
    return _sections(brief, ("goal", "assumptions"))


def challenge(brief: str, where: str = "") -> str:
    return ((REPO / "templates" / "challenger.md").read_text()
            .replace("{{BRIEF}}", brief_for_challenger(brief)).replace("{{WHERE}}", where or "not given"))


def diff(repo: Path, base: str) -> str:
    """The change as git sees it, including uncommitted work. Read-only."""
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    run = lambda *args: subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True, env=env).stdout
    return run("diff", "--stat", base) + "\n" + run("diff", base)


def prompt(brief: str, phase: str, change: str = "", where: str = "") -> str:
    if phase not in PHASES:
        raise ValueError(f"phase must be one of {', '.join(PHASES)}")
    if phase == "after" and not change.strip():
        raise ValueError("the after phase needs the change")
    template = (REPO / "templates" / f"verifier-{phase}.md").read_text()
    return (template.replace("{{SITUATION}}", PHASES[phase]).replace("{{BRIEF}}", brief_for_verifier(brief))
            .replace("{{WHERE}}", where or "not given").replace("{{CHANGE}}", change.strip()))
