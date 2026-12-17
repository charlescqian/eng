# Attribution

No text or code was copied from the sources below. These are the ideas adapted and where each one lives here.

## pstack, by Lauren Tan (MIT)

https://github.com/cursor/plugins/tree/main/pstack

| Idea in pstack | Where it is used here |
|---|---|
| `correct`: fix each class of mistake at the highest level that works; prose rules come last because nothing fails when an agent skips them | `skills/retro` step 3, `templates/proposal.md` (`level`) |
| Shipping playbook: only a verdict from an agent that did not write the code counts | `skills/verify`, `eng/verify.py` |
| `interrogate`: "no findings" is a valid result; report, do not fix | `templates/verifier-after.md`, `templates/challenger.md` |
| Reply rules: give each claim its evidence or a label (measured, inferred, guess); never hand the human a check you could run | `templates/return.md`, `skills/return` |
| `swarm`: every brief stands alone; no raw worker dumps | `skills/map` step 3 |
| `sharpen`: deepen a prompt with practitioner cuts, raw primary material, exact methods, and an external proof check before execution | `skills/sharpen` |
| `reframe`: map fuzzy problem descriptions to expert vocabulary, verified references, and neighboring-field analogies | `skills/reframe` |
| `arena`: run parallel candidates across distinct model families in isolated workspaces, cross-judge against a hidden rubric, pick one clean base, and graft verified ideas without averaging divergence | `skills/arena`, `skills/challenge` (3-model Council) |
| `principle-subtract-before-you-add`: look for layers, flags, dependencies, or steps to delete one layer up before adding code | `templates/challenger.md`, `skills/challenge` |

Not adopted: pstack's position that the best spec is code and planning skills are unnecessary. The brief here stays, sized to the tier, because the measured problem is questions arriving after implementation has started.

MIT License. Copyright (c) 2026 Lauren Tan.

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions: The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

## Other sources

| Source | Idea | Where |
|---|---|---|
| Prithvi Rajasekaran, "Harness design for long-running application development" (Anthropic, 2026) | Generator and evaluator agree what done means before code is written; an evaluator is worth its cost only beyond what a model does reliably alone | Verifier precheck phase; verification required from tier 2 only |
| Ryan Lopopolo, "Harness engineering" (OpenAI, 2026) | Human attention is the scarce resource; when documentation falls short, promote the rule into code | Reading budgets in `config.json`; proposal levels |
| Simon Willison, "Agentic Engineering Patterns" | Walkthroughs built from quoted lines, not paraphrase; interactive explanations against cognitive debt | Map facts carry a quoted line; `eng show` pages |
| Mitchell Hashimoto, "My AI Adoption Journey" (2026) | Engineer each agent mistake out of the harness | Weekly retro |
| Jesse Vincent, Superpowers (MIT) | Skills that trigger by description | Skill descriptions. Its session-start hook that injects a bootstrap skill was considered and not adopted: it adds text to every session |
