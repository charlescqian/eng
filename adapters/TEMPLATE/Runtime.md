# Runtime Adapter: Generic (Non-BB)

Use this runtime when you run coding agents directly in a terminal, IDE, or CLI (such as Claude Code, Codex, or Pi) without BB.

## Cross-domain routing via Vault `## Inbox`

Without persistent cross-thread messaging, the notes vault carries handoffs between Chief of Staff and Domain Leads:

1. **Chief of Staff routes a task:** Append one dated bullet to the `## Inbox` section of `Work/Domains/<Domain>.md`:
   `- YYYY-MM-DD [from Chief of Staff]: <exact user request>`
2. **Tell the user:** Reply in one line naming `Work/Domains/<Domain>.md` so the user can open or resume a session for that domain.
3. **Domain Lead starts a turn:** Read `## Inbox` in `Work/Domains/<Domain>.md` first. Process each item, move active work into `## Current state` or `## Active sub-streams`, and remove handled inbox items.

## Spawning ephemeral workers

Use your agent harness native subagent or task-delegation mechanism for Layer 2 task workers, challengers, and verifiers:

- Pass the approved brief (or the prompt from `bin/eng verify prompt` / `bin/eng verify challenge`) unchanged.
- Keep Layer 2 workers scoped to one concrete task and require `return` output.
- Use a separate model family for `challenge` and `verify` when available in your harness.
- If your harness cannot spawn subagents, open a fresh terminal session with no shared conversation history for verification.

## Council and arena seats

Configure 3 distinct frontier model families in your local `Engineering/Adapters/Runtime.md` for 3-model Council `challenge` passes and opt-in `arena` bake-offs:

| Seat | Model family | Model ID and reasoning level | Context cap / notes |
|---|---|---|---|
| Seat 1 | `<family-a>` | `<provider/model-a>` (`<max-reasoning>`) | Read-only `< 200` words for Council; isolated worktree for `arena` |
| Seat 2 | `<family-b>` | `<provider/model-b>` (`<max-reasoning>`) | Set any context or compaction cap here |
| Seat 3 | `<family-c>` | `<provider/model-c>` (`<max-reasoning>`) | Degrade to N-1 on failure or quota cap; never duplicate a family |

## Tracking and dashboards

Run `~/.agents/skills/eng/run track` (or `bin/eng track`) to rebuild `Work/Now.md` from `Work/Domains/*.md` and `Work/Streams/Active/*.md`.
With `"runtime": "generic"`, the tracker skips live thread polling and renders the full vault dashboard cleanly.

## Event-log telemetry (optional)

By default, `"runtime": "generic"` uses a no-op event log.
To enable automated `journal` and `retro` metrics from your agent transcripts, implement a `LogAdapter` using `adapters/TEMPLATE/adapter.py` and point `settings.json` at it.

## Visuals

Save interactive HTML maps to `Engineering/Visuals/` or `Engineering/Maps/` and link the file path in Markdown.
