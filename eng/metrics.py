"""Metric definitions.

Everything here is computed from the event log by the same code before and
after any change to the workflow, so a movement in a number reflects a change
in behaviour and not a change in the instrument.

Definitions (also written into the baseline note):

Task
    A thread family in which an agent changed a file outside scratch locations.
    A family is a top-level thread he started plus every thread spawned or
    forked from it. Families with no such change are conversations, reviews or
    investigations and are left out of the delegation measures.

Implementation start
    The first file change in the family outside scratch locations.

Go-ahead
    His last prompt in the family at or before implementation start: the
    prompt that let an agent begin changing things.

Time to confident delegation
    Go-ahead time minus the time of his first prompt in the family.

Late questions
    His prompts after implementation start that ask to understand or question
    the design. Matched by keyword, so the count is rough; see `is_question`.

Reading load
    Words in agent messages per working day. It measures what was written to
    him, not what he read.

Reply latency
    Time from the end of an agent turn to his next prompt in that thread.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime

from . import bb

# Understanding and design questions. Deliberately keyword-based: cheap, stable
# from week to week, and auditable. Precision is reported next to the baseline.
_ASKS = re.compile(
    r"\b(why|how come|explain|walk me through|go over|help me understand|what happens|what if|"
    r"how does|how do|how is|how would|what does|what is the (reason|point|difference)|"
    r"i thought|i assumed?|my understanding|shouldn'?t|wouldn'?t|isn'?t (it|this|that)|"
    r"doesn'?t (it|this|that)|does (it|this|that) mean|is (it|this|that) (safe|correct|right|necessary|needed)|"
    r"do we (need|even)|seems? (so )?(fragile|wrong|weird|odd|risky|off)|feels? (weird|wrong|off)|"
    r"not sure (i|we)|confus\w+|makes? sense)\b",
    re.I,
)
# Supervision chores: moving work along rather than understanding it.
_CHORE = re.compile(
    r"\b(rebase|restack|re-?run|trigger|kick off|ci\b|merge|deploy|push|pull request|pr status|"
    r"stack status|status of|did you|have you|are you done|is it done|update the pr|mark .* ready)\b",
    re.I,
)
_CORRECTION = re.compile(
    r"^\W*(no[,. ]|nope|that'?s (not|wrong)|not what i|i (said|meant|asked|didn'?t (want|ask|mean))|"
    r"you (missed|forgot|didn'?t|ignored)|wrong|stop\b|don'?t\b|undo|revert)",
    re.I,
)
_REWORK = re.compile(r"\b(redo|re-?implement|start over|rewrite|scrap|revert (that|this|it)|throw (it|this|that) away|different approach)\b", re.I)
_CATCH_UP = re.compile(r"\b(catch me up|where (did|were) we|where are we|remind me|what'?s the (status|state)|summari[sz]e (where|what)|what did we|look (at|through) (the )?(earlier|previous|other) threads?)\b", re.I)


_WHY = re.compile(r"\b(why|how come|explain|understand|i thought|shouldn'?t)\b", re.I)
# Openers that make a prompt an instruction even when it ends in a question mark.
_INSTRUCTION = re.compile(r"^\W*((yes|yep|ok(ay)?|sure|great)\W+)?((can|could|would) you|please|let'?s|go ahead)\b", re.I)
_SEEKS_CONFIRMATION = re.compile(r"\?|\bright\W*$", re.I | re.M)


def is_question(text: str) -> bool:
    """True when a prompt asks to understand something or questions the design.

    Chores ("Did you trigger CI?") and instructions phrased as questions
    ("Can you rebase this?") do not count unless they also ask why. A pasted
    brief, which starts with a markdown heading, is not his question either.
    """
    head = text[:600]
    if not head.strip() or head.lstrip().startswith("#"):
        return False
    asks_why = bool(_WHY.search(head))
    if (_CHORE.search(head) or _INSTRUCTION.search(head)) and not asks_why:
        return False
    return asks_why or bool(_ASKS.search(head)) or bool(_SEEKS_CONFIRMATION.search(head))


def is_chore(text: str) -> bool:
    """A short prompt that moves work along: trigger CI, rebase, push, status.
    Long prompts that merely mention a deploy or a merge are not chores."""
    head = text[:300]
    return len(text.split()) <= 30 and bool(_CHORE.search(head)) and not _WHY.search(head)


FRICTION = {
    "late question": None,  # filled in from tasks, not from a pattern
    "supervision chore": is_chore,
    "correction": lambda text: bool(_CORRECTION.search(text[:400])),
    "rework": lambda text: bool(_REWORK.search(text[:400])),
    "catch-up": lambda text: bool(_CATCH_UP.search(text[:400])),
}


def local_day(ts_ms: int) -> date:
    """Calendar day on this machine's clock. Named time zones are avoided on
    purpose: bundled zone data can be out of date, the system clock is not."""
    return datetime.fromtimestamp(ts_ms / 1000).date()


def quantile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def spread(values: list[float], digits: int = 1) -> dict:
    return {
        "n": len(values),
        "median": _round(quantile(values, 0.5), digits),
        "p75": _round(quantile(values, 0.75), digits),
        "p90": _round(quantile(values, 0.9), digits),
    }


def _round(value, digits):
    return None if value is None else round(value, digits)


@dataclass
class Task:
    root: str
    title: str
    first: bb.Prompt
    go_ahead: bb.Prompt
    implementation_start: int
    implementation_thread: str
    prompts_before: int                       # his prompts up to and including the go-ahead
    late_prompts: int
    late_questions: list[bb.Prompt] = field(default_factory=list)

    @property
    def minutes(self) -> float:
        return (self.go_ahead.ts - self.first.ts) / 60000

    @property
    def same_day(self) -> bool:
        return local_day(self.first.ts) == local_day(self.go_ahead.ts)

    @property
    def immediate(self) -> bool:
        """He delegated in his opening prompt, with no exchange first."""
        return self.go_ahead is self.first


def families(log: bb.Log) -> dict[str, set[str]]:
    """Top-level thread id -> itself plus every thread spawned or forked from it."""
    def root_of(thread_id: str) -> str:
        seen = set()
        while thread_id in log.threads and thread_id not in seen:
            seen.add(thread_id)
            thread = log.threads[thread_id]
            origin = thread.parent or thread.source
            if not origin:
                break
            thread_id = origin
        return thread_id

    result: dict[str, set[str]] = defaultdict(set)
    for thread_id in log.threads:
        result[root_of(thread_id)].add(thread_id)
    return result


def is_scratch(path: str, patterns: list[str]) -> bool:
    return any(p in path for p in patterns)


def tasks(log: bb.Log, scratch: list[str]) -> list[Task]:
    prompts_by_thread = defaultdict(list)
    for prompt in log.prompts:
        if prompt.initiator == "user":
            prompts_by_thread[prompt.thread].append(prompt)
    changes_by_thread = defaultdict(list)
    for change in log.changes:
        if any(not is_scratch(path, scratch) for path in change.paths):
            changes_by_thread[change.thread].append(change)

    result = []
    for root, members in families(log).items():
        mine = sorted((p for m in members for p in prompts_by_thread[m]), key=lambda p: p.ts)
        root_prompts = [p for p in mine if p.thread == root]
        real_changes = sorted((c for m in members for c in changes_by_thread[m]), key=lambda c: c.ts)
        if not root_prompts or not real_changes:
            continue
        first, start = root_prompts[0], real_changes[0]
        before = [p for p in mine if first.ts <= p.ts <= start.ts]
        if not before:
            continue  # the change predates his first prompt: an agent- or system-started thread
        late = [p for p in mine if p.ts > start.ts]
        result.append(Task(
            root=root, title=log.threads[root].title, first=first, go_ahead=before[-1],
            implementation_start=start.ts, implementation_thread=start.thread,
            prompts_before=len(before), late_prompts=len(late),
            late_questions=[p for p in late if is_question(p.text)],
        ))
    return sorted(result, key=lambda t: t.first.ts)


def reply_latencies(log: bb.Log) -> list[float]:
    """Minutes from the end of an agent turn to his next prompt in that thread."""
    timeline = defaultdict(list)
    for turn in log.turns:
        if turn.completed:
            timeline[turn.thread].append((turn.completed, "done"))
    for prompt in log.prompts:
        if prompt.initiator == "user":
            timeline[prompt.thread].append((prompt.ts, "prompt"))
    waits = []
    for events in timeline.values():
        finished = None
        for ts, kind in sorted(events):
            if kind == "done":
                finished = ts
            elif finished is not None:
                waits.append((ts - finished) / 60000)
                finished = None
    return waits


def turn_minutes(log: bb.Log) -> list[float]:
    return [(t.completed - t.started) / 60000 for t in log.turns
            if t.started and t.completed and t.completed >= t.started]


def reading_load(log: bb.Log) -> dict[date, dict[str, int]]:
    """Words written to him per day: all agent messages, and the last message
    of each turn (the part most likely to be read in full)."""
    per_day: dict[date, dict[str, int]] = defaultdict(lambda: {"all": 0, "final": 0})
    last_in_turn: dict[tuple[str, str | None], bb.AgentMessage] = {}
    for message in log.messages:
        per_day[local_day(message.ts)]["all"] += len(message.text.split())
        key = (message.thread, message.turn)
        if key not in last_in_turn or message.seq > last_in_turn[key].seq:
            last_in_turn[key] = message
    for message in last_in_turn.values():
        per_day[local_day(message.ts)]["final"] += len(message.text.split())
    return per_day


def working_days(log: bb.Log) -> list[date]:
    """Weekdays on which he wrote at least one prompt."""
    days = {local_day(p.ts) for p in log.prompts if p.initiator == "user"}
    return sorted(d for d in days if d.weekday() < 5)


def friction(log: bb.Log, task_list: list[Task]) -> dict[str, list[bb.Prompt]]:
    """His follow-up prompts grouped by recurring kind of friction, with the
    prompts themselves kept as evidence."""
    groups: dict[str, list[bb.Prompt]] = {name: [] for name in FRICTION}
    groups["late question"] = [p for t in task_list for p in t.late_questions]
    seen_first = set()
    for prompt in sorted((p for p in log.prompts if p.initiator == "user"), key=lambda p: (p.thread, p.seq)):
        if prompt.thread not in seen_first:
            seen_first.add(prompt.thread)
            continue
        for name, matches in FRICTION.items():
            if matches is not None and matches(prompt.text):
                groups[name].append(prompt)
    return groups


def since(log: bb.Log, start_ms: int) -> bb.Log:
    """The part of a log from `start_ms` on."""
    return bb.Log(log.threads,
                  [p for p in log.prompts if p.ts >= start_ms],
                  [m for m in log.messages if m.ts >= start_ms],
                  [t for t in log.turns if (t.started or t.completed or 0) >= start_ms],
                  [c for c in log.changes if c.ts >= start_ms])


def summary(log: bb.Log, scratch: list[str], report_from: int | None = None) -> dict:
    """The numbers the baseline and the weekly retro report.

    A task can start before the reporting window and still be drawing questions
    inside it, so tasks are found over the whole log and then attributed: a
    go-ahead counts in the window it was given in, and a late question in the
    window it was asked in.
    """
    task_list = tasks(log, scratch)
    if report_from is not None:
        for task in task_list:
            task.late_questions = [p for p in task.late_questions if p.ts >= report_from]
        task_list = [t for t in task_list if t.go_ahead.ts >= report_from or t.late_questions]
        log = since(log, report_from)
        started_here = [t for t in task_list if t.go_ahead.ts >= report_from]
    else:
        started_here = task_list
    days = working_days(log)
    load = reading_load(log)
    user_prompts = [p for p in log.prompts if p.initiator == "user"]
    discussed = [t for t in started_here if not t.immediate]
    levels = Counter(p.reasoning for p in user_prompts)

    def per_day(kind: str) -> int | None:
        return round(sum(load[d][kind] for d in days) / len(days)) if days else None

    return {
        "working_days": len(days),
        "prompts": len(user_prompts),
        "threads": len({p.thread for p in user_prompts}),
        "delegation": {
            "tasks": len(started_here),
            "tasks_still_drawing_questions": len(task_list) - len(started_here),
            "immediate": sum(t.immediate for t in started_here),
            "discussed": len(discussed),
            "minutes_to_go_ahead": spread([t.minutes for t in discussed]),
            "minutes_to_go_ahead_same_day": spread([t.minutes for t in discussed if t.same_day]),
            "multi_day_share": _round(sum(not t.same_day for t in discussed) / len(discussed), 2) if discussed else None,
            "prompts_before_go_ahead": spread([float(t.prompts_before) for t in discussed]),
            "late_questions_per_task": spread([float(len(t.late_questions)) for t in task_list]),
            "late_questions_total": sum(len(t.late_questions) for t in task_list),
            "tasks_with_late_questions": sum(bool(t.late_questions) for t in task_list),
        },
        "reading": {"words_per_working_day": per_day("all"), "final_message_words_per_working_day": per_day("final")},
        "reply_latency_minutes": spread(reply_latencies(log)),
        "agent_turn_minutes": spread(turn_minutes(log)),
        "reasoning_levels": {k: round(v / len(user_prompts), 2) for k, v in levels.most_common()} if user_prompts else {},
        "friction": {name: len(items) for name, items in friction(log, task_list).items()},
    }
