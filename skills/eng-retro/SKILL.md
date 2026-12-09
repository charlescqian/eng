---
name: eng-retro
description: Weekly retro of how the user works with agents, with a research scan. Use when the user says "weekly retro", "run the retro", "what should we improve", "how did this week go", "research scan", or when a weekly automation asks for it. Recomputes the metrics from the transcripts, groups recurring friction, and writes one note with one chart, at most five proposals with evidence, at most three research items, and the gate table.
---

# Weekly retro

Everything measured comes from the script. You write the note. You change no behaviour: every change is a proposal.

1. `~/.agents/skills/eng/run retro` prints the pack: this week against the baseline, friction with example prompts and their links, gates, proposal statuses, skipped learning steps, and journal health. It also writes the chart.
2. Read the week's requests to any optional chat agent listed in `<adapters>/Sources.md`, and count repeated asks.
2b. **Compaction limits audit.** If compaction telemetry is listed in `<adapters>/Sources.md`, check the last 7 days of compaction history plus active compaction limits (via the runtime command in `<adapters>/Runtime.md`, if configured) across Chief of Staff, Domain Lead, and worker sessions. Compare peak token counts, compaction frequency, and context-recall churn against the limits in your workspace policy file (`AGENTS.md` or `Work/Chief of Staff.md`). Raise a proposal if a tier compacts too often or drifts too high.
2c. **Reasoning level audit.** If agent session logs are listed in `<adapters>/Sources.md`, inspect the last 7 days grouped by model and reasoning level (`medium`, `high`, `xhigh`). Compare median and p90 step latency, output tokens, error or stall rates, and rework or verification-failure rates across roles against your workspace policy file. Raise a proposal if maximum reasoning slows a role without cutting rework, or lower reasoning causes avoidable rework.
2d. **Model landscape and sentiment audit.** Review whether role-based model routing in your workspace policy file still matches the best available models by use case (coordination, coding, data verification, PR review, UI/creative, scheduled runs):
   - **Catalog check:** Inspect local model catalogs listed in `<adapters>/Sources.md` for models added or updated in the last 14 days, context or reasoning-effort changes, and pricing or quota shifts.
   - **Team sentiment:** Read the last 7 days of any model-discussion channels listed in `<adapters>/Sources.md` (read-only; confirm chat identity first if required) for wins, regressions, stall audits, refusal issues, and shifting defaults. Verify claims at the primary thread and include dissent.
   - **External signal:** During Step 6 research, scan public frontier model releases, coding-agent benchmarks, and practitioner posts (using generic queries only — no employer, project, or personal terms) for major model shifts.
   - **Telemetry and proposals:** Cross-check sentiment against 7-day agent logs (latency, provider errors, verifier catch rate). When evidence supports a role change, raise a proposal in Step 3 citing primary sources to update your workspace policy file and relevant skills. Never auto-switch models without approval.
3. **Proposals, at most five.** Each needs a friction with its number and at least two evidence links from the pack. Choose the strongest fix that works: a script, hook, or check first; a skill second; instruction prose last. Append each to `Proposals.md` using `templates/proposal.md`, numbered after the last one. Fewer or none is fine.
4. **Earlier proposals.** For each accepted proposal, report the targeted number before and after. If a proposal did not move its number, propose removing it.
5. **Gates.** Run `run gates --write`. If a gate condition is met, raise a proposal to enable the capability.
6. **Research, at most three items.** Fit comes before rank.
   - Run `run research fetch --friction "<largest>" "<second>" > candidates.json`, then `run research rank --input candidates.json --wide` for thirty one-line candidates.
   - Keep only candidates that address a measured friction. Stars alone are not fit.
   - Check the watchlist in `config.json` for a release or post from this week. Add it to `candidates.json` with `"source": "watchlist"` and the specific post URL.
   - Open the primary source of each candidate you might show. Prefer the author's own post, talk, or repository to a recap, and prefer authors who state trade-offs. Include dissent. Drop any claim you could not verify at the source.
   - Run `run research rank --input candidates.json --fit <urls that fit> --log --shown <up to three urls>`.
   - Report every source in `unreachable`. Never fill gaps from memory.
   - For each item give: link, idea in one line, addressed friction, and a one-week trial. Keep queries generic with zero employer, project, or personal terms.
7. **Calibration.** From `research.last_runs`, report reactions to last week's items (`run research react --url <url> --reaction opened|useful|adopted|dismissed`). Propose parameter changes only when the log supports them.
8. Write `<retros>/<YYYY-MM-DD>.md` from `templates/retro.md`. `run budget retro <note>` must report ok. Show the chart inline (or link it) and link the note.
