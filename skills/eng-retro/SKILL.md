---
name: eng-retro
description: Weekly retro of how the user works with agents, with a research scan. Use when the user says "weekly retro", "run the retro", "what should we improve", "how did this week go", "research scan", or when a weekly automation asks for it. Recomputes the metrics from the transcripts, groups recurring friction, and writes one note with one chart, at most five proposals with evidence, at most three research items, and the gate table.
---

# Weekly retro

Everything measured comes from the script. You write the note. You change no behaviour: every change is a proposal.

1. `~/.agents/skills/eng/run retro` prints the pack: this week against the baseline, friction with example prompts and their links, gates, proposal statuses, skipped learning steps, journal health. It also writes the chart.
2. Read the week's requests to any chat agent listed in `<adapters>/Sources.md`, and count repeated asks.
3. **Proposals, at most five.** Each needs a friction with its number and at least two evidence links from the pack. Choose the strongest fix that works: a script, hook or check first, a skill second, instruction prose last. Append each to `Proposals.md` using `templates/proposal.md`, numbered after the last one. Fewer is fine. None is fine.
4. **Earlier proposals.** For each accepted one, report the number it targeted before and after. For one that did not move its number, propose removing it.
5. **Gates.** `run gates --write`. If a gate's condition is met, raise a proposal to switch the capability on.
6. **Research, at most three items.** Fit comes before rank.
   - `run research fetch --friction "<largest>" "<second>" > candidates.json`, then `run research rank --input candidates.json --wide` for thirty one-line candidates.
   - Keep the ones that could address a measured friction. Stars alone say nothing: most of the list will not fit.
   - Check the watchlist in `config.json` for a release or post from this week. Add it to `candidates.json` with `"source": "watchlist"` and the URL of that release or post, never the watchlist page.
   - Open the primary source of each candidate you might show. Prefer the engineer's own post, talk or repository to a recap, and authors who say what the practice cost them. Include dissent. A claim you could not confirm at the source is dropped.
   - `run research rank --input candidates.json --fit <urls that fit> --log --shown <up to three urls>`.
   - Report every source in `unreachable`. Do not fill the gap from memory.
   - Each item: link, the idea in one line, the friction it addresses, a one-week trial. Queries stay generic: no employer, project or personal terms.
7. **Calibration.** From the pack's `research.last_runs`, say how he reacted to last week's items (`run research react --url <url> --reaction opened|useful|adopted|dismissed`). Propose a parameter change only when the log supports it. Most weeks: no change.
8. Write `<retros>/<YYYY-MM-DD>.md` from `templates/retro.md`. `run budget retro <note>` must say ok. Show the chart inline and link the note.
