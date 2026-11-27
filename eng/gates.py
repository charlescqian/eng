"""Capabilities that are built but stay off until the evidence supports them.

Each gate has a condition and current numbers. The weekly retro recomputes
them; when a condition is met it raises a proposal, and switching the
capability on is still his decision.
"""

from __future__ import annotations

from . import records
from .settings import Settings

VERIFICATIONS = "verifications"


def record_verdict(settings: Settings, task: str, tier: int, verdict: str, note: str = "") -> dict:
    if verdict not in ("pass", "fail", "blocked"):
        raise ValueError("verdict must be pass, fail or blocked")
    return records.append(settings, VERIFICATIONS, {"task": task, "tier": tier, "event": "verdict",
                                                    "verdict": verdict, "note": note})


def record_sent_back(settings: Settings, task: str, check_gap: bool, note: str = "") -> dict:
    """He sent back work the verifier had passed. `check_gap` means the brief's
    checks should have caught it, which is what the gate counts."""
    return records.append(settings, VERIFICATIONS, {"task": task, "event": "sent back",
                                                    "check_gap": check_gap, "note": note})


def evaluate(settings: Settings) -> list[dict]:
    rows = records.read(settings, VERIFICATIONS)
    verdicts = {r["task"]: r for r in rows if r["event"] == "verdict"}  # the latest verdict per task
    passed = {task for task, r in verdicts.items() if r["verdict"] == "pass"}
    tier2 = {task for task, r in verdicts.items() if r["tier"] >= 2}
    sent_back = {r["task"] for r in rows if r["event"] == "sent back" and r["task"] in passed}
    gaps = {r["task"] for r in rows if r["event"] == "sent back" and r.get("check_gap") and r["task"] in tier2}
    rule = settings.config["gates"]["parallel_implementation"]
    return [{
        "gate": "parallel implementation",
        "condition": f"at least {rule['min_tier2_verified']} tier 2+ tasks verified, "
                     f"at most {rule['max_check_gaps']} sent back for something the checks should have caught",
        "tier2_verified": len(tier2),
        "check_gaps": len(gaps),
        "verifier_passed": len(passed),
        "passed_then_sent_back": len(sent_back),
        "met": len(tier2) >= rule["min_tier2_verified"] and len(gaps) <= rule["max_check_gaps"],
    }]


def note(settings: Settings) -> str:
    lines = ["# Gates", "", "Built but switched off until the numbers support switching on. Recomputed by the weekly retro.", "",
             "| Capability | Condition | Now | Met |", "|---|---|---|---|"]
    for gate in evaluate(settings):
        now = (f"{gate['tier2_verified']} verified, {gate['check_gaps']} check gaps, "
               f"{gate['passed_then_sent_back']} of {gate['verifier_passed']} passed tasks sent back")
        lines.append(f"| {gate['gate']} | {gate['condition']} | {now} | {'yes' if gate['met'] else 'no'} |")
    return "\n".join(lines) + "\n"
