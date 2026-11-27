"""Keep company content out of this repository.

Two layers. Shape rules live here because they are generic: thread and project
ids, chat ids, home-directory paths. The words that identify an employer
(hostnames, system names, vault paths) live in a list outside the repository,
because that list is itself confidential. Without the list the check cannot
vouch for anything, so it fails.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

SHAPES = {
    "agent thread or project id": re.compile(r"\b(thr|proj|auto|env)_[a-z0-9]{8,14}\b"),
    "chat workspace id": re.compile(r"\b[CUWDG](?=[A-Z0-9]{8,11}\b)(?=[A-Z]*\d)(?=\d*[A-Z])[A-Z0-9]{8,11}\b"),
    "home directory path": re.compile(r"/(Users|home)/(?!you\b|me\b|example\b|name\b)[A-Za-z][\w.-]*/"),
    "pull request on a private host": re.compile(r"https?://[\w.-]+/repos/[\w.-]+/[\w.-]+/pulls/\d+"),
}
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".ico", ".woff", ".woff2", ".pyc"}


@dataclass
class Finding:
    path: str
    line: int
    rule: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.rule}"


class CannotCheck(RuntimeError):
    """The forbidden-terms list is missing or empty."""


def load_terms(path: Path) -> list[tuple[str, re.Pattern]]:
    """One term per line. `re:` starts a regular expression; `#` starts a comment."""
    if not path.exists():
        raise CannotCheck(f"forbidden-terms list not found at the configured location; refusing to pass")
    terms = []
    for number, raw in enumerate(path.read_text().splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        pattern = line[3:].strip() if line.startswith("re:") else re.escape(line)
        # The term itself is never printed: the output of this check can end up in a commit log.
        terms.append((f"forbidden term #{number}", re.compile(pattern, re.I)))
    if not terms:
        raise CannotCheck("forbidden-terms list is empty; refusing to pass")
    return terms


def scan_text(path: str, text: str, terms: list[tuple[str, re.Pattern]]) -> list[Finding]:
    findings = [Finding(path, 0, name) for name, pattern in terms if pattern.search(path)]
    rules = list(SHAPES.items()) + terms
    for number, line in enumerate(text.splitlines(), 1):
        for name, pattern in rules:
            if pattern.search(line):
                findings.append(Finding(path, number, name))
    return findings


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def files_to_check(repo: Path, staged: bool) -> list[tuple[str, str]]:
    """(path, content) for what is about to be committed, or for the whole tree."""
    if staged:
        names = _git(repo, "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").split("\0")
        read = lambda name: _git(repo, "show", f":{name}")
    else:
        try:
            names = _git(repo, "ls-files", "-co", "--exclude-standard", "-z").split("\0")
        except (subprocess.CalledProcessError, FileNotFoundError):
            names = [str(p.relative_to(repo)) for p in repo.rglob("*") if p.is_file() and ".git" not in p.parts]
        read = lambda name: (repo / name).read_text(errors="replace")
    result = []
    for name in filter(None, names):
        if Path(name).suffix.lower() in SKIP_SUFFIXES:
            continue
        try:
            result.append((name, read(name)))
        except (OSError, subprocess.CalledProcessError):
            continue
    return result


def check(repo: Path, terms_path: Path, staged: bool = False) -> list[Finding]:
    terms = load_terms(terms_path)
    findings: list[Finding] = []
    for name, text in files_to_check(repo, staged):
        findings.extend(scan_text(name, text, terms))
    return findings
