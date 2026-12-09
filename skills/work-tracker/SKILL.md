---
name: work-tracker
description: Track ongoing work across domains, workstreams, and agent sessions in the user's notes vault. Use when asked what am I working on, where did I leave off, what needs me, what is open, to checkpoint or save the state of a session, to file a session under a workstream, to close or drop a workstream, to triage sessions, to update the work tracker, or about the optional to-do list.
---

# Work tracker

The unit of tracking is a **workstream** grouped under a **domain**, not an individual chat session.
Each domain and stream has one note in the vault, and session IDs attach to it.
The `eng track` command inventories sessions (when a live runtime adapter is active) and renders `Work/Now.md`; you supply judgement on current state, domain/stream grouping, and next actions.

## Files

Vault path comes from `~/.agents/skills/eng/run where` (override with `ENG_VAULT` or `--vault`).

| File | Written by | Holds |
| --- | --- | --- |
| `Work/Now.md` | `eng track` only | Dashboard: Top 3 decisions, needs you, domains, active streams grouped by domain, waiting, stale, optional chat agent, unfiled sessions, parked, recently closed, problems |
| `Work/Chief of Staff.md` | Chief of Staff | Top-level CoS session ID (`lead_session` or `cos_thread`), domain registry, standing rules, `## Inbox` |
| `Work/Domains/<name>.md` | Domain Leads | Domain note (`domain`, `status`, `lead_session` / `lead_thread` / `chief_thread`, `## Inbox`, `## Open decisions`) |
| `Work/Streams/Active/<name>.md` | you | Open workstream: `active`, `waiting`, or `parked` |
| `Work/Streams/Past/<YYYY-MM>/<name>.md` | you; `eng track` moves it there | Closed workstream under the month it closed |
| `Work/Streams/Past/<YYYY-MM>/<name> (<YYYY-MM>).md` | `eng track` only | Earlier-month part of a multi-month closed stream |
| `Work/Untracked.md` | you | One-off session IDs to keep out of the unfiled list |
| `Work/<ChatAgent>.md` (optional) | you | Delegated chat-agent asks, shown only when `chat_agent` is configured in `settings.json` |
| `Work/Todo.md` (optional) | user and `eng todo` | Action list and "Done today" record (disabled by default; enable via `todo.enabled: true` in `settings.json`) |
| `Work/Done/<YYYY-MM>.md` (optional) | `eng todo` only | Archived daily completed records |

## Folders

`eng track` files every stream note by `status` on each write.
`active`, `waiting`, and `parked` go to `Streams/Active`; `done` goes to `Streams/Past/<month of updated>`.
Do not move stream notes manually: set `status` and run `eng track`.
Do not edit notes carrying `part_of` in frontmatter; edit the main stream note instead.

## Stream note

```markdown
---
domain: backend
status: active
next: "One concrete action that can start without rereading the session"
waiting_on: ""
updated: 2026-12-09
---

## Goal
## State
## Threads
## Links
## Log
```

- `domain` matches a `domain:` slug in `Work/Domains/*.md`.
- `status` is `active`, `waiting`, `parked`, or `done`. `waiting` needs `waiting_on`; `active` needs `next`.
- Keep frontmatter values single-line with no trailing comments. Double-quote `next` and `waiting_on`.
- `updated` is the date work last moved (`YYYY-MM-DD`), not the date of a no-op edit.
- **Goal**: one or two lines defining done.
- **State**: current truth, rewritten at each checkpoint with date and source.
- **Threads**: one line per session ID (backticked), provider, date (`YYYY-MM-DD`), and purpose.
- **Links**: PRs, plans, artifacts, and chat links.
- **Log**: one dated line per checkpoint, newest last.

## Commands

```sh
~/.agents/skills/eng/run track
~/.agents/skills/eng/run track --no-write --json
~/.agents/skills/eng/run track --stdout
```

- `--days N` sets the recency window (default 14).
- `--no-write` and `--stdout` leave `Now.md` and folders untouched.
- `--quiet` suppresses output on success.
- Exit code `2` means the runtime thread list was unavailable and `Now.md` was rendered from vault notes alone.
- An active stream becomes **stale** after 7 days with no thread activity and no `updated` change.

### Optional to-do refresh

If enabled in `settings.json` (`"todo": {"enabled": true, "model": "..."}`), run:

```sh
~/.agents/skills/eng/run todo
```

When disabled (the default), `run todo` exits `0` without touching the vault.
It reads `Work/Domains/*.md` open decisions, active streams, runtime thread statuses, and configured PR hosts under file lock (`Work/.todo.lock`). Never edit `Work/Todo.md` directly from an agent; update domain or stream notes instead.

## Operations

### Status: "what am I working on", "where did I leave off", "what needs me"
1. Run `~/.agents/skills/eng/run track` (or `--no-write` if read-only).
2. Read `Work/Now.md`, `Work/Domains/*.md`, and any relevant stream note.
3. Answer with Top decisions and what needs the user first, then active streams with next actions and checkpoint dates.

### Checkpoint: "checkpoint", "save where we are"
1. Identify the session ID (from `$BB_THREAD_ID` on BB, or by topic on other runtimes).
2. Find the matching stream in `Work/Streams/` (skip `part_of` parts), or create one in `Work/Streams/Active/` with a valid `domain:` slug.
3. Rewrite State lines this session owns, set `next`, `status`, `waiting_on`, `updated`, add the session under Threads, and append one Log line.
4. Run `~/.agents/skills/eng/run track`.
5. Reply with the stream name and its new next action.

### Close: "X is done", "drop X"
1. Set `status: done`, empty `next` and `waiting_on`, and set `updated` to today (or `status: parked` to pause).
2. Append a Log line with the reason.
3. Run `~/.agents/skills/eng/run track` to archive it under `Streams/Past/<YYYY-MM>`.

### Triage: "triage my threads", "update my work tracker"
1. Run `~/.agents/skills/eng/run track --no-write --json` and read `unfiled`, `needs_you`, and `problems`.
2. Inspect each unfiled session using the commands in `Engineering/Adapters/Runtime.md`, then file it into a stream, start a new stream, dismiss it in `Untracked.md`, or leave it and report why.
3. Review every stream marked `"stale": true` against live PR/repo evidence from your project adapter before closing.
4. Run `~/.agents/skills/eng/run track` and summarize changes and open decisions.

## Rules

- Record dates and sources for every state claim. Never present an old report as live state.
- Never edit `Work/Now.md` directly; change notes and run `eng track`.
- Never delete a stream note; set `status: done`.
- Put chat channel names in backticks so Obsidian does not treat `#name` as a tag.
- Write replies and notes in ASD-STE100: active voice, short sentences, one idea per sentence.
