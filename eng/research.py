"""Research scan: fetch public candidates, rank them, remember what was seen.

Ranking is `reactions x 0.5 ^ (age_in_days / half_life)`, compared within one
source because stars, points and likes are not comparable. Queries come from
`config.json` and contain generic terms only. Fit to a measured friction is
decided before ranking: a candidate exists only because a friction's query
found it, and the agent drops what does not fit when it reads the top of the
list.
"""

from __future__ import annotations

import http.client
import json
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

from . import records
from .settings import Settings

SEEN, CALIBRATION = "research-seen", "research-calibration"
AGENT = "eng-research-scan/1.0"


def score(reactions: float, age_days: float, half_life_days: float) -> float:
    return reactions * 0.5 ** (max(age_days, 0) / half_life_days)


def _get(url: str, attempts: int = 2) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/json"})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.loads(response.read())
        except (OSError, ValueError, http.client.HTTPException):
            if attempt == attempts - 1:
                raise
    raise RuntimeError("unreachable")


def _hn(query: str, since: date, minimum: int) -> list[dict]:
    stamp = int(datetime.combine(since, datetime.min.time()).timestamp())
    url = "https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode({
        "query": query, "tags": "story", "hitsPerPage": 20,
        "numericFilters": f"created_at_i>{stamp},points>{minimum}"})
    return [{"source": "hn", "title": hit.get("title") or "", "url": hit.get("url") or f"https://news.ycombinator.com/item?id={hit['objectID']}",
             "discussion": f"https://news.ycombinator.com/item?id={hit['objectID']}",
             "reactions": hit.get("points") or 0, "created": (hit.get("created_at") or "")[:10]}
            for hit in _get(url).get("hits", [])]


def _github(query: str, since: date, minimum: int) -> list[dict]:
    url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode({
        "q": f"{query} created:>{since.isoformat()} stars:>{minimum}", "sort": "stars", "per_page": 15})   # larger pages are cut off by some proxies
    return [{"source": "github", "title": f"{item['full_name']}: {item.get('description') or ''}"[:160],
             "url": item["html_url"], "reactions": item.get("stargazers_count") or 0,
             "created": (item.get("created_at") or "")[:10]}
            for item in _get(url).get("items", [])]


SOURCES = {"hn": _hn, "github": _github}
PAUSE_SECONDS = {"github": 7.0}   # the public search API allows about ten unauthenticated requests a minute


def fetch(settings: Settings, frictions: list[str], today: date | None = None) -> dict:
    """Candidates for the given frictions, plus every source that could not be read."""
    rules = settings.config["research"]
    since = (today or date.today()) - timedelta(days=rules["max_age_days"])
    candidates, unreachable = [], []
    for friction in frictions:
        for query in rules["queries"].get(friction, []):
            for name, source in SOURCES.items():
                try:
                    found = source(query, since, rules["min_reactions"].get(name, 0))
                    time.sleep(PAUSE_SECONDS.get(name, 0))
                except Exception as error:  # report it; a recap must never fill the gap
                    unreachable.append({"source": name, "query": query, "error": f"{type(error).__name__}: {error}"[:160]})
                    continue
                candidates.extend({**item, "friction": friction, "query": query} for item in found)
    return {"candidates": candidates, "unreachable": unreachable}


def rank(settings: Settings, candidates: list[dict], today: date | None = None,
         fit: list[str] | None = None, limit: int | None = None) -> list[dict]:
    """Unseen candidates, scored within their source and interleaved by rank.

    Fit comes before rank. A query only finds candidates; whether one answers a
    measured friction is a judgement, so the agent reads a wide list first and
    passes back the URLs that fit. Only those are ranked, logged and shown.
    """
    rules = settings.config["research"]
    today = today or date.today()
    seen = {r["url"] for r in records.read(settings, SEEN)}
    unique: dict[str, dict] = {}
    for item in candidates:
        if item["url"] in seen or not item.get("created") or (fit is not None and item["url"] not in fit):
            continue
        age = (today - date.fromisoformat(item["created"])).days
        reactions = item.get("recent_reactions") or item["reactions"]  # recent growth beats the lifetime total
        scored = {**item, "age_days": age, "score": round(score(reactions, age, rules["half_life_days"]), 1)}
        if item["url"] not in unique or scored["score"] > unique[item["url"]]["score"]:
            unique[item["url"]] = scored
    by_source: dict[str, list[dict]] = {}
    for item in unique.values():
        by_source.setdefault(item["source"], []).append(item)
    for items in by_source.values():
        items.sort(key=lambda i: -i["score"])
        for position, item in enumerate(items, 1):
            item["rank_in_source"] = position
    merged = sorted(unique.values(), key=lambda i: (i["rank_in_source"], i["source"]))
    return merged[: limit or rules["logged_per_run"]]


def log_run(settings: Settings, ranked: list[dict], shown: list[str], considered: int = 0) -> None:
    """Remember the run for weekly calibration, and mark every candidate as seen."""
    rules = settings.config["research"]
    limit = rules.get("shown_per_run", 3)
    if len(shown) > limit:
        raise ValueError(f"at most {limit} items are shown per run")
    records.append(settings, CALIBRATION, {
        "half_life_days": rules["half_life_days"], "considered": considered,
        "top": [{"url": i["url"], "source": i["source"], "score": i["score"], "reactions": i["reactions"],
                 "age_days": i["age_days"], "friction": i["friction"], "shown": i["url"] in shown} for i in ranked]})
    for item in ranked:
        records.append(settings, SEEN, {"url": item["url"], "title": item["title"], "friction": item["friction"],
                                        "status": "shown" if item["url"] in shown else "ranked, not shown"})


def react(settings: Settings, url: str, reaction: str) -> dict:
    """His reaction to a shown item: opened, useful, adopted or dismissed."""
    return records.append(settings, SEEN, {"url": url, "status": reaction})


def seen_note(settings: Settings) -> str:
    """Everything already surfaced, latest status first, as a table for the vault."""
    latest: dict[str, dict] = {}
    for record in records.read(settings, SEEN):
        latest[record["url"]] = {**latest.get(record["url"], {}), **record}
    rows = sorted(latest.values(), key=lambda r: r["at"], reverse=True)
    lines = ["# Research already seen", "", "| Date | Status | Friction | Item |", "|---|---|---|---|"]
    lines += [f"| {r['at'][:10]} | {r['status']} | {r.get('friction', '')} | [{(r.get('title') or r['url'])[:80]}]({r['url']}) |" for r in rows]
    return "\n".join(lines) + "\n"
