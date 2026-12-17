---
name: eng
description: Start here for any engineering task that will change code, configuration or data, before planning or editing anything. Use when the user says "let's do", "implement", "fix", "build", "migrate", "address these comments", "take this PR stack", hands over a ticket, or asks for a plan. Picks the risk tier and runs the delegation loop (map, brief, challenge, verify, ready, shepherd, return) at the size that tier needs.
---

# Delegation loop

Run `~/.agents/skills/eng/run status` first. It prints active learning modes and any warning in one line. Get vault paths from `~/.agents/skills/eng/run where`.

0. **Prompt check (Tier 2/3, open-ended, optimization, or fuzzy requests only):** Before picking a tier or drafting a brief, offer one line: *"This looks open-ended or optimization-heavy — want to run `sharpen` (deepen the goal/bounds) or `reframe` (name the problem) first, or go straight to `brief`?"* Never ask on clear Tier 1 fixes, typos, or concrete PR comments. If the user says skip, proceed immediately.

1. **Pick the tier** and state it in one line with the reason. The user can overrule it.

| Tier | What it is | What it needs |
|---|---|---|
| 0 | Read-only, scratch work, a spike | `return` only |
| 1 | Reversible, small reach: behind a flag, docs, tests | Two-line brief with one check, `ready` before the first push if `>= 30` non-test lines changed or touching shared specs, manifests, CI/publish pipelines, schemas, migrations, or cross-service contracts, `shepherd` if a PR is opened or pushed, then `return` |
| 2 | Reversible with effort, or wide reach: a stack, a shared interface | `map` if the area is unfamiliar, `brief`, `challenge` (single cross-family challenger for routine single-PR briefs; 3-model Council for architectural or multi-PR briefs), `verify`, `ready` before the first push, `shepherd` if a PR is opened or pushed, teach-back |
| 3 | Irreversible, costly or outward-facing: deleting data, a migration, a merge, a message to people, an expensive run | Tier 2 with automatic 3-model Council `challenge`, plus the pre-flight question, a cheap smoke test first, and explicit go-ahead |

For uncertain design or code choices, invoke `arena` explicitly to run a parallel cross-family bake-off in isolated workspaces.

2. **Before go-ahead, change nothing in the project.** Maps, briefs, and scratch files are fine. Surface open questions now instead of in review.
3. **After go-ahead**, implement or delegate. Give each delegate the brief and require `return`.
4. **Tier 2 and above:** the Verified section of the final report comes from `verify`, never from the implementer.
5. **Before the first push on a non-trivial PR:** run `ready` on the local `git diff` after tests pass. Apply it to PRs with `>= 30` changed non-test lines, any Tier 2 or Tier 3 PR, or any diff touching shared specs, manifests, CI/publish pipelines, schemas, migrations, or cross-service contracts (even if `< 30` lines). Skip only trivial Tier 1 diffs (`< 30` changed non-test lines outside those files). Fix all Bucket 1 objective slop locally, re-run tests, and push once. After logical fixes or conflict-resolving rebases, run a fresh zero-history `ready` pass against the full final diff (`<base>...HEAD`) before pushing or re-requesting human review.
6. **After opening or pushing a PR:** load `shepherd` and wait until all required CI and automated review checks are green (or blocked on a human decision or unfixable failure). Never return early while required checks stay pending. Never merge or reply to people without explicit approval.

Write all briefs, maps, reports, and replies in ASD-STE100 (Simplified Technical English): active voice, short sentences (at most 20 words for instructions, 25 for descriptions), one idea per sentence, plain words, and unchanged code identifiers, paths, and commands. Tell delegates to use ASD-STE100 too.

Do not add ceremony. A tier 0 or 1 task that gets a full brief fails the reading budget.

If the user skips a learning step, log it with `run learn skip --mode <mode> --why "<their words>"` and continue without comment.
