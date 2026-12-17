---
name: arena
description: Run an explicit parallel multi-model candidate bake-off in isolated worktrees or directories, cross-judge the outputs, pick one clean base, graft the strongest verified parts, and verify.
disable-model-invocation: true
---

# Arena

Run a parallel bake-off across distinct model families when one design or implementation path is genuinely uncertain and worth comparing side by side.
Use this skill only when invoked explicitly.

## 1. Frame

1. Name the exact artifact each candidate must produce (code patch, architecture spec, prompt, or query) and any hard constraints.
2. Write 3–6 gradeable rubric criteria (for example: boundary clarity, deleted complexity, failure modes, test coverage, and 10× coupling risk). Keep the rubric for the judge and picker; do not hand it to the runners.
3. Select 2–3 runners from distinct model families in the cross-family runner pool configured in `Engineering/Adapters/Runtime.md`.
4. Give each runner its own isolated git worktree or temporary directory so candidates never see or overwrite each other.

## 2. Fan out

1. Send all N runners the exact same prompt and shared primary grounding in parallel.
2. Require each runner to return two things:
   - The finished artifact in its isolated workspace.
   - A brief rationale naming the main alternatives it rejected and why.
3. Keep runners isolated with zero cross-talk.
4. If a runner fails, times out, or hits a quota cap, continue with the remaining N-1 candidates. Note the dropout and never duplicate another runner's model family.

## 3. Cross-judge and pick

1. Read every candidate artifact and rationale end-to-end yourself.
2. Optionally run one read-only cross-family judge that scores all candidates against the hidden rubric and checks claims against primary sources.
3. Compare candidate boundaries:
   - If candidates diverge wildly on the problem itself, do not blend them. Stop, name the split, and reframe the task before writing code.
   - Otherwise pick one maintainable base: the candidate with the cleanest boundary and fewest moving parts.

## 4. Graft and verify

1. Port only the 1–2 strongest verified ideas from losing candidates by hand into the chosen base.
2. Keep one coherent mental model. Never average incompatible designs into a hybrid.
3. Discard the unused worktrees or temporary directories after grafting.
4. Run independent `verify` against the final result before shipping.
5. Keep the final shipped PR small, safe, and reversible in line with **Ship incrementally**.
