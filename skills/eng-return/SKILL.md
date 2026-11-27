---
name: eng-return
description: Report results in the standard return format. Use whenever finishing or reporting on delegated work, a subtask, an investigation, a review, an experiment or an eval run, and whenever a child thread or subagent reports back to its parent. Leads with the decision needed, then what changed, the difference from baseline, cost, what was verified with the command and output, what was inferred, and what was not checked.
---

# Return format

Use `templates/return.md` exactly, in this order. Under 150 words before the visual: save the draft and run `~/.agents/skills/eng/run budget return <file>`; cut until it says ok.

1. **Decision needed** comes first. If none, say "none, this is done".
2. **What changed** in one or two lines, with a link to the diff.
3. **Against the baseline:** the number or behaviour before, and now.
4. **Cost.**
5. **Verified:** each line is a command and the decisive line of its output. For tier 2 and above these lines come from the verifier (`eng-verify`), not from whoever made the change. If you wrote the change and nobody else ran the checks, put your runs under Inferred and say so.
6. **Inferred:** believed, not run.
7. **Not checked.** Never leave this empty by omission; write "nothing known" only if you looked.

One visual: a diagram, a chart or a small table. Logs, long tables and reasoning go in a file, linked.

Never hand him a check you could have run yourself.

For an agent that cannot load skills, paste `templates/chat-agent-ask.md` into the request.
