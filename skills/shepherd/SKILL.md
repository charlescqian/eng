---
name: shepherd
description: Look after the user's open pull request or PR stack until all required CI and automated review checks are green so they do not have to ask. Use automatically after opening or pushing any PR in the `eng` loop, when the user says "trigger CI", "did CI pass", "rebase the stack", "restack", "check my PRs", "any new review comments", "what needs me on my PRs", "babysit this stack", or when a scheduled check asks for it. Does the safe, reversible chores itself and returns one digest of what needs the user.
---

# Stack shepherd

1. Read `<adapters>/<project>.md` (`~/.agents/skills/eng/run where` gives the folder). It lists project commands for CI, automated review gates, and restacking, and marks which commands are safe without asking. If no adapter exists, draft one from `templates/adapter.md` with confirmed commands and ask the user to mark what is safe.
2. For each open change in the stack, inspect: behind its base, CI state, automated review gates (configured in the project adapter), and new human review comments.
3. When called after opening or pushing a PR, wait and poll until all required CI and automated review checks settle instead of returning while checks stay `pending`.
4. Do only safe, reversible work allowed by the adapter: re-run a failed CI job once, fix clear CI or automated-review failures on your own PR branch, or rebase/restack a branch only the user works on. Whenever you make logical code fixes (for CI or automated or human review feedback) or resolve rebase conflicts, run a fresh zero-history `ready` pass against the full final diff (`<base>...HEAD`) before pushing or handing back for human review. Never rely only on an automated reviewer's incremental patch check. Never merge, never force-push a shared branch, and never reply to a person without explicit approval.
5. Report once (when all required checks are green, or when blocked on the user), as one table with nothing above it:

| Change | State | What I did | Needs you |
|---|---|---|---|

Put rows that need nothing from the user last. If the same chore repeats twice, state it in one line so the retro turns repeats into a script.
