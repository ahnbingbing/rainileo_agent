# TODO (next session) — deep-research verify bug → UPSTREAM report (approach #1)

> **Scope: NOT this repo.** `deep-research` is a **built-in skill compiled into the Claude Code
> native binary** (`~/.local/share/claude/versions/<ver>`, e.g. 2.1.158) — not in our repo, not
> in user skills (`~/.claude/skills/` only has aligned-delivery, life-reading). So it affects ALL
> Claude Code projects, not just rianileo-leo. **Do not edit the binary** (compiled, overwritten on
> update). PD decision 2026-12-05: **approach #1 = write an upstream bug report**; defer actual fix.
> (Approach #2 — a local patched copy of the generated workflow `.js` run via `scriptPath` — was
> NOT chosen; only do it if PD later wants our own runs verified before upstream lands.)

## The task for next session
Write a precise, reproducible bug report for Anthropic (Claude Code deep-research skill) with the
diagnosis below. Deliver it as a file/message PD can forward (or via the official feedback channel
`/bug` if appropriate). Don't fix the binary.

## Diagnosis (already done 2026-12-05 — reuse, don't re-derive)
**Symptom:** a deep-research run returned "All 25 claims refuted by adversarial verification —
inconclusive," but the sources were primary/authoritative (Anthropic engineering, arXiv Mem0 2504.19413
& SuperCoder 2606.22417, Claude memory-tool docs). Real refutations = 0.

**Root cause (read from the generated workflow script):** the Verify phase spawns, per claim,
`VOTES_PER_CLAIM` voter agents with BOTH `schema: VERDICT_SCHEMA` (forces a StructuredOutput call)
AND a prompt (`VERIFY_PROMPT`) instructing "WebSearch for contradicting evidence." The agents did the
searching/reasoning then **ended in prose WITHOUT calling StructuredOutput** — every vote failed with
`agent({schema}): subagent completed without calling StructuredOutput (after 2 in-conversation nudges)`.
All 75 votes (25 claims × 3) → null → treated as **abstain**.
- Contrast that proves the pattern: the immediately-prior Fetch phase (WebFetch → same structured-output
  mechanism) **succeeded** (23 sources, 113 claims). The difference is the open-ended **WebSearch +
  mandatory final schema** combo in Verify — the model treats the tool-search turn as "done" and
  narrates a conclusion instead of emitting the forced tool call. (Possible compounding: Verify runs
  after Search/Fetch already spent many WebSearches → rate-limit pressure.)

**Secondary bug (reporting):** the script's `survives` logic correctly treats abstentions as
"unverified → don't pass" (good), BUT the final summary line labels the result
**"refuted by adversarial verification"** when it was actually **all-abstain (unadjudicated)**. So a
mechanical voting failure reads to the user as "the claims are false/low-quality." abstain ≠ refuted.

## Suggested fixes to include in the report (for Anthropic to weigh)
1. Split Verify into two steps: (a) a search/gather turn, then (b) a separate judge turn that ONLY
   reads the gathered evidence + the claim's quote/source and emits the schema (no tool use in the
   schema turn) — so the forced StructuredOutput reliably fires.
2. OR: have the verifier judge from the claim's supporting quote + source quality **without
   WebSearch** (WebSearch in verify is what derails the forced output).
3. Distinguish **abstain vs refuted** in the tally and summary: "N abstained (unverified)" must not be
   reported as "refuted/ inconclusive — sources low quality."
4. Consider a fallback: if ≥ quorum votes abstain due to no-structured-output, retry the judge turn
   with a stricter output-only prompt before giving up.

## Evidence pointers (for the report)
- Run output: `/private/tmp/claude-501/.../tasks/wawdq9bnz.output` (may be gc'd — the failure lines +
  "Verify done: 25 claims → 0 confirmed, 25 killed" + per-claim "0-0 (3 abstain) ✗" are the proof).
- Generated script (shows the Verify structure): the session's
  `workflows/scripts/deep-research-wf_*.js` — see `VERIFY_PROMPT`, `VERDICT_SCHEMA`, and the nested
  `parallel(... agent({schema}) ...)` Verify block (~lines 151-272).
- Note for whoever writes it: the research CONTENT was still usable (primary sources); only the
  verify/label stage broke. Our knowledge-system design doc already used the findings with a caveat
  (`notes/knowledge_system_design.md` §2).
