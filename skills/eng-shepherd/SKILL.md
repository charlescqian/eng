---
name: eng-shepherd
description: Look after the user's open pull request stack so they do not have to ask. Use when the user says "trigger CI", "did CI pass", "rebase the stack", "restack", "check my PRs", "any new review comments", "what needs me on my PRs", "babysit this stack", or when a scheduled check asks for it. Does the safe, reversible chores itself and returns one digest of what needs the user.
---

# Stack shepherd

1. Read `<adapters>/<project>.md` (`~/.agents/skills/eng/run where` gives the folder). It lists this project's commands and which are safe to run without asking. If there is no adapter, write one from `templates/adapter.md` with the commands you can confirm, and ask him to mark what is safe.
2. For each open change in the stack, find out: behind its base, CI state, new review comments.
3. Do only what the adapter marks safe: re-run a failed CI job once, rebase or restack a branch that only he works on. Never merge, never force-push a shared branch, never reply to a person.
4. Report once, as a table, nothing above it:

| Change | State | What I did | Needs you |
|---|---|---|---|

Rows that need nothing from him go last. If the same chore came up twice, say so in one line: the retro turns repeats into a script.
