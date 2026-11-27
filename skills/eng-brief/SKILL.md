---
name: eng-brief
description: Draft the delegation brief for a task so the user can judge it and say go. Use after a plan is agreed in outline and before any implementation, when the user says "plan this", "write the brief", "hand this to an agent", "spawn a thread for this", "what should we tell the implementer", or approves a direction. Produces goal, risk tier, assumptions marked verified, inferred or guessed, checks someone else can run, and a pre-flight question, sized to the tier.
---

# Brief

`~/.agents/skills/eng/run status`, then `run where`. Start from the map if there is one; make one with `eng-map` if the area is unfamiliar and the tier is 2 or more.

1. **Draft it for him.** He judges a draft; he does not write from a blank page. Use `templates/brief.md`.
   - Tier 1: goal in two lines and one check. Nothing else.
   - Tier 2: goal, assumptions, checks, out of scope. One screen.
   - Tier 3: tier 2 plus the pre-flight answer and the smoke test to run first.
2. **Assumptions.** Mark each `verified` (cite the line or command), `inferred` or `guessed`, with how to check it and what breaks if it is wrong. Settle what you can by reading before you show him. Low confidence should arrive as a short list of specific guesses.
3. **Spike a guess that reading cannot settle.** Throwaway code on a scratch branch or worktree, never reviewed for merge. Its product is the questions it raised and the answers it gave, written back into the assumptions.
4. **Checks.** Commands with the result that counts as a pass. Someone who did not write the change must be able to run each one, and each must be able to fail.
5. **Tier 2 and above, in parallel:** `eng-challenge` on the premise, and `eng-verify` in its precheck phase on the checks. Fold in what they find. Say what changed because of them in one line each.
6. **Present.** Lead with the decision: "Go, or change what?" Then the guesses that remain. Everything above `## Assumptions` is what he reads before saying go; `run budget brief <file>` must say ok. The table and the checks are for the implementer and the verifier. Show the map's diagram, not prose, for anything structural.
7. **Teach-back** (tier 2 and above, if `teach_back` is on). Ask him to explain the design in three to five sentences. Compare it with the map and name each gap in one line. Each gap becomes a review card (`run learn card ...`).
8. **Wait for his go-ahead.** Change nothing in the project before it.
9. **On go:** save the brief to `<briefs>/<YYYY-MM-DD> <task>.md` and give it to the implementer with the instruction to report using `eng-return`.
