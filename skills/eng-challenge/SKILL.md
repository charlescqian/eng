---
name: eng-challenge
description: A separate agent attacks the premise of a plan before any code is written and proposes the simplest alternative. Use for tier 2 and tier 3 briefs, and when the user says "is this the right approach", "this seems fragile", "this feels heavy handed", "is there a simpler way", "poke holes in this", or hesitates over a design.
---

# Challenge

1. Build the prompt with `~/.agents/skills/eng/run verify challenge --brief <brief.md>`. It passes only the goal and assumptions and omits the plan, because a challenger who reads the argument tends to accept it.
2. Send that prompt, unchanged, to a separate agent (a fresh subagent or child thread, on a different model family where available). For high-stakes plans or post-build adversarial audits (outward dashboards, deprecation inventories, bulk deletions), use a cross-family frontier model at maximum reasoning effort from your harness. It reads code and primary sources; it changes nothing.
3. Return its answer in four lines: the premise it doubts and why, the simplest alternative, what that gives up, and the deciding question. For post-build adversarial audits, group findings into **Must fix before sharing**, **Caveats to clarify**, and **Confirmed accurate**, checking claims against primary sources (imports, live runtime state, full paginated APIs, and owners).
4. If reading settles the deciding question, answer it now. Otherwise add it as a `guessed` assumption in the brief, or run a spike.

"The premise holds and nothing simpler exists" is a valid result. Report it in one line and move on.
