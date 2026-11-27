---
name: eng-verify
description: Independent verification by an agent that did not write the change. Use for tier 2 and tier 3 work, twice. Before implementation, to confirm the brief's checks can be run and would catch a wrong result. After implementation, to run them and report pass or fail with output. Also use when the user asks "has anyone else checked this", "verify this independently", "is this really done", or before reporting tier 2+ work as verified.
---

# Verify

The verifier is a separate agent: a fresh subagent or child thread, on a different model where one is available. It is never the implementer, and never a fork of the implementer's thread, because a fork carries the implementer's reasoning with it.

1. **Build its prompt with the script.** Do not write it by hand and do not add context.
   - Before implementation: `~/.agents/skills/eng/run verify prompt --brief <brief.md> --phase precheck --repo <path>`
   - After: `~/.agents/skills/eng/run verify prompt --brief <brief.md> --phase after --repo <path> --base <ref the work started from>`
   The script passes on the brief's goal, tier, assumptions and checks, plus the diff. It leaves out the plan and anything the implementer wrote about its own work.
2. **Send that prompt, unchanged, to the separate agent.** It may read and run; it may not edit.
3. **Precheck result:** fix every check marked `not ready` in the brief before asking for the go-ahead.
4. **After result:** record it.
   `run verify record --task "<task>" --tier <n> --verdict pass|fail|blocked --note "<one line>"`
5. **Report** with `eng-return`. The Verified section is the verifier's lines, quoted. On `FAIL` or `BLOCKED`, that is the decision he needs to see first.

If he later sends back work the verifier passed, record it:
`run verify sent-back --task "<task>" [--check-gap] --note "<what was wrong>"`. Use `--check-gap` when the brief's checks should have caught it. The gate for parallel implementation counts these.
