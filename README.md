# eng

A platform-agnostic kit for delegating engineering work to coding agents, tracking workstreams, and measuring friction.
It runs with Python 3.10+ using only the standard library.

```mermaid
flowchart LR
  init[bin/eng init] --> cfg[settings.json + vault + agent links]
  subgraph adapters[Runtime adapters]
    bb[adapters/bb: BB SQLite + CLI]
    tmpl[adapters/TEMPLATE: JSON contract + Inbox routing]
  end
  adapters --> base[eng/adapters/base.py: 5 dataclasses]
  base --> core[journal, metrics, retro, track, todo]
  skills[17 Agent Skills] --> core
  check[hooks/pre-commit + bin/eng check] --> repo[(Public repo)]
```

## What is included

- `skills/`: 17 skills in the Agent Skills format:
  - **Engineering loop (14):** `eng`, `arena` (opt-in parallel bake-offs), `brief`, `challenge` (single challenger and 3-model Council), `journal`, `map`, `quiz`, `ready`, `reframe`, `retro`, `return`, `sharpen`, `shepherd`, `verify`.
  - **Orchestration (2):** `chief-of-staff` (top-level peer router) and `domain-lead` (Layer 0 workstream lead with 3-layer delegation cap).
  - **Work tracking (1):** `work-tracker` (paired with `bin/eng track` and optional `bin/eng todo`).
- `eng/`: Python standard-library CLI (`init`, `track`, `todo`, `journal`, `retro`, `metrics`, `verify`, `budget`, `gates`, `learn`, `research`, `show`, `install`, `doctor`, `check`).
- `adapters/bb/`: Read-only BB event-log and CLI adapter plus `Runtime.md`.
- `adapters/TEMPLATE/`: Reference `LogAdapter` implementation (`adapter.py`), non-BB Vault `## Inbox` routing guide (`Runtime.md`), and authoring docs (`README.md`).
- `templates/`: Note and prompt templates for briefs, maps, returns, challengers, verifiers, journals, retros, proposals, and project adapters.
- `config.json`: Learning toggles, reading budgets, gate conditions, research settings, and disabled-by-default `todo` config.
- `hooks/pre-commit`: Confidentiality guard that blocks commits containing private terms or IDs.

## Quick start

Requirements: Python 3.10+ and Git.
Run the idempotent initializer to create private settings, starter vault files, and cross-agent skill links:

```sh
./bin/eng init --runtime bb --agents claude-code,codex,pi --non-interactive
```

For non-BB setups (direct Claude Code, Codex, or Pi CLI usage), select the `generic` runtime:

```sh
./bin/eng init --runtime generic --agents claude-code,codex,pi --non-interactive
```

What `bin/eng init` creates without overwriting existing files:
- `~/.config/eng/settings.json` and `~/.config/eng/forbidden-terms.txt` (override with `ENG_SETTINGS` or `--settings`).
- Starter vault contract in `~/Notes` (override with `--vault`): `Work/Chief of Staff.md`, `Work/Domains/`, `Work/Streams/Active/`, `Work/Untracked.md`, `Engineering/Adapters/Sources.md`, and `Engineering/Adapters/Runtime.md`.
- All 17 skills installed in `~/.agents/skills` with an executable runner `~/.agents/skills/eng/run`.
- Starter `~/.agents/AGENTS.md` linked to `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, and `~/.pi/agent/AGENTS.md` (when missing).
- Skill links in `~/.claude/skills`, `~/.codex/skills`, and `~/.pi/agent/skills` for the agents you selected.

Install the pre-commit confidentiality hook and verify setup:

```sh
cp -i hooks/pre-commit .git/hooks/pre-commit
./bin/eng doctor
```

Add this snippet to your global agent instructions (`~/.agents/AGENTS.md` or equivalent):

```markdown
## Engineering loop

Before changing code, configuration, or data, load the eng skill.
For a system walkthrough, use map. Report results with return.
```

## Runtime adapters and non-BB orchestration

Core modules (`eng/journal.py`, `eng/metrics.py`, `eng/retro.py`, `eng/track.py`) depend only on `eng/adapters/base.py`.
They never import a runtime database directly.

- **BB (`"runtime": "bb"`):** Reads `bb_db` read-only through `adapters/bb/adapter.py` and uses live session routing described in `adapters/bb/Runtime.md`.
- **Generic (`"runtime": "generic"`):** Runs with zero external runtime dependencies. Chief of Staff routes tasks to `## Inbox` inside `Work/Domains/<Domain>.md`, and Domain Leads delegate ephemeral workers through native subagents.
- **Custom adapters:** Copy `adapters/TEMPLATE/`, implement `LogAdapter`, and set `"runtime": "your_module:from_settings"` in `settings.json`.

## Tracking and optional to-do refresh

- Run `./bin/eng track` to file streams by status, parse both bulleted and numbered `## Open decisions` in `Work/Domains/*.md`, and render `Work/Now.md`.
- Run `./bin/eng track --no-write --json` for read-only JSON output.
- Optional chat-agent tracking stays off unless you configure `"chat_agent": {"name": "...", "note": "..."}` in `settings.json`.
- Optional `./bin/eng todo` is disabled by default (`config.json` sets `"todo.enabled": false`) and exits `0` as a no-op. Enable it in private `settings.json` with `"todo": {"enabled": true, "model": "<model>", "pr_hosts": [...]}`.

## Common commands

```sh
./bin/eng status
./bin/eng track --no-write --json
./bin/eng check
./bin/eng budget brief <note>
python3 -m unittest discover -s tests -v
```

## Enforced rules

- **Reading budgets:** `bin/eng budget` counts note words against `config.json` before showing output to the user.
- **Structural verifier isolation:** `bin/eng verify prompt` keeps only goal, tier, assumptions, and checks (including nested subheadings) plus the diff.
- **Fail-closed confidentiality:** `bin/eng check` refuses to pass if `forbidden-terms.txt` is missing or empty.
- **Fit before rank:** `bin/eng research rank` requires explicit fit selection before logging at most three items.

Sources adapted are listed in `docs/ATTRIBUTION.md`.
