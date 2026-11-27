"""Learning modes: toggles, skips, predictions and spaced review.

Each mode is one line in `config.json`. A skip is logged, never argued with:
the weekly retro reads the skip log to see which modes earn their time.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from . import records
from .settings import Settings

SKIPS, PREDICTIONS, CARDS = "learning-skips", "predictions", "review-cards"


def modes(settings: Settings) -> dict[str, bool]:
    return dict(settings.config["learning"])


def skip(settings: Settings, mode: str, why: str) -> dict:
    if mode not in settings.config["learning"]:
        raise ValueError(f"unknown learning mode '{mode}'; known: {', '.join(settings.config['learning'])}")
    return records.append(settings, SKIPS, {"mode": mode, "why": why})


def predict(settings: Settings, domain: str, claim: str, confidence: int) -> dict:
    key = records.short_id(domain, claim)
    return records.append(settings, PREDICTIONS, {"id": key, "event": "made", "domain": domain,
                                                  "claim": claim, "confidence": confidence})


def score_prediction(settings: Settings, key: str, correct: bool, truth: str = "") -> dict:
    return records.append(settings, PREDICTIONS, {"id": key, "event": "scored", "correct": correct, "truth": truth})


def calibration(settings: Settings) -> dict[str, dict]:
    """Per domain: how often he was right, against how confident he said he was."""
    made, outcome = {}, {}
    for record in records.read(settings, PREDICTIONS):
        (made if record["event"] == "made" else outcome)[record["id"]] = record
    domains: dict[str, list[tuple[int, bool]]] = defaultdict(list)
    for key, result in outcome.items():
        if key in made:
            domains[made[key]["domain"]].append((made[key]["confidence"], result["correct"]))
    return {domain: {"scored": len(rows), "right": round(sum(c for _, c in rows) / len(rows), 2),
                     "mean_confidence": round(sum(conf for conf, _ in rows) / len(rows) / 100, 2)}
            for domain, rows in domains.items()}


def add_card(settings: Settings, question: str, answer: str, source: str) -> dict:
    return records.append(settings, CARDS, {"id": records.short_id(question), "event": "added",
                                            "question": question, "answer": answer, "source": source})


def grade_card(settings: Settings, key: str, result: str) -> dict:
    if result not in ("good", "again", "retire"):
        raise ValueError("result must be good, again or retire")
    return records.append(settings, CARDS, {"id": key, "event": result})


def due_cards(settings: Settings, today: date | None = None) -> list[dict]:
    """Cards due today, oldest first, capped at the daily budget."""
    today = today or date.today()
    intervals = settings.config["review"]["intervals_days"]
    cards: dict[str, dict] = {}
    for record in records.read(settings, CARDS):
        day = date.fromisoformat(record["at"][:10])
        if record["event"] == "added":
            cards.setdefault(record["id"], {**record, "box": 0, "due": day + timedelta(days=intervals[0])})
        elif record["id"] in cards:
            card = cards[record["id"]]
            if record["event"] == "retire":
                card["due"] = None
                continue
            card["box"] = min(card["box"] + 1, len(intervals) - 1) if record["event"] == "good" else 0
            card["due"] = day + timedelta(days=intervals[card["box"]])
    due = sorted((c for c in cards.values() if c["due"] and c["due"] <= today), key=lambda c: c["due"])
    limit = settings.config["budgets"]["review_cards_per_day"]
    return [{"id": c["id"], "question": c["question"], "answer": c["answer"], "source": c["source"]} for c in due[:limit]]
