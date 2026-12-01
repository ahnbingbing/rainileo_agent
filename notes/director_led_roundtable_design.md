# Director-led production roundtable — architecture (PD 2026-12-01)

> **Status: DESIGN (alignment artifact). No code yet.** Captures the architecture PD
> laid out across the 2026-12-01 session. Build order decided after PD sign-off.

## The problem this replaces

The pipeline became a **linear stage hand-off with a thicket of deterministic gates
between stages** (Senior Director → brainstorm → Writer → Director → Cameraman →
drop/reject gates → Giri). Every time something went wrong, a hard gate was bolted on
instead of improving the agents' decision. Result: the gates **usurped the editorial
judgment** the agents were supposed to make.

Two failure poles, both low-quality:
- **Gate-drop** (status quo): a rigid rule drops/rejects usable footage → gutted/empty slots.
- **Use-everything** (a wrong over-correction): remove the gates → junk ships.

Neither is right. The answer is **judgment**: the agents decide, in conversation, how to
make a high-quality episode from the available footage + trends. That is what the
Director↔Writer design was FOR; the gates smothered it.

## The model: a Director-LED roundtable (production meeting)

Not a linear pipeline. A **collaborative decision** among agents, each bringing one lens,
**led by the Director who makes the final call.**

### Participants (each a voice in the room — all exist in code today)
- **Senior Director** (`senior_director.py`) — originates the diverse source bible (A=함미하비 note / B=VLM 관찰 / C=컨셉·arc). Brings the batch-level creative premise.
- **Writer** (`writer.py` / `writer_director.py`) — story, beats, captions. Brings narrative.
- **Director** (`writer_director.py`) — shot/camera/edit-grammar/framing. **LEADS the room; makes the FINAL decision.**
- **Cameraman** (`cameraman.py`) — footage REALITY: which clips exist, their dates/outings, reuse state, render feasibility, grounding. Brings "what we can actually shoot/show."
- **Trend agent** (`concept_brainstorm._active_trends_block` + `writer.active_trends` + `producer._rf_trends_hint`, trends table) — timeliness / reach / viral hooks. Brings discoverability.
- **Lenses (advisory voices):** pd_taste / pd_reviewer (PD taste mirror), bandit / channel_manager (what performs), knowledge / pet_profile (character facts), geo (place). They inform; they don't gate.

### How the room works
1. Senior Director puts a premise + candidate footage on the table.
2. **Cameraman speaks the footage reality** — "cut2/3 are from different cafe outings", "this clip won't render dynamic action", "these two are the same outing (dup)". This REPLACES the deterministic coherence/reuse/render gates: the fact is spoken INTO the room, not enforced by a post-hoc drop.
3. Trend speaks timeliness. Taste/perf lenses speak what lands.
4. Writer composes; Director shapes framing/grammar.
5. They **iterate until converged** on an episode that is high-quality AND uses the footage intelligently (e.g. "different cafe outings → frame as a '카페 투어' compilation" instead of dropping them) AND is discoverable.
6. **Director makes the FINAL decision** on the plan.
7. Render → **Giri reviews.**

## Giri = PD's mirror (unchanged, essential)

Giri **always** performs the review PD used to do by hand — the "이게 뭐야!" quality
judgment. It is NOT demoted. It is the final quality gate on the DECISION the room made
(not a thicket of micro-rules; those move into the room as inputs).

## The learning loop — Director is the hub

**Giri / PD feedback ("이게 뭐야!") flows BACK to the Director.** The Director:
1. absorbs the feedback,
2. sets the **learning / improvement direction**,
3. **leads the other agents** accordingly (updates how Writer/Cameraman/Trend contribute).

So corrections don't get scattered across prompt band-aids (today's review-learning
problem) — the Director is the single learning owner that propagates improvement to the
team. (The "이게 뭐야" corrections PD gave the CLI this session are exactly this signal; in
the system, the Director is the one that should receive and act on them.)

## Gate reclassification (3 tiers) — from the 2026-12-01 full audit

- **Tier 1 — safety / canon floors: STAY deterministic hard gates.**
  Human face · Ryani nape-white / genitalia canon · marking identity · missing file ·
  branding / [EXCLUDE] · sub-1.5s fragment · Seedance text-only refusal · harness safety.
  (~14 gates. Hard constraints, not judgment calls.)
- **Tier 2 — editorial / taste / coherence / framing: MOVE into the roundtable as INPUTS.**
  cross-outing coherence · clip-reuse · era-mix framing · "too similar" freshness ·
  hook-buried · theme-in-captions · location-contradiction · split composition · both-pet ·
  role-swap/kickless (concept taste). Today these DROP/REJECT; they should become FACTS the
  Cameraman/Trend speak and the Director DECIDES on. (~15+ gates.)
- **Tier 3 — Giri: reviews the room's decision** (PD mirror), feedback → Director.

## Migration (incremental — never a big-bang rewrite)

The agents and their data already exist; what's missing is the **conversation + Director
leadership + feedback-to-Director loop**. Likely order (TBD with PD):
1. Give the Cameraman a voice: surface footage reality (dates/outings/reuse/render) as
   structured INPUT to the Director↔Writer decision (not a post-hoc gate).
2. Demote ONE Tier-2 gate (coherence — the currently-painful one) from drop → room input,
   prove quality holds (no empty slot, coherent compilation framing), then extend.
3. Make the Director the explicit final-decider + the Giri-feedback recipient + team lead.
4. Keep Tier-1 floors + Giri throughout; change-impact both lanes each step.

## Decisions (PD 2026-12-01)
- **Build order:** Cameraman-voice FIRST (surface footage reality as structured input to
  the Director↔Writer decision) → then demote the coherence gate (drop → room input) and
  prove quality holds → then make the Director the explicit final-decider + Giri-feedback
  recipient + team lead. (confirmed)
- **Lane scope:** **RF ONLY first; AV expansion later.** RF is the current pain, renders are
  free (ffmpeg — safe to iterate), and it's the production focus. The AV lane keeps its
  current path until the RF roundtable is proven, then extends.
- **Conversation style:** a **real multi-turn agent dialogue** — BUT **bounded by a turn/time
  cap; when exceeded, the Director WRAPS IT UP (정리) and commits the decision.** The cap is
  also the **cost guard**: it prevents the conversation itself from becoming a new runaway
  (the exact failure this whole session fought) and guarantees the room always closes on a
  Director decision — never an empty slot from infinite deliberation. Cap is kill-switchable
  and tunable (turns + wall-clock).

## Phase 1 (RF) — concrete scope
1. **Cameraman voice:** a structured "footage reality" brief the Cameraman contributes per
   candidate set — per clip: date, outing-id, activity, reuse/cooldown state, render
   feasibility, grounded subjects/place. This is the SAME data today's Tier-2 gates compute;
   now it's spoken INTO the room instead of enforced as a drop.
2. **Bounded multi-turn room (RF):** Director leads a capped dialogue with Writer + Cameraman
   (+ Trend when timely); they converge on cuts + framing (e.g. cross-outing → compilation).
   On cap, Director commits. Kill-switch to fall back to today's linear path.
3. **Demote coherence gate:** drop → the Cameraman's spoken fact; the room decides framing.
   Tier-1 floors + Giri stay. change-impact both lanes (RF changes must not break AV).
4. Prove on the recurring 03:00-batch failure case (cross-outing cafe mix → compilation,
   not empty slot), verified with FREE component/dry-run tests — no paid render loops.
