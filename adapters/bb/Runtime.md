# Runtime Adapter: BB

This file defines runtime commands for the BB agentic IDE.
Keep machine-specific model names, project IDs, and private paths in your local copy under `Engineering/Adapters/Runtime.md`.

## Event log

- **Adapter:** `runtime: "bb"` in `settings.json`
- **Database:** `bb_db` in `settings.json` (for example `~/.bb/bb.db`), opened read-only
- **Link format:** `@thread:<thread_id>` and `@thread:<thread_id>#msg=<seq>`

## Orchestration commands

| Operation | Command |
|---|---|
| List sections | `bb thread section list --json` |
| Create a domain section | `bb thread section create "<Name>" --json` |
| Order sidebar sections | `bb thread-list prefs set manualSectionOrder <ids...>` |
| Spawn a top-level Domain Lead | `bb thread spawn --project <vault_project> --section <sec_id> --provider <provider> --model <model> --reasoning-level <level> --title "<Name> Lead" --prompt-file -` |
| Spawn a child L1/L2 worker | `bb thread spawn --project <project_id> --parent-self --parent-notifications stuck --provider <provider> --model <model> --reasoning-level <level> --title "<Title>" --prompt-file -` |
| Attach a short-lived verifier or challenger | `bb thread spawn --project <project_id> --lifecycle-owner-thread <task_thread_id> --provider <provider> --model <cross_family_model> --reasoning-level <max_level> --title "<Title>" --prompt-file -` |
| Route a task to a Domain Lead | `bb thread tell <lead_session> --message-file -` |
| Report results to a parent thread | `bb thread tell <parent_thread> --message-file -` |
| Inspect thread history | `bb thread history <thread_id>` |
| Inspect thread output | `bb thread output <thread_id>` |
| List live threads | `bb thread list --json` |
| Set a compaction limit (optional plugin) | Add your compaction-limit command to your local copy of this file |

## Visuals

In a BB thread, render interactive HTML maps inside an `inline-vis` fenced block.

## Policy file

Record your preferred models, reasoning levels, and compaction tiers in your workspace policy file (such as `AGENTS.md` or `Work/Chief of Staff.md`).
