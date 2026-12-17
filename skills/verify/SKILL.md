---
name: verify
description: Independent verification by an agent that did not write the change. Use for tier 2 and tier 3 work, twice. Before implementation, to confirm the brief's checks can be run and would catch a wrong result. After implementation, to run them and report pass or fail with output. Also use when the user asks "has anyone else checked this", "verify this independently", "is this really done", or before reporting tier 2+ work as verified.
---

# Verify

The verifier is a separate agent: a fresh subagent, child thread, or clean terminal session, on a different model family where available. It is never the implementer, and never a fork of the implementer's thread, because a fork carries the implementer's reasoning. After logical code fixes or conflict-resolving rebases on Tier 2 or Tier 3 changes, run re-verification in a brand-new zero-history verifier session against the full final diff (`<base>...HEAD`) instead of reusing the prior verifier thread.

The orchestrator or approved brief defines the checks — never let the implementer invent its own checklist. Split verification into **Plumbing** (commands, HTTP status, syntax, isolation) and **Data accuracy** (primary-source ground truth, complete API pagination, full unread outputs, and fail-closed error handling where `404` or errors never report `clear` or `resolved`).

For outward-facing dashboards, deprecation inventories, or bulk deletion work, suggest a read-only adversarial verification pass on a cross-family frontier model at maximum reasoning effort (picked from the models available in your harness) before sharing or merging.

1. **Build the prompt with the script.** Do not write it by hand and do not add extra commentary.
   - Before implementation: `~/.agents/skills/eng/run verify prompt --brief <brief.md> --phase precheck --repo <path>`
   - After implementation: `~/.agents/skills/eng/run verify prompt --brief <brief.md> --phase after --repo <path> --base <ref the work started from>`
   The script passes only the brief's goal, tier, assumptions, and checks, plus the diff. It strips the plan and anything the implementer wrote.
2. **Send that prompt, unchanged, to the separate agent.** It may read and run commands; it may not edit.
3. **Precheck result:** fix every check marked `not ready` in the brief before asking for go-ahead.
4. **After result:** record it with:
   `run verify record --task "<task>" --tier <n> --verdict pass|fail|blocked --note "<one line>"`
5. **Report** with `return`. Quote the verifier's lines in the Verified section. On `FAIL` or `BLOCKED`, lead with that decision first.

If the user later sends back work the verifier passed, record it with:
`run verify sent-back --task "<task>" [--check-gap] --note "<what was wrong>"`. Use `--check-gap` when the brief's checks should have caught it. The parallel-implementation gate counts these.
