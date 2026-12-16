---
name: reframe
description: Name a fuzzy problem with expert vocabulary, verified references, and neighboring-field analogies before mapping or drafting a brief. Read-only; never executes the task.
disable-model-invocation: true
---

# Reframe

Name a fuzzy problem with expert vocabulary and neighboring-field analogies before `eng-map` or `eng-brief`.
Read-only: inspect files to ground your analysis, but do not execute the task or change project files.

1. **Start from primary material:** Read the user's actual files, code, and words—never a summary.
2. **Disambiguate first:** If the description fits 2–3 distinct problems, list each with its one-term name and the observable sign that separates them. Pick the likeliest one and state why.
3. **Ranked expert terms (8–12):** For each term, give:
   - A plain one-sentence meaning.
   - Which part of the user's description it names.
   - One verified real project, paper, or system with a checked link (cut any citation you cannot verify).
   - What the term lets the user ask an agent for.
4. **Neighboring fields (2–3):** Name 2–3 fields that solved the same problem shape. For each, state what carries over, where the analogy breaks, and which terms return.
5. **Key omission:** Name one important factor the user left out.
6. **Rewritten description:** Rewrite the user's problem statement using the new terms so they can feed it straight into `eng-map` or `eng-brief`.
