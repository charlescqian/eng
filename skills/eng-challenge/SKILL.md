---
name: eng-challenge
description: A separate agent attacks the premise of a plan before any code is written and proposes the simplest alternative. Use for tier 2 and tier 3 briefs, and when the user says "is this the right approach", "this seems fragile", "this feels heavy handed", "is there a simpler way", "poke holes in this", or hesitates over a design.
---

# Challenge

1. Build the prompt with the script: `~/.agents/skills/eng/run verify challenge --brief <brief.md>`. It passes on the brief's goal and assumptions and leaves out the plan, because a challenger who reads the argument tends to accept it.
2. Send that prompt, unchanged, to a separate agent (a fresh subagent or child thread, on a different model where one is available). It reads the code; it changes nothing.
3. Bring back its answer in four lines: the premise it doubts and why, the simplest alternative, what that gives up, the deciding question.
4. If the deciding question can be answered by reading, answer it now. If not, it becomes a `guessed` assumption in the brief, or a spike.

"The premise holds and nothing simpler exists" is a valid result. Report it in one line and move on.
