---
name: challenge
description: A separate agent or 3-model council attacks the premise of a plan before any code is written, forces layer-up deletion, and proposes the simplest alternative. Use for tier 2 and tier 3 briefs, and when the user says "is this the right approach", "this seems fragile", "this feels heavy handed", "is there a simpler way", "poke holes in this", "council", "bake-off", or hesitates over a design.
---

# Challenge

Build the stripped prompt first with `~/.agents/skills/eng/run verify challenge --brief <brief.md>`.
It passes only the goal and assumptions and omits the plan, because a challenger who reads the argument tends to accept it.
Every challenger reads code and primary sources; it changes nothing.

## Choose the mode

- **Single Challenger (default for routine single-PR Tier 2 briefs):** Send the prompt unchanged to one separate agent on a different model family. Use maximum reasoning effort for high-stakes plans or post-build adversarial audits.
- **3-Model Council Mode (automatic on Tier 3 briefs and architectural or multi-PR Tier 2 briefs, or on demand via "council" or "bake-off"):** Fan the prompt out across 3 distinct frontier model families configured in `Engineering/Adapters/Runtime.md`.

## Single Challenger protocol

1. Send the exact prompt from `run verify challenge --brief <brief.md>` to one fresh, isolated cross-family session.
2. Return its answer in four lines: the premise it doubts and why, the layer-up deletion or simpler alternative, what that gives up plus the 10× coupling risk, and the deciding question.
3. For post-build adversarial audits (outward dashboards, deprecation inventories, bulk deletions), group findings into **Must fix before sharing**, **Caveats to clarify**, and **Confirmed accurate**. Check every claim against primary sources (imports, live runtime state, full paginated APIs, and owners).
4. If reading settles the deciding question, answer it now. Otherwise add it as a `guessed` assumption in the brief, or run a spike.

## 3-Model Council protocol

1. **Parallel fan-out:** Send the exact stripped prompt in parallel to the 3 configured council seats (3 distinct frontier model families from `Engineering/Adapters/Runtime.md`). Run each seat in an isolated ephemeral session: read-only, zero cross-talk, under 200 words each.
2. **Graceful degradation:** If a seat fails, times out, or hits a quota cap, continue with N-1 seats. Note the dropout in the verdict and never duplicate another seat's model family to fill the gap.
3. **Verify before synthesis:** Before summarizing, check every cited `file:line`, symbol, or primary source yourself. Drop any claim that the code or primary source does not support.
4. **Council Verdict (`<= 200` words):** Synthesize all verified findings into one compact verdict with four parts:
   - **Consensus:** Where 2–3 seats converge on a false premise, simpler alternative, or coupling risk.
   - **Strongest Layer-Up Deletion / Graft:** Any verified single-seat insight worth adopting (a layer, flag, dependency, or step to delete outright).
   - **Divergence & Deciding Question:** Never average conflicting designs. State the split clearly and name the one observation or spike that settles it.
   - **Ship incrementally guard:** Keep the shipped increment minimal and reversible without locking out the 10× path.
5. Fold accepted findings into the brief and record any unresolved deciding question as a `guessed` assumption.

"The premise holds and nothing simpler exists" is a valid result. Report it in one line and move on.
