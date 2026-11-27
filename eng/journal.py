"""Daily journal: collect a day's work from every agent, and notice missed runs.

The script gathers and counts; an agent writes the note from what it returns.
No scheduler is trusted to keep running. A run stamps a record when it
succeeds, and `health` compares those stamps with the days he actually worked,
so a scheduler that dies quietly shows up the next time anything asks.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path

from . import bb, budget, metrics, records
from .settings import Settings

RUNS = "journal-runs"
START, END = "<!-- eng-journal:start -->", "<!-- eng-journal:end -->"


class Refused(ValueError):
    """The note or the stamp would be wrong, so nothing was written."""


def _squash(text: str, limit: int) -> str:
    return " ".join(text.split())[:limit]


def day_bounds(day: date) -> tuple[int, int]:
    """Start and end of a calendar day on this machine's clock, in ms."""
    start = datetime.combine(day, time.min)
    return int(start.timestamp() * 1000), int((start + timedelta(days=1)).timestamp() * 1000)


def collect(settings: Settings, day: date) -> dict:
    """What happened on `day`, grouped by thread, for the agent writing the note."""
    start, end = day_bounds(day)
    log = bb.read(settings.bb_db, start, end)
    rules = settings.config["journal"]
    scratch = settings.scratch
    threads: dict[str, dict] = {}

    def entry(thread_id: str) -> dict:
        thread = log.threads.get(thread_id)
        return threads.setdefault(thread_id, {
            "thread": thread_id,
            "title": thread.title if thread else "",
            "project": thread.project if thread else "",
            "agent": thread.provider if thread else "",
            "parent": (thread.parent or thread.source) if thread else None,
            "link": f"@thread:{thread_id}",
            "exchanges": [], "files_changed": set(), "last_reply": "", "first": None, "last": None,
        })

    def touch(item: dict, ts: int) -> None:
        item["first"] = ts if item["first"] is None else min(item["first"], ts)
        item["last"] = ts if item["last"] is None else max(item["last"], ts)

    for prompt in log.prompts:
        if prompt.initiator == "user":
            item = entry(prompt.thread)
            item["exchanges"].append({"at": prompt.ts, "seq": prompt.seq, "he": _squash(prompt.text, 200),
                                      "agent": "", "link": bb.message_link(prompt.thread, prompt.seq)})
            touch(item, prompt.ts)
    for change in log.changes:
        item = entry(change.thread)
        item["files_changed"].update(p for p in change.paths if not metrics.is_scratch(p, scratch))
        touch(item, change.ts)
    for message in log.messages:  # ordered by sequence, so the last message after each prompt wins
        if message.thread in threads or log.threads.get(message.thread):
            item = entry(message.thread)
            item["last_reply"] = _squash(message.text, 400)
            asked = [e for e in item["exchanges"] if e["seq"] < message.seq]
            if asked:  # a decision or an answer in the middle of a thread stays sourceable
                asked[-1]["agent"] = _squash(message.text, 300)
            touch(item, message.ts)

    def clock(ts: int | None) -> str | None:
        return datetime.fromtimestamp(ts / 1000).strftime("%H:%M") if ts else None

    rows = []
    for item in sorted(threads.values(), key=lambda i: i["first"] or 0):
        if not item["exchanges"] and not item["files_changed"]:
            continue  # an agent talking to itself; nothing he did or shipped
        shown = [{"at": clock(e["at"]), "he": e["he"], "agent": e["agent"], "link": e["link"]}
                 for e in item["exchanges"][:rules["exchanges_per_thread"]]]
        rows.append({**item, "files_changed": len(item["files_changed"]),
                     "exchanges": shown, "prompt_count": len(item["exchanges"]),
                     "first": clock(item["first"]), "last": clock(item["last"])})
    by_agent: dict[str, int] = defaultdict(int)
    for row in rows:
        by_agent[row["agent"] or "unknown"] += 1
    before, _ = day_bounds(day - timedelta(days=rules["agent_lookback_days"]))
    quiet = sorted(bb.agents_prompted(settings.bb_db, before, start) - set(by_agent))
    return {"day": day.isoformat(), "note": str(note_path(settings, day)),
            "sources_to_read": rules["sources"], "threads_by_agent": dict(by_agent),
            "agents_used_recently_but_not_this_day": quiet, "threads": rows}


def exchange(settings: Settings, link: str, limit: int = 6000) -> dict:
    """The exchange behind a link from `collect`, for when its excerpt stops before the result."""
    found = re.fullmatch(r"@thread:([\w-]+)#msg=(\d+)", link.strip())
    if not found:
        raise Refused(f"not a message link: {link}")
    try:
        full = bb.exchange(settings.bb_db, found.group(1), int(found.group(2)))
    except LookupError as error:
        raise Refused(str(error)) from None
    return {"link": link.strip(), "he": full["he"][:limit], "agent": full["agent"][:limit]}


def note_path(settings: Settings, day: date) -> Path:
    return settings.vault / settings.private.get("daily_note", "Daily Notes/{day}.md").format(day=day.isoformat())


def section(text: str) -> str:
    """The generated part of a daily note; all of it when there are no markers."""
    if START in text and END in text:
        return text.split(START, 1)[1].split(END, 1)[0]
    return text


def write(settings: Settings, day: date, body: str) -> dict:
    """Put the generated section into the day's note and leave everything he wrote alone."""
    measured = budget.measure(settings, "journal", body)[0]
    if measured["count"] > measured["limit"]:
        raise Refused(f"OVER: {measured['count']} of {measured['limit']} words; nothing written")
    path = note_path(settings, day)
    block = f"{START}\n{body.strip()}\n{END}"
    if path.exists():
        text = path.read_text()
        if START in text and END in text:
            text = text.split(START, 1)[0] + block + text.split(END, 1)[1]
        else:
            text = text.rstrip("\n") + "\n\n" + block + "\n"
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        text = f"# {day.isoformat()}\n\n{block}\n"
    path.write_text(text)
    return {"note": str(path), "words": measured["count"], "limit": measured["limit"]}


def stamp(settings: Settings, day: date, sources: list[str]) -> dict:
    """Record that the journal for `day` was written, and which sources it did not read."""
    path = note_path(settings, day)
    if not path.exists() or START not in path.read_text():
        raise Refused(f"no generated section in {path}; write the note first")
    known = settings.config["journal"]["sources"]
    unknown = sorted(set(sources) - set(known))
    if unknown:
        raise Refused(f"unknown source(s) {unknown}; the names are {known}")
    return records.append(settings, RUNS, {
        "day": day.isoformat(), "note": str(path.relative_to(settings.vault)), "sources": sources,
        "not_read": [name for name in known if name not in sources]})


def health(settings: Settings, now: datetime | None = None) -> dict:
    """Working days in the lookback window that have no journal run."""
    now = now or datetime.now()
    rules = settings.config["journal"]
    first = now.date() - timedelta(days=rules["lookback_days"])
    cutoff = datetime.combine(now.date(), time(rules["end_of_day_hour"])) + timedelta(hours=rules["grace_hours"])
    last_due = now.date() if now >= cutoff else now.date() - timedelta(days=1)
    start, _ = day_bounds(first)
    _, end = day_bounds(last_due)
    worked = {metrics.local_day(ts) for ts in bb.prompt_times(settings.bb_db, start, end)}
    expected = sorted(d for d in worked if d.weekday() < 5)
    runs = records.read(settings, RUNS)
    done = {r["day"] for r in runs}
    missed = [d.isoformat() for d in expected if d.isoformat() not in done]
    return {"expected": [d.isoformat() for d in expected], "missed": missed,
            "last_run": max(done) if done else None}


def warning(report: dict) -> str | None:
    if not report["missed"]:
        return None
    return (f"JOURNAL MISSED {len(report['missed'])} working day(s): {', '.join(report['missed'])}"
            f" (last run: {report['last_run'] or 'never'})")
