---
name: sharpen
description: Deepen a task before planning or execution by checking what work could disappear, the rawest primary material, exact methods, and an external proof check, then hand back a rewritten prompt. Read-only; never executes the task.
disable-model-invocation: true
---

# Sharpen

Make the task deeper, not bigger, then hand back a rewritten prompt.
Read-only: inspect primary files if needed, but do not execute the task or change project files.

Answer four checks before rewriting:

1. **Top-practitioner cut:** State what a top practitioner would do or eliminate here that the user did not ask for. For performance, cost, or architecture tasks, ask what work can disappear and state any defensible bound labeled `measured`, `estimated`, `proved in a model`, or `unknown`.
2. **Rawest material:** Name the rawest primary material to start from instead of pre-digested summaries.
3. **Methods and tools:** Name the specific methods, measurements, or tools to use.
4. **External proof:** Name the external check—other than the user or agent—that proves the result is right.

Then rewrite the prompt to ask for exactly that:
- Flag which empirical fork needs a cheap probe or prototype first.
- Leave product and preference choices to the user.
- Keep execution aligned with `eng-brief` and **Ship incrementally**: widen the question, keep the shipped step small and reversible.

Output only the four short check answers and the rewritten prompt.
