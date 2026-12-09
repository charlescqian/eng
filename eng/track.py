"""Render Work/Now.md from domain notes, stream notes, Untracked.md, and optional runtime threads.

It writes Work/Now.md, files each stream note under Streams/Active or
Streams/Past/<month> by its status, and writes one part per earlier month for
a closed stream that ran over several months.

Exit codes:
  0  ok
  2  Now.md written without live thread data (runtime thread list unavailable)
  1  other failure
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

from . import adapters
from .adapters.base import LogAdapter
from .settings import NotConfigured, Settings

WORK_DIR = "Work"
STATUSES = ("active", "waiting", "parked", "done")
DOMAIN_STATUSES = ("active", "paused")
TOP_DECISIONS_CAP = 3
THREAD_ID = re.compile(r"\bthr_[a-z0-9]{8,14}\b")
SESSION_ID = re.compile(r"^[A-Za-z0-9_.:/-]+$")
CHECKBOX = re.compile(r"^\s*[-*] \[( |x|X)\] (.+)$")
DECISION_LINE = re.compile(r"^(?:[-*]|\d+[.)])\s+(.+)$")
PROVIDERS = {"claude-code": "claude"}
RUNNING = ("active", "starting", "pending", "stopping")
UNFILED_CAP = 40
STALE_DAYS = 7
ACTIVE_DIR, PAST_DIR = "Active", "Past"
PART_KEY = "part_of"
LOG_LINE = re.compile(r"^[-*] (\d{4}-\d{2})-\d{2}\b")
ISO_MONTH = re.compile(r"\b(\d{4}-\d{2})-\d{2}\b")


def parse_note(text: str) -> tuple[dict[str, str], str]:
    """Split a note into (frontmatter dict, body). Handles single-line scalar values only."""
    if not text.startswith("---"):
        return {}, text
    lines = text.split("\n")
    try:
        end = lines.index("---", 1)
    except ValueError:
        return {}, text
    meta: dict[str, str] = {}
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        elif len(value) >= 2 and value[0] == value[-1] == "'":
            value = value[1:-1].replace("''", "'")
        meta[key.strip()] = value
    return meta, "\n".join(lines[end + 1:])


def parse_date(value: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(value.strip()[:10])
    except (ValueError, AttributeError):
        return None


def unique(seq):
    seen = set()
    return [x for x in seq if not (x in seen or seen.add(x))]


def sections(body: str) -> dict[str, list[str]]:
    """Map each '## Heading' to the lines under it."""
    out: dict[str, list[str]] = {}
    current: str | None = None
    for line in body.split("\n"):
        if line.startswith("## "):
            current = line[3:].strip()
            out[current] = []
        elif current is not None:
            out[current].append(line)
    return out


def stream_paths(folder: Path) -> list[Path]:
    """Stream notes in Active/, in Past/<month>/, and loose in Streams/ (not yet filed)."""
    paths = [*folder.glob(f"{ACTIVE_DIR}/*.md"), *folder.glob(f"{PAST_DIR}/*/*.md"), *folder.glob("*.md")]
    return sorted(paths, key=lambda p: (p.stem.lower(), str(p)))


def load_streams(work: Path) -> tuple[list[dict], list[str]]:
    streams, problems = [], []
    folder = work / "Streams"
    if not folder.is_dir():
        return streams, [f"{folder} does not exist"]
    seen: dict[str, Path] = {}
    for path in stream_paths(folder):
        text = path.read_text(encoding="utf-8")
        meta, _ = parse_note(text)
        if PART_KEY in meta:
            continue
        name = path.stem
        if name in seen:
            problems.append(
                f"two notes are named [[{name}]]: `{seen[name].relative_to(work)}` and "
                f"`{path.relative_to(work)}`; the second is ignored"
            )
            continue
        seen[name] = path
        status = meta.get("status", "").lower()
        if status not in STATUSES:
            problems.append(
                f"[[{name}]]: status is '{status or 'missing'}', expected one of {', '.join(STATUSES)}; shown as active"
            )
            status = "active"
        updated = parse_date(meta.get("updated", ""))
        if updated is None:
            problems.append(f"[[{name}]]: `updated` is missing or not a YYYY-MM-DD date")
        stream = {
            "name": name,
            "domain": meta.get("domain", "").strip().lower(),
            "status": status,
            "next": meta.get("next", "").strip(),
            "waiting_on": meta.get("waiting_on", "").strip(),
            "updated": updated,
            "threads": unique(THREAD_ID.findall(text)),
            "path": str(path),
        }
        if status == "active" and not stream["next"]:
            problems.append(f"[[{name}]]: active but `next` is empty")
        if status == "waiting" and not stream["waiting_on"]:
            problems.append(f"[[{name}]]: waiting but `waiting_on` is empty")
        streams.append(stream)
    return streams, problems


def load_cos(work: Path) -> tuple[str, list[str]]:
    """Return (cos_session_id, problems) from Work/Chief of Staff.md."""
    path = work / "Chief of Staff.md"
    if not path.is_file():
        return "", []
    meta, _ = parse_note(path.read_text(encoding="utf-8"))
    for key in ("lead_session", "cos_session", "cos_thread"):
        tid = meta.get(key, "").strip()
        if not tid:
            continue
        if key == "cos_thread" and not THREAD_ID.fullmatch(tid):
            return "", [f"[[Chief of Staff]]: `cos_thread` '{tid}' is not a valid thread ID"]
        if key != "cos_thread" and not SESSION_ID.fullmatch(tid):
            return "", [f"[[Chief of Staff]]: `{key}` '{tid}' is not a valid session ID"]
        return tid, []
    return "", []


def _parse_open_decisions(body: str) -> list[str]:
    """Parse both bullet (- , * ) and numbered (1. , 2. , 1) ) lines under ## Open decisions."""
    items: list[str] = []
    for line in sections(body).get("Open decisions", []):
        m = DECISION_LINE.match(line)
        if not m:
            continue
        item = m.group(1).strip()
        if not item or item.lower() in ("(none)", "none") or item.startswith("<!--"):
            continue
        items.append(item)
    return items


def load_domains(work: Path) -> tuple[list[dict], list[str]]:
    """Return (domains, problems) from Work/Domains/*.md."""
    folder = work / "Domains"
    if not folder.is_dir():
        return [], []
    domains, problems, seen = [], [], {}
    for path in sorted(folder.glob("*.md"), key=lambda p: p.stem.lower()):
        text = path.read_text(encoding="utf-8")
        meta, body = parse_note(text)
        name = path.stem
        slug = meta.get("domain", "").strip().lower()
        if not slug:
            problems.append(f"[[{name}]]: missing `domain` slug in frontmatter")
            continue
        if slug in seen:
            problems.append(f"duplicate domain slug '{slug}' in [[{seen[slug]}]] and [[{name}]]; the second is ignored")
            continue
        seen[slug] = name
        status = meta.get("status", "").strip().lower() or "active"
        if status not in DOMAIN_STATUSES:
            problems.append(
                f"[[{name}]]: domain status is '{status}', expected one of {', '.join(DOMAIN_STATUSES)}; shown as active"
            )
            status = "active"

        lead_session = ""
        for key in ("lead_session", "lead_thread", "chief_thread"):
            raw_val = meta.get(key, "").strip()
            if not raw_val:
                continue
            if key == "lead_session":
                if not SESSION_ID.fullmatch(raw_val):
                    problems.append(f"[[{name}]]: `lead_session` '{raw_val}' is not a valid session ID")
                    continue
            else:
                if not THREAD_ID.fullmatch(raw_val):
                    problems.append(f"[[{name}]]: `{key}` '{raw_val}' is not a valid thread ID")
                    continue
            lead_session = raw_val
            break

        open_decisions = _parse_open_decisions(body)
        referenced_threads = unique(([lead_session] if lead_session else []) + THREAD_ID.findall(text))
        domains.append({
            "name": name,
            "slug": slug,
            "status": status,
            "lead_session": lead_session,
            "chief_thread": lead_session,  # backward-compatible alias
            "section": meta.get("section", "").strip() or meta.get("bb_section", "").strip(),
            "updated": parse_date(meta.get("updated", "")),
            "open_decisions": open_decisions,
            "threads": referenced_threads,
            "path": str(path),
        })
    domains.sort(key=lambda d: (0 if d["status"] == "active" else 1, d["name"].lower()))
    return domains, problems


def load_untracked(work: Path) -> set[str]:
    path = work / "Untracked.md"
    return set(THREAD_ID.findall(path.read_text(encoding="utf-8"))) if path.is_file() else set()


def load_chat_agent(work: Path, chat_agent: dict | None) -> dict | None:
    """Return optional configured chat-agent backlog, or None when not configured."""
    if not chat_agent or not chat_agent.get("note"):
        return None
    name = str(chat_agent.get("name") or Path(chat_agent["note"]).stem).strip()
    note_rel = str(chat_agent["note"]).strip()
    path = work / note_rel
    open_items, done, synced = [], 0, ""
    if path.is_file():
        meta, body = parse_note(path.read_text(encoding="utf-8"))
        synced = meta.get("synced_through", "")
        for line in body.split("\n"):
            m = CHECKBOX.match(line)
            if not m:
                continue
            if m.group(1) == " ":
                open_items.append(m.group(2).strip())
            else:
                done += 1
    return {
        "name": name,
        "note": note_rel,
        "open": open_items,
        "done": done,
        "synced_through": synced,
    }


def activity_ms(thread: dict) -> int:
    return max(thread.get("latestAttentionAt") or 0, thread.get("createdAt") or 0)


def as_date(ms_val: int) -> dt.date:
    return dt.datetime.fromtimestamp(ms_val / 1000).date()


def short(day: dt.date | None) -> str:
    return f"{day:%b} {day.day}" if day else "?"


def title_of(thread: dict, limit: int = 90) -> str:
    title = " ".join((thread.get("title") or thread.get("titleFallback") or "(untitled)").split())
    title = title.replace("[[", "[ [").replace("|", "/")
    title = re.sub(r"(?<![\w/])#(?=[A-Za-z])", r"\\#", title)
    return title if len(title) <= limit else title[: limit - 1].rstrip() + "…"


def provider_of(thread: dict) -> str:
    return PROVIDERS.get(thread.get("providerId"), thread.get("providerId") or "?")


def month_of(day: dt.date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def months_between(first: dt.date, last: dt.date) -> list[str]:
    out, year, month = [], first.year, first.month
    while (year, month) <= (last.year, last.month):
        out.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return out


def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def set_meta(path: Path, key: str, value: str) -> bool:
    """Set one frontmatter line of a note and leave the rest unchanged. True when it changed."""
    lines = path.read_text(encoding="utf-8").split("\n")
    if lines[0] != "---" or "---" not in lines[1:]:
        return False
    end = lines.index("---", 1)
    new = f'{key}: "{value}"'
    for i in range(1, end):
        if lines[i].split(":", 1)[0].strip() == key:
            if lines[i] == new:
                return False
            lines[i] = new
            break
    else:
        lines.insert(end, new)
    write_atomic(path, "\n".join(lines))
    return True


def earlier_months(text: str, closed: str, by_id: dict[str, dict]) -> tuple[dict, str]:
    parts = sections(parse_note(text)[1])
    found: dict[str, dict[str, list[str]]] = {}

    def add(month: str, section: str, line: str) -> None:
        if month < closed:
            found.setdefault(month, {"Threads": [], "Log": []})[section].append(line)

    for line in parts.get("Log", []):
        match = LOG_LINE.match(line)
        if match:
            add(match.group(1), "Log", line)
    for line in parts.get("Threads", []):
        ids = THREAD_ID.findall(line)
        if not ids:
            continue
        thread = by_id.get(ids[0])
        if thread:
            last = as_date(activity_ms(thread))
            months = months_between(as_date(thread.get("createdAt") or activity_ms(thread)), last)
        else:
            months = ISO_MONTH.findall(line)[:1]
        for month in months:
            add(month, "Threads", line)
    return found, "\n".join(parts.get("Goal", [])).strip()


def part_name(name: str, month: str) -> str:
    return f"{name} ({month})"


def render_part(name: str, month: str, previous: str, following: str, goal: str, found: dict) -> str:
    quoted = name.replace("\\", "\\\\").replace('"', '\\"')
    out = ["---", f'{PART_KEY}: "{quoted}"', f"month: {month}"]
    if previous:
        out.append(f'previous_month: "[[{previous}]]"')
    out += [
        f'next_month: "[[{following}]]"', "---", "",
        f"What [[{name}]] did in {month}. Generated by `eng track` from that note; do not edit this page.", "",
        " · ".join(([f"Previous month: [[{previous}]]"] if previous else []) + [f"Next month: [[{following}]]"]), "",
    ]
    if goal:
        out += ["## Goal", "", goal, ""]
    for section in ("Threads", "Log"):
        if found[section]:
            out += [f"## {section}", ""] + found[section] + [""]
    return "\n".join(out)


def write_parts(work: Path, stream: dict, by_id: dict[str, dict]) -> list[str]:
    past = work / "Streams" / PAST_DIR
    name, closed, main_path = stream["name"], month_of(stream["updated"]), Path(stream["path"])
    found, goal = earlier_months(main_path.read_text(encoding="utf-8"), closed, by_id)
    kept = (
        {d.name for d in past.iterdir() if d.is_dir() and (d / f"{part_name(name, d.name)}.md").is_file()}
        if past.is_dir() else set()
    )
    chain = sorted(m for m in set(found) | kept if m < closed)
    changed = []
    for i, month in enumerate(chain):
        if month not in found:
            continue
        previous = part_name(name, chain[i - 1]) if i else ""
        following = part_name(name, chain[i + 1]) if i + 1 < len(chain) else name
        text = render_part(name, month, previous, following, goal, found[month])
        path = past / month / f"{part_name(name, month)}.md"
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            path.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(path, text)
            changed.append(f"wrote `{path.relative_to(work)}`")
    if chain and set_meta(main_path, "previous_month", f"[[{part_name(name, chain[-1])}]]"):
        changed.append(f"linked [[{name}]] to its part for {chain[-1]}")
    return changed


def file_streams(work: Path, streams: list[dict], by_id: dict[str, dict]) -> tuple[list[str], list[str]]:
    folder, changed, problems = work / "Streams", [], []
    for stream in streams:
        path = Path(stream["path"])
        closed = stream["status"] == "done"
        if closed and not stream["updated"]:
            continue
        target = folder / PAST_DIR / month_of(stream["updated"]) / path.name if closed else folder / ACTIVE_DIR / path.name
        try:
            if path != target:
                if target.exists():
                    problems.append(
                        f"[[{stream['name']}]] belongs in `{target.parent.relative_to(work)}`, "
                        "but a note with that name is already there"
                    )
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                os.replace(path, target)
                stream["path"] = str(target)
                changed.append(f"moved [[{stream['name']}]] to `{target.parent.relative_to(work)}`")
                if path.parent.parent == folder / PAST_DIR and not any(path.parent.iterdir()):
                    path.parent.rmdir()
            if closed:
                changed += write_parts(work, stream, by_id)
        except OSError as err:
            problems.append(f"[[{stream['name']}]] could not be filed: {err}")
    return changed, problems


def signal_of(thread: dict) -> str | None:
    if thread.get("hasPendingInteraction"):
        return "waiting on your answer"
    if thread.get("status") == "error":
        return "errored"
    if (thread.get("latestAttentionAt") or 0) > (thread.get("lastReadAt") or 0):
        return "finished, unread"
    return None


def build(
    work: Path,
    days: int,
    now: dt.datetime,
    write: bool = False,
    adapter: LogAdapter | None = None,
    chat_agent_cfg: dict | None = None,
) -> dict:
    streams, problems = load_streams(work)
    cos_thread, cos_problems = load_cos(work)
    domains, domain_problems = load_domains(work)
    problems += cos_problems + domain_problems
    untracked = load_untracked(work)
    chat_agent = load_chat_agent(work, chat_agent_cfg)

    threads, warnings = adapter.list_threads() if adapter is not None else (None, [])
    have_threads = threads is not None
    by_id = {t["id"]: t for t in threads or []}
    filed: list[str] = []
    if write:
        filed, not_filed = file_streams(work, streams, by_id)
        problems += not_filed

    domain_by_slug = {d["slug"]: d for d in domains}
    if domains:
        for stream in streams:
            if stream["status"] == "done":
                continue
            slug = stream["domain"]
            if not slug:
                problems.append(f"[[{stream['name']}]]: missing `domain` frontmatter; shown under Unassigned")
            elif slug not in domain_by_slug:
                problems.append(f"[[{stream['name']}]]: unknown `domain` '{slug}'; shown under Unassigned")

    coordinator_threads: dict[str, str] = {}
    if cos_thread:
        coordinator_threads[cos_thread] = "Chief of Staff"
    for d in domains:
        if d["lead_session"]:
            coordinator_threads[d["lead_session"]] = d["name"]
        for tid in d.get("threads", []):
            coordinator_threads.setdefault(tid, d["name"])

    owner: dict[str, str] = {}
    for stream in streams:
        for tid in stream["threads"]:
            if tid in owner and owner[tid] != stream["name"]:
                problems.append(f"`{tid}` is listed in both [[{owner[tid]}]] and [[{stream['name']}]]")
            owner.setdefault(tid, stream["name"])

    cutoff_ms = (now - dt.timedelta(days=days)).timestamp() * 1000
    top_level = [t for t in by_id.values() if not t.get("parentThreadId")]

    for stream in streams:
        present = [by_id[tid] for tid in stream["threads"] if tid in by_id]
        stream["missing"] = [tid for tid in stream["threads"] if tid not in by_id] if have_threads else []
        stream["last_thread_activity"] = as_date(max(map(activity_ms, present))) if present else None
        stream["running"] = sum(1 for t in present if t.get("status") in RUNNING)
        stream["signals"] = sum(1 for t in present if signal_of(t))
        dates = [d for d in (stream["updated"], stream["last_thread_activity"]) if d]
        stream["last_touched"] = max(dates) if dates else None
        stream["stale"] = bool(
            stream["status"] == "active"
            and stream["last_touched"]
            and (now.date() - stream["last_touched"]).days >= STALE_DAYS
        )

    for d in domains:
        d_streams = [s for s in streams if s["domain"] == d["slug"] and s["status"] != "done"]
        d["streams"] = [s["name"] for s in d_streams]
        d["active_streams"] = sum(1 for s in d_streams if s["status"] == "active" and not s["stale"])
        d["stale_streams"] = sum(1 for s in d_streams if s["stale"])
        d["waiting_streams"] = sum(1 for s in d_streams if s["status"] == "waiting")

    closed = {s["name"] for s in streams if s["status"] == "done"}
    needs_you = []
    for t in top_level:
        reason = signal_of(t)
        if not reason:
            continue
        if reason == "finished, unread" and (
            activity_ms(t) < cutoff_ms or t["id"] in untracked or owner.get(t["id"]) in closed
        ):
            continue
        label = owner.get(t["id"]) or coordinator_threads.get(t["id"])
        needs_you.append({
            "id": t["id"], "title": title_of(t), "provider": provider_of(t), "reason": reason,
            "last_active": as_date(activity_ms(t)), "stream": label,
        })
    needs_you.sort(key=lambda x: x["last_active"], reverse=True)

    unfiled = []
    for t in top_level:
        if t["id"] in owner or t["id"] in untracked or t["id"] in coordinator_threads:
            continue
        if activity_ms(t) < cutoff_ms and not t.get("pinnedAt"):
            continue
        unfiled.append({
            "id": t["id"], "title": title_of(t), "provider": provider_of(t),
            "last_active": as_date(activity_ms(t)), "pinned": bool(t.get("pinnedAt")),
            "running": t.get("status") in RUNNING, "branch": t.get("environmentBranchName"),
        })
    unfiled.sort(key=lambda x: x["last_active"], reverse=True)

    top_decisions = []
    for d in domains:
        if d["status"] != "active":
            continue
        for item in d["open_decisions"]:
            if len(top_decisions) >= TOP_DECISIONS_CAP:
                break
            top_decisions.append({
                "source": "domain",
                "domain": d["slug"],
                "domain_name": d["name"],
                "text": item,
            })
        if len(top_decisions) >= TOP_DECISIONS_CAP:
            break

    if len(top_decisions) < TOP_DECISIONS_CAP:
        priority = {"waiting on your answer": 0, "errored": 1, "finished, unread": 2}
        ranked_threads = sorted(needs_you, key=lambda x: (priority.get(x["reason"], 9), -(x["last_active"].toordinal())))
        for item in ranked_threads:
            if len(top_decisions) >= TOP_DECISIONS_CAP:
                break
            where = f"[[{item['stream']}]]" if item["stream"] else "unfiled"
            top_decisions.append({
                "source": "thread",
                "id": item["id"],
                "stream": item["stream"],
                "reason": item["reason"],
                "text": f"`{item['id']}` ({item['reason']}) · {where} · {item['title']}",
            })

    return {
        "generated": now,
        "days": days,
        "cos_thread": cos_thread,
        "domains": domains,
        "top_decisions": top_decisions,
        "streams": streams,
        "problems": problems,
        "warnings": warnings,
        "filed": filed,
        "have_threads": have_threads,
        "needs_you": needs_you,
        "unfiled": unfiled,
        "chat_agent": chat_agent,
    }


def stream_meta(stream: dict, today: dt.date) -> str:
    parts = [f"updated {short(stream['updated'])}"]
    activity = stream["last_thread_activity"]
    if activity and activity != stream["updated"]:
        parts.append(f"threads last active {short(activity)}")
    count = len(stream["threads"])
    extras = []
    if stream["running"]:
        extras.append(f"{stream['running']} running")
    if stream["signals"]:
        extras.append(f"{stream['signals']} need{'s' if stream['signals'] == 1 else ''} you")
    if stream["missing"]:
        extras.append(f"{len(stream['missing'])} archived or deleted")
    parts.append(f"{count} thread{'s' if count != 1 else ''}" + (f" ({', '.join(extras)})" if extras else ""))
    if stream["stale"]:
        parts.append(f"quiet for {(today - stream['last_touched']).days} days")
    return " · ".join(parts)


def render(data: dict) -> str:
    now, today = data["generated"], data["generated"].date()
    by_status = {s: [x for x in data["streams"] if x["status"] == s] for s in STATUSES}
    for group in by_status.values():
        group.sort(key=lambda s: s["last_touched"] or dt.date.min, reverse=True)
    out = [
        "# Now", "",
        f"Generated {now:%Y-%m-%d %H:%M} by `eng track`. Do not edit this page: change domain or stream notes, then rerun.",
        "",
    ]

    for note in data["warnings"]:
        out += [f"> [!warning] {note}", ""]

    top_decisions = data.get("top_decisions") or []
    out += [f"## Top {TOP_DECISIONS_CAP} decisions", ""]
    if top_decisions:
        for item in top_decisions:
            if item.get("source") == "domain":
                out.append(f"- **[[{item['domain_name']}]]**: {item['text']}")
            else:
                out.append(f"- {item['text']}")
    else:
        out.append("No open decisions right now.")
    out.append("")

    if data["have_threads"]:
        out += [f"## Needs you ({len(data['needs_you'])})", ""]
        if data["needs_you"]:
            for item in data["needs_you"]:
                where = f"[[{item['stream']}]]" if item["stream"] else "unfiled"
                out.append(
                    f"- `{item['id']}` {item['provider']} · {item['reason']} · {short(item['last_active'])} · {where} · {item['title']}"
                )
        else:
            out.append("No thread is waiting on an answer, errored, or finished unread.")
        out.append("")

    domains = data.get("domains") or []
    if domains:
        out += [
            f"## Domains ({len(domains)})", "",
            "| Domain | Status | Lead session | Active streams | Open decisions |",
            "| --- | --- | --- | ---: | ---: |",
        ]
        for d in domains:
            lead = f"`{d['lead_session']}`" if d.get("lead_session") else "—"
            out.append(
                f"| [[{d['name']}]] | {d['status']} | {lead} | {d.get('active_streams', 0)} | {len(d.get('open_decisions', []))} |"
            )
        out.append("")

    live = [s for s in by_status["active"] if not s["stale"]]
    stale = [s for s in by_status["active"] if s["stale"]]
    out += [f"## Active ({len(live)})", ""]
    if domains and live:
        grouped: dict[str, list[dict]] = {d["slug"]: [] for d in domains}
        unassigned = []
        for stream in live:
            slug = stream.get("domain", "")
            if slug in grouped:
                grouped[slug].append(stream)
            else:
                unassigned.append(stream)
        for d in domains:
            items = grouped[d["slug"]]
            if not items:
                continue
            out += [f"### [[{d['name']}]]", ""]
            for stream in items:
                out += [f"#### [[{stream['name']}]]", f"**Next:** {stream['next'] or '(not set)'}", "", stream_meta(stream, today), ""]
        if unassigned:
            out += ["### Unassigned", ""]
            for stream in unassigned:
                out += [f"#### [[{stream['name']}]]", f"**Next:** {stream['next'] or '(not set)'}", "", stream_meta(stream, today), ""]
    else:
        for stream in live:
            out += [f"### [[{stream['name']}]]", f"**Next:** {stream['next'] or '(not set)'}", "", stream_meta(stream, today), ""]
    if not live:
        out += ["No active streams.", ""]

    out += [f"## Waiting ({len(by_status['waiting'])})", ""]
    for stream in by_status["waiting"]:
        out += [f"### [[{stream['name']}]]", f"**Waiting on:** {stream['waiting_on'] or '(not set)'}", ""]
        if stream["next"]:
            out += [f"**Then:** {stream['next']}", ""]
        out += [stream_meta(stream, today), ""]
    if not by_status["waiting"]:
        out += ["Nothing is waiting on someone else.", ""]

    if stale:
        out += [
            f"## Stale: close or continue? ({len(stale)})", "",
            f"Active streams where no thread ran and no new fact was recorded for {STALE_DAYS} days or more. "
            "Review each one and close it when the work is finished, or set `status` to `done` or `parked`.", "",
        ]
        out += [f"- [[{s['name']}]] · {stream_meta(s, today)} · next: {s['next'] or '(not set)'}" for s in stale]
        out.append("")

    chat = data.get("chat_agent")
    if chat is not None:
        synced = f", synced through {chat['synced_through']}" if chat.get("synced_through") else ""
        note_stem = Path(chat["note"]).stem
        out += [
            f"## {chat['name']}: open ({len(chat['open'])})", "",
            f"From [[{note_stem}]] ({chat['done']} closed{synced}).", "",
        ]
        out += [f"- {item}" for item in chat["open"]] or [f"No open {chat['name']} delegations recorded."]
        out.append("")

    if data["have_threads"]:
        unfiled = data["unfiled"]
        out += [
            f"## Unfiled threads ({len(unfiled)})", "",
            f"Top-level threads active in the last {data['days']} days, or pinned, that no domain or stream lists. "
            "File one by pasting its ID into a stream note; dismiss one by adding it to [[Untracked]].", "",
        ]
        for item in unfiled[:UNFILED_CAP]:
            flags = "".join([" · pinned" if item["pinned"] else "", " · running" if item["running"] else ""])
            out.append(f"- `{item['id']}` {item['provider']} · {short(item['last_active'])}{flags} · {item['title']}")
        if len(unfiled) > UNFILED_CAP:
            out.append(f"- and {len(unfiled) - UNFILED_CAP} more")
        if not unfiled:
            out.append("Every recent thread is filed or dismissed.")
        out.append("")

    out += [f"## Parked ({len(by_status['parked'])})", ""]
    out += [f"- [[{s['name']}]] · {stream_meta(s, today)}" for s in by_status["parked"]] or ["Nothing parked."]
    out.append("")

    if data["problems"]:
        out += [f"## Problems ({len(data['problems'])})", ""] + [f"- {p}" for p in data["problems"]] + [""]

    recent = [s for s in by_status["done"] if s["updated"] and (today - s["updated"]).days < STALE_DAYS]
    if recent:
        out += [
            f"## Closed in the last {STALE_DAYS} days ({len(recent)})", "",
            "Set `status` back to `active` on one that was closed by mistake.", "",
        ]
        out += [f"- [[{s['name']}]] · closed {short(s['updated'])}" for s in recent]
        out.append("")
    older = len(by_status["done"]) - len(recent)
    out += [
        f"{older} older closed stream{'s' if older != 1 else ''} not shown. "
        "Closed streams are in `Work/Streams/Past`, by month.", "",
    ]
    return "\n".join(out)


def to_json(data: dict) -> str:
    def conv(value):
        if isinstance(value, (dt.date, dt.datetime)):
            return value.isoformat()
        raise TypeError(type(value).__name__)
    return json.dumps(data, default=conv, indent=1)


def resolve_vault(settings: Settings, override: str | None = None) -> Path:
    if override:
        return Path(override).expanduser()
    env_vault = os.environ.get("ENG_VAULT")
    if env_vault:
        return Path(env_vault).expanduser()
    return settings.vault


def run(
    settings: Settings,
    vault_override: str | None = None,
    days: int = 14,
    as_json: bool = False,
    to_stdout: bool = False,
    no_write: bool = False,
    quiet: bool = False,
    adapter: LogAdapter | None = None,
) -> int:
    try:
        vault = resolve_vault(settings, vault_override)
    except NotConfigured as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    work = vault / WORK_DIR
    if not work.is_dir():
        print(f"error: {work} does not exist", file=sys.stderr)
        return 1

    if adapter is None:
        try:
            adapter = adapters.for_settings(settings)
        except (NotConfigured, ValueError):
            adapter = adapters.GenericAdapter()

    write = not (to_stdout or no_write)
    data = build(work, days, dt.datetime.now(), write=write, adapter=adapter, chat_agent_cfg=settings.chat_agent)
    page = render(data)

    if to_stdout:
        print(page)
    else:
        if write:
            write_atomic(work / "Now.md", page)
        if as_json:
            print(to_json(data))
        elif not quiet:
            active = sum(1 for s in data["streams"] if s["status"] == "active" and not s["stale"])
            stale = sum(1 for s in data["streams"] if s["stale"])
            waiting = sum(1 for s in data["streams"] if s["status"] == "waiting")
            parts = [f"{len(data['domains'])} domains", f"{active} active", f"{waiting} waiting"]
            if stale:
                parts.append(f"{stale} stale")
            if data["have_threads"]:
                parts += [f"{len(data['needs_you'])} need you", f"{len(data['unfiled'])} unfiled"]
            if data["chat_agent"] is not None:
                parts.append(f"{len(data['chat_agent']['open'])} {data['chat_agent']['name']} open")
            if data["problems"]:
                parts.append(f"{len(data['problems'])} problems")
            print(", ".join(parts))
            for line in data["filed"]:
                print(f"filed: {line}")
            for line in data["warnings"]:
                print(f"warning: {line}", file=sys.stderr)

    # Exit 2 only when an adapter tried to load threads and failed with warnings.
    if not data["have_threads"] and data["warnings"]:
        return 2
    return 0
