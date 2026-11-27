# eng

A personal environment for delegating engineering work to agents and understanding what comes back.

```mermaid
flowchart LR
  ask[Task] --> tier{Tier}
  tier -->|0| ret[Return format]
  tier -->|1| brief[Brief] --> go((Go-ahead))
  tier -->|2-3| map[Map when needed] --> brief
  brief -.-> ch[Challenge]
  brief -.-> pre[Verifier precheck]
  go --> impl[Implement] --> ver[Verifier] --> ret
  ret --> log[(BB event log)] --> retro[Weekly retro] --> prop[Proposals]
  prop -->|approved| install[Update skills, scripts, or config] --> ask
```

- `skills/`: ten skills in the Agent Skills format. Agents load installed copies, so nothing here changes behaviour until `bin/eng install --apply` runs.
- `eng/`: the scripts the skills call. Python standard library only.
- `templates/`: brief, map, return format, verifier and challenger prompts, proposal.
- `config.json`: learning toggles (one line each), reading budgets, gate conditions, research ranking parameters.
- `hooks/pre-commit`: the confidentiality check.

## Set up

Use Python 3.10 or newer and Git. Set up BB for event collection, journaling, and retros.
Choose a local notes directory outside this checkout.

Create `~/.config/eng/settings.json` using these example values.
Edit `vault` and `bb_db` to point at your notes and BB database.
The `ENG_SETTINGS` environment variable can select a different settings file.

```json
{
  "vault": "~/Notes",
  "bb_db": "~/.bb/bb.db",
  "skills_dir": "~/.agents/skills",
  "extra_skill_dirs": ["~/.claude/skills", "~/.pi/agent/skills"],
  "forbidden_terms": "~/.config/eng/forbidden-terms.txt",
  "scratch_paths": ["/Notes/"]
}
```

Create the notes directory if needed.
Create the forbidden-terms file with at least one term, such as a hostname or name you want the check to catch.
Use one term per line, with `re:` for a regular expression.
Keep the lists and settings outside the repo.

From the checkout, run:

```sh
bin/eng install
bin/eng install --apply
cp -i hooks/pre-commit .git/hooks/pre-commit
bin/eng doctor
```

The first command previews skill changes. The second installs the skills and writes a runner that points to this checkout.
Rerun the install if you move the checkout or update the skills.
Use the skill discovery directories for the agents you run.

Add this routing snippet to the instructions your agent already loads.
Start a new session to pick it up.

```markdown
## Engineering loop

Before changing code, configuration, or data, load the eng skill.
For a system walkthrough, use eng-map. Report results with eng-return.
```

## Use across projects

Start a task in the project you want to work on. The same installed skills apply across projects.
Write any project-specific PR and CI commands in a private adapter using [the adapter template](templates/adapter.md).
The journal and retro look at the configured BB database across projects.
For optional additional journal inputs, describe them in `Engineering/Adapters/Sources.md` in the notes folder.
If you use BB only, record that there.

- Ask your agent for a **daily journal** to summarize activity in your notes.
- Ask it to **run the weekly retro** to compute metrics, scan public research, and propose improvements. You decide which proposals to apply.
- For scheduled journals in BB, run the `eng-journal` skill from a scheduled agent.
  Include `nobody at the keyboard` in the prompt so the collector can recognize the run.
  [The journal health script](automations/journal-health.sh) is an optional BB script automation.
  Set `VAULT` to your notes path and `MODEL` to a model supported by its configured provider.

Keep notes, transcripts, runtime settings, and adapters in your private local setup.
The pre-commit hook checks staged text and paths. Review the files and Git history you plan to share.

```sh
bin/eng status
bin/eng check
bin/eng budget brief <note>
python3 -m unittest discover -s tests
```

Two rules are enforced by commands, not by prose in a skill:

- Reading budgets. Every note a skill writes is counted against `config.json` before it is shown. A brief is counted above `## Assumptions`: that part is what has to be read before saying go.
- Fit before rank in the research scan. `research rank --wide` prints a wide list, the agent judges which items fit a measured friction, and `research rank --fit <urls> --log --shown <urls>` ranks and logs only those. More than three shown is an error.

Metric definitions are in `eng/metrics.py`. The event-log schema is read in `eng/bb.py` and nowhere else. Sources adapted: `docs/ATTRIBUTION.md`.
