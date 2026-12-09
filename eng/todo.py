"""Optional Work/Todo.md refresh engine (disabled by default in config.json).

Enable in private settings.json with `"todo": {"enabled": true, "model": "..."}`.
When disabled, `bin/eng todo` exits 0 as a no-op without touching the vault.

Reads Work/Domains/*.md open decisions directly alongside active streams,
runtime threads, and configured PR hosts. Applies model suggestions and
verification evidence under fcntl.flock while keeping user lines intact.
"""

from __future__ import annotations

import concurrent.futures
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import adapters, journal, track
from .settings import NotConfigured, Settings

WORK_DIR, NOTE, DONE_DIR, STATE = "Work", "Todo.md", "Done", ".todo-state.json"
EVIDENCE, LOCK = ".todo-evidence.json", ".todo.lock"
TODO_HEAD, DONE_HEAD = "To do", "Done today"
AUTO = "ticked by the refresh"
KEEP_DAYS, KEEP_ITEMS = 30, 100
INACTIVE_DAYS = 14
MAX_ADD, MAX_DID, MIN_MISSING = 40, 10, 3
ACTIVITY_CAP = 80000
OPEN_COOLDOWN_HOURS, UNVERIFIABLE_COOLDOWN_HOURS, EVIDENCE_MAX_AGE_DAYS = 6.0, 24.0, 7

TASK = re.compile(r"^[-*+] \[(.)\] (.*)$")
REF = re.compile(r"#\d{3,}\b|\bthr_[a-z0-9]{6,}\b")
PR_NUM = re.compile(r"(?<![\w/])#(\d{3,})\b")
STREAM_LINK = re.compile(r"\[\[([^\]]+)\]\]")
ISO_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
SHORT_DATE = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(\d{1,2})\b")
MONTHS = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
          "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12}
HEADING = re.compile(r"^## +(.+?)\s*$")
THREAD_ID = re.compile(r"\bthr_[a-z0-9]{8,14}\b")
TAG = re.compile(r"(?<![\w&/#])#(?=[\w/-]*[A-Za-z_])([\w/-]+)")
SECRETS = [
    (re.compile(r"(password:?\**[ \t]*`?)[^`\s]+", re.I), r"\1[redacted]"),
    (re.compile(r"(-u\s+[\w.-]+:)\S+"), r"\1[redacted]"),
    (re.compile(r"\b(Bearer\s+)[\w.~+/=-]{12,}", re.I), r"\1[redacted]"),
    (re.compile(r"\b(?:sk|ghp|gho|xox[abprs])[-_][\w-]{12,}"), "[redacted]"),
]

TEMPLATE = """# To do

Tick a box when something is done. A refresh moves it to "Done today", adds newly owed items, and ticks items backed by evidence (untick an item if that is wrong).
Add, edit, or delete lines freely: the refresh never changes your wording, and a line you tick or delete does not come back.
Earlier days are in the `Done` folder next to this note.

## To do

## Done today

"""

SYSTEM = """You keep the user's to-do list current. You receive the current list, today's completed record, open domain decisions and tracker streams, live PR and thread statuses, and today's agent activity. Reply with one JSON object and nothing else:

{"add": [{"text": "", "stream": "", "ref": ""}],
 "done": [{"id": "", "evidence": ""}],
 "did": [{"at": "HH:MM", "text": "", "ref": ""}]}

add: actions the user still owes that are not on the list yet.
- Check every line under DOMAIN OPEN DECISIONS, TRACKER STREAMS, THREADS THAT NEED YOU, and optional OPEN CHAT-AGENT ASKS.
- One item per concrete step. Start with a verb. At most 140 characters. Keep PR numbers (#123) and thread IDs intact.
- Do not duplicate an item already on the list, checked or unchecked.
- Do not add review, approval, rebase, or merge actions for a PR whose PR STATUS is MERGED or CLOSED.
- Only add actions stated by a source. Never invent follow-ups.

done: open items on the list that sources prove are finished.
- Mark an item done only when a source proves the action happened.
- Cite date/time and decisive status or words in `evidence`.
- Never list an item that is already checked.

did: outcomes finished in exchanges marked NEW (at most 10 lines, past tense, one per outcome).
- Copy `at` as HH:MM from the NEW exchange.

Empty arrays are fine."""


class Problem(Exception):
    """A source, the model, or the note layout failed. User edits stay intact."""


def one_line(value) -> str:
    return " ".join(str(value or "").split())


def unique(seq):
    seen = set()
    return [x for x in seq if not (x in seen or seen.add(x))]


def redact(text: str, extra_prefixes: list[str] | None = None) -> str:
    for pattern, put_val in SECRETS:
        text = pattern.sub(put_val, text)
    prefixes = [re.escape(p.strip()) for p in (extra_prefixes or []) if isinstance(p, str) and p.strip()]
    if prefixes:
        custom = re.compile(r"\b(?:" + "|".join(prefixes) + r")[-_][\w-]{12,}")
        text = custom.sub("[redacted]", text)
    return text


def clean(text, limit: int, extra_prefixes: list[str] | None = None) -> str:
    text = re.sub(r"^(?:[-*+] +)?(?:\[.\] +)?", "", redact(one_line(text), extra_prefixes))
    pieces = text.split("`")
    for i in range(0, len(pieces), 2):
        pieces[i] = TAG.sub(r"`#\1`", pieces[i])
    text = "`".join(pieces)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def key(text: str) -> str:
    text = re.sub(r"^[-*+] +(?:\d{1,2}:\d{2} +)?", "", text)
    return re.sub(r"\W+", " ", text.split(" · ")[0].lower()).strip()


def thread_suffix(ref, text: str) -> str:
    found = THREAD_ID.search(str(ref or ""))
    return " · `%s`" % found.group(0) if found and found.group(0) not in text else ""


def split(text: str) -> list:
    parts = [[None, []]]
    for line in text.split("\n"):
        if HEADING.match(line):
            parts.append([line, []])
        else:
            parts[-1][1].append(line)
    return parts


def find(parts: list, name: str):
    for part in parts:
        match = HEADING.match(part[0]) if part[0] else None
        if match and match.group(1).strip().lower() == name.lower():
            return part
    return None


def join(parts: list) -> str:
    return "\n".join(line for head, body in parts for line in ([] if head is None else [head]) + body)


def blocks(lines: list[str]) -> list[list[str]]:
    out = []
    for line in lines:
        if line.strip() and line[0] in " \t" and out and out[-1][0].strip():
            out[-1].append(line)
        else:
            out.append([line])
    return out


def put(section: list, new: list) -> None:
    if not new:
        return
    end = len(section)
    while end and not section[end - 1][0].strip():
        end -= 1
    section[end:] = ([] if end else [[""]]) + new + [[""]]


def log(done: list, line: str) -> None:
    for n, block in enumerate(done):
        stamp = re.match(r"- (\d\d:\d\d) ", block[0])
        if stamp and stamp.group(1) > line[2:7]:
            done.insert(n, [line])
            return
    put(done, [[line]])


def mark(block: list[str]) -> str | None:
    match = TASK.match(block[0])
    return match.group(1) if match else None


def label(block: list[str]) -> str:
    return TASK.match(block[0]).group(2).strip()


def rejected(block: list[str]) -> bool:
    return any(AUTO in line for line in block[1:])


class Note:
    """Todo.md as two sections of blocks, keeping every other line intact."""

    def __init__(self, text: str) -> None:
        self.parts = split(text)
        self._todo, self._done = find(self.parts, TODO_HEAD), find(self.parts, DONE_HEAD)
        for part, name in ((self._todo, TODO_HEAD), (self._done, DONE_HEAD)):
            if part is None:
                raise Problem(
                    '%s has no "## %s" heading. Put the heading back, or delete the note to start a new one.'
                    % (NOTE, name)
                )
        self.todo, self.done = blocks(self._todo[1]), blocks(self._done[1])

    def text(self) -> str:
        self._todo[1] = [line for block in self.todo for line in block]
        self._done[1] = [line for block in self.done for line in block]
        return join(self.parts)

    def file(self) -> int:
        stay, ticked, kept, reopened = [], [], [], []
        for block in self.todo:
            (ticked if mark(block) in ("x", "X") else stay).append(block)
        for block in self.done:
            (reopened if mark(block) == " " else kept).append(block)
        for section, left in ((stay, ticked), (kept, reopened)):
            while left and len(section) > 1 and not section[-1][0].strip() and not section[-2][0].strip():
                section.pop()
        self.todo, self.done = stay, kept
        put(self.done, ticked)
        put(self.todo, reopened)
        return len(ticked) + len(reopened)

    def open(self) -> list[list[str]]:
        return [block for block in self.todo if mark(block) == " "]

    def closed(self) -> list[str]:
        return [label(block) for block in self.todo + self.done if mark(block) not in (None, " ")]

    def texts(self) -> list[str]:
        return [label(block) for block in self.open()] + self.closed()

    def record(self) -> list[str]:
        return [block[0] for block in self.done if block[0].strip() and mark(block) is None]

    def tick(self, text: str, proof: str) -> bool:
        for block in self.open():
            if label(block) == text and not rejected(block):
                block[0] = block[0].replace("[ ]", "[x]", 1)
                block.append("\t- " + proof)
                return True
        return False

    def take_done(self) -> list[list[str]]:
        moved = [block for block in self.done if block[0].strip()]
        if moved:
            self.done = [[""]]
        return moved


def load_domain_decisions(work: Path | None, tracker: dict | None = None) -> list[dict]:
    """Read open decisions directly from Work/Domains/*.md, falling back to tracker['domains']."""
    decisions: list[dict] = []
    if work is not None and (work / "Domains").is_dir():
        domains, _ = track.load_domains(work)
        for d in domains:
            if d.get("status") != "active":
                continue
            for item in d.get("open_decisions") or []:
                decisions.append({"domain": d["name"], "text": item})
        if decisions:
            return decisions
    for d in (tracker or {}).get("domains") or []:
        if not isinstance(d, dict) or d.get("status", "active") != "active":
            continue
        for item in d.get("open_decisions") or []:
            decisions.append({"domain": d.get("name") or d.get("slug") or "", "text": item})
    return decisions


def render_list(note: Note, gone: list[str]) -> tuple[str, dict[str, str]]:
    lines, ids = [], {}
    for n, block in enumerate(note.open(), 1):
        ids["T%02d" % n] = label(block)
        lines.append(
            "T%02d [ ] %s%s" % (n, label(block), " (user unticked this: it is not done)" if rejected(block) else "")
        )
    for n, text in enumerate(unique(note.closed() + gone), 1):
        lines.append("X%02d [x] %s" % (n, text))
    if not lines:
        return "LIST\n(empty)", ids
    return "LIST (id, checkbox, text; [x] means finished or removed by user)\n" + "\n".join(lines), ids


def render_record(note: Note) -> str:
    lines = note.record()
    return "RECORD OF THE DAY SO FAR (already written down)\n" + ("\n".join(lines) if lines else "(nothing yet)")


def _parse_iso_date(value) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def is_inactive_day(day_str, now: dt.datetime, days: int = INACTIVE_DAYS) -> bool:
    d = _parse_iso_date(day_str)
    return bool(d and (now.date() - d).days >= days)


def chat_line_day(line: str, now: dt.datetime) -> str:
    dates = []
    for raw in ISO_DATE.findall(str(line or "")):
        d = _parse_iso_date(raw)
        if d:
            dates.append(d)
    for mon, day in SHORT_DATE.findall(str(line or "")):
        try:
            cand = dt.date(now.year, MONTHS[mon], int(day))
            if (cand - now.date()).days > 30:
                cand = dt.date(now.year - 1, MONTHS[mon], int(day))
            dates.append(cand)
        except ValueError:
            continue
    return max(dates).isoformat() if dates else ""


def filter_tracker(tracker: dict, now: dt.datetime, days: int = INACTIVE_DAYS) -> dict:
    if not isinstance(tracker, dict):
        return tracker
    streams = [
        s for s in (tracker.get("streams") or [])
        if s.get("status") != "done"
        and not is_inactive_day(s.get("last_touched") or s.get("updated"), now, days)
    ]
    needs_you = [
        t for t in (tracker.get("needs_you") or [])
        if not is_inactive_day(t.get("last_active"), now, days)
    ]
    out = dict(tracker)
    out["streams"] = streams
    out["needs_you"] = needs_you
    chat = tracker.get("chat_agent")
    if isinstance(chat, dict):
        out["chat_agent"] = {
            **chat,
            "open": [r for r in (chat.get("open") or []) if not is_inactive_day(chat_line_day(r, now), now, days)],
        }
    return out


def prune_inactive(note: Note, tracker: dict, threads: dict, now: dt.datetime, days: int = INACTIVE_DAYS) -> list[str]:
    stream_days = {
        s.get("name"): (s.get("last_touched") or s.get("updated") or "")
        for s in (tracker.get("streams") or [])
        if isinstance(s, dict) and s.get("name")
    }
    kept, pruned = [], []
    for block in note.todo:
        if mark(block) != " ":
            kept.append(block)
            continue
        text = label(block)
        tids = THREAD_ID.findall(text)
        known_tids = [tid for tid in tids if tid in threads]
        drop = False
        if known_tids and len(known_tids) == len(tids):
            if all(
                threads[tid].get("status") != "active"
                and is_inactive_day(threads[tid].get("updated_day"), now, days)
                for tid in known_tids
            ):
                drop = True
        if not drop and not known_tids:
            m = STREAM_LINK.search(text)
            if m and m.group(1) in stream_days and is_inactive_day(stream_days[m.group(1)], now, days):
                drop = True
        if drop:
            pruned.append(text)
        else:
            kept.append(block)
    if pruned:
        note.todo = kept
    return pruned


def render_tracker(data: dict, work: Path | None = None) -> str:
    lines: list[str] = []
    decisions = load_domain_decisions(work, data)
    if decisions:
        lines.append("DOMAIN OPEN DECISIONS (domain | open decision)")
        for item in decisions:
            lines.append("- %s | %s" % (item["domain"], one_line(item["text"])))
        lines.append("")

    lines.append("TRACKER STREAMS (name | status | next action | waiting on)")
    for s in data.get("streams") or []:
        if s["status"] == "done":
            continue
        status = s["status"] + (", quiet for 7+ days" if s.get("stale") else "")
        lines.append("- %s | %s | %s | %s" % (s["name"], status, s.get("next") or "-", s.get("waiting_on") or "-"))
    lines.append("")
    lines.append("THREADS THAT NEED YOU (thread | agent | why | last active | stream | title)")
    for t in data.get("needs_you") or []:
        lines.append("- %s | %s | %s | %s | %s | %s" % (
            t["id"], t["provider"], t["reason"], t["last_active"], t.get("stream") or "-", one_line(t.get("title"))[:90]
        ))

    chat = data.get("chat_agent")
    if isinstance(chat, dict) and chat.get("open"):
        lines.append("")
        lines.append("OPEN CHAT-AGENT ASKS (%s)" % (chat.get("name") or "chat agent"))
        for r in chat["open"]:
            lines.append("- " + re.sub(r"\]\(https?://[^)]*\)", "]", r))
    return "\n".join(lines)


def uncovered(tracker: dict, note: Note, gone: list[str], prs: dict | None = None, work: Path | None = None) -> list[str]:
    prs = prs or {}
    closed_prs = {"#" + str(n) for n, info in prs.items() if info.get("state") in ("MERGED", "CLOSED")}
    owed = [s.get("next") or "" for s in tracker.get("streams") or [] if s.get("status") != "done"]
    owed += [d["text"] for d in load_domain_decisions(work, tracker)]
    chat = tracker.get("chat_agent")
    if isinstance(chat, dict):
        owed += list(chat.get("open") or [])
    have = set(REF.findall("\n".join([note.text()] + gone))) | closed_prs
    return unique(ref for ref in REF.findall("\n".join(str(line) for line in owed)) if ref not in have)


@contextlib.contextmanager
def work_lock(work: Path):
    lock_path = work / LOCK
    with open(lock_path, "a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def resolve_exe(env_name: str, cmd_name: str) -> str:
    if env_name in os.environ:
        return os.environ[env_name]
    return shutil.which(cmd_name) or cmd_name


def _run_tool_json(cmd: list[str], timeout: int = 15):
    if not cmd or not cmd[0]:
        return None
    env = dict(os.environ)
    exe_dir = os.path.dirname(cmd[0])
    if exe_dir:
        env["PATH"] = exe_dir + os.pathsep + env.get("PATH", "")
    try:
        proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, env=env)
        if proc.returncode != 0:
            return None
        return json.loads(proc.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def _host_specs(todo_cfg: dict) -> list[dict]:
    hosts = todo_cfg.get("pr_hosts")
    if isinstance(hosts, list) and hosts:
        return [h for h in hosts if isinstance(h, dict) and h.get("host")]
    return [{"name": "github", "host": "github.com", "cli": "gh", "kind": "github"}]


def scan_pr_repos(work: Path, todo_cfg: dict, chat_agent_cfg: dict | None = None) -> dict[str, tuple[dict, str]]:
    """Map PR number -> (host_spec, owner/repo) from configured PR host URLs in Work notes."""
    hosts = _host_specs(todo_cfg)
    patterns = [
        (spec, re.compile(rf"https?://{re.escape(spec['host'])}/([\w.-]+/[\w.-]+)/pull/(\d+)"))
        for spec in hosts
    ]
    files = [work / NOTE]
    if chat_agent_cfg and chat_agent_cfg.get("note"):
        files.append(work / chat_agent_cfg["note"])
    for folder in (work / "Domains", work / "Streams" / "Active"):
        if folder.is_dir():
            files.extend(sorted(folder.glob("*.md")))

    repos: dict[str, tuple[dict, str]] = {}
    for path in files:
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for spec, pattern in patterns:
            for repo, num in pattern.findall(text):
                repos.setdefault(num, (spec, repo))
    return repos


def collect_pr_targets(
    work: Path,
    note: Note,
    tracker: dict,
    todo_cfg: dict,
    chat_agent_cfg: dict | None = None,
) -> dict[str, tuple[dict, str]]:
    repos = scan_pr_repos(work, todo_cfg, chat_agent_cfg)
    chunks = [label(block) for block in note.open()]
    chunks += [s.get("next") or "" for s in tracker.get("streams") or [] if s.get("status") != "done"]
    chunks += [d["text"] for d in load_domain_decisions(work, tracker)]
    chat = tracker.get("chat_agent")
    if isinstance(chat, dict):
        chunks += list(chat.get("open") or [])

    hosts = _host_specs(todo_cfg)
    targets: dict[str, tuple[dict, str]] = {}
    for num in unique(PR_NUM.findall("\n".join(str(c) for c in chunks))):
        if num in repos:
            targets[num] = repos[num]
            continue
        for spec in hosts:
            default_repo = spec.get("default_repo")
            min_num = int(spec.get("min_number") or 0)
            if default_repo and int(num) >= min_num:
                targets[num] = (spec, default_repo)
                break
    return targets


def _is_bot_reviewer(login: str, user_type: str = "", app=None, bot_logins: list[str] | None = None) -> bool:
    low = (login or "").lower()
    if app or str(user_type or "").lower() == "bot":
        return True
    configured = {b.lower() for b in (bot_logins or []) if b}
    return low.endswith("[bot]") or low.endswith("gserviceaccount.com") or low in configured


def _summarize_reviews(reviews, bot_logins: list[str] | None = None) -> str:
    latest = {}
    for rev in reviews or []:
        if not isinstance(rev, dict) or rev.get("dismissed_by"):
            continue
        user = rev.get("user") or rev.get("author") or {}
        login = user.get("login") or ""
        if not login or _is_bot_reviewer(login, user.get("type"), rev.get("performed_via_github_app"), bot_logins):
            continue
        state = str(rev.get("state") or "").upper()
        if state in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            latest[login] = state
    approved = sorted(u for u, st in latest.items() if st == "APPROVED")
    changes = sorted(u for u, st in latest.items() if st == "CHANGES_REQUESTED")
    if changes:
        return "human changes requested by " + ", ".join(changes)
    if approved:
        return "human approved by " + ", ".join(approved)
    return "no human approval yet"


def summarize_pr(num: str, kind: str, repo: str, raw, bot_logins: list[str] | None = None) -> dict | None:
    if not isinstance(raw, dict):
        return None
    if kind == "github":
        raw_state = str(raw.get("state") or "OPEN").upper()
        merged = raw_state == "MERGED" or bool(raw.get("mergedAt"))
        state = "MERGED" if merged else raw_state
        day = str(raw.get("mergedAt") or "")[:10] if merged else (
            str(raw.get("closedAt") or "")[:10] if state == "CLOSED" else ""
        )
        draft = bool(raw.get("isDraft"))
        if state == "OPEN":
            review = _summarize_reviews(raw.get("reviews"), bot_logins)
            if review == "no human approval yet":
                decision = str(raw.get("reviewDecision") or "").upper()
                if decision == "APPROVED":
                    review = "human approved"
                elif decision == "CHANGES_REQUESTED":
                    review = "human changes requested"
        else:
            review = ""
    else:
        merged = bool(raw.get("merged"))
        state = "MERGED" if merged else str(raw.get("state") or "open").upper()
        day = str(raw.get("merged_at") or "")[:10] if merged else (
            str(raw.get("closed_at") or "")[:10] if state == "CLOSED" else ""
        )
        draft = bool(raw.get("draft"))
        review = _summarize_reviews(raw.get("reviews"), bot_logins) if state == "OPEN" else ""
    return {"number": str(num), "repo": repo, "state": state, "date": day, "draft": draft, "review": review}


def fetch_pr_status(
    work: Path,
    note: Note,
    tracker: dict,
    todo_cfg: dict,
    fixture: Path | None,
    chat_agent_cfg: dict | None = None,
) -> dict:
    if fixture:
        path = fixture / "prs.json"
        if not path.exists():
            return {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {str(k).lstrip("#"): v for k, v in raw.items() if isinstance(v, dict)} if isinstance(raw, dict) else {}

    targets = collect_pr_targets(work, note, tracker, todo_cfg, chat_agent_cfg)
    if not targets:
        return {}
    bot_logins = list(todo_cfg.get("bot_logins") or [])

    def one(item):
        num, (spec, repo) = item
        cli_name = str(spec.get("cli") or "gh")
        kind = str(spec.get("kind") or "github")
        env_key = f"TODO_{str(spec.get('name') or cli_name).upper()}_CLI"
        exe = resolve_exe(env_key, cli_name)
        if kind == "github":
            raw = _run_tool_json(
                [exe, "pr", "view", str(num), "-R", repo, "--json",
                 "number,state,isDraft,reviewDecision,mergedAt,closedAt,reviews,headRefOid"],
                timeout=15,
            )
        else:
            raw = _run_tool_json([exe, "pr", "view", str(num), "-R", repo, "--json"], timeout=15)
        return str(num), summarize_pr(num, kind, repo, raw, bot_logins)

    out = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(targets))) as pool:
        for num, info in pool.map(one, targets.items()):
            if info:
                out[num] = info
    return out


def render_prs(prs: dict) -> str:
    if not prs:
        return ""
    lines = ["PR STATUS (live state from configured PR hosts; authoritative over older tracker text)"]
    for num in sorted(prs, key=lambda x: (int(x) if str(x).isdigit() else 0, str(x))):
        p = prs[num]
        repo = p.get("repo") or "unknown"
        state = str(p.get("state") or "UNKNOWN").upper()
        day = p.get("date") or ""
        if state == "MERGED":
            detail = "MERGED (%s)" % day if day else "MERGED"
        elif state == "CLOSED":
            detail = "CLOSED (not merged, %s)" % day if day else "CLOSED (not merged)"
        else:
            kind = "draft" if p.get("draft") else "ready"
            rev = p.get("review") or "no human approval yet"
            detail = "OPEN (%s; %s)" % (kind, rev)
        lines.append("- #%s (%s): %s" % (num, repo, detail))
    return "\n".join(lines)


def collect_thread_ids(note: Note, tracker: dict) -> list[str]:
    chunks = [label(block) for block in note.open()]
    chunks += [str(t.get("id") or "") for t in tracker.get("needs_you") or []]
    return sorted(set(THREAD_ID.findall("\n".join(chunks))))


def summarize_thread(tid: str, raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    t = raw.get("thread") if isinstance(raw.get("thread"), dict) else raw
    if not isinstance(t, dict) or not (t.get("id") or tid):
        return None
    status = str((t.get("runtime") or {}).get("displayStatus") or t.get("status") or "unknown").lower()
    read_at = t.get("lastReadAt") or 0
    attn_at = t.get("latestAttentionAt") or 0
    unread = bool(attn_at > read_at)
    archived = bool(t.get("archivedAt"))
    pending = bool(t.get("hasPendingInteraction"))
    active_ms = t.get("latestAttentionAt") or t.get("updatedAt") or 0
    updated_day = dt.datetime.fromtimestamp(active_ms / 1000).strftime("%Y-%m-%d") if active_ms else ""
    return {
        "id": str(t.get("id") or tid),
        "status": status,
        "read": not unread,
        "archived": archived,
        "pending": pending,
        "updated_day": updated_day,
    }


def fetch_thread_status(note: Note, tracker: dict, settings: Settings, fixture: Path | None) -> dict:
    if fixture:
        path = fixture / "threads.json"
        if not path.exists():
            return {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {str(k): v for k, v in raw.items() if isinstance(v, dict)} if isinstance(raw, dict) else {}

    tids = collect_thread_ids(note, tracker)
    if not tids:
        return {}
    try:
        adapter = adapters.for_settings(settings)
    except (NotConfigured, ValueError):
        return {}
    if type(adapter).thread_status is adapters.LogAdapter.thread_status:
        return {}

    def one(tid):
        raw = adapter.thread_status(tid)
        return tid, summarize_thread(tid, raw)

    out = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(tids))) as pool:
        for tid, info in pool.map(one, tids):
            if info:
                out[tid] = info
    return out


def render_threads(threads: dict) -> str:
    if not threads:
        return ""
    lines = ["THREAD STATUS (live runtime state; authoritative over older tracker text)"]
    for tid in sorted(threads):
        t = threads[tid]
        bits = []
        if t.get("archived"):
            bits.append("archived")
        bits.append(str(t.get("status") or "unknown"))
        bits.append("read" if t.get("read") else "unread")
        if t.get("pending"):
            bits.append("waiting_for_input")
        suffix = " (updated %s)" % t["updated_day"] if t.get("updated_day") else ""
        lines.append("- %s: %s%s" % (tid, ", ".join(bits), suffix))
    return "\n".join(lines)


def _parse_stamp(value) -> dt.datetime | None:
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(str(value or "")[:19], fmt)
        except ValueError:
            continue
    return None


def load_evidence(work: Path) -> dict:
    try:
        data = json.loads((work / EVIDENCE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"items": {}}
    if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
        return {"items": {}}
    return data


def save_evidence(work: Path, data: dict, now: dt.datetime) -> None:
    cutoff = now - dt.timedelta(days=KEEP_DAYS)
    kept = {}
    for k, entry in (data.get("items") or {}).items():
        if not isinstance(entry, dict):
            continue
        ts = _parse_stamp(entry.get("checked_at"))
        if ts is None or ts >= cutoff:
            kept[k] = entry
    write_atomic(work / EVIDENCE, json.dumps({"items": kept}, indent=1, sort_keys=True))


def apply_evidence(note: Note, evidence: dict, now: dt.datetime, when: str) -> int:
    items = (evidence or {}).get("items") or {}
    cutoff = now - dt.timedelta(days=EVIDENCE_MAX_AGE_DAYS)
    ticked = 0
    for block in list(note.open()):
        text = label(block)
        entry = items.get(key(text))
        if not isinstance(entry, dict) or entry.get("status") != "done":
            continue
        ts = _parse_stamp(entry.get("checked_at"))
        if ts is None or ts < cutoff:
            continue
        proof = clean(entry.get("evidence"), 240)
        if proof and note.tick(text, "%s %s: %s" % (AUTO, when, proof)):
            ticked += 1
    if ticked:
        note.file()
    return ticked


def build_check_queue(
    work: Path,
    now: dt.datetime,
    open_hours: float = OPEN_COOLDOWN_HOURS,
    unverifiable_hours: float = UNVERIFIABLE_COOLDOWN_HOURS,
    include_all: bool = False,
) -> dict:
    path = work / NOTE
    note = Note(path.read_text(encoding="utf-8") if path.exists() else TEMPLATE)
    evidence_items = load_evidence(work).get("items") or {}
    queue = []
    skipped = {"rejected": 0, "done": 0, "cooldown": 0}
    for n, block in enumerate(note.open(), 1):
        if rejected(block):
            skipped["rejected"] += 1
            continue
        text = label(block)
        item_key = key(text)
        prev = evidence_items.get(item_key) if isinstance(evidence_items.get(item_key), dict) else None
        if prev:
            st = prev.get("status")
            ts = _parse_stamp(prev.get("checked_at"))
            age_hours = (now - ts).total_seconds() / 3600.0 if ts else 1e9
            if st == "done" and age_hours < EVIDENCE_MAX_AGE_DAYS * 24:
                skipped["done"] += 1
                continue
            if not include_all:
                if st == "open" and age_hours < open_hours:
                    skipped["cooldown"] += 1
                    continue
                if st == "unverifiable" and age_hours < unverifiable_hours:
                    skipped["cooldown"] += 1
                    continue
        queue.append({
            "id": "T%02d" % n,
            "key": item_key,
            "text": text,
            "refs": unique(REF.findall(text)),
            "last_check": prev,
        })
    return {"generated_at": now.strftime("%Y-%m-%d %H:%M"), "due": queue, "skipped": skipped}


def record_evidence(work: Path, raw_text: str, now: dt.datetime) -> int:
    try:
        payload = json.loads(raw_text)
    except ValueError as err:
        raise Problem("invalid evidence JSON: %s" % err)
    rows = payload.get("items") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise Problem('evidence JSON must be a list or {"items": [...]}')
    data = load_evidence(work)
    items = data.setdefault("items", {})
    stamp = now.strftime("%Y-%m-%d %H:%M")
    recorded = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        status = one_line(row.get("status")).lower()
        if status not in ("done", "open", "unverifiable"):
            continue
        text = one_line(row.get("text"))
        raw_key = one_line(row.get("key"))
        item_key = key(raw_key) if raw_key else (key(text) if text else "")
        if not item_key:
            continue
        proof = clean(row.get("evidence"), 240)
        if status == "done" and not proof:
            continue
        items[item_key] = {
            "text": text or items.get(item_key, {}).get("text", ""),
            "checked_at": stamp,
            "status": status,
            "evidence": proof,
        }
        recorded += 1
    save_evidence(work, data, now)
    return recorded


def fingerprint(*fields) -> str:
    return hashlib.sha256("|".join(one_line(f) for f in fields).encode("utf-8")).hexdigest()[:12]


def render_day(data: dict, seen: set[str]):
    head = (
        "TODAY'S ACTIVITY IN AGENT THREADS (user message, then start of agent reply; "
        "NEW marks what happened since the last look)"
    )
    chunks = []
    for t in data.get("threads") or []:
        lines, prints, fresh = ["== %s [%s] %s" % (t["thread"], t["agent"], one_line(t["title"])[:80])], [], {}

        def new(at, *fields):
            prints.append(fingerprint(t["thread"], *fields))
            if prints[-1] in seen:
                return ""
            fresh[at] = str(t["thread"])
            return "NEW "

        for e in t.get("exchanges") or []:
            at = str(e["at"])
            lines.append("%s%s USER: %s" % (new(at, at, e.get("he"), e.get("agent")), at, one_line(e.get("he"))))
            lines.append("      AGENT: %s" % one_line(e.get("agent")))
        hidden = int(t.get("prompt_count") or 0) - len(t.get("exchanges") or [])
        last = str(t.get("last") or "")
        if hidden > 0:
            lines.append("%s%s (%d later messages not shown) LATEST REPLY: %s" % (
                new(last, "latest", t.get("last_reply")), last, hidden, one_line(t.get("last_reply"))
            ))
        chunks.append((last, "\n".join(lines), prints, fresh))
    room, keep = ACTIVITY_CAP, set()
    for i in sorted(range(len(chunks)), key=lambda i: chunks[i][0], reverse=True):
        room -= len(chunks[i][1])
        if room < 0:
            break
        keep.add(i)
    shown = [chunk for i, chunk in enumerate(chunks) if i in keep]
    if len(shown) < len(chunks):
        head += "\n(%d quiet threads omitted)" % (len(chunks) - len(shown))
    fresh = {}
    for chunk in shown:
        for at, thread in chunk[3].items():
            fresh.setdefault(at, []).append(thread)
    return "\n".join([head] + ([c[1] for c in shown] or ["(none)"])), [p for c in shown for p in c[2]], fresh


def render(note: Note, gone: list[str], sources: str):
    listing, ids = render_list(note, gone)
    return "\n\n".join([listing, render_record(note), sources]), ids


def load_sources(settings: Settings, vault: Path, day: str, fixture: Path | None):
    if fixture:
        tracker = json.loads((fixture / "tracker.json").read_text(encoding="utf-8"))
        path = fixture / ("activity-%s.json" % day)
        return tracker, json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    raw_tracker = json.loads(
        track.to_json(track.build(vault / WORK_DIR, 14, dt.datetime.now(), write=False, chat_agent_cfg=settings.chat_agent))
    )
    try:
        activity = journal.collect(settings, dt.date.fromisoformat(day))
    except Exception:
        activity = {"threads": []}
    return raw_tracker, activity


def render_sources(
    tracker: dict,
    activity: dict,
    seen: set[str],
    prs=None,
    threads=None,
    work: Path | None = None,
    redact_prefixes: list[str] | None = None,
):
    try:
        day, prints, fresh = render_day(activity, seen)
        parts = [render_tracker(tracker, work=work)]
        pr_text = render_prs(prs or {})
        if pr_text:
            parts.append(pr_text)
        thread_text = render_threads(threads or {})
        if thread_text:
            parts.append(thread_text)
        parts.append(day)
        return redact("\n\n".join(parts), redact_prefixes), prints, fresh, [s["name"] for s in tracker.get("streams") or []]
    except (KeyError, TypeError, AttributeError) as err:
        raise Problem("unexpected tracker or activity shape: %r" % err)


def parse(reply: str):
    start, end = reply.find("{"), reply.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        data = json.loads(reply[start:end + 1])
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    out = {}
    for name in ("add", "done", "did"):
        rows = data.get(name) or []
        if not isinstance(rows, list):
            return None
        out[name] = [row for row in rows if isinstance(row, dict)]
    return out


def build_model_cmd(prompt: str, todo_cfg: dict) -> list[str]:
    model = os.environ.get("TODO_MODEL") or str(todo_cfg.get("model") or "").strip()
    thinking = os.environ.get("TODO_THINKING") or str(todo_cfg.get("thinking") or "low").strip()
    cmd_name = (
        os.environ.get("TODO_COMMAND")
        or os.environ.get("TODO_CLI")
        or os.environ.get("TODO_PI")
        or str(todo_cfg.get("command") or todo_cfg.get("cli") or "pi").strip()
    )
    exe = shutil.which(cmd_name) or cmd_name
    custom_args = todo_cfg.get("args")
    if isinstance(custom_args, list) and custom_args:
        if any("{model}" in str(a) for a in custom_args) and not model:
            raise Problem("todo.model is not configured in settings.json")
        values = {"model": model, "thinking": thinking, "system": SYSTEM, "prompt": prompt}
        rendered = [str(a).format(**values) for a in custom_args]
        if not any("{prompt}" in str(a) for a in custom_args):
            rendered.append(prompt)
        return [exe, *rendered]
    if not model:
        raise Problem("todo.model is not configured in settings.json")
    return [
        exe, "-p", "--model", model, "--thinking", thinking, "--no-tools", "--no-mcp", "--no-skills",
        "--no-context-files", "--no-prompt-templates", "--no-session", "--mode", "json",
        "--system-prompt", SYSTEM, prompt,
    ]


def ask(prompt: str, todo_cfg: dict, fixture: Path | None):
    if fixture and (fixture / "reply.json").exists():
        return parse((fixture / "reply.json").read_text(encoding="utf-8")), 0.0
    cmd = build_model_cmd(prompt, todo_cfg)
    exe = cmd[0]
    env = dict(os.environ)
    exe_dir = os.path.dirname(exe)
    if exe_dir:
        env["PATH"] = exe_dir + os.pathsep + env.get("PATH", "")
    why = "no reply"
    for _ in range(2):
        try:
            proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=90, env=env)
        except subprocess.TimeoutExpired:
            why = "no reply from %s in 90 seconds" % exe
            continue
        except OSError as err:
            why = "%s: %s" % (exe, err)
            continue
        text, cost = "", 0.0
        for line in proc.stdout.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict) or not isinstance(event.get("message"), dict):
                continue
            message = event["message"]
            if event.get("type") == "message_end" and message.get("role") == "assistant":
                text = "".join(p.get("text", "") for p in message.get("content", []) if p.get("type") == "text")
                cost = float(((message.get("usage") or {}).get("cost") or {}).get("total") or 0)
        answer = parse(text) if text else parse(proc.stdout)
        if answer is not None:
            return answer, cost
        why = "exit %d, %s" % (proc.returncode, one_line(proc.stderr or text or "empty reply")[-300:])
    raise Problem("the model call failed (%s)" % why)


def apply(note: Note, answer: dict, ids: dict, when: str, streams: list[str], gone: list[str], fresh: dict):
    names = {name.lower(): name for name in streams}
    taken = {key(text) for text in note.texts() + gone}
    added = []
    for item in answer["add"][:MAX_ADD]:
        text = clean(item.get("text"), 200)
        if not text or key(text) in taken:
            continue
        taken.add(key(text))
        stream = names.get(one_line(item.get("stream")).lower())
        if stream and "[[%s]]" % stream not in text:
            text += " · [[%s]]" % stream
        added.append(["- [ ] " + text + thread_suffix(item.get("ref"), text)])
    put(note.todo, added)

    ticked = 0
    for item in answer["done"]:
        text, proof = ids.get(one_line(item.get("id"))), clean(item.get("evidence"), 240)
        if text and proof and note.tick(text, "%s %s: %s" % (AUTO, when, proof)):
            ticked += 1

    seen = {key(line) for line in note.record()}
    logged = []
    for item in answer["did"]:
        text = clean(item.get("text"), 200)
        at = re.fullmatch(r"(\d{1,2}):(\d{2})", one_line(item.get("at")))
        at_str = "%02d:%s" % (int(at.group(1)), at.group(2)) if at else ""
        threads = fresh.get(at_str) if at_str else None
        if not text or key(text) in seen or not threads or len(logged) == MAX_DID:
            continue
        seen.add(key(text))
        ref = threads[0] if len(threads) == 1 else one_line(item.get("ref"))
        logged.append("- " + at_str + " " + text + thread_suffix(ref if ref in threads else "", text))
    for line in sorted(logged, key=lambda line: line[2:7]):
        log(note.done, line)
    note.file()
    return len(added), ticked, len(logged)


def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(".%s.tmp" % path.name)
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def archive(work: Path, day: str, moved: list) -> None:
    path = work / DONE_DIR / (day[:7] + ".md")
    path.parent.mkdir(exist_ok=True)
    parts = split(path.read_text(encoding="utf-8") if path.exists() else "# Done, %s\n" % day[:7])
    part = find(parts, day)
    if part is None:
        if parts[-1][1][-1:] != [""]:
            parts[-1][1].append("")
        part = ["## " + day, [""]]
        parts.append(part)
    have = set(part[1])
    body = blocks(part[1])
    put(body, [block for block in moved if block[0] not in have])
    part[1] = [line for block in body for line in block]
    write_atomic(path, join(parts))


def recent_done(work: Path, now: dt.datetime) -> list[str]:
    first = (now.date() - dt.timedelta(days=KEEP_DAYS)).isoformat()
    days = []
    for month in unique([now.strftime("%Y-%m"), first[:7]]):
        path = work / DONE_DIR / (month + ".md")
        if not path.exists():
            continue
        for head, body in split(path.read_text(encoding="utf-8")):
            day = HEADING.match(head).group(1) if head else ""
            if day >= first:
                found = [TASK.match(line) for line in body]
                days.append((day, [m.group(2).strip() for m in found if m and m.group(1) != " "]))
    days.sort(key=lambda pair: pair[0], reverse=True)
    return [text for _, texts in days for text in texts][:KEEP_ITEMS]


def forget(state: dict, note: Note, now: dt.datetime) -> None:
    first = (now.date() - dt.timedelta(days=KEEP_DAYS)).isoformat()
    kept = [d for d in state.get("dismissed") or [] if isinstance(d, dict) and str(d.get("on", "")) >= first]
    known = {d.get("text") for d in kept} | set(note.texts())
    kept += [{"text": text, "on": now.date().isoformat()} for text in unique(state.get("known") or []) if text not in known]
    state["dismissed"] = kept[-KEEP_ITEMS:]


def load_state(work: Path) -> dict:
    try:
        state = json.loads((work / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def digest(prompt: str) -> str:
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def refresh(settings: Settings, vault: Path, state: dict, day: str, closing: bool, now: dt.datetime, args):
    work = vault / WORK_DIR
    path = work / NOTE
    fixture = Path(args.fixture) if args.fixture else None
    todo_cfg = settings.todo_config
    inactive_days = int(todo_cfg.get("inactive_days") or INACTIVE_DAYS)
    stamp = "%s 23:59 (the day is over)" % day if closing else now.strftime("%Y-%m-%d %H:%M")
    when = "when the day closed" if closing else "at " + now.strftime("%H:%M")

    def read_note() -> str:
        return path.read_text(encoding="utf-8") if path.exists() else TEMPLATE

    try:
        note = Note(read_note())
    except Problem as err:
        return [str(err)], ""
    note.file()
    forget(state, note, now)
    evidence = load_evidence(work)
    if not closing:
        apply_evidence(note, evidence, now, when)
    gone = recent_done(work, now) + [d["text"] for d in state["dismissed"]]

    errors, answer, ids, settled, prints, fresh_times, streams, cost, calls = [], None, {}, None, [], {}, [], 0.0, 0
    tracker = raw_tracker = activity = sources = None
    prs, threads = {}, {}
    try:
        raw_tracker, activity = load_sources(settings, vault, day, fixture)
        tracker = filter_tracker(raw_tracker, now, inactive_days)
        threads = fetch_thread_status(note, raw_tracker, settings, fixture)
        if not closing:
            prune_inactive(note, raw_tracker, threads, now, inactive_days)
        active_threads = threads if fixture else {k: v for k, v in threads.items() if k in collect_thread_ids(note, tracker)}
        prs = fetch_pr_status(work, note, tracker, todo_cfg, fixture, settings.chat_agent)
        extra_prefixes = list(todo_cfg.get("redact_prefixes") or [])
        sources, prints, fresh_times, streams = render_sources(
            tracker, activity, set(state.get("seen") or []), prs, active_threads, work=work, redact_prefixes=extra_prefixes
        )
        settled = render_sources(
            tracker, activity, set(prints), prs, active_threads, work=work, redact_prefixes=extra_prefixes
        )[0]
        prompt, ids = render(note, gone, sources)
        if digest(prompt) != state.get("hash"):
            calls = 1
            answer, cost = ask("NOW: %s\n\n%s" % (stamp, prompt), todo_cfg, fixture)
    except Problem as err:
        errors.append(str(err))

    try:
        before = read_note()
        fresh = Note(before)
    except Problem as err:
        return errors + [str(err)], ""
    filed = fresh.file()
    pruned = prune_inactive(fresh, raw_tracker or {}, threads, now, inactive_days) if (not closing and raw_tracker is not None) else []
    ev_ticked = apply_evidence(fresh, evidence, now, when) if not closing else 0
    added, ticked, logged = apply(fresh, answer, ids, when, streams, gone, fresh_times) if answer else (0, 0, 0)
    ticked += ev_ticked
    try:
        missing = uncovered(tracker, fresh, gone, prs, work=work) if answer and not closing else []
        if len(missing) >= MIN_MISSING:
            calls = 2
            again, more = ask(
                "NOW: %s\n\n%s\n\nSECOND LOOK: the tracker mentions %s and the list does not. "
                "Add any still-owed actions; leave done and did empty."
                % (stamp, render(fresh, gone, sources)[0], ", ".join(missing)),
                todo_cfg,
                fixture,
            )
            cost += more
            added += apply(fresh, {"add": again["add"], "done": [], "did": []}, {}, when, streams, gone, {})[0]
    except (Problem, KeyError, TypeError) as err:
        errors.append(str(err) if isinstance(err, Problem) else "unexpected tracker output (%r)" % err)
    moved = fresh.take_done() if closing else []
    after = fresh.text()

    summary = "%s: added %d, ticked %d, logged %d, filed %d" % (day, added, ticked, logged, filed)
    if pruned:
        summary += ", pruned %d" % len(pruned)
    summary += ", archived %d" % len(moved) if closing else ""
    summary += (
        " (%s $%.4f)" % ("model call" if calls == 1 else "2 model calls", cost)
        if answer
        else " (model call failed)" if calls else " (sources unchanged, no model call)"
    )
    if args.dry_run:
        return errors, summary + "\n\n" + after

    try:
        if moved:
            archive(work, day, moved)
        if after != before or not path.exists():
            write_atomic(path, after)
    except OSError as err:
        return errors + ["could not write %s: %s" % (path, err)], summary
    state["day"] = now.date().isoformat()
    state["known"] = fresh.texts()
    if settled is not None and not errors:
        if closing:
            state["seen"] = []
            state["hash"] = None
        else:
            next_prs = prs if fixture else {
                k: v for k, v in prs.items()
                if k in collect_pr_targets(work, fresh, tracker, todo_cfg, settings.chat_agent)
            }
            next_threads = threads if fixture else {
                k: v for k, v in threads.items() if k in collect_thread_ids(fresh, tracker)
            }
            next_settled = render_sources(
                tracker, activity, set(prints), next_prs, next_threads, work=work,
                redact_prefixes=list(todo_cfg.get("redact_prefixes") or []),
            )[0]
            state["seen"] = prints
            state["hash"] = digest(render(fresh, gone, next_settled)[0])
    else:
        state["hash"] = None
    if calls:
        month = now.strftime("%Y-%m")
        for name, amount in (("calls", calls), ("spend", cost)):
            state.setdefault(name, {})[month] = round(state.get(name, {}).get(month, 0) + amount, 6)
    try:
        write_atomic(work / STATE, json.dumps(state, indent=1))
    except OSError as err:
        errors.append("could not write %s: %s" % (work / STATE, err))
    return errors, summary


def run(settings: Settings, args) -> int:
    todo_cfg = settings.todo_config
    if not todo_cfg.get("enabled", False) and not getattr(args, "force", False):
        if not getattr(args, "quiet", False):
            print('todo is disabled (set "todo": {"enabled": true} in settings.json to enable)')
        return 0

    try:
        vault = track.resolve_vault(settings, getattr(args, "vault", None))
    except NotConfigured as err:
        print("error: %s" % err, file=sys.stderr)
        return 1
    work = vault / WORK_DIR
    if not work.is_dir():
        print("error: %s does not exist" % work, file=sys.stderr)
        return 1

    now = dt.datetime.strptime(args.now, "%Y-%m-%d %H:%M") if getattr(args, "now", None) else dt.datetime.now()
    today = now.date().isoformat()

    if getattr(args, "check_queue", False):
        try:
            q = build_check_queue(
                work, now, args.open_cooldown_hours, args.unverifiable_cooldown_hours, args.all
            )
        except Problem as err:
            print("error: " + str(err), file=sys.stderr)
            return 1
        print(json.dumps(q, indent=2))
        return 0

    if getattr(args, "dump_sources", False):
        fixture = Path(args.fixture) if args.fixture else None
        try:
            path = work / NOTE
            note = Note(path.read_text(encoding="utf-8") if path.exists() else TEMPLATE)
            raw_tracker, _ = load_sources(settings, vault, today, fixture)
            tracker = filter_tracker(raw_tracker, now, int(todo_cfg.get("inactive_days") or INACTIVE_DAYS))
            prs = fetch_pr_status(work, note, tracker, todo_cfg, fixture, settings.chat_agent)
            threads = fetch_thread_status(note, tracker, settings, fixture)
        except Problem as err:
            print("error: " + str(err), file=sys.stderr)
            return 1
        parts = [p for p in (render_prs(prs), render_threads(threads)) if p]
        print("\n\n".join(parts) if parts else "(no PR or thread statuses)")
        return 0

    if getattr(args, "record_evidence", None) is not None:
        try:
            raw = sys.stdin.read() if args.record_evidence == "-" else Path(args.record_evidence).read_text(encoding="utf-8")
            with work_lock(work):
                count = record_evidence(work, raw, now)
        except (OSError, Problem) as err:
            print("error: " + str(err), file=sys.stderr)
            return 1
        if not args.quiet:
            print("recorded %d evidence item(s)" % count)
        return 0

    def run_refresh():
        state = load_state(work)
        errors, lines = [], []
        last = state.get("day")
        passes = [(last, True)] if isinstance(last, str) and last < today else []
        for day, closing in passes + [(today, False)]:
            failed, summary = refresh(settings, vault, state, day, closing, now, args)
            errors += failed
            lines.append(summary)
        return errors, lines

    if args.dry_run:
        errors, lines = run_refresh()
    else:
        with work_lock(work):
            errors, lines = run_refresh()
    for line in unique(errors):
        print("error: " + line, file=sys.stderr)
    if not args.quiet:
        print("\n".join(line for line in lines if line))
    return 1 if errors else 0
