---
name: eng-journal
description: Write the daily work journal from every agent's activity, and the weekly and monthly summaries. Use when the user says "daily journal", "end of day", "daily check-in", "what did I do today", "weekly summary", "monthly summary", when an end-of-day automation asks for it, or when the status line reports a missed journal day.
---

# Journal

The journal records past progress for reviews. The work tracker covers ongoing work: take its domain and stream names for grouping, and write what happened that day rather than standing state.

1. `~/.agents/skills/eng/run journal collect --day <YYYY-MM-DD>` returns the day's sessions from every agent: each exchange (prompt, reply, link), edited files (`files_changed` and `changed_paths`), read-only child workers with output, mapped `domain` and `stream` names (including Domain Lead sessions from `Work/Domains/*.md`), and the last reply. It also lists sources to read and recently used agents that were quiet that day.
2. Read `<adapters>/Sources.md` (`run where` gives the folder) for tracker locations (`Work/Domains/*.md` and `Work/Streams/Active/*.md`) and any optional chat-agent channel. Read configured chat-agent channels for the day, including replies under earlier requests.
3. Write the body to a scratch file from `templates/journal.md`, at most 250 words. End each item with one link copied from `collect`, or a URL for a chat-agent message or change. Use evidence, not adjectives. If an excerpt cuts off before the result, call `run journal exchange --link <link>` for the full exchange. Group threads by `stream` or `domain` from `collect`; put unmapped threads under "Not in a stream". Drop empty headings. Name any quiet agent or unreadable source in the first line.
   `run journal write --day <YYYY-MM-DD> --body <file>` updates only the generated section in the daily note, keeps user text untouched, and refuses a body over budget.
4. Run `run journal stamp --day <YYYY-MM-DD> --sources <source names you read>`. It refuses if the note has no generated section. An unstamped working day shows as missed in `status`.
5. **Missed days.** If `run status` reports missed days, repeat steps 1 to 4 for each day, oldest first.
6. **Summaries.** On the last working day of the week, write `Weekly/<YYYY>-W<nn>.md` from that week's daily notes: five lines of outcomes and one table of streams with their state. On the last working day of the month, write `Monthly/<YYYY-MM>.md` from the weekly notes. Summaries cite daily notes and add nothing new.
