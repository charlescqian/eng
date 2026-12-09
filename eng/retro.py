"""Weekly retro: recompute the numbers and gather the evidence.

The script produces a data pack and one chart. An agent reads the pack and
writes the note, with at most five proposals, each pointing at the prompts in
the pack that justify it. Nothing here changes behaviour.
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta

from . import adapters, gates, journal, learning, metrics, records, research, visual
from .adapters.base import Log
from .settings import Settings

PROPOSAL = re.compile(r"^## (P-\d+)\b.*?$(.*?)(?=^## |\Z)", re.M | re.S)


HISTORY_DAYS = 70   # how far back to look for the start of a task that is active in the window


def measure(settings: Settings, first: date, last: date) -> tuple[dict, Log, list[metrics.Task]]:
    """Numbers for [first, last], with tasks traced back to where they began."""
    start, _ = journal.day_bounds(first)
    history, _ = journal.day_bounds(first - timedelta(days=HISTORY_DAYS))
    _, end = journal.day_bounds(last)
    adapter = adapters.for_settings(settings)
    log = adapter.read(history, end)
    task_list = metrics.tasks(log, settings.scratch)
    for task in task_list:
        task.late_questions = [p for p in task.late_questions if p.ts >= start]
    return metrics.summary(log, settings.scratch, report_from=start), metrics.since(log, start), task_list


def per_day(summary: dict) -> dict[str, float]:
    """Friction per working day, so weeks of different length compare."""
    days = max(summary["working_days"], 1)
    return {name: round(count / days, 1) for name, count in summary["friction"].items()}


def proposals(settings: Settings) -> dict:
    """Statuses read from the inbox note, which is where he changes them."""
    path = settings.home / "Proposals.md"
    found = []
    if path.exists():
        for key, body in PROPOSAL.findall(path.read_text()):
            status = re.search(r"^- status:\s*(\w+)", body, re.M)
            target = re.search(r"^- measure:\s*(.+)$", body, re.M)
            found.append({"id": key, "status": status.group(1).lower() if status else "open",
                          "measure": target.group(1).strip() if target else ""})
    counts: dict[str, int] = {}
    for item in found:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return {"counts": counts, "items": found}


def pack(settings: Settings, last: date) -> dict:
    first = last - timedelta(days=6)
    week, log, task_list = measure(settings, first, last)
    baseline_path = settings.home / "Metrics" / "baseline.json"
    baseline = json.loads(baseline_path.read_text()) if baseline_path.exists() else None

    adapter = adapters.for_settings(settings)
    evidence = {}
    for name, prompts in metrics.friction(log, task_list).items():
        recent = sorted(prompts, key=lambda p: p.ts, reverse=True)[:6]
        evidence[name] = {"count": len(prompts), "examples": [
            {"link": adapter.message_link(p.thread, p.seq), "day": metrics.local_day(p.ts).isoformat(),
             "text": " ".join(p.text.split())[:160]} for p in recent]}

    month, _, _ = measure(settings, last - timedelta(days=27), last)
    row = {"week_ending": last.isoformat(), "working_days": week["working_days"],
           "four_weeks": {"tasks": month["delegation"]["tasks"],
                          "minutes_to_go_ahead": month["delegation"]["minutes_to_go_ahead"],
                          "late_questions": month["delegation"]["late_questions_total"],
                          "words_per_working_day": month["reading"]["words_per_working_day"]},
           "minutes_to_go_ahead_median": week["delegation"]["minutes_to_go_ahead"]["median"],
           "tasks": week["delegation"]["tasks"],
           "late_questions": week["delegation"]["late_questions_total"],
           "words_per_working_day": week["reading"]["words_per_working_day"],
           "friction_per_day": per_day(week)}
    history = [r for r in records.read(settings, "weekly-metrics") if r["week_ending"] != row["week_ending"]]
    (settings.home / "Records").mkdir(parents=True, exist_ok=True)
    (settings.home / "Records" / "weekly-metrics.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in history + [{"at": date.today().isoformat(), **row}]))

    kinds = list(week["friction"])
    series = {"this week": [per_day(week)[k] for k in kinds]}
    if baseline:
        series = {"baseline": [per_day(baseline["summary"])[k] for k in kinds], **series}
    title = f"Friction per working day, week ending {last.isoformat()}"
    visuals = settings.home / "Visuals"
    visuals.mkdir(parents=True, exist_ok=True)
    (visuals / f"retro-{last.isoformat()}.svg").write_text(visual.bars_svg(title, kinds, series, themed=False))
    (visuals / f"retro-{last.isoformat()}.html").write_text(
        visual.chart_page(title, visual.bars_svg("", kinds, series), "Counts of his prompts matching each friction pattern."))

    return {
        "week": {"first": first.isoformat(), "last": last.isoformat()},
        "metrics": week,
        "four_weeks": row["four_weeks"],   # one week holds about one task; read the trend here
        "baseline": baseline["summary"] if baseline else None,
        "friction_evidence": evidence,
        "gates": gates.evaluate(settings),
        "proposals": proposals(settings),
        "learning": {"modes": learning.modes(settings),
                     "skips": [r for r in records.read(settings, learning.SKIPS) if r["at"][:10] >= first.isoformat()],
                     "prediction_calibration": learning.calibration(settings)},
        "journal": journal.health(settings),
        "research": {"parameters": {k: settings.config["research"][k] for k in ("half_life_days", "max_age_days", "min_reactions")},
                     "last_runs": records.read(settings, research.CALIBRATION)[-2:]},
        "chart": {"svg": f"Visuals/retro-{last.isoformat()}.svg", "page": f"Visuals/retro-{last.isoformat()}.html"},
    }
