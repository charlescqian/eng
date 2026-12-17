---
name: brief
description: Draft the delegation brief for a task so the user can judge it and say go. Use after a plan is agreed in outline and before any implementation, when the user says "plan this", "write the brief", "hand this to an agent", "spawn a thread for this", "what should we tell the implementer", or approves a direction. Produces goal, risk tier, assumptions marked verified, inferred or guessed, checks someone else can run, and a pre-flight question, sized to the tier.
---

# Brief

Run `~/.agents/skills/eng/run status`, then `run where`. Start from an existing map, or make one with `map` if the area is unfamiliar and the tier is 2 or higher.

1. **Draft it for the user.** They judge a draft instead of writing from a blank page. Use `templates/brief.md`.
   - Tier 1: goal in two lines and one check. Nothing else.
   - Tier 2: goal, assumptions, checks, out of scope. One screen.
   - Tier 3: tier 2 plus the pre-flight answer and the smoke test to run first.
2. **Assumptions.** Mark each `verified` (cite the file:line or command), `inferred`, or `guessed`, with how to check it and what breaks if wrong. Settle what you can by reading first. Never mark a claim `verified` from proxy heuristics (commit recency, stale local checkouts) or truncated output (`head`, string slices, partial API pages). For deletion or deprecation work, verify against primary sources: static import or reference search (`git grep` or AST), live runtime queries, and cross-repo search.
3. **Spike a guess that reading cannot settle.** Write throwaway code on a scratch branch or worktree, never reviewed for merge. Record its questions and answers back into the assumptions.
4. **Checks.** Give commands with exact pass criteria. Someone other than the implementer must be able to run each check, and each check must be able to fail. For data pipelines, inventories, or dashboards, split checks into **Plumbing** (exit codes, HTTP status, syntax, isolation) and **Data accuracy** (primary-source spot checks, full pagination against total counts, and fail-closed error handling so `404` or API errors never report `clear` or `resolved`).
5. **Tier 2 and above, in parallel:** run `challenge` on the premise and `verify` (precheck phase) on the checks. Fold in their findings and state what changed in one line each.
6. **Tier 1 and clear Tier 2 (reversible feature branch or worktree):** Save the brief to `<briefs>/<YYYY-MM-DD> <task>.md`. Fold in `challenge` and `verify` precheck findings. Hand off directly to the implementer without pausing for go-ahead, and require `return`. Stop for go-ahead only if `challenge` surfaces a fatal premise flaw, an unresolved product/architecture fork, or Tier 3 risk.
7. **Tier 3 or ambiguous briefs — present and wait:** Present the one-screen brief and lead with the decision: "Go, or change what?" Follow with remaining guesses. Everything above `## Assumptions` is what the user reads before saying go; `run budget brief <file>` must report ok. Show a diagram, not prose, for structural work. Wait for explicit go-ahead and change nothing in the project before approval.
8. **On go (Tier 3 or blocked briefs):** Save the approved brief to `<briefs>/<YYYY-MM-DD> <task>.md`. Give it to the implementer with the instruction to report using `return`.
9. **Teach-back (optional, post-delivery only):** Never block implementation on `teach-back`. If `teach_back` is on after PR delivery, invite an optional three-to-five-sentence summary alongside the 2-Minute Author's Mechanism Brief. Compare the summary with the map, name each gap in one line, and add a review card (`run learn card ...`) for each gap.
