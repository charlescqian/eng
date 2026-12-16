"""Install skills by copying, and report drift.

Agents load the installed copies, not this repository, so editing a skill here
changes nothing until `install --apply` runs. That step is the approval gate
for behaviour changes: a proposal is accepted by applying it.
"""

from __future__ import annotations

import filecmp
import shutil
import stat
from pathlib import Path

from .settings import REPO, Settings

RUNNER = """#!/bin/sh
# Written by `eng install`. Runs the eng CLI with this machine's private settings.
ENG_SETTINGS="{settings}" exec python3 "{repo}/bin/eng" "$@"
"""

LEGACY_SKILL_NAMES = (
    "eng-map",
    "eng-brief",
    "eng-challenge",
    "eng-verify",
    "eng-ready",
    "eng-shepherd",
    "eng-return",
    "eng-journal",
    "eng-retro",
    "eng-review",
)


def _prune_legacy(settings: Settings, skills_root: Path) -> None:
    """Remove renamed eng-* skill installs and symlinks without touching unrelated directories."""
    for legacy in LEGACY_SKILL_NAMES:
        target = settings.skills_dir / legacy
        if target.is_symlink():
            target.unlink()
        elif target.is_dir() and (target / "SKILL.md").is_file():
            shutil.rmtree(target)
    for extra in settings.private.get("extra_skill_dirs", []):
        extra_dir = Path(extra).expanduser()
        if extra_dir.exists() and extra_dir.resolve() == skills_root:
            continue
        for legacy in LEGACY_SKILL_NAMES:
            link = extra_dir / legacy
            if link.is_symlink():
                link.unlink()


def _files(root: Path) -> list[Path]:
    return sorted(p.relative_to(root) for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts)


def plan(settings: Settings) -> list[dict]:
    """What installing would change, one row per skill."""
    rows = []
    for source in sorted((REPO / "skills").iterdir()):
        if not (source / "SKILL.md").exists():
            continue
        target = settings.skills_dir / source.name
        if not target.exists():
            state = "new"
        else:
            changed = [str(f) for f in _files(source) if not (target / f).exists()
                       or not filecmp.cmp(source / f, target / f, shallow=False)]
            state = f"differs: {', '.join(changed)}" if changed else "same"
        rows.append({"skill": source.name, "state": state, "target": str(target)})
    return rows


def apply(settings: Settings) -> list[dict]:
    """Copy every skill, write the runner, and link skills for agents that
    look somewhere else."""
    rows = plan(settings)
    for row in rows:
        source, target = REPO / "skills" / row["skill"], Path(row["target"])
        for relative in _files(source):
            (target / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / relative, target / relative)
    runner = settings.skills_dir / "eng" / "run"
    runner.write_text(RUNNER.format(settings=settings.private_path, repo=REPO))
    runner.chmod(runner.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    skills_root = settings.skills_dir.resolve()
    for extra in settings.private.get("extra_skill_dirs", []):
        extra_dir = Path(extra).expanduser()
        if extra_dir.exists() and extra_dir.resolve() == skills_root:
            continue
        for row in rows:
            link = extra_dir / row["skill"]
            if link.is_symlink() and not link.exists():
                link.unlink()
            if not link.exists() and not link.is_symlink():
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to(row["target"])
    _prune_legacy(settings, skills_root)
    return plan(settings)


def doctor(settings: Settings) -> list[str]:
    """Everything that would make the system quietly not work."""
    problems = []
    required_keys = ["vault", "forbidden_terms", "skills_dir"]
    if settings.runtime == "bb":
        required_keys.insert(1, "bb_db")
    for key in required_keys:
        try:
            path = getattr(settings, key)
        except Exception as error:
            problems.append(str(error))
            continue
        if not path.exists():
            problems.append(f"{key} does not exist at the configured location")
    try:
        for row in plan(settings):
            if row["state"] != "same":
                problems.append(f"skill {row['skill']} is {row['state']} (run install --apply after approval)")
        if not (settings.skills_dir / "eng" / "run").exists():
            problems.append("runner script is not installed")
    except Exception as error:
        problems.append(f"cannot compare installed skills: {error}")
    hook = REPO / ".git" / "hooks" / "pre-commit"
    if (REPO / ".git").exists() and not hook.exists():
        problems.append("pre-commit hook is not installed (copy hooks/pre-commit to .git/hooks/)")
    return problems
