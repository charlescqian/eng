---
name: ready
description: Run a read-only pre-review anti-slop gate and produce a 2-Minute Author's Mechanism Brief before pushing a PR or reviewing an open PR or branch. Use automatically before the first push on non-trivial PRs (>= 30 changed non-test lines, any Tier 2/3 PR, or any diff touching shared specs, manifests, CI/publish pipelines, schemas, migrations, or cross-service contracts), or ad-hoc when the user asks for a PR readiness check, anti-slop check, or 2-minute mechanism brief.
---

# Pre-review anti-slop gate and 2-minute mechanism brief

## Purpose and model

Run this check as a read-only pass on a separate agent.
Use a separate cross-family frontier model at high or maximum reasoning effort.
Follow `Engineering/Adapters/Runtime.md` and the workspace policy file for local spawning and model rules.
Always spawn a brand-new read-only session with zero historical context against the full final diff (`<base>...HEAD`).
Never run this check in the implementer session, in a fork of it, or by reusing an earlier `ready` session.
Read the full final diff (`<base>...HEAD`) plus surrounding repo and zone `AGENTS.md` files.
Edit nothing.

## When to run

- **Automatic inside the Domain Lead or PR loop:** Run on the local `git diff` before the first push. Run after local tests pass, and alongside or after `verify` on Tier 2 and Tier 3 PRs. Apply to every non-trivial PR (`>= 30` changed non-test lines, or any Tier 2 or Tier 3 PR). Also apply to any diff touching shared specs, manifests, CI or publish pipelines, schemas, migrations, or cross-service contracts, even if `< 30` non-test lines changed. Skip only trivial Tier 1 diffs (`< 30` changed non-test lines outside those files, such as typo or single-flag tweaks) to avoid ceremony. Fix objective slop before pushing to avoid double CI and automated-review cycles.
- **Fresh zero-history re-run after fixes or rebases:** Spawn a brand-new zero-history `ready` session against the full final diff (`<base>...HEAD`) after any logical code fix. Run the same fresh pass after automated or human review fixes, or after a conflict-resolving or logic-altering rebase. Complete this re-run before pushing or re-requesting human review. Never reuse an earlier `ready` session or rely only on an automated reviewer's narrow incremental patch check.
- **Standalone (ad-hoc):** Run on any open PR or local branch on demand. Invoke from a Domain Lead, from Chief of Staff (routed to the owning Domain Lead), or from a solo terminal.

## Verify review inputs first

Confirm the exact review target before sizing the change or reviewing code:
- Pin the base or parent ref, head ref, and changed file set.
- Compare committed branch changes against the actual base or parent (`git diff <base>...<head>`), not bare `git diff` on a clean working tree.
- Include staged, unstaged, or untracked files only when the user intends to review uncommitted work.
- If diff inputs are missing, empty, or contradict claimed changes, recover the intended diff or report `Review incomplete` with the missing inputs. Never treat an empty or missing diff as a clean pass.

## Strict 2-Bucket Contract

Sort every finding into exactly one of two buckets.

### Bucket 1 — Objective Slop (auto-fix silently; never ping the user)

Include only unambiguous, objective defects:
- Dead code, unused imports or shims, and type-guaranteed unreachable runtime guards.
- Repo or zone `AGENTS.md` rule violations (file-size caps, prompt-pinning test assertions, prohibited hooks).
- Duplicate, padded, or out-of-scope tests that pin deferred gaps in unchanged code.
- Factual PR description drift against `git diff` (stale filenames, wrong counts, wrong scope claims).
- Broken CLI, shell, code, or prompt examples in modified `SKILL.md`, prompt, or operational doc files. Literally trace or execute each changed example against the real output format to catch quoting, flag, or parsing bugs.

**Loop rule:** The Domain Lead (or implementer) fixes all Bucket 1 items locally -> re-runs tests -> pushes once -> runs `shepherd`. Never interrupt the user for Bucket 1 items.

### Bucket 2 — Judgment Calls (never auto-decide; bubble up to the user)

Include only real engineering or product trade-offs:
- Cost, latency, or scale trade-offs.
- Cross-team blast radius.
- Privacy or data-retention choices.
- Implicit scope or UX decisions made by the implementer.
- Repeatedly patched heuristic, regex, exit-code, or special-case lists across review rounds. Inspect the full underlying command, parser, or exit-code boundary instead of judging the narrow patch alone.

**Mandatory 3-part schema for every Bucket 2 item (no bare questions allowed):**
1. **Choice in diff:** State what the code does now vs. the realistic alternative.
2. **Concrete implications and impact:** State concrete or quantified cost, latency, memory/timeout, blast-radius, or UX impact for each option.
3. **Recommendation:** State one clear pick with a one-sentence reason.

### Shippability and post-merge disruption pass

Run this pass whenever a diff touches shared specs, manifests, CI or publish pipelines, schemas, migrations, or cross-service contracts.
Run it even when production runtime code does not change.

Answer one question: *what breaks, freezes, or degrades the moment this merges to main?*
Trace actual consumers and pipelines for three disruption classes:
- **Release and CI freezes:** Check publish blocks, conformance guards, and downstream checks. Flag merging when it freezes releases, deploys, or required CI for other packages or services without an immediate unblocking follow-up.
- **Deploy and rollout order:** Check live readers, writers, migrations, schemas, and feature flags. Flag merging when it breaks a live caller or relies on an unlanded prerequisite deploy, backfill, or config change.
- **Shared-contract breakage:** Check external consumers of modified specs, manifests, protos, or wire formats. Flag merging when it leaves other packages broken or frozen with only backlog work behind it.

Surface every verified concrete post-merge disruption as a blocking Bucket 2 item using the mandatory 3-part schema.
Judge concrete post-merge disruption only.
Never block a clean, non-disruptive PR solely because another team owns the zone.
Mandatory team sign-off belongs in repository or automated review policies.

## 2-Minute Author's Mechanism Brief

Always produce this brief, even when Bucket 1 and Bucket 2 are empty:
- **How it works:** Write a 3–5 line plain-English summary plus one compact ASCII flow (`trigger -> code path -> observable effect`).
- **Load-bearing hunks:** List only the 2–3 `file:line` hunks that carry real risk. Skip boilerplate and signatures.
- **3-line reviewer guide:** Provide a copy-pasteable summary with `What changed`, `Where to look`, and `Verified by`.

## Output format

Keep output compact, crisp, and in ASD-STE100.
`"No findings in Bucket 1 / Bucket 2"` is a valid result.
Always include the 2-Minute Author's Mechanism Brief.

```markdown
## Bucket 1 — Objective Slop
- <file:line — concrete defect and fix>
(or: No findings in Bucket 1.)

## Bucket 2 — Judgment Calls
1. **Choice in diff:** <current code vs. realistic alternative>
   **Concrete implications and impact:** <quantified or concrete impact of each option>
   **Recommendation:** <one pick — one-sentence reason>
(or: No findings in Bucket 2.)

## 2-Minute Author's Mechanism Brief
### How it works
<3-5 short plain-English lines>

`trigger -> code path -> observable effect`

### Load-bearing hunks
- `<file:line>` — <why this hunk carries real risk>

### 3-line reviewer guide
- **What changed:** <one line>
- **Where to look:** <2-3 key file:line anchors>
- **Verified by:** <exact command and result>
```
