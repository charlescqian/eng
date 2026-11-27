---
name: eng-map
description: Map an area of code or a system before working in it. Use when the user is about to change, review or plan work in code they have not touched recently, or says "catch me up", "how does this work", "walk me through", "explain this PR", "explain this stack", "I don't understand", "what is this", "onboard me". Returns one diagram, five to ten load-bearing facts with file references, a glossary and open questions, saved to the vault and reused next time.
---

# Map

`~/.agents/skills/eng/run status`, then `run where` for the `maps` folder. If `maps` is OFF, answer the question normally.

1. **Reuse.** Look in the maps folder for this area. If a map exists, check the commit in its frontmatter against the files it cites, refresh only what moved, and show it.
2. **Predict** (only if `predict_then_reveal` is on). Before showing anything, ask one to three questions the map will settle, each with a confidence from 0 to 100. Log each: `run learn predict --domain <area> --claim "<his answer>" --confidence <n>`. One short message, no lecture.
3. **Read.** Read-only. If the area spans several components, send up to three explorers in parallel, each with one narrow question, each told to return facts as `path:line` plus the quoted line. Merge their answers yourself.
4. **Keep only what is proven.** A load-bearing fact needs a quoted line that you or an explorer actually read. Anything else goes under open questions.
5. **Draw.** Write `<maps>/<area>.json`:
   `{"title": "...", "nodes": [{"id": "a", "label": "...", "group": "<owner or boundary>", "detail": "...", "ref": "path:line"}], "edges": [{"from": "a", "to": "b", "label": "..."}]}`
   Then `run show <maps>/<area>.json`. It prints a Mermaid block and writes an interactive page beside the JSON.
6. **Save** `<maps>/<Area>.md` from `templates/map.md`: the Mermaid block, at most ten facts, at most eight glossary terms, at most five open questions.
7. **Show.** In a bb thread, put the page's HTML in an `inline-vis` fenced block. Elsewhere, link the file. Then the facts, glossary and open questions. Nothing else.
8. **Score** each prediction: `run learn score --id <id> --correct yes|no --truth "<what is true>"`. For each miss and for the two facts a change is most likely to break, add a review card: `run learn card --question "..." --answer "..." --source "<Area> map"`.

The map replaces "catch me up". `run budget map <note>` must say ok before you show it.
