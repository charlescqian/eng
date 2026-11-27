---
name: eng
description: Start here for any engineering task that will change code, configuration or data, before planning or editing anything. Use when the user says "let's do", "implement", "fix", "build", "migrate", "address these comments", "take this PR stack", hands over a ticket, or asks for a plan. Picks the risk tier and runs the delegation loop (map, brief, challenge, verify, return) at the size that tier needs.
---

# Delegation loop

Run `~/.agents/skills/eng/run status` first. It prints which learning modes are on and any warning to pass on in one line. Paths come from `~/.agents/skills/eng/run where`.

1. **Pick the tier** and say it in one line with the reason. He can overrule it.

| Tier | What it is | What it needs |
|---|---|---|
| 0 | Read-only, scratch work, a spike | `eng-return` only |
| 1 | Reversible, small reach: behind a flag, docs, tests | Two-line brief with one check, then `eng-return` |
| 2 | Reversible with effort, or wide reach: a stack, a shared interface | `eng-map` if the area is unfamiliar, `eng-brief`, `eng-challenge`, `eng-verify`, teach-back |
| 3 | Irreversible, costly or outward-facing: deleting data, a migration, a merge, a message to people, an expensive run | Tier 2, plus the pre-flight question, a cheap smoke test first, and his explicit go-ahead |

2. **Before his go-ahead, change nothing in the project.** Maps, briefs and scratch files are fine. His questions belong here, not in review, so surface what he will want to know now.
3. **After the go-ahead**, implement or delegate. Each delegate gets the brief and must report with `eng-return`.
4. **Tier 2 and above:** the "verified" part of the final report comes from `eng-verify`, never from whoever wrote the change.

Do not add ceremony. A tier 0 or 1 task that gets a full brief has failed the reading budget.

If he skips a learning step, log it with `run learn skip --mode <mode> --why "<his words>"` and carry on without comment.
