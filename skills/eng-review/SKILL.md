---
name: eng-review
description: Daily spaced review, five minutes at most, of facts from maps, decisions and missed predictions. Use when the user says "review", "quiz me", "what's due", "daily review", or at the start of a working day when the status line reports cards due.
---

# Review

`~/.agents/skills/eng/run status`. If `spaced_review` is OFF, say so in one line and stop.

1. `run learn due` returns at most five cards.
2. Ask one question at a time. He answers in a line. Show the stored answer and its source.
3. Grade it with him: `run learn grade --id <id> --result good|again`. A card he finds pointless: `--result retire`.
4. Stop after five cards or five minutes, whichever comes first. Do not add cards during the session.

If he says "not now": `run learn skip --mode spaced_review --why "<his words>"` and stop.
