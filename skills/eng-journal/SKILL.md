---
name: eng-journal
description: Write the daily work journal from every agent's activity, and the weekly and monthly summaries. Use when the user says "daily journal", "end of day", "daily check-in", "what did I do today", "weekly summary", "monthly summary", when an end-of-day automation asks for it, or when the status line reports a missed journal day.
---

# Journal

The journal records past progress for performance reviews. The work tracker covers ongoing work: take its stream names for grouping, and write what happened that day, not a stream's standing state.

1. `~/.agents/skills/eng/run journal collect --day <YYYY-MM-DD>` returns the day's threads from every agent: each exchange (what he asked, how the agent answered, a link to it), files changed, the last reply. It also names the sources to read and any agent he used recently that has no thread that day.
2. Read `<adapters>/Sources.md` (`run where` gives the folder) for the tracker's streams and the chat-agent channel. Read that channel for the day, including the replies under each request.
3. Write the body to a scratch file from `templates/journal.md`, at most 250 words. Every item ends with one link copied from `collect`, or a URL for a chat-agent message or a change. Evidence, not adjectives. If an excerpt stops before the result, `run journal exchange --link <link>` prints that exchange in full. A thread no stream lists goes under "Not in a stream". Drop a heading that has no items. The first line names any quiet agent and any source you could not read.
   `run journal write --day <YYYY-MM-DD> --body <file>` places the section in the daily note, keeps everything he wrote, and refuses a body over budget.
4. `run journal stamp --day <YYYY-MM-DD> --sources <the names from collect that you read>`. It refuses when the note has no generated section. An unstamped working day shows as missed in every later `status`.
5. **Missed days.** If `run status` reports missed days, repeat steps 1 to 4 for each, oldest first.
6. **Summaries.** On the last working day of the week, write `Weekly/<YYYY>-W<nn>.md` from that week's daily notes: five lines of outcomes and one table of streams with their state. On the last working day of the month, `Monthly/<YYYY-MM>.md` from the weekly notes. Summaries cite daily notes and add nothing new.
