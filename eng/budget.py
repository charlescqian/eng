"""Reading budgets, counted instead of promised.

Every artifact the system produces is something he has to read. The limits
live in `config.json`; this module measures a note against its limit so a
skill can fix an over-long note before he sees it.
"""

from __future__ import annotations

import re

from .settings import Settings

_FENCE = re.compile(r"^```.*?^```", re.M | re.S)
_FRONTMATTER = re.compile(r"\A---\n.*?\n---\n", re.S)
_LINK_TARGET = re.compile(r"\]\([^)]*\)")


def words(text: str) -> int:
    """Words he reads: no frontmatter, no code or diagram blocks, no link targets."""
    text = _FENCE.sub("", _FRONTMATTER.sub("", text))
    return len(_LINK_TARGET.sub("]", text).split())


def _section(text: str, heading: str) -> str:
    found = re.search(rf"^## {re.escape(heading)}.*?$(.*?)(?=^## |\Z)", text, re.M | re.S | re.I)
    return found.group(1) if found else ""


def _items(text: str, heading: str) -> int:
    return len(re.findall(r"^\d+\. ", _section(text, heading), re.M))


def measure(settings: Settings, kind: str, text: str) -> list[dict]:
    """One row per limit that applies to this kind of note."""
    limits = settings.config["budgets"]
    if kind == "brief":
        # What he must read before saying go is everything above the assumptions.
        # The table and the checks below it are for the implementer and the verifier.
        tier = re.search(r"\d", _section(text, "Tier"))
        if not tier:
            raise ValueError("the brief has no tier")
        top = text.split("\n## Assumptions", 1)[0]
        return [{"what": f"words before the go-ahead, tier {tier.group()}", "count": words(top),
                 "limit": limits["brief_words_to_go_by_tier"][tier.group()]}]
    if kind == "return":
        return [{"what": "words", "count": words(text), "limit": limits["return_words_max"]}]
    if kind == "journal":
        return [{"what": "words", "count": words(text), "limit": limits["journal_words_max"]}]
    if kind == "map":
        return [{"what": "load-bearing facts", "count": _items(text, "Load-bearing facts"), "limit": limits["map_facts_max"]}]
    if kind == "retro":
        return [{"what": "proposals", "count": _items(text, "Proposals"), "limit": limits["retro_proposals_max"]},
                {"what": "research items", "count": _items(text, "Research"), "limit": limits["research_items_max"]},
                {"what": "words", "count": words(text), "limit": limits["retro_words_max"]}]
    raise ValueError(f"no budget for {kind}")


def over(rows: list[dict]) -> list[dict]:
    return [row for row in rows if row["count"] > row["limit"]]
