# ENV_FLAGS — all env-var kill-switches / knobs (AUTO-GENERATED, do not edit)

> Regenerate: `python3 scripts/gen_knowledge_index.py`. Grep this before adding a NEW flag —
> the behaviour you want may already have a switch. Default `—` = no default / computed.

**543 distinct flags.**

| flag | default(s) | what it does | used in |
|------|-----------|--------------|---------|
| `ANTHROPIC_API_KEY` | `—` | — | agents/character_knowledge_builder.py, agents/set_knowledge_builder.py |
| `ARCHIVE_PER_YEAR` | `"8"` | — | agents/producer.py |
| `ARC_ENABLED` | `"0"` | — | agents/arc.py |
| `ARK_API_KEY` | `""` | — | scripts/render_first_swim.py |
| `ASSEMBLE_LUMA_NORMALIZE` | `"1"` | preference). The earlier version was disabled for creating visible JUMPS, but the real bug was the SCALE: eq=brightness is a [0,1] offset, yet delta used /100,  | scripts/assemble_episode.py |
| `ASSEMBLE_LUMA_OUTLIER` | `"12"` | preference). The earlier version was disabled for creating visible JUMPS, but the real bug was the SCALE: eq=brightness is a [0,1] offset, yet delta used /100,  | scripts/assemble_episode.py |
| `ASSEMBLE_LUMA_STRENGTH` | `"0.7"` | — | scripts/assemble_episode.py |
| `ASSET_DEDUP_DUR_TOL` | `"2.5"` | Members of one group whose durations diverge by more than this (and are not within 20% of each other) are treated as a suspicious phash collision, NOT merged. | agents/asset_dedup.py |
| `ASSET_DEDUP_ENABLED` | `"1"` | — | agents/asset_dedup.py |
| `ASSET_DEDUP_HAMMING` | `"32"` | (visual_hash.NEAR_DUP=108). So 32 cleanly isolates "literally the same clip" with a ~3× margin and never merges two distinct moments. (The reported iCloud+Slack | agents/asset_dedup.py |
| `AV_BLOCK_REPROPOSE` | `"5"` | and lives INSIDE produce_and_render. RF keeps 1 propose (it has its own Giri retry loop). Pass batch_used_assets so each slot avoids the others' clips. PD 2026- | agents/launch.py |
| `AV_CHAIN_CUTS` | `"1"` | is a declared continuous take with a single consistent subject; otherwise each cut drives Seedance from ITS OWN still (background stays consistent anyway via th | agents/cameraman.py |
| `AV_CHAIN_SHOT_DELTA` | `"2"` | — | agents/writer_director.py |
| `AV_CLEAN_CHAR_REF` | `"1"` | better (validated: same prompt, base_both ref → correct orange Leo). Use it as a CHARACTER LOCK — identity from the ref, scene/pose still from each cut's own pr | agents/cameraman.py |
| `AV_CONCEPT_REF` | `"0"` | Single concept-grounded character ref pins every cut to ONE scene → ONLY when the scene is locked (single-space). Multi-location → None (per-cut own space). | agents/cameraman.py |
| `AV_CONCEPT_REF_BEST_OF` | `"4"` | Lever 1: best-of-N reference candidates, judged for canon fidelity. | agents/cameraman.py |
| `AV_CUT_OUTPUT_SECONDS` | `"0"` | PD 2026-06-11: ai_vtuber cuts are SPEED-RETIMED to AV_CUT_OUTPUT_SECONDS after render. Time the captions to that OUTPUT length, not the writer's pre-retime dura | agents/cameraman.py |
| `AV_DEDUP_GATE` | `"1"` | shares an excluded episode's core content nouns, re-propose ONCE with the collision named (a concept re-run is an LLM call, not the $3 render). Semantic near-du | agents/producer.py |
| `AV_END_LINGER_S` | `"2.0"` | one-take gag. Slow each cut to its target_duration_seconds via setpts=<ratio>*PTS — captions were already authored against the target playback length. cc metada | agents/cameraman.py |
| `AV_ERA_FLOOR` | `—` | — | agents/photo_selector.py, agents/producer.py |
| `AV_FACE_CORROBORATE` | `"1"` | is persistent and both calls catch it; a flaky hallucination isn't confirmed and is demoted (→ soft path, which still needs holistic disagreement to fail). This | agents/reviewer.py |
| `AV_FORCE_STRONG_WINK` | `"1"` | NO visible wink and the channel sign-off "disappears" (8/13 12:30 weird, 8/14 08:00 gone). The strong, renderable one-eye-close lives in the _build_wink_cut tem | agents/writer_director.py |
| `AV_GATE_ALT_PROMPT` | `"0"` | — | agents/cameraman.py |
| `AV_GATE_HEAL_TRIES` | `"0"` | almost nothing: the scene/action defect is reproducible (same refs/prompt → same defect), so re-rendering repeats it. DEFAULT OFF — flag the cut for PD (board w | agents/cameraman.py |
| `AV_HEAL_MARKINGS` | `"0"` | (2× every Ryani cut, every episode — the doubling PD saw on the BytePlus bill). Make markings ADVISORY by default: flag for PD veto, spend NO heal. Heal only th | agents/cameraman.py |
| `AV_KICKLESS_META_GATE` | `"1"` | PD 2026-08-31: forbid the kick-less "fake system observes/analyzes the pets" framing. PD: "이게 뭐야, 돈만 쓰고, 재미도 없고, kick이 없잖아" (9/2 관찰카메라). AV_KICKLESS_META_GATE=0 | agents/producer.py |
| `AV_LOFI` | `"1"` | PD 2026-06-14: bake a REAL casual-phone LO-FI look into the generation itself (NOT a post-process) so the AV doesn't read as glossy AI. Append unless disabled. | agents/cameraman.py |
| `AV_LOFI_GRADE` | `"1"` | — | agents/cameraman.py |
| `AV_LOFI_GRADE_VF` | `"eq=contrast=1.05:saturation=0.90:bright` | clean, not like an actual phone clip. Apply a deterministic lo-fi *grade* as a post-process on every real-look (non-fantasy) AV cut so it reads as genuinely fil | agents/cameraman.py |
| `AV_MAX_RETRIES` | `"0"` | PD 2026-06-10: 0 = render ONCE, no whole-episode re-render (that redid all 6 cuts incl. their per-cut heals — the cost multiplier). A Giri-fail is SAVED for PD  | agents/producer.py |
| `AV_MIN_CUTS` | `"3"` | — | agents/cameraman.py |
| `AV_MOTION_EMPHASIS` | `"1"` | PD 2026-06-14: motion must ALWAYS be plentiful — lively, dynamic characters. Only genuine rest/sleep beats are calm. Push the i2v toward active, energetic movem | agents/cameraman.py |
| `AV_PRECISE_STILL` | `"0"` | — | agents/cameraman.py |
| `AV_REF_REAL_SEED` | `"1"` | Lever 2: prefer a real both-pets photo as the markings seed. | agents/cameraman.py |
| `AV_REF_VIDEO` | `"1"` | PD 2026-08-13: the R2V (reference_video from a Drive URL) makes each ref Seedance call very heavy and it HUNG mid-episode (8/13 catwheel stuck on cut3's R2V cal | agents/cameraman.py |
| `AV_ROLESWAP_GATE` | `"1"` | PD 2026-08-31: forbid the recurring role/routine-SWAP premise (AV only). PD: "왜 자꾸 역할 바꾸기를 하냐 — 그만, 못하게 해." The content-dedup gate below can't see it (swap epis | agents/producer.py |
| `AV_SCENE_LOCK` | `"auto"` | and for multi-location DON'T build the single scene-grounded ref at all; each cut renders its OWN space from its own regen_prompt (character fidelity then rides | agents/cameraman.py |
| `AV_SCENE_REF_PROMOTE` | `"1"` | — | agents/cameraman.py |
| `AV_WINK_FRESH_STILL` | `"1"` | Re-seeding it from a separately generated char-ref still is exactly what drifted the old standalone wink into idealized/chubby pets in a hallucinated garden. Fo | agents/cameraman.py |
| `BANDIT_LAG_MARGIN` | `"0.08"` | laggard() thresholds — the mirror of stable: an arm is a clear LOSER when its P(best) ≤ THETA_LAG, it has ≥ N_LAG observations, AND its mean reward sits ≥ LAG_M | agents/bandit.py |
| `BANDIT_LAG_MIN_N` | `"6"` | laggard() thresholds — the mirror of stable: an arm is a clear LOSER when its P(best) ≤ THETA_LAG, it has ≥ N_LAG observations, AND its mean reward sits ≥ LAG_M | agents/bandit.py |
| `BANDIT_LAG_THETA` | `"0.05"` | laggard() thresholds — the mirror of stable: an arm is a clear LOSER when its P(best) ≤ THETA_LAG, it has ≥ N_LAG observations, AND its mean reward sits ≥ LAG_M | agents/bandit.py |
| `BANDIT_MIN_AGE_HOURS` | `"48"` | Min age before a video's 48h window is considered settled enough to collect. | agents/bandit.py |
| `BANDIT_RESTAT_DAYS` | `"7"` | Re-pull a row if it's younger than this many days (numbers still moving). | agents/bandit.py |
| `BANDIT_STABLE_MIN_N` | `"8"` | A dimension "stabilizes" (stop exploring, pin the winner) once one arm both wins P(best)≥THETA_STABLE and has ≥N_STABLE observations. Tunable via env. | agents/bandit.py |
| `BANDIT_STABLE_THETA` | `"0.9"` | A dimension "stabilizes" (stop exploring, pin the winner) once one arm both wins P(best)≥THETA_STABLE and has ≥N_STABLE observations. Tunable via env. | agents/bandit.py |
| `BANDIT_STEER` | `"1"` | Bandit loop-closure: once a lane clearly WON, tilt 2-2 → 3-1 toward it (keep one loser slot for drift detection). NO-OP until a lane stabilizes. Disable: BANDIT | agents/launch.py |
| `BOARD_AUTO_PUSH` | `"1"` | Optional allowlist: when set (comma-sep Slack user IDs), only escalations authored by these users get auto-exec; everyone else falls back to analyze even in aut | scripts/process_board_escalations.py |
| `BOARD_EXEC_AUTHORS` | `""` | Optional allowlist: when set (comma-sep Slack user IDs), only escalations authored by these users get auto-exec; everyone else falls back to analyze even in aut | scripts/process_board_escalations.py |
| `BOARD_EXEC_MODE` | `"analyze"` | Fail-safe default: read-only ANALYSIS. Autonomous code-edit+commit+push is a real security surface (untrusted Slack input → auto-pushed code), so it must be OPT | scripts/process_board_escalations.py |
| `BOARD_EXEC_RENDER` | `"1"` | PD 2026-07-23 the counter resets at each render_card, so this bounds one episode's runaway, not the whole process. The 25-min timeout + single-flight lock still | scripts/process_board_escalations.py |
| `BOARD_EXEC_SEEDANCE_CAP` | `"12"` | PD 2026-07-23 the counter resets at each render_card, so this bounds one episode's runaway, not the whole process. The 25-min timeout + single-flight lock still | scripts/process_board_escalations.py |
| `BOARD_LOCK_STALE_SECONDS` | `"1800"` | lock that wedges EVERY future run forever. The real one sat since Aug 19 — "another executor run holds the lock — exiting" printed 9278× and the board auto-exec | scripts/process_board_escalations.py |
| `BOARD_PICKER_ENABLED` | `"1"` | — | scripts/process_board_escalations.py |
| `BOARD_PICKER_MAX` | `"3"` | — | scripts/process_board_escalations.py |
| `BOARD_PICKER_TIMEOUT_S` | `"1500"` | — | scripts/process_board_escalations.py |
| `BOARD_PROGRESS_CHANNEL` | `""` | — | agents/board_progress.py |
| `BOARD_PROGRESS_THREAD` | `""` | — | agents/board_progress.py |
| `BUMPER_MODE` | `"outro_only"` | PD 2026-11-17: the intro bumper was dropped (outro_only is the standing rule), so episodes start with CONTENT at t=0 — not a 1.5s branded card. Offsetting past  | agents/cameraman.py, agents/reviewer.py |
| `BUMPER_MUSIC` | `"assets/bgm/redproductions-whistling-bri` | — | agents/cameraman.py |
| `BURST_FPS` | `"10"` | — | scripts/build_burst_clips.py |
| `BURST_MAX_GAP` | `"2.0"` | — | scripts/build_burst_clips.py |
| `BURST_MIN_FRAMES` | `"4"` | — | scripts/build_burst_clips.py |
| `BURST_SMOOTH_FPS` | `"30"` | — | scripts/build_burst_clips.py |
| `BYTEPLUS_API_KEY` | `""` / `—` | Step 3: Seedance 2.0 per cut, dispatched on seedance_mode (or Veo fallback) | agents/cameraman.py, scripts/animate_seedance_i2v.py, scripts/render_first_swim.py |
| `CACHED_MAX_TOKENS_CAP` | `"24000"` | — | agents/llm_cascade.py |
| `CAMERAMAN_SALVAGE_DAYS` | `"3"` | — | agents/cameraman.py |
| `CAMERAMAN_TMP_KEEP` | `"6"` | — | agents/cameraman.py |
| `CAMERAMAN_TMP_KEEP_DAYS` | `"7"` | — | agents/cameraman.py |
| `CAPTION_AGENT_MODEL` | `_models.ANTHROPIC_LIGHT` | — | agents/writer_director.py |
| `CAPTION_BOX` | `"1"` | and RF over a bright sink/sunlight was marginal. Add a SUBTLE semi-transparent box behind the text (padded via boxborderw) so the line is always readable regard | scripts/burn_captions.py |
| `CAPTION_BOX_COLOR` | `"black@0.40"` | and RF over a bright sink/sunlight was marginal. Add a SUBTLE semi-transparent box behind the text (padded via boxborderw) so the line is always readable regard | scripts/burn_captions.py |
| `CAPTION_BOX_PAD` | `"16"` | and RF over a bright sink/sunlight was marginal. Add a SUBTLE semi-transparent box behind the text (padded via boxborderw) so the line is always readable regard | scripts/burn_captions.py |
| `CAPTION_ENDING_FADE_SEC` | `"0.7"` | — | agents/cameraman.py |
| `CAPTION_FIT_EXTEND` | `"1"` | Scope: only real_footage (real clips, vlog reading-pace, no blanket speed-up). AV/sticker/t2v keep their existing pacing (1.3× default) — pinning tempo there wo | agents/cameraman.py |
| `CAPTION_JUDGE_MODEL` | `_models.OPENAI_TEXT` | Judge runs on OpenAI gpt-4.1 (PD 2026-06-02: no Anthropic for text). | agents/writer_director.py |
| `CAPTION_MIN_SEC` | `"2.5"` / `"2.7"` | cut carry 2 captions (~2s each) so the punchline appeared too late to read ("물만 보면…참을 수가 없어요 / 캡션이 너무 늦게 나와 읽을 시간이 없어"). 2.5s floor ⇒ a 4s cut holds ONE caption | agents/cameraman.py |
| `CAPTION_MIN_SPEED` | `"0.6"` | Playback speed to fill display_needed with the (real) clip we now have. If the clip is shorter than needed (source exhausted), SLOW it (speed<1, ≥ min). | agents/cameraman.py |
| `CAPTION_POLISHER_MODEL` | `DIRECTOR_MODEL` | — | agents/writer_director.py |
| `CAPTION_READ_BASE_SEC` | `"0.9"` | — | agents/cameraman.py |
| `CAPTION_READ_MAX_SEC` | `"7.0"` | — | agents/cameraman.py |
| `CAPTION_READ_PER_CHAR` | `"0.13"` | — | agents/cameraman.py |
| `CAPTION_TAIL_SEC` | `"1.5"` | PD 2026-07-06: the last caption ended too fast to read (the clip hard-cut ~0.8s after it appeared). Give it a longer 여운 tail so the final line lingers a beat. | agents/cameraman.py |
| `CHAIN_TRANSITION` | `"hardcut"` | of any black fade. PD 2026-06-11: apply the dissolve to EVERY cut boundary, not just chain_from_prev ones — the inter-cut fade-to-black is now removed entirely  | agents/cameraman.py, agents/caption_salvage.py |
| `CHAIN_XFADE_DUR` | `"0.2"` | — | agents/cameraman.py, agents/caption_salvage.py |
| `CLAUDE_BIN` | `os.path.expanduser("~/.local/bin/claude"` | — | scripts/process_board_escalations.py |
| `COMMENT_AGENT_AUTOPOST_SAFE` | `"0"` | — | agents/comment_agent.py |
| `COMMENT_AGENT_POST` | `"0"` | — | agents/comment_agent.py |
| `CONCEPT_BRAINSTORM` | `"1"` | PD 2026-06-14: brainstorm storylines and let the reviewer (YouTube-audience lens) pick the winner BEFORE the expensive render — the reviewer gates the IDEA, not | agents/producer.py |
| `CONCEPT_BRAINSTORM_N` | `"5"` | — | agents/producer.py, scripts/_b05_smoke.py |
| `CONCEPT_DIRECTIVE_ROLL` | `"1"` | — | agents/arc.py |
| `CONCEPT_GAG_DF_MAX` | `"2"` | — | agents/concept_brainstorm.py |
| `CONTE_AGENT` | `"1"` | start→end per cut) and the Director then REALIZES that cue-sheet in prompts. Default ON (verified 2026-07-01: 3-model shadow-jury win + component test); best-ef | agents/writer_director.py |
| `CONTE_MAX_TOKENS` | `"4000"` | — | agents/writer_director.py |
| `CURRENT_CARD_ID` | `—` | — | agents/cameraman.py, agents/llm_cascade.py, scripts/gen_still_multiref.py |
| `CURRENT_STAGE` | `—` | — | agents/llm_cascade.py |
| `DB_PATH` | `str(ROOT / "data" / "agent.db"` | named 'icloud'" on EVERY slack clip since it was added → every slack clip became an orphan (DB row, no GCS bytes) → once the local copy pruned it was a ghost →  | agents/api_ledger.py, agents/asset_dedup.py, agents/cameraman.py +26 |
| `DIRECTOR_MAX_TOKENS` | `"16000"` | PD 2026-06-16: 9000 truncated the per-cut cinematography (rich regen/ motion prompts ×6 cuts) → Director raised "output truncated" → the whole writer_director p | agents/writer_director.py |
| `DIRECTOR_MODEL` | `_models.ANTHROPIC_TEXT` | Companion PALETTE of diverse editing techniques to choose from (anti-default-to-one). | agents/writer_director.py |
| `DIRECTOR_REF_MAXCHARS` | `"5000"` | ~41KB) + 20K output tokens → OpenAI/Gemini TIME OUT on the request (only the slow Anthropic fallback finished, so every concept pass crawled). CAP each injected | agents/writer_director.py |
| `EDITOR_AGENT` | `"1"` | Step 0e (#3): Editor agent — judge INTENT vs actual FOOTAGE, then set per-cut technique/tempo/trim, reorder, drop, and flag any intent↔footage mismatch. Runs BE | agents/cameraman.py |
| `EDITOR_AV_STRUCTURAL` | `"0"` | Step 4c (#3): Editor agent for AV. Runs AFTER the VLM rewrite (so it judges the ACTUAL rendered footage via vlm_actual_action). CONSERVATIVE: tempo + intent↔ fo | agents/cameraman.py |
| `EDITOR_MAX_LOOPS` | `"1"` / `'1'` | 3 upstream loop: if the Editor judged the CLIP itself can't deliver the intent (different_clip), exclude that asset + re-propose with the editor's note — BEFORE | agents/producer.py |
| `EDIT_GRAMMAR_MODE` | `"1"` | variant per day across D/D+1/D+2. The earlier 8h self-heal runaway had SEPARATE roots that are already fixed (face-gate corroboration 6fe509d + wall-clock caps  | agents/grammar_slot.py |
| `EMBED_BATCH` | `"100"` | PD 2026-10-07: BATCH embeddings — pass a LIST of contents per call (~100/call) instead of one per call, so a 26k rebuild is ~260 requests not ~26k (≈100× fewer  | agents/asset_embed.py |
| `EMBED_MAX_RETRIES` | `"6"` | — | agents/asset_embed.py |
| `EMBED_MODEL` | `"gemini-embedding-001"` | — | agents/asset_embed.py |
| `FACE_AVOID_TOP_FRAC` | `"0.6"` | ≈ upper 60%) so the crop excludes ONLY that — keeping a WIDE framing instead of zooming into the pet to remove the entire face (ep 234320 turned into an extreme | agents/cameraman.py |
| `FACE_CROP_MIN_FRAC` | `"0.56"` | 안 보임"). Stop at ~0.56: if no window that big can drop the FIDO region, return "" and let the post-render face gate handle it, rather than over-cropping the pet  | agents/cameraman.py |
| `FACE_CROP_PROBE_STEP` | `"1.5"` | crop never knew to avoid (face slipped through at 37.9s of an 11s cut, caught only by the post-render facecheck's 1.5s grid). Sample at the SAME ~1.5s density s | agents/cameraman.py |
| `FACE_SCAN_INTERVAL` | `str(interval` | — | agents/facecheck.py |
| `FAL_V2V_PROMPT` | `—` | — | scripts/_fal_v2v.py |
| `FAL_V2V_THEME` | `""` | — | scripts/_fal_v2v.py |
| `FFMPEG` | `"ffmpeg"` | — | scripts/build_burst_clips.py |
| `FONT_STYLE` | `"modern"` | PD 2026-06-02: switched default to "modern" (Pretendard) so the entire episode uses a consistent typeface — and Pretendard has heart ♥ glyphs. Earlier default w | scripts/burn_captions.py |
| `FOOTAGE_CLUSTER_MIN_HITS` | `"2"` | — | agents/concept_brainstorm.py, agents/producer.py |
| `FOOTAGE_OVERLAP_MAX` | `"0.6"` | — | agents/footage_diversity.py |
| `FOOTAGE_WATER_TRUST_INLAND` | `"0"` | trust the high-precision pixel signal (sc via theme_clusters above) + activity=swimming; drop inland_water, keep ocean (reliable, and effectively absent). This  | agents/concept_brainstorm.py |
| `FORCE_EDITING_CONCEPT` | `""` | PD 2026-06-02: force a specific real_footage editing concept for A/B testing. Valid: rapid_montage / long_take / twist_ending / themed_compilation / photo_i2v / | agents/writer_director.py |
| `GATE_AUDIT_MIN_SEC` | `"14"` | — | scripts/_batch_gate_audit.py |
| `GCP_PROJECT` | `""` / `—` | — | scripts/animate_hero_veo3_vertex.py, scripts/gen_music.py |
| `GCP_REGION` | `"us-central1"` | — | scripts/animate_hero_veo3_vertex.py |
| `GEMINI_API_KEY` | `—` | Compose each locked-space cut's still from the CLEAN scene_ref (the literal room) + character refs placed per the cut — instead of letting Seedance freelance th | agents/cameraman.py, scripts/_ab_panel.py, scripts/_av1230_ice_test.py +2 |
| `GEMINI_FALLBACK_MODEL` | `_models.GEMINI_TEXT` | — | agents/writer_director.py |
| `GEMINI_VIDEO_MODEL` | `"gemini-2.5-flash"` | — | scripts/video_actions.py |
| `GEO_SCENE_ENABLED` | `—` | — | scripts/backfill_geo_scene.py |
| `GIRI_AUDIT_MAX_TOKENS` | `"3000"` | — | agents/giri_audit.py |
| `GIRI_AUDIT_MODEL` | `DIRECTOR_MODEL` | — | agents/giri_audit.py |
| `GIRI_BOTHPET_GATE` | `"0"` | (RF_FRESH_BOTHPET_FLOOR supplies fresh both-pet + RF_BOTHPET_FLOOR surfaces it so the Writer is biased toward it); there is no checker-side hard cap. GIRI_BOTHP | agents/reviewer.py |
| `GIRI_CONCEPT_FIDELITY_GATE` | `"1"` | — | agents/reviewer.py |
| `GIRI_CROSSCUT_EXEMPT` | `"1"` | the outdoor footage and fires a false positive (this was the 6/10 on iaFDwAUBuys). Exempt the LOCATION check (NOT the subject-erasure check) when the concept re | agents/reviewer.py |
| `GIRI_DEVICE_REPEAT_GATE` | `"1"` | — | agents/reviewer.py |
| `GIRI_DISTILL_MODEL` | `DIRECTOR_MODEL` | — | agents/pd_taste.py |
| `GIRI_FEWSHOT_MIN` | `"8.0"` | Few-shot threshold | agents/writer_director.py |
| `GIRI_FEWSHOT_N` | `"2"` | Few-shot threshold | agents/writer_director.py |
| `GIRI_GEO_OCEAN_GATE` | `"1"` | — | agents/reviewer.py |
| `GIRI_MEMLANE_STRUCT_GATE` | `"1"` | — | agents/reviewer.py |
| `GIRI_MILESTONE_FIRST_GATE` | `"1"` | — | agents/reviewer.py |
| `GIRI_MISMATCH_GATE` | `"1"` | — | agents/reviewer.py |
| `GIRI_OUTING_GATE` | `"0"` | — | agents/reviewer.py |
| `GIRI_PD_LENS` | `"0"` | PD-mirror P2 — PD's reasoning METHOD (skeptical, footage-match-first, root-over-surface) so Giri judges PD-style even on cases not in the corpus. OFF by default | agents/reviewer.py |
| `GIRI_PD_TASTE` | `"0"` | The pd_taste corpus (every PD veto/correction + reason) already feeds the GENERATORS; feed the SAME ground truth to the CHECKER so a defect PD has flagged befor | agents/reviewer.py |
| `GIRI_PD_TASTE_N` | `"40"` | — | agents/reviewer.py |
| `GIRI_PD_VETO_GATE` | `"1"` | — | agents/reviewer.py |
| `GIRI_PHOTO_FIRST_GATE` | `"1"` | — | agents/reviewer.py |
| `GIRI_SAVE_JUDGMENT` | `"1"` | Giri saves its OWN judgment while it judges (PD 2026-11-13: "기리가 판단하면서 저장해야해") — a distilled record (verdict, score, which standards fired, defect count), NOT a | agents/reviewer.py |
| `GIRI_SUBJECT_LOCATION_GATE` | `"1"` | — | agents/reviewer.py |
| `GIRI_TITLE_SCRIPT_GATE` | `"1"` | — | agents/reviewer.py |
| `GIRI_WATER_CLAIM_GATE` | `"1"` | — | agents/reviewer.py |
| `GOOGLE_API_KEY` | `""` / `—` | Compose each locked-space cut's still from the CLEAN scene_ref (the literal room) + character refs placed per the cut — instead of letting Seedance freelance th | agents/cameraman.py, agents/cameraman_brain.py, agents/caption_salvage.py +29 |
| `GRAMMAR_ACTION_MAX_FRAMES` | `"16"` | — | agents/openai_vision.py |
| `GRAMMAR_ACTION_READ` | `"1"` | PD 2026-10-06: a DENSE action read (who does what, time-ordered) so the copy Writer attributes actions to the RIGHT pet instead of guessing (레오↔랴니 bug). Grammar | agents/grammar_slot.py |
| `GRAMMAR_ACTION_SEC_PER_FRAME` | `"1.0"` | — | agents/openai_vision.py |
| `GRAMMAR_CLIP_COOLDOWN_DAYS` | `"21"` | (captured_iso DESC + thin fresh inflow) and recycled ~5 clips across ~8 scheduled episodes (PD 2026-10-08 "이 영상 너무 많이 썼잖아"). This is the caption-grounding-bypas | agents/grammar_slot.py |
| `GRAMMAR_RENDER_CONCURRENCY` | `"2"` | Cap concurrency: the VM has 2 vCPUs, so 3 simultaneous CPU-bound renders thrash (loadavg ~7, slower wall-clock than 2-wide). 2-wide keeps it parallel without st | agents/grammar_slot.py |
| `GRAMMAR_WRITER_MODEL` | `—` | — | agents/edit_grammar_writer.py |
| `IMAGE_GEN_MODEL` | `"gemini-3-pro-image-preview"` | gemini-2.5-flash-image is LEGACY; default to non-legacy Nano Banana Pro. Shares the IMAGE_GEN_MODEL knob with agents/models.py. (See notes/model_prompting_guide | scripts/gen_still_multiref.py, scripts/regen_end_frame.py, scripts/regen_vtuber_style.py |
| `INGEST_EXPORT_TIMEOUT` | `"600"` | the GCS snapshot — and with it the VM Writer pool — at a stale 11-14 state while fresh photos piled up locally. Use a RESUMABLE chunked upload (setting chunk_si | scripts/ingest_register.py |
| `KNOWLEDGE_MEMORY_DIR` | `str(_DEFAULT_MEM` | The auto-memory lives in the Claude projects dir keyed by repo path; overridable. | scripts/knowledge_search.py |
| `LAUNCH_AV_DATES` | `""` | — | agents/launch.py |
| `LAUNCH_CONCURRENCY` | `"3"` | — | agents/launch.py |
| `LAUNCH_LANE_MIX` | `"rfonly"` | — | agents/launch.py |
| `LAUNCH_LEAD_DAYS` | `"1"` | default LAUNCH_LEAD_DAYS ahead (1=tomorrow; PD 2026-07-21 set cron to 2 for an extra spot-check day). An explicit --date always wins. | agents/launch.py, agents/launch_selfheal.py |
| `LAUNCH_MODEL` | `""` | HARD batch wall-clock cap (mirrors the 4-slot SELFHEAL_MAX_SECONDS runaway backstop). run_v2_batch renders up to 9 RF + up to 2 AV × the reroll — bounded, but a | agents/launch_v2.py |
| `LAUNCH_PAUSE_LANES` | `""` | Pause a lane's auto-fill WITHOUT unloading the whole batch: LAUNCH_PAUSE_LANES is a comma-sep list of lanes to SKIP. Paused slots are left empty: no junk, no sp | agents/launch.py |
| `LAUNCH_PREBATCH_VLM` | `"1"` | when this overnight batch selects, and best_videos (which requires VLM analysis) silently skips them → the batch reuses OLD footage and ignores fresh grandmompa | agents/launch.py |
| `LAUNCH_PREBATCH_VLM_TIMEOUT` | `"1200"` | — | agents/launch.py |
| `LAUNCH_PREBATCH_VPHASH` | `"1"` | identical 산책/낮잠 컷 kept getting picked ("산책도 유사한 컷이 자꾸 들어간다"). Compute missing vis_phash recent-first here, next to the VLM drain, so a clip's LOOK is known befo | agents/launch.py |
| `LAUNCH_PREBATCH_VPHASH_LIMIT` | `"150"` | identical 산책/낮잠 컷 kept getting picked ("산책도 유사한 컷이 자꾸 들어간다"). Compute missing vis_phash recent-first here, next to the VLM drain, so a clip's LOOK is known befo | agents/launch.py |
| `LAUNCH_SKIP_FILLED` | `"1"` | 9 videos across 4 slots; 07-24 had 6). The schedule is ground truth: read the LIVE YouTube schedule for the target day and drop already-filled slots so ONLY emp | agents/launch_selfheal.py |
| `LAUNCH_SPECIAL_AV` | `"0"` | — | agents/launch.py |
| `LAUNCH_START_DATE` | `""` | — | agents/arc.py, agents/knowledge.py |
| `LAUNCH_TIMESLOTS` | `"18:00,21:00,23:00"` | the theme-cluster cooldown (so it's fresh, NOT the re-tread/AV flood that caused the collapse). The audience is SEA-majority (Indonesia ~50%, UTC+7), so slots t | agents/launch.py |
| `LAUNCH_TIMESLOTS_V2` | `"08:00,09:00,13:00,18:00,20:00,21:00"` | — | agents/launch_v2.py |
| `LAUNCH_TRANSIENT_RETRIES` | `"2"` | exception — incl. transient LLM/provider blips (timeout/504/unavailable) that just need a re-try. Retry ONLY on transient signatures (NOT on real failures — re- | agents/launch.py |
| `LLM_CLIENT_REUSE` | `"1"` | — | agents/llm_cascade.py |
| `LLM_TIMEOUT_S` | `"45"` / `"90"` | 1. OpenAI — fail FAST to Gemini. NEVER use a reasoning model (gpt-5) here: it returned empty output + timed out, silently dropping the whole cascade to Anthropi | agents/llm_cascade.py, agents/writer_director.py |
| `LOG_LEVEL` | `"INFO"` | ────────────────────────────────────────────────────────────────────── CLI ────────────────────────────────────────────────────────────────────── | agents/bandit.py, agents/cameraman.py, agents/character_knowledge_builder.py +17 |
| `LYRIA_REGION` | `"us-central1"` | — | scripts/gen_music.py |
| `MACRO_REVIEW_DAYS` | `"21"` | — | agents/reviewer_macro.py |
| `MAIN_BGM` | `"assets/bgm/sonican-optimistic-music-hop` | — | agents/cameraman.py |
| `MEME_MOTION_FLOOR` | `"11.0"` | So before rendering a grammar we check the shared cast clears that grammar's motion floor; if not, skip it → standard RF fallback (never an empty slot). Story i | agents/grammar_slot.py |
| `MILESTONE_FORCE` | `"1"` | — | agents/arc.py |
| `MILESTONE_POOL` | `"1"` | (383 assets) sat unused while the directive asked for it (directive ≠ availability — the milestone twin of D26). So when a milestone is active, GUARANTEE footag | agents/producer.py |
| `MILESTONE_POOL_DAYS` | `"1"` | (produced the day before), so a milestone episode is essentially never 2 days late; ±1 keeps the day-of + a one-day late-render tolerance while excluding the po | agents/producer.py |
| `MILESTONE_POOL_N` | `"16"` | The milestone's PET of interest = first token of the tag when it's a pet name (leo_adoption → leo, ryani_birthday → ryani); channel/holiday tags → both pets. Fi | agents/producer.py |
| `MV_ALLOW_CROWD` | `"1"` | ★Street-musical lane (opt-in per cut): allow a bustling human/cat CROWD and light ANTHROPOMORPHISM (pets standing / working / performing on two legs, clothed, u | scripts/mv_still.py |
| `MV_ANTHRO` | `"1"` | ★Street-musical lane (opt-in per cut): allow a bustling human/cat CROWD and light ANTHROPOMORPHISM (pets standing / working / performing on two legs, clothed, u | agents/mv_producer.py, scripts/mv_still.py |
| `MV_AV_HEAD_SKIP` | `"0.25"` | head reads as a 0.2-0.3s "pause before it moves" at every scene change. So AV/Seedance (`fill`) cuts start reading HERE, past the head, so the cut opens already | scripts/make_mv.py |
| `MV_BOUNDARY_ANCHOR` | `"0"` | P2 boundary motion anchor — MUST be appended LAST (build_prompt's continuity clause references the LAST reference). Pose/position continuity only; identity stay | scripts/mv_still.py |
| `MV_CAMERA_FIXED` | `"1"` | — | scripts/mv_render.py |
| `MV_CANONICAL_REF` | `"1"` | per-MV canonical asset reference (recurring car + pets at correct size) — image anchor against cross-shot drift. Kill-switch MV_CANONICAL_REF=0. Resolve relativ | scripts/mv_still.py |
| `MV_DROP_CANONICAL_FLOOR` | `"1"` | Canonical-anchor decision: honor the Director's explicit drop, OR floor it deterministically for a tight-face intimacy CU (so a forgotten flag still drops the a | agents/mv_director.py |
| `MV_EDIT_TEMPLATE` | `"1"` | Edit-grammar template load runs FIRST and independently of homage — it's a separate enhancer (the reliable frame-analysis distilled into a shot-size mix / chang | agents/mv_producer.py |
| `MV_ENTITY_BANK` | `"1"` | — | agents/mv_entities.py |
| `MV_GATES` | `""` | — | agents/mv_producer.py |
| `MV_HLG_NPL` | `"600"` | (YHIGH 255→~214) MV의 약간 가라앉은 무드에 맞게 착지한다. 무드는 brightness를 깎아서가 아니라 npl(하이라이트) + 가벼운 gamma/contrast로 만든다. saturation은 mobius가 과포화시키니 1.0 아래로만 당겨 'natural'로(PD "실 | scripts/make_mv.py |
| `MV_I2V_INTERP` | `"1"` | — | scripts/mv_render.py |
| `MV_I2V_QC_FRAMES` | `"4"` | — | agents/mv_physics_gate.py |
| `MV_I2V_REF_AUTO` | `"0"` | Pet lane: ref only when MV_I2V_REF_AUTO=1 (opt-in cost policy). family_memory: a cut carrying its own identity_refs (face crops of the real parents) ALWAYS auto | scripts/mv_render.py |
| `MV_I2V_REF_MODE` | `"1"` | — | scripts/mv_render.py |
| `MV_PAST_CATALOG` | `"1"` | — | agents/mv_producer.py |
| `MV_PHYSICS_GATE` | `"1"` | — | agents/mv_physics_gate.py |
| `MV_PHYSICS_GATE_I2V` | `"1"` | — | agents/mv_physics_gate.py |
| `MV_PHYSICS_MODEL` | `—` | — | agents/mv_physics_gate.py |
| `MV_REFERENCE` | `"1"` | — | agents/mv_producer.py |
| `MV_REF_PALETTE` | `—` | — | agents/mv_producer.py |
| `MV_REF_STILL_QUALITY` | `"low"` | 2 ROUGH-STILL cost lever: a cut that will be i2v-rendered in REF mode only needs a cheap composition hint (identity rides taepoong_canonical/ryani_real2), so re | scripts/_mv_taepoong_rebuild.py |
| `MV_REF_URL` | `—` | — | agents/mv_producer.py |
| `MV_REVIEW_FAMILY_VLM` | `"0"` | Family face-identity layer — OPT-IN (MV_REVIEW_FAMILY_VLM=1). The pixel mirror of the deterministic face-anchor lock: samples each RENDERED family clip and asks | agents/mv_reviewer.py |
| `MV_REVIEW_VLM` | `"0"` | (b) per-still pixel layer — OPT-IN (MV_REVIEW_VLM=1). Reads EVERY still (grown tail, too-thick blaze, CGI look, foreign animal, canonical prop/set drift — the a | agents/mv_reviewer.py |
| `MV_RF_GROUND` | `"1"` | — | agents/mv_producer.py |
| `MV_SCENE_SETTING` | `"1"` | — | scripts/mv_still.py |
| `MV_SEEDANCE_FAST` | `"1"` | AV cuts → Seedance FAST i2v from their approved stills (scripts/mv_render, brillion pattern). | agents/mv_producer.py |
| `MV_SHOTSIZE` | `"1"` | — | scripts/mv_still.py |
| `MV_VLM_MODEL` | `—` | — | agents/mv_physics_gate.py |
| `MV_WARDROBE_LOCK` | `"1"` | unless the wardrobe is positively locked — the still shows the dress/coat but i2v renders bare fur (and on an upright belly-exposed pose, spurious anatomy + a s | agents/mv_producer.py, scripts/mv_render.py |
| `OPENAI_ADMIN_KEY` | `—` | — | scripts/api_cost_report.py |
| `OPENAI_API_KEY` | `""` / `—` | 3) Check API key | agents/cameraman.py, scripts/_gen_overlay_openai.py, scripts/animate_hero.py +6 |
| `OPENAI_FALLBACK_MODEL` | `_models.OPENAI_TEXT` | — | agents/writer_director.py |
| `OPENAI_IMAGE_MODEL` | `"gpt-image-2"` | PD 2026-06-08: image gen must use gpt-image-2 (newer, better fidelity). | agents/cameraman.py, scripts/generate_character_scene.py |
| `OPENAI_IMAGE_MODEL_TRANSP` | `"gpt-image-1"` | — | scripts/overlay_fx.py |
| `OVERLAY_GEMINI_MODEL` | `"gemini-3-pro-image-preview"` | — | scripts/_gen_overlay_gemini.py, scripts/_nano_filter.py |
| `PACKAGING_OBJECTIVE` | `"reach"` | — | agents/channel_manager.py |
| `PANEL_GEMINI_MODEL` | `"gemini-2.5-pro"` | — | scripts/_ab_panel.py |
| `PATH` | `""` | recaption_finish's drawtext uses text_align (ffmpeg 7.0+). VM /usr/bin/ffmpeg is 5.1 (no text_align); the newer static in ~/.local/bin supports it — prepend it  | scripts/_finish_0921_0800.py, scripts/_recap_av_0821_2100.py |
| `PD_DIRECTIVE_DROPS_FEWSHOTS` | `"1"` | '빛나는 소라' 세계관 훅 directive into "사료 폭풍" (a feeding gag). The exemplar CONCEPT TEXT is the anchor, not the note. So when a PD-designated concept is active, drop th | agents/writer_director.py |
| `PD_RERENDER_DIRECTIVE` | `""` / `—` | two concurrent same-lane re-renders each carry their OWN direction with no collision, and it is never blocked by the "earliest applicable date" guard (that guar | agents/arc.py, agents/cameraman.py, agents/launch_v2.py +1 |
| `PD_REVIEW_APPLY` | `—` | SAFETY DEFAULT = flag-only. The LLM review is non-deterministic run-to-run (an episode that passes one pass gets flagged the next), so blind auto-fix CHURNS goo | agents/pd_reviewer.py |
| `PD_REVIEW_LEAD_DAYS` | `os.getenv("LAUNCH_LEAD_DAYS", "2"` | default to the batch the 03:00 cron just built (LAUNCH_LEAD_DAYS ahead) so issues are caught with maximum lead before it goes public. | agents/pd_reviewer.py |
| `PD_REVIEW_MAX_RERENDER` | `"2"` | SAFETY DEFAULT = flag-only. The LLM review is non-deterministic run-to-run (an episode that passes one pass gets flagged the next), so blind auto-fix CHURNS goo | agents/pd_reviewer.py |
| `PD_REVIEW_MODEL` | `"gemini-2.5-flash"` | — | agents/pd_reviewer.py |
| `PD_REVIEW_RERENDER` | `"1"` | SAFETY DEFAULT = flag-only. The LLM review is non-deterministic run-to-run (an episode that passes one pass gets flagged the next), so blind auto-fix CHURNS goo | agents/pd_reviewer.py |
| `PD_REVISION_ROUNDS` | `"5"` | — | agents/producer.py |
| `PHOTO_I2V_FRONTAL_REF` | `"1"` | a wrong face when the motion lifts her head. Switch to ref mode with the frontal Ryani reference (ryani_solo.png) instead of trusting the source. BytePlus can't | agents/cameraman.py |
| `PHOTO_I2V_MAX_TRIES` | `"3"` | PD 2026-06-06 HARD requirement: on a photo/image cut the CHARACTER must visibly move — a zoom is NOT motion. We don't just hope the prompt works: render, MEASUR | agents/cameraman.py |
| `PHOTO_I2V_MIN_MOTION` | `"3.0"` | Below this average motion, a photo_i2v clip reads as a frozen still — PD 2026-06-06 HARD requirement: the pet MUST visibly move on photo/image cuts. | agents/cameraman.py |
| `PHOTO_I2V_MODEL` | `"dreamina-seedance-2-0-260128"` | PD 2026-06-06: default photo_i2v to the STANDARD model — verified to give visible PET motion on a real photo, where the fast model only applied a camera zoom (P | agents/cameraman.py |
| `PREFETCH_BUDGET` | `"1200"` | PD 2026-06-21: bumped 600→1200 so the prefetch can WAIT OUT a transient slow osxphotos window (common in the 03:00 batch hour). With the per-attempt cap + slow- | agents/cameraman.py |
| `PRODUCER_DB_REUSE` | `"1"` | fails → MORE self-heal → the spiral the diagnosis flagged. Reuse ONE connection per THREAD (each launch slot already runs in its own thread; sqlite isn't cross- | agents/producer.py |
| `PROMPT_SET` | `"v1"` | — | agents/prompt_loader.py |
| `PROVIDER_COOLDOWN_S` | `"45"` | — | agents/circuit.py |
| `PROVIDER_FAILS_TO_OPEN` | `"3"` | — | agents/circuit.py |
| `PUBLISHED_CORPUS_N` | `"500"` | PD 2026-11-17 distinctive-theme cooldown inputs: the full-history corpus (for token document-frequency → staple vs distinctive) + the recency window a repeat mu | agents/reviewer_macro.py |
| `RECONCILE_RELINK` | `"1"` | — | agents/reconcile.py |
| `RECONCILE_RESCHEDULE` | `"1"` | — | agents/reconcile.py |
| `REGEN_BEST_OF` | `"1"` | is so each cut inherits a marking-accurate seed instead of re-rolling here. A per-cut best-of-2 double-spent that budget — the dominant OpenAI gpt-image cost (c | scripts/generate_character_scene.py |
| `REGEN_MODEL` | `"gemini-3-pro-image-preview"` | from the IMAGE_GEN_MODEL knob, now the non-legacy Nano Banana Pro). REGEN_MODEL / the constants below are LEGACY and unused — kept only so old callers importing | scripts/generate_character_scene.py |
| `RENDER_NO_ICLOUD_FETCH` | `"0"` | (force=True), never mid-render. RENDER_NO_ICLOUD_FETCH=1 makes mid-render _ensure_local calls fail fast (caller drops the cut) instead of triggering a serialize | agents/cameraman.py |
| `RENDER_STEP_TIMEOUT` | `"600"` | — | agents/cameraman.py |
| `RENDER_STOP_TTL_SEC` | `"21600"` | — | agents/render_control.py |
| `REVIEWER_ACTIVITY_DIVERSITY` | `"1"` | PD pd_selections (footage diversity): same ACTIVITY scheduled back-to-back. ADVISORY ONLY — PD 2026-07-05 makes activity/theme variety a SELECTION concern, neve | agents/reviewer_macro.py |
| `REVIEWER_AGENT` | `"1"` | — | agents/reviewer_macro.py |
| `REVIEWER_FETCH_COMMENTS` | `"1"` | — | agents/reviewer_macro.py |
| `REVIEWER_FRESHNESS_YOUTUBE` | `"1"` | PD 2026-11-26: include BOTH halves of a split cut so the freshness/overlap gate isn't blind to a recent episode's secondary clip (same re-use blind spot the lau | agents/reviewer_macro.py |
| `REVIEWER_LOC_OVERUSE_FRAC` | `"0.40"` | A LOCATION alone is over-represented if it is ≥ this share of recent cuts. Catches "전부 집안" monotony that the (loc,act) check misses (home is ~56% of recent cuts | agents/reviewer_macro.py |
| `REVIEWER_MAX_REWRITES` | `"3"` | PD 2026-11-30 (비용 폭주): this reviewer-rewrite loop re-ran the FULL propose stack (Opus Writer/Director + VLM grounding) once per pass, and the self-heal loop wra | agents/producer.py |
| `REVIEWER_MOTIF_DEDUP` | `"1"` | 다르면 소재가 같아도 다른 내용"). Fresh footage of a recurring motif (간식·루틴·카페…) is different content and MUST pass — visual_overlap above already blocks same-video reuse. S | agents/reviewer_macro.py |
| `REVIEWER_OVERUSE_FRAC` | `"0.15"` | A (loc, act) pair counts as over-represented if it is ≥ this share of recent cuts. ~15% ≈ 4–5× a uniform baseline (~30 realistic combos), so only genuinely over | agents/reviewer_macro.py |
| `REVIEWER_RETRY_REWRITES` | `"2"` | — | agents/producer.py |
| `REVIEWER_SIGNATURE_DAYS` | `"30"` | PD 2026-06-30: signature-prop dedup vs recently RENDERED cards (not just public). Catches a distinctive gimmick (곶감꼭지 등) re-run that the public-only motif gate  | agents/reviewer_macro.py |
| `REVIEWER_SIGNATURE_DEDUP` | `"1"` | PD 2026-06-30: signature-prop dedup vs recently RENDERED cards (not just public). Catches a distinctive gimmick (곶감꼭지 등) re-run that the public-only motif gate  | agents/reviewer_macro.py |
| `REVIEWER_VHASH_FAIL_RATIO` | `"0.5"` | • ratio ≥ FAIL_RATIO → FAIL even if the LLM passed (footage too repetitive) • ratio ≤ PASS_RATIO → PASS even if the LLM failed (footage is FRESH — don't let the | agents/reviewer_macro.py |
| `REVIEWER_VHASH_MIN_COMPARABLE` | `"2"` | • ratio ≥ FAIL_RATIO → FAIL even if the LLM passed (footage too repetitive) • ratio ≤ PASS_RATIO → PASS even if the LLM failed (footage is FRESH — don't let the | agents/reviewer_macro.py |
| `REVIEWER_VHASH_PASS_MIN_COMPARABLE` | `"3"` | • ratio ≥ FAIL_RATIO → FAIL even if the LLM passed (footage too repetitive) • ratio ≤ PASS_RATIO → PASS even if the LLM failed (footage is FRESH — don't let the | agents/reviewer_macro.py |
| `REVIEWER_VHASH_PASS_RATIO` | `"0.34"` | • ratio ≥ FAIL_RATIO → FAIL even if the LLM passed (footage too repetitive) • ratio ≤ PASS_RATIO → PASS even if the LLM failed (footage is FRESH — don't let the | agents/reviewer_macro.py |
| `REVIEWER_VHASH_TIGHT` | `"96"` |  phash calibration: on moving-pet footage a loose threshold false-positives (~17% at 114/256), so the pixel-dup check runs only at a TIGHT threshold (high preci | agents/reviewer_macro.py |
| `REVIEW_FFMPEG_TIMEOUT` | `"30"` | vCPU) runs Seedance renders + ffmpeg concurrently; a single review frame-extract ("-ss … -frames:v 1") that was fine on the Mac hit the old 10s ceiling and thre | agents/reviewer.py |
| `RF_ACTION_CAPTIONS` | `"1"` | — | agents/cameraman.py |
| `RF_ACTION_TRIM` | `"1"` | — | agents/producer.py |
| `RF_ARCHIVE_NEVERUSED_FIRST` | `"1"` | exhausted slot with ~9 usable clips while 3000+ NEVER-USED clips sat unseen in the deep archive. Prioritize NEVER-USED clips within each year's quota (they ARE  | agents/producer.py |
| `RF_AUTO_TRIM_SHIFT` | `"1"` | (PD: "항상 영상 앞만 쓰면서... 영상 전체 단위로 봐서"). WHERE to cut is a MECHANICAL concern = Python's job (the one-take path already shifts via _action/_free_trim_start). Shift | agents/producer.py |
| `RF_AVAIL_FILTER` | `"1"` | Writer builds a concept around one, it drops at render ("gutted render: only 1/2 cuts survived — missing source"), the slot fails and self-heal re-rolls into th | agents/producer.py |
| `RF_AV_FALLBACK` | `"1"` | — | agents/producer.py |
| `RF_BESTEFFORT_FLOOR` | `"7"` | PD 2026-11-17 junk-gate (same rule as exhaustion): on timeout, don't ship a sub-floor best-effort — an empty slot beats a Giri-failed episode. | agents/producer.py |
| `RF_BODY_CAP_AFTER_EDIT` | `"1"` | applied (it emitted 23s for an 18s episode) → RF drags, retention dies (the 10-29 cap lesson). Re-clamp DETERMINISTICALLY here — the authoritative budget is cod | agents/cameraman.py |
| `RF_BODY_MAX_SEC` | `"50"` | applied (it emitted 23s for an 18s episode) → RF drags, retention dies (the 10-29 cap lesson). Re-clamp DETERMINISTICALLY here — the authoritative budget is cod | agents/cameraman.py, agents/producer.py |
| `RF_BOTHPET_ENFORCE` | `"0"` | (RF_FRESH_BOTHPET_FLOOR supplies + RF_BOTHPET_FLOOR surfaces both-pet so the Writer is BIASED toward it), and this hard enforce re-propose is OFF: forcing both- | agents/producer.py |
| `RF_BOTHPET_FLOOR` | `"12"` | loss. Per "both-pet is a PRIORITY not a requirement", if fresh both-pet is short for this slot we simply surface fewer (or none) and let the concept go solo — w | agents/producer.py |
| `RF_BOTHPET_MAX_TRIES` | `"3"` | — | agents/producer.py |
| `RF_CACHE_MODEL` | `"claude-sonnet-4-6"` | — | agents/llm_cascade.py |
| `RF_CACHE_TTL` | `"5m"` | — | agents/llm_cascade.py |
| `RF_CAMERAMAN_VOICE` | `"1"` | — | agents/producer.py |
| `RF_CAPTION_CONCURRENCY` | `"4"` | Run the per-cut workers IN PARALLEL (cuts are independent — each does its own frame-extract + native-action + VLM) then apply results serially. This is the bigg | agents/cameraman.py |
| `RF_CAPTION_MAX_HOLD_S` | `"8.0"` | — | agents/reviewer.py |
| `RF_CAPTION_PUNCHUP` | `"1"` | — | agents/cameraman.py |
| `RF_CAPTION_RECONCILE` | `"0"` | — | agents/cameraman.py |
| `RF_CAPTION_SEC_PER_FRAME` | `"0.5"` | head turn, lick) takes ~0.3-1s — even 1.5s samples BETWEEN the beat and mis-attributes it. RF cuts are short (~2-6s), so sampling the WHOLE cut at ~2 fps (0.5s) | agents/cameraman.py |
| `RF_CAPTION_VLM_VIDEO` | `"1"` | grooming/stretching/head-turning pet reads as "자는 중/꿀잠" — the action was misread and that wrong caption shipped. Gemini watches the clip natively (motion), the  | agents/cameraman.py |
| `RF_CAPTION_VLM_VIDEO_MAX_BYTES` | `"18000000"` | — | agents/cameraman.py |
| `RF_CAPTION_VOICE` | `""` | — | agents/producer.py |
| `RF_CHAIN_TRANSITION` | `"hardcut"` | the weird editing — setting aside any length tuning. So RF now defaults to CLEAN CUTS (hardcut), matching the AV path's CHAIN_TRANSITION default; a cut is the n | agents/cameraman.py |
| `RF_CLEAN_POOL_MIN` | `"8"` | keeps human clips ONLY if excluding them would leave too few to build an episode — RF is pet-observation and almost never NEEDS the owner in frame (owner intera | agents/producer.py |
| `RF_CLIP_COOLDOWN_EPISODES` | `"4"` | PD 2026-06-06: a clip used in a real_footage episode is on COOLDOWN for the next N episodes — don't reuse the same footage back-to-back. | agents/producer.py |
| `RF_COHERENCE_GATE` | `"1"` | — | agents/cameraman.py |
| `RF_COHERENCE_GATE_DEMOTE` | `"1"` | different outings → a compilation/비교, not a fake single event. And Giri stays as the backstop — reviewer.py caps an UNFRAMED incoherent stitch ("무관 클립 나열" ≤6) → | agents/cameraman.py |
| `RF_COHERENCE_MARGIN_SECONDS` | `"2.0"` | — | agents/cameraman.py |
| `RF_COHERENCE_VIABILITY_GUARD` | `"1"` | LONGEST dropped cuts (fewest re-admitted) until the body clears floor+margin — leaving headroom above the reject floor instead of landing 0.1s under it. If keep | agents/cameraman.py |
| `RF_CONCEPT_BRAINSTORM` | `"0"` | "침묵의 엄마") that don't fit the clips → captions fabricate, RF "산으로 갔다". PD's call: turn the RF brainstorm OFF and go back to the writer-direct path (the "예전" good | agents/producer.py |
| `RF_COOLDOWN_RECENT_CARDS` | `str(max(n, 8` | 'approved' cafe drafts re-appeared in a fresh candidate ("이전거랑 똑같아"). Switch to a DENYLIST: count EVERY produced RF card except explicitly-dead states, so a new | agents/producer.py |
| `RF_COOLDOWN_RECENT_HOURS` | `"24"` | — | agents/producer.py |
| `RF_CUT_MIN_SEC` | `"2.5"` | applied (it emitted 23s for an 18s episode) → RF drags, retention dies (the 10-29 cap lesson). Re-clamp DETERMINISTICALLY here — the authoritative budget is cod | agents/cameraman.py, agents/producer.py |
| `RF_DEDUP_GATE` | `"1"` | 6-days-prior upload of the SAME premise (footage-freshness passed because the clips differed; there was no concept-vs-past-upload check). Deterministically reje | agents/producer.py |
| `RF_DEHAZE` | `"1"` | — | agents/cameraman.py |
| `RF_DEHAZE_LAPVAR` | `"800"` | — | agents/cameraman.py |
| `RF_DEHAZE_LAPVAR_MIN` | `"40"` | Below this the frame is near-black / static / extreme-blur — unsharp there just amplifies noise instead of recovering detail, so leave it alone (a soft clip wit | agents/cameraman.py |
| `RF_DEHAZE_VF` | `"unsharp=5:5:0.9:5:5:0.0"` | indoor clip (할로윈 카페) looked oversaturated because the old `eq=contrast=1.09: gamma=0.98` AMPLIFIED the tungsten cast — "saturation 넣지 말라니까 넣었다". A contrast bump | agents/cameraman.py |
| `RF_DIRECTOR_LEAD` | `"1"` | BEFORE the Writer composes, fixing the hook-buried / title-over-promise / un-labelled-era defects at the framing layer. Computed ONCE per propose (cached in con | agents/producer.py |
| `RF_DIRECTOR_LEAD_MAX_TOKENS` | `"1500"` | — | agents/writer_director.py |
| `RF_DIRECTOR_MAX_TOKENS` | `"4000"` | — | agents/writer_director.py |
| `RF_DIRECTOR_PASS` | `"0"` | carry a per-clip prominence signal (close-up vs wide), so the Director only splits clips whose pet is prominent (a split of a wide shot shrinks the subject to n | agents/cameraman.py |
| `RF_DIVERSE_RECENT_DAYS` | `"150"` | Result: the cast prefers unused, recent footage AND leads with the most HOOK-bearing of it (every selected clip carried a described moment in the sim, vs 14/60  | agents/producer.py |
| `RF_DUR_PROBE` | `"1"` | PD 2026-09-04: un-blind the long-clip / one-take filters. ~89% of ingested clips carried NULL duration_sec (osxphotos gave none), so the dur>=12 gates dropped l | agents/producer.py |
| `RF_DUR_PROBE_CAP` | `"40"` | PD 2026-09-04: un-blind the long-clip / one-take filters. ~89% of ingested clips carried NULL duration_sec (osxphotos gave none), so the dur>=12 gates dropped l | agents/producer.py |
| `RF_END_LINGER_S` | `"2.0"` | caption stays alive over it (the final caption is held to clip end later by _hold_final_caption). "마지막을 그냥 멈추는게 아니라 동영상을 2초 더 넣으라고 캡션을 보여주는 상태에서." Only if the s | agents/cameraman.py |
| `RF_ERA_AUTOLABEL` | `"1"` | episode is almost always an era-mix the Writer can't self-label → the gate ground forever. Auto-insert the time marker (아기 레오 시절 / N개월 전 … 지금은) so it reads as a | agents/producer.py |
| `RF_ERA_DATE_GROUNDED` | `"1"` | these as "프레임 확인불가". When the frame otherwise matches (caption_matches), the only unconfirmable bit is the historical era, which the existence gate snaps/keeps  | agents/cameraman.py |
| `RF_ERA_FLOOR` | `—` | — | agents/photo_selector.py |
| `RF_ERA_GATE` | `"1"` | present moment (baby-Leo + grown, puppy-Ryani + now) read as "레오가 갑자기 작아짐". Giri already caps this POST-render (reviewer._temporal_grounding_gate), but the Writ | agents/producer.py |
| `RF_ERA_JUMP_DAYS` | `"180"` | — | agents/cameraman.py |
| `RF_ERA_MAX_TRIES` | `"3"` | (temporal gate 2/10) and the cheapest to fix PRE-render — a re-propose (~30s) beats a wasted render + Giri + whole-slot self-heal (~12min). The default 1 try le | agents/producer.py |
| `RF_EVENTLESS_GATE` | `"1"` | ADVISORY the LLM ignores, exactly like the dedup soft-note). Every recurrence had to be hand-fixed per episode; the generator never stopped producing it. Enforc | agents/producer.py |
| `RF_EVENT_CLUSTERS` | `"1"` | outing (same day+place, already past cooldown = never shipped as an event) from the over-used-location demotion/cap. Variety comes from picking a DIFFERENT outi | agents/producer.py |
| `RF_EXCLUDE_HUMAN` | `"1"` | keeps human clips ONLY if excluding them would leave too few to build an episode — RF is pet-observation and almost never NEEDS the owner in frame (owner intera | agents/producer.py |
| `RF_EXISTENCE_GATE` | `"1"` | — | agents/cameraman.py |
| `RF_EXISTENCE_MAP` | `"1"` | · step 1 — footage-reality VOICE (RF_CAMERAMAN_VOICE): outings/era/reuse/feasibility/ grounding as composition framing. The existence map SUPERSEDES it (it embe | agents/producer.py |
| `RF_FACE_ALLDROP_GUARD` | `"1"` | has_human backfill below would permanently exclude those (good) clips, eroding the pool. So when the gate would empty the episode, treat it as a hallucination:  | agents/cameraman.py |
| `RF_FACE_CORROBORATE` | `"1"` | wrong), and every false drop then PERMANENTLY poisons the pool via the has_human backfill, eroding the clean pool until RF can't fill a slot (the runaway). Requ | agents/cameraman.py |
| `RF_FACE_GATE_BACKFILL` | `"1"` | singlepass pool), a mis-tagged clip keeps getting re-picked and re-dropped, so the reroll can't converge (8/14 21:00 gutted after 6 rounds on face-leak-that-the | agents/cameraman.py |
| `RF_FINISHED_SOURCE_GATE` | `"1"` | 1c. NEVER caption over an already-finished/decorated source (PD 2026-07-12): a clip with baked-in text/stickers is a finished short, not raw footage. Drop those | agents/cameraman.py |
| `RF_FOOTAGE_GATE` | `"1"` | 5.2s stub). Estimate achievable CONTENT seconds up front — each cut capped by its clip's ACTUAL duration when known — and re-propose ONCE if a concept can't rea | agents/producer.py |
| `RF_FOOTAGE_MAX_TRIES` | `"3"` | PD 2026-09-04: give RF up to 3 DIFFERENT concepts to reach the floor with distinct footage (each re-propose is cheap — no render). If all 3 still can't, this sl | agents/producer.py |
| `RF_FORCE_ONETAKE` | `"auto"` | editing JUDGMENT guide — NOT a random/деterministic coin flip ("자꾸 원테이크"). one-take is chosen only when a single clip's continuous moment is itself the story; m | agents/producer.py |
| `RF_FORCE_VLM_REWRITE` | `—` | `author == realfootage_singlepass`, but a RE-RENDER rebuilds manifests from the card and loses that tag → the episode fell to the legacy path and PD's caption f | agents/cameraman.py |
| `RF_FOREIGN_ANIMAL_DROP` | `"1"` | rewrite), which shipped the foreign animal in our episode — e.g. a 2020 cafe orange CORGI mis-ingested as '레오' (Leo the cat didn't exist until 2025-11) rode cut | agents/cameraman.py |
| `RF_FRESH_BOTHPET_FLOOR` | `"12"` | PD 2026-11-20 (VERIFIED, re-enabled): floor ON adds fresh 2026 both-pet to the pool linearly (floor 0→12→24 : both_in_pool 28→39→51, all fresh, zero archive bab | agents/producer.py |
| `RF_FRESH_NEVERUSED_FLOOR` | `"30"` | 0<8' and fell back to pre-Leo 2016 archive while 100+ fresh clips (incl. recent Leo) sat unused in the pool. Re-add the top recent never-used clips the sample d | agents/producer.py |
| `RF_FRESH_RELAX_DAYS` | `"75"` | 09-13 empty-slot root, surfaced once the asset_id writeback [db71e3d] correctly populated the exact-id cooldown). Fix: keep the all-time exclusion for OLD foota | agents/producer.py |
| `RF_FRESH_RELAX_MIN` | `"8"` | 09-13 empty-slot root, surfaced once the asset_id writeback [db71e3d] correctly populated the exact-id cooldown). Fix: keep the all-time exclusion for OLD foota | agents/producer.py |
| `RF_GIRI_MAX_ATTEMPTS` | `"3"` | PD 2026-06-08: sane cap (was 100 — an unfixable Giri verdict looped for hours and blocked the whole day's batch with 0 published). | agents/producer.py |
| `RF_GRAMMAR_MIN_SECONDS` | `"12"` | edit_grammar episodes (velocity/meme/story) are a DIFFERENT format: velocity is an intentionally short, fast-cut edit (~15s), so the 16s "gutted stub" floor fal | agents/producer.py |
| `RF_GROUNDING_GATE` | `"1"` | — | agents/cameraman.py |
| `RF_GROUNDING_TRUTH` | `"1"` | — | agents/cameraman.py |
| `RF_HLG_NPL` | `"400"` | "원본 그대로"); the mild saturation/contrast touch here only counters tonemap flatness. Only HLG/PQ clips hit this (SDR incl. the bumper passes through untouched), s | scripts/assemble_episode.py |
| `RF_HOOK_JITTER` | `"0.5"` | — | agents/producer.py |
| `RF_HOOK_WEIGHTED` | `"1"` | — | agents/producer.py |
| `RF_HUMAN_DISCOUNT` | `"0.6"` | be cropped is removed whole (7/30 18:00/21:00 lost 6 self-heal rounds to "dropping face-leaking cuts (0)"). So DISCOUNT a has_human cut's usable seconds: it bia | agents/producer.py |
| `RF_INTRACLIP` | `"0"` | table shot) that reads as "동일 구간 무한 반복". PD: "반복으로 동영상을 짜르는게 문제". DISABLE it by default; only one-take (ONE continuous segment, not repeated) remains as the occ | agents/producer.py |
| `RF_LANDSCAPE_MODE` | `"letterbox"` | 720×1280 then upscaled by burn — lossy). Color/HDR is untouched: a plain scale preserves the HLG tag, so assemble still tone-maps HLG→SDR (see _color_prefix). K | agents/cameraman.py |
| `RF_MATERIAL_KB` | `"1"` | small brown object Leo bats on the floor is a 곶감 꼭지 he loves — it captioned it a generic '발라당'. The material bank is where these props/games live, so inject it  | agents/cameraman.py |
| `RF_MATERIAL_KB_N` | `"30"` | — | agents/cameraman.py |
| `RF_MAX_CUT_SEC` | `"28"` | long clips (duration backfill un-blinded 30-100s footage) and caption-fit used to keep the whole thing — slow render + a loose spread (2 captions dragged over 4 | agents/cameraman.py |
| `RF_MAX_SPEED` | `"1.2"` | PD 2026-06-07: fast-forward was TOO fast — clamp to a gentle max so the action stays readable (1.3x felt frantic; ~1.2x reads better). | agents/cameraman.py |
| `RF_MILESTONES` | `"1"` | PD 2026-12-01: verified "첫" milestones — so the Writer can claim "첫 눈/첫 드라이브" ONLY when this pool holds that milestone clip (our record is the truth), not as an | agents/producer.py |
| `RF_MILESTONES_LAZY_BACKFILL` | `"1"` | Lazy build on first use (free — reads existing tags). A periodic/nightly refresh (geo pattern) picks up new clips later; milestones are historical EARLIESTS so  | agents/milestones.py |
| `RF_MIN_CLIP_SECONDS` | `"1.5"` | PD 2026-07-23: also drop sub-second burst fragments (see _drop_tiny_clips) so a Live-Photo capture can't be picked as a one-take clip. | agents/producer.py, scripts/_diag_0913_state.py |
| `RF_MIN_CONTENT_SECONDS` | `"13"` | 8/6: floor 11 let an 11.5s single clip through → a 15.5s episode PD called "너무 짧아". Recent RF episodes are 17–61s (median 36, 0% under 16s), so raising the floo | agents/producer.py |
| `RF_MIN_CUTS` | `"2"` | has_human backfill below would permanently exclude those (good) clips, eroding the pool. So when the gate would empty the episode, treat it as a hallucination:  | agents/cameraman.py |
| `RF_MIN_SECONDS` | `"14"` / `"16"` | — | agents/cameraman.py, agents/producer.py |
| `RF_MOMENT_DEDUP` | `"1"` | 22:54:59 wall clip for one slot and a 22:55:02 one for another as if different events (the asset-id cooldown only excluded the exact id, not its 3-seconds-later | agents/producer.py |
| `RF_ONETAKE_COOLDOWN` | `"1"` | "other window" looks IDENTICAL ("어제 영상에 자막만 바꾼 것"), so the recent cooldown excludes the WHOLE clip. Per-segment reuse applies only AFTER the clip exits cooldown | agents/producer.py |
| `RF_ONETAKE_EXCLUDE_HUMAN` | `"1"` | single-long-clip concepts whose only clip was face-leaking). The pool is ~76% human-free, so a one-take must be drawn from a CLEAN clip; a human clip still serv | agents/producer.py |
| `RF_ONETAKE_MAX_SEC` | `"16"` | — | agents/producer.py |
| `RF_ONETAKE_MIN_SEC` | `"12"` | render feasibility: low-motion reads as a still (ken-burns only, never an action lead); long originals can carry a whole episode if one of them tells the story. | agents/cameraman.py, agents/producer.py |
| `RF_ONETAKE_RATE` | `"0.3"` | — | agents/producer.py |
| `RF_ORPHAN_REROLL` | `"1"` | — | agents/launch_selfheal.py |
| `RF_OUTING_DEDUP` | `"0"` / `"1"` | — | agents/launch.py, agents/producer.py |
| `RF_OUTING_RICH_MIN` | `"4"` | outing (same day+place, already past cooldown = never shipped as an event) from the over-used-location demotion/cap. Variety comes from picking a DIFFERENT outi | agents/producer.py |
| `RF_OVERUSED_LOC_CAP` | `"0.34"` | Hard scarcity cap so the Writer can't fill with over-used locations (reorder alone wasn't enough — it kept picking home). Only when there's a real fresh pool to | agents/producer.py |
| `RF_PANSCAN` | `"1"` | 720×1280 then upscaled by burn — lossy). Color/HDR is untouched: a plain scale preserves the HLG tag, so assemble still tone-maps HLG→SDR (see _color_prefix). K | agents/cameraman.py |
| `RF_PAN_FRACTION` | `"0.5"` | CENTERED partial sweep across the middle `frac` of the available width, so the subject (usually centre-framed) stays in view while the sides are revealed — a fu | agents/cameraman.py |
| `RF_PET_NAME_FIX` | `"1"` | — | agents/cameraman.py |
| `RF_PET_VISIBILITY_GATE` | `"1"` | 1b. DROP pet-absent cuts (human/scenery only — our pet is not the visible subject). | agents/cameraman.py |
| `RF_PHOTO_FLASH` | `"0"` | KEEPS its (grounded) caption, NOT a 0.5s flash. The content still rides on video cuts at full length; photos accent with ken-burns (zoom/pan) + cross-dissolve.  | agents/cameraman.py |
| `RF_PHOTO_FLASH_SEC` | `"0.5"` | second ken-burns story cut (that reads static/생성형 and pads the concept off-target, the 풀먹방→낮잠사진 drift). So when the episode has ≥1 real video cut, every photo c | agents/cameraman.py |
| `RF_PHOTO_MAX_SEC` | `"3.5"` | PD 2026-12-05 (Y1gM9aeXLh0 "그 앞에 사진들만 긴것도 어색"): a still held for its FULL writer duration (6-8s) reads as a draggy frozen slide — a ken-burns still has far less | agents/cameraman.py |
| `RF_PHOTO_MODE` | `"kenburns"` | character drift — drift comes ONLY from Seedance photo_i2v GENERATION. For real_footage, default to ken-burns of the REAL photo so same-location photos are usab | agents/cameraman.py, agents/producer.py |
| `RF_PHOTO_POOL_MAX` | `"40"` | PD 2026-09-07 (token cost): photos are the SECONDARY, video-first pool — used only for occasional same-location past↔present ken-burns bridges, rarely more than | agents/producer.py |
| `RF_PHOTO_RAG` | `"1"` | PD 2026-11-10: pull STORY-RELEVANT photos (location/time/subject) for THIS episode via the embedding RAG and place them FIRST — the diversity sample is concept- | agents/producer.py |
| `RF_PHOTO_RAG_K` | `"40"` | — | agents/producer.py |
| `RF_PROMPT_CACHE` | `"1"` | — | agents/producer.py |
| `RF_PROPOSE_DAILY_MAX` | `"16"` | today's propose calls in the shared ledger (survives the self-heal subprocess boundary) and STOP once the ceiling is hit — leave the slot EMPTY rather than grin | agents/producer.py |
| `RF_PUNCHUP_FABGUARD` | `"1"` | — | agents/cameraman.py |
| `RF_RECENCY_B14` | `"1.2"` | — | agents/producer.py |
| `RF_RECENCY_B30` | `"0.6"` | — | agents/producer.py |
| `RF_RECENCY_B60` | `"0.2"` | — | agents/producer.py |
| `RF_RECENCY_BONUS` | `"1"` | fresh tiers (A/B are ≤RF_DIVERSE_RECENT_DAYS); memory-lane (C) is ~0 and still served by archive_videos. Tuned to match, not wildly exceed, pd_notes so owner-de | agents/producer.py |
| `RF_RECENT_PUBLISH_COOLDOWN_DAYS` | `"21"` | Recently-PUBLISHED clips stay visible to viewers far longer than the old 7d window — the 11-14 re-upload reused a clip published 12 days earlier (11-02), outsid | agents/launch.py, agents/producer.py |
| `RF_RENDER_CLIP_PREFLIGHT` | `"1"` | dropped cut takes its own caption, no mismatch), ZERO LLM. Only if NOTHING renders do we fall through to the existing reroll. (content_gutted — coherence droppi | agents/producer.py |
| `RF_REUSE_MIN_WINDOW` | `"6"` | the Writer is handed its used windows (recently_used_segments) and picks a fresh one. "used" = UPLOADED windows only (reconcile to YouTube reality, not failed a | agents/producer.py |
| `RF_REWRITE_EXHAUSTION_STOP` | `"1"` | for nothing. This is a GENERATOR convergence stall, NOT pool exhaustion — the pool is ~3.6k usable clips (PD 2026-12-01); the Writer just isn't widening its sel | agents/producer.py |
| `RF_SCENE_MOTIF_COOLDOWN` | `"1"` | can publish-time-interleave the couch run (the 21:00 tree ending sat after the 18:00 couch), so "N of the last WINDOW endings share a sig" catches it where "N i | agents/launch.py |
| `RF_SCENE_MOTIF_EXEMPT_NEVERUSED` | `"1"` | all-time usage history) ∪ the durable usage ledger (orphan-safe). NB the ledger ALONE is unreliable here — it only began recording 2026-11-26 (≈41 ids) while th | agents/launch.py |
| `RF_SCENE_MOTIF_REPEAT` | `"2"` | — | agents/launch.py |
| `RF_SCENE_MOTIF_WINDOW` | `"3"` | — | agents/launch.py |
| `RF_SEGMENT_COOLDOWN_DAYS` | `os.getenv("RF_SEGMENT_RESCUE_MIN_AGE_DAY` | expansion over-shrank the pool below the writer's floor — the "(+같은 나들이) N개 하드 제외" → batch-dedup "<6 relaxing" → reject/re-propose grind that burned the Opus pr | agents/cameraman.py, agents/producer.py, agents/reviewer.py |
| `RF_SEGMENT_GATE_NORMAL` | `"1"` | If a cut reuses a clip on a window that overlaps a recently-used segment of the SAME clip → "동일 구간 반복"; re-write ONCE with the specifics ("[구간중복]" sentinel boun | agents/producer.py |
| `RF_SEGMENT_GATE_VERIFY_ONLY` | `"1"` | net. Re-running the Opus Writer here was a redundant inner re-propose — a code-checkable constraint forcing an LLM re-run, the grind root. A residual overlap is | agents/producer.py |
| `RF_SEGMENT_HISTORY_DAYS` | `"60"` | one-take path already picks a non-overlapping trim (_free_trim_start); singlepass had ONLY whole-clip cooldown, so once that expired a reused clip could come ba | agents/producer.py |
| `RF_SEGMENT_MAX_SEC` | `"6"` | — | agents/producer.py |
| `RF_SEGMENT_RESCUE` | `"1"` | RF_SEGMENT_COOLDOWN_DAYS (default 3) — "3일 동안 그 동영상 내 사용된 트림만". No min-age whole-block any more (a reused clip is never whole-blocked, only its used trim). Gate | agents/cameraman.py, agents/producer.py, agents/reviewer.py |
| `RF_SELFHEAL_REROLLS` | `"1"` | round until one lands ≥ the guard. AV (paid) still surfaces the orphan and stops. This closes the loop the pre-render footage gate can't (it estimates from raw  | agents/launch_selfheal.py |
| `RF_SELFHEAL_ROUNDS` | `"3"` | stubborn slot ~36× and still shipped it EMPTY (stubborn = the generator keeps producing the same unsatisfiable concept, e.g. a coherence-gutted cross-outing mix | agents/launch_selfheal.py |
| `RF_SLOT_MAX_SECONDS` | `"900"` | — | agents/producer.py |
| `RF_SLOT_ROTATE` | `"1"` | list, so a fixed order structurally starves the final slot (23:00 was empty every batch: it inherited the thinnest pool AND ran past the 90-min wall). Rotating  | agents/launch.py |
| `RF_SPLIT_AUTOCOMPOSE` | `"1"` | — | agents/producer.py |
| `RF_SPLIT_BLUR` | `"24"` | — | agents/cameraman.py |
| `RF_SPLIT_COMPOSE` | `"1"` | N-pane (PD 2026-11-30): triptych/quad are splits too. startswith is the robust test. | agents/producer.py |
| `RF_SPLIT_ENFORCE` | `"0"` | grind → cost runaway). Instead COMPOSE the split deterministically here: merge the distinct clips into one N-pane cut (2 상하 / 3 트립틱 / 4 쿼드, "4컷도 더 다양해야"). No Wr | agents/producer.py |
| `RF_SPLIT_FACE_CROP` | `"1"` | The iOS-Memories motion wipe (top/bottom, top←left, bottom←right, blurred no-black base, both live). Each panel zooms to the pet's FACE (detected per clip) so t | agents/cameraman.py |
| `RF_SPLIT_MAX_DUR` | `"8"` | The split now REPLACES the merged standalone cuts, so give it enough screen time to read all panels and to keep the episode's length (a 5s panel-packed split is | agents/producer.py |
| `RF_SPLIT_MAX_PANES` | `"4"` | Need ≥3 distinct clips: merge up to (len-1) into the split and LEAVE ≥1 distinct as a normal cut for episode length (a lone ~5s split is too short for an 18s RF | agents/producer.py |
| `RF_SPLIT_MEANINGFUL_GATE` | `"1"` | frame what the panels share. The deterministic composer must honour the SAME bar the manual Director path already states (director_realfootage.md: "compose a sp | agents/producer.py |
| `RF_SPLIT_MIN_DUR` | `"1.5"` | — | agents/cameraman.py |
| `RF_SPLIT_MOTION` | `"1"` | Multi-pane (3/4) uses a robust STATIC grid; the motion wipe stays 2-pane-only. | agents/cameraman.py |
| `RF_SPLIT_MOTION_VARY` | `"1"` | PD 2026-11-17: vary the sweep motion per split (여러 모션). Deterministic by the primary clip path (stable on re-render, differs across episodes/footage) unless the | agents/cameraman.py |
| `RF_SPLIT_NUDGE` | `"1"` | defaults to cross-cutting the two pets (허용≠행동 — permission alone didn't move it: "랴니는 뛰고 레오는 버팅기고" shipped as sequential cuts, 0 splits). When the concept READS | agents/producer.py |
| `RF_SPLIT_PANEL_CAPTION` | `"1"` | 하고 아래는 설명도 안 하고"). Mirror the manual Director path (writer_director split_caption): install a caption that narrates each panel's subject in turn across the spli | agents/producer.py |
| `RF_SPLIT_PROM_TIMEOUT` | `"30"` | — | agents/cameraman.py |
| `RF_SPLIT_WIDE_SPEED` | `"1.6"` | A wide/non-prominent panel plays faster so its subject's face-moment scans into the window (PD 2026-11-13); a close-up that's already good stays 1×. | agents/cameraman.py |
| `RF_SPLIT_WIPE_SEC` | `"0.5"` | — | agents/cameraman.py |
| `RF_STALE_FALLBACK` | `"1"` | UNUSED clips, ALREADY in `filtered` (not cooled, repeat_ratio 0 → reviewer passes). So prefer fresh, then degrade to old-unused; re-admit recently-used clips ON | agents/producer.py |
| `RF_STRUCTURE_GATE` | `"1"` | Structure gate: a clip reused across non-adjacent cuts, or a body over the length budget, is "fixed" downstream only destructively (collapse scrambles the arc,  | agents/producer.py |
| `RF_STRUCTURE_GATE_VERIFY_ONLY` | `"1"` | regardless. So the Opus re-propose for pure-structure is optional churn → verify-only. But an ERA-mix whose auto-label FAILED (_era_violation) or a both-pet vio | agents/producer.py |
| `RF_STRUCTURE_MAX_TRIES` | `"1"` | — | agents/producer.py |
| `RF_SUBJECT_TAIL_TRIM` | `"1"` | — | agents/cameraman.py |
| `RF_TAIL_MIN_SEC` | `"3.0"` | — | agents/cameraman.py |
| `RF_TEMPORAL_GATE` | `"1"` | PD 2026-06-16: deterministic TEMPORAL-coherence gate. The NON-NEGOTIABLE STEP 1.4 rule (mixed-period clips MUST be time-anchored; never frame an archival montag | agents/producer.py |
| `RF_THEME_COOLDOWN` | `"1"` | above compares surface tokens; a water/간식/etc. theme that recurs under a different word slips it. Canonicalize to the theme cluster and re-propose once if it ai | agents/producer.py |
| `RF_THEME_COOLDOWN_DAYS` | `"3"` | water-only day keeps its clips and ships via the downstream exhaustion-waive instead of starving. both-pet is a priority-not-requirement, so deferring a cooled  | agents/producer.py |
| `RF_THEME_COOLDOWN_EXHAUST_WAIVE` | `"1"` | relaxed the clip pool to its floor (<6 fresh), it stamped the concept _pool_exhausted and let a same-theme concept through rather than empty the slot. The check | agents/producer.py, agents/reviewer_macro.py |
| `RF_THEME_POOL_CAP` | `"1"` | water-only day keeps its clips and ships via the downstream exhaustion-waive instead of starving. both-pet is a priority-not-requirement, so deferring a cooled  | agents/producer.py |
| `RF_TOD_MATCH` | `"1"` | PD 2026-07-16: match footage time-of-day to the slot's time-of-day (a 밤 clip must not lead a 12:30 lunch slot). Soft ordering, not a hard drop — a mismatched cl | agents/producer.py |
| `RF_TRANSITION_GRAMMAR` | `"0"` | PD 2026-11-12 RF visual grammar: deterministic per-cut dissolve lengths (era-jump long / photo gentle / same-outing tight) instead of a uniform 0.4s. OFF by def | agents/cameraman.py, agents/caption_salvage.py |
| `RF_TRIM_LEVEL_COOLDOWN` | `"1"` | the Writer is handed its used windows (recently_used_segments) and picks a fresh one. "used" = UPLOADED windows only (reconcile to YouTube reality, not failed a | agents/producer.py |
| `RF_TRIM_PROXY` | `"1"` | this OVERWRITES the proxy-downscaled trim output, so a 720 here would reintroduce the lossy 720→1080 upscale at burn and contradict the _trim_real_footage_clips | agents/cameraman.py |
| `RF_UPLOAD_MIN_GUARD` | `"1"` | salvage RE-ASSEMBLES without it and manual builds skip it — so guard at the UPLOAD choke point instead, where render + salvage + manual all funnel. Refuse to SC | agents/producer.py |
| `RF_USED_CLIP_ALLTIME` | `"1"` | 7/5 episode because it fell off the 4-episode window. Exclude EVERY uploaded RF episode's clips (all-time); the pool is large (~1.7k videos) so fresh material r | agents/producer.py |
| `RF_VALID_PET_NAMES` | `"1"` | primary enforcement; canon.correct_preleo_pet_names_text stays as the $0 verify-only backstop. Root of the "고양이 고양이" doubling: Writer named 레오 on a pre-Leo clip | agents/producer.py |
| `RF_VISUAL_COOLDOWN` | `"0"` | the all-time FILE cooldown (_recently_used_rf_assets, RF_USED_CLIP_ALLTIME) never re-airs the same clip, and the TRIM/segment cooldown (_recently_used_rf_segmen | agents/producer.py |
| `RF_VISUAL_COOLDOWN_NEARDUP` | `str(_ND` | — | agents/producer.py |
| `RF_VISUAL_COOLDOWN_NEVERUSED_EXEMPT` | `"1"` | pre-Leo 2016 archive fallback while 100+ fresh never-used clips (incl. recent Leo) sat look-alike-blocked. So the visual gate applies only to clips we've actual | agents/producer.py |
| `RF_WEATHER_WEAVE` | `"1"` | — | agents/cameraman.py |
| `RF_XFADE_DUR` | `"0.4"` | — | agents/cameraman.py |
| `RF_XFADE_LONG` | `"0.7"` | — | agents/cameraman.py |
| `RF_XFADE_PHOTO` | `"0.5"` | — | agents/cameraman.py |
| `RF_XFADE_TIGHT` | `"0.25"` | — | agents/cameraman.py |
| `SCENE_REF_CLEAN_CHECK` | `"1"` | — | agents/cameraman.py |
| `SCENE_REF_OVERRIDE` | `""` | 0. Explicit override (PD 2026-06-14): force a specific canonical empty-room image so every cut shares the SAME room. The set_anchor → library lookup occasionall | agents/cameraman.py |
| `SEEDANCE_MAX_CALLS` | `"40"` | PD 2026-06-10 COST GUARD: hard per-process Seedance ceiling. | agents/cameraman.py |
| `SEEDANCE_MODEL` | `"dreamina-seedance-2-0-fast-260128"` / `DEFAULT_MODEL_SEEDANCE` | "duration not valid for ... in i2v" (verified). So per-cut RENDER length can't be shortened on the fast model; EPISODE length is controlled by POST-TRIMMING eac | agents/cameraman.py, scripts/_fix_0815_2100_cut5.py, scripts/_fix_0921_0800_cut4_genitalia.py +1 |
| `SELFHEAL_DETERMINISTIC_DIAG` | `"1"` | does not exist). The REAL, measured bottleneck is almost always the cooldown/filter stack over-thinning the eligible pool — and it is logged as explicit counter | agents/launch_selfheal.py |
| `SELFHEAL_DROP_TIMELY` | `—` | Seedance can't visually implement it → giri_fail every round → the 08:00 slot ships EMPTY (only 3/day). An empty slot is worse than a non-timely AV, so self-hea | agents/launch.py, agents/launch_v2.py |
| `SELFHEAL_ESCALATE_AT` | `"3"` | — | agents/launch_selfheal.py, agents/selfheal_feedback.py |
| `SELFHEAL_FEEDBACK` | `"1"` | escalation threshold) so THIS batch's proposer steers away from the failing shape from its first draft. Classes AT the threshold are NOT nudged here — they surf | agents/launch.py, agents/launch_selfheal.py |
| `SELFHEAL_FEEDBACK_STORE` | `str(STORE` | — | agents/selfheal_feedback.py |
| `SELFHEAL_FEEDBACK_WINDOW_DAYS` | `"14"` / `'14'` | — | agents/launch_selfheal.py, agents/selfheal_feedback.py |
| `SELFHEAL_KEEP_TIMELY` | `—` | can't render → giri_fail every round → 08:00 ships EMPTY (only 3/day, recurring). After the timely concept has failed a couple renders, drop the timely requirem | agents/launch_selfheal.py |
| `SELFHEAL_MAX_SECONDS` | `"5400"` / `'5400'` | HARD batch wall-clock cap (PD 2026-09-11 runaway): RF self-heal runs up to 6 rounds and each RF attempt is a SLOW streamed re-write + render + Giri, so a batch  | agents/launch_selfheal.py |
| `SELFHEAL_REROLL` | `"1"` | The cost rule that made it terminal was about not re-rendering the SAME broken concept every round. So allow exactly ONE re-roll with a COMPLETELY FRESH concept | agents/launch_selfheal.py |
| `SENIOR_DIRECTOR_REROLLS` | `"2"` | — | agents/senior_director.py |
| `SEQ_QUALITY` | `"0.65"` | scores (first live attempt scored 4/10 and self-heal had to gut it). So they are BUILT + READY but do NOT auto-enter live batches until PD reviews the style and | scripts/build_photo_sequences.py |
| `SKIP_VALIDATOR_RETRY` | `"0"` | — | agents/writer_director.py |
| `SLACK_APP_TOKEN` | `—` | — | scripts/slack_listener.py |
| `SLACK_BOARD_CHANNEL` | `—` | — | scripts/process_board_escalations.py |
| `SLACK_BOT_TOKEN` | `""` / `—` | Slack wiring (PD 2026-06-10): post to the workroom + open per-slot threads, exactly like launch.main — without this the self-heal run was stdout-only and nothin | agents/board_progress.py, agents/launch.py, agents/launch_selfheal.py +10 |
| `SLACK_GCS_MIRROR` | `"1"` | mirror FIRST and INSERT only if it succeeded — a failure SKIPS the row (no orphan) and leaves the Slack file to be re-ingested next run (no dedup row blocks the | scripts/slack_sync.py |
| `SLACK_GRANDMOMPAPA_CHANNEL` | `"C0BASN221UL"` | — | scripts/_backfill_grandma_photo_refs.py, scripts/_remap_grandma_desc.py, scripts/grandmompapa_nudge.py |
| `SLACK_PD_USER_ID` | `"U0B166M9C9F"` | PD 2026-07-23 the counter resets at each render_card, so this bounds one episode's runaway, not the whole process. The 25-min timeout + single-flight lock still | scripts/process_board_escalations.py |
| `SLACK_VERBOSE` | `"0"` | ("[3/6] Seedance …", "[1c/3] Burning …") are ~40/batch of pure play-by-play noise ("슬랙 메시지 너무 많아 보기 힘들어"). They still print + feed the classifier above; we just | agents/launch.py, agents/launch_selfheal.py |
| `SLACK_WORKROOM_CHANNEL` | `—` | channel, then let each slot open its OWN thread (4 threads/day) for its progress + result mp4 + `/veto`. Day-level progress_cb posts to the channel (un-threaded | agents/bandit.py, agents/launch.py, agents/launch_selfheal.py +8 |
| `SLOT_COLLISION_GUARD` | `"1"` | Enforce it HERE, where all scheduling funnels: if another uploaded card already owns this publish_at, keep the incumbent and SKIP this upload (loud log, never s | agents/producer.py |
| `SORA_POLL_TIMEOUT` | `"1200"` | sora-2 큐가 적체될 때 10분으로는 자주 부족 — 기본 20분으로 늘리고, 필요하면 SORA_POLL_TIMEOUT 환경변수로 override. | scripts/animate_hero.py |
| `STAGE_TIMING` | `"0"` | — | agents/stage_timing.py |
| `STILL_ASPECT` | `"9:16"` | nano-banana honors a 9:16 request via imageConfig (Shorts = vertical) | scripts/gen_still_multiref.py |
| `STRUCT_OUT_GEMINI` | `"1"` | — | agents/mv_ref_director.py, scripts/video_actions.py |
| `STRUCT_OUT_OPENAI` | `"1"` | — | agents/openai_vision.py |
| `SUNO_API_BASE` | `"https://api.sunoapi.org"` | — | scripts/gen_song.py, scripts/make_mv.py |
| `SUNO_API_KEY` | `—` | Poll generously — Suno usually finishes in 1-3 min; cap so a stuck job can't hang forever. | scripts/gen_song.py, scripts/make_mv.py |
| `SUNO_CALLBACK_URL` | `"https://example.com/suno/callback"` | we poll record-info instead of hosting a callback; gateways still require the field. | scripts/gen_song.py |
| `SUNO_MODEL` | `"V6"` | — | scripts/gen_song.py |
| `SUNO_POLL_MAX_SECONDS` | `"480"` | Poll generously — Suno usually finishes in 1-3 min; cap so a stuck job can't hang forever. | scripts/gen_song.py |
| `SUNO_POLL_SECONDS` | `"8"` | Poll generously — Suno usually finishes in 1-3 min; cap so a stuck job can't hang forever. | scripts/gen_song.py |
| `SUNO_USER_AGENT` | `"Mozilla/5.0 (Macintosh; Intel Mac OS X ` | Cloudflare in front of the gateway bans python-urllib's default signature (Error 1010). A normal browser UA clears the bot check. | scripts/gen_song.py |
| `TAG_ALLOW_TRUNCATED` | `"1"` | Match the tagging path: a slightly-truncated JPEG still hashes fine (content is intact bar a few tail bytes) rather than being dropped as skipped_missing/failed | agents/visual_hash.py, scripts/tag_assets_vlm.py |
| `TAG_GCS_FETCH` | `"1"` | GCS-first fetch (parity with the render path's _ensure_local): on the VM, fresh slack/icloud clips live only in GCS, not on local disk. Without this, the whole  | scripts/tag_assets_vlm.py |
| `THEME_CLUSTER_COOLDOWN` | `"1"` | (수영장 → 바다 → 계곡) slips it — exactly the "쿨다운이 물/수영 못 잡음" PD flagged. Canonicalize the title to its theme CLUSTER and nudge a rewrite if that cluster aired within | agents/reviewer_macro.py |
| `THEME_CLUSTER_COOLDOWN_DAYS` | `os.getenv("RF_THEME_COOLDOWN_DAYS", "3"` | PD 2026-12-02 theme-CLUSTER cooldown input: clusters (water/…) aired in the SHORT window (3d), canonicalized so 수영장/바다/계곡 count as one '물' theme the token coold | agents/reviewer_macro.py |
| `THEME_COOLDOWN` | `"1"` | relaxed the clip pool to its floor (<6 fresh), it stamped the concept _pool_exhausted and let a same-theme concept through rather than empty the slot. The check | agents/reviewer_macro.py |
| `THEME_COOLDOWN_DAYS` | `"14"` | PD 2026-11-17 distinctive-theme cooldown inputs: the full-history corpus (for token document-frequency → staple vs distinctive) + the recency window a repeat mu | agents/reviewer_macro.py |
| `THEME_COOLDOWN_DISTINCTIVE_MAX` | `"6"` | — | agents/reviewer_macro.py |
| `TITLE_CAPTION_GUARD` | `"1"` | clip). If the final title shares ZERO distinctive content nouns with the burned captions, it's ungrounded → fall back to a caption-derived title. Conservative ( | agents/producer.py |
| `TITLE_CAST_GUARD` | `"1"` | PD 2026-10-29: title↔CAST subject gate. The guard above compares title vs CAPTIONS, but when the concept imagines the wrong pet (박쥐 '레오' over Ryani-only costume | agents/producer.py |
| `TMPDIR` | `"/tmp"` | — | agents/openai_vision.py |
| `TOPUP_DAYS_AHEAD` | `"2"` | — | agents/slot_topup.py |
| `TOPUP_MAX_SECONDS` | `"1800"` | batch 5400s), but topup loops it PER gap — 4 gaps × up to 5400s = a 6-hour runaway (the 9/23 topup ground 2.25h grinding empty slots, un-killable from Slack). B | agents/slot_topup.py |
| `USE_CLIP_ACTIONS` | `"1"` | — | agents/clip_actions.py |
| `USE_CLIP_KNOWLEDGE` | `"0"` | + material-typed beats + audio events + the frame-truth(subjects_in_video) vs pd_notes(pd_verified) separation. Stored in its OWN column so it can be built + ba | agents/clip_actions.py |
| `USE_GENERATED_BGM` | `"0"` | pool and keep the thin-pool widen WITHIN the generated originals — so a thin seed (1-2 tracks) isn't diluted back into the licensed library. An UN-seeded mood k | agents/cameraman.py |
| `USE_WRITER_DIRECTOR` | `"1"` | — | agents/producer.py |
| `V2_AV_DOMINANCE` | `"2.0"` | Day-2 AV feedback: a Day-1 winner is "dominant" when its early views ≥ this × the runner-up. | agents/launch_v2.py |
| `V2_AV_REROLL` | `"1"` | bad concept (e.g. a role-swap premise Giri caps, 9/30) shipped the slot empty for the whole batch. Mirror the 4-slot self-heal's SELFHEAL_REROLL: retry once wit | agents/launch_v2.py |
| `V2_BANDIT_SLOT_STEER` | `"1"` | P(best)≥THETA_STABLE AND enough observations), put the premium AV in it so the schedule finally acts on what the bandit learned (until now choose_* was computed | agents/launch_v2.py |
| `V2_BATCH_MAX_SECONDS` | `"10800"` | HARD batch wall-clock cap (mirrors the 4-slot SELFHEAL_MAX_SECONDS runaway backstop). run_v2_batch renders up to 9 RF + up to 2 AV × the reroll — bounded, but a | agents/launch_v2.py |
| `V2_CYCLE_ANCHOR_ORDINAL` | `str(dt.date(2026, 1, 1` | ── 2-day cycle ──────────────────────────────────────────────────────────── | agents/launch_v2.py, scripts/slot_ab_report.py |
| `V2_DAY1_RF` | `"5"` | Which of the 9 produced RF air on Day 1 (the rest carry to Day 2). 5 today, 4 tomorrow. | agents/launch_v2.py |
| `V2_MIN_SLOTS` | `"5"` | — | agents/launch_v2.py |
| `V2_SLOT_MODE` | `"ab"` | data can't settle it, so we MEASURE: alternate 6-slot vs 5-slot by 2-day BLOCK, phase-aligned to the produce/carry cycle so each block holds one produce + one c | agents/launch_v2.py |
| `V2_START_DATE` | `"2026-09-30"` | The first date v2 GOVERNS. Days before it were produced under the 4-slot model, so treating them as v2's 6 slots makes slot_topup see the 2 extra v2 slots (09:0 | agents/launch_v2.py |
| `V2_TREND_MUSIC` | `"1"` | — | agents/grammar_slot.py |
| `VALIDATOR_MODEL` | `_models.ANTHROPIC_LIGHT` | — | agents/writer_director.py |
| `VELOCITY_BUILD_FLOOR` | `"11.0"` | So before rendering a grammar we check the shared cast clears that grammar's motion floor; if not, skip it → standard RF fallback (never an empty slot). Story i | agents/grammar_slot.py |
| `VELOCITY_MOTION_FLOOR` | `"16.0"` | So before rendering a grammar we check the shared cast clears that grammar's motion floor; if not, skip it → standard RF fallback (never an empty slot). Story i | agents/grammar_slot.py |
| `VEO_MODEL` | `"veo-3.0-generate-001"` | — | agents/cameraman.py |
| `VEO_POLL_TIMEOUT` | `"1200"` | — | scripts/animate_hero_veo3.py, scripts/animate_hero_veo3_vertex.py |
| `VIDEO_ACTIONS_PROXY` | `"1"` | — | scripts/video_actions.py |
| `VIDEO_ACTIONS_PROXY_FPS` | `"12"` | — | scripts/video_actions.py |
| `VIDEO_ACTIONS_PROXY_H` | `"854"` | — | scripts/video_actions.py |
| `VIS_PHASH_GCS_FETCH` | `"1"` | — | agents/visual_hash.py |
| `VIS_PHASH_GCS_FETCH_MAX` | `"40"` | — | agents/visual_hash.py |
| `VIS_PHASH_NEARDUP` | `"108"` | Default near-duplicate threshold (best-frame Hamming, out of 256). Calibrated: same-scene p90≈106, different-scene p10≈112. ~108 sits in the gap. | agents/visual_hash.py |
| `VLM_FALLBACK_MODELS` | `"gemini-flash-latest"` | with an empty slot (7/9 AV 08:00+18:00). The primary model itself is fine; this only guards the intermittent case. Mirror the tag_assets fallback: retry transie | agents/reviewer.py, scripts/tag_assets_vlm.py |
| `VLM_FRAME_MAX_PX` | `"1024"` | passes were ~43% of the 9-min render). A long edge of ~1024px keeps pets/breed/water/action fully legible for judgment while cutting decode + upload. Applied ON | agents/cameraman.py |
| `VLM_GROUNDING_CACHE` | `"1"` | path, so grounding is a PURE function of (path, pd_notes, captured_iso, model-config): memoize it for the life of the process (one batch run) so a re-grounded c | agents/openai_vision.py |
| `VLM_GROUNDING_ENSEMBLE` | `"1"` | — | agents/openai_vision.py |
| `VLM_GROUNDING_FRACS` | `"0.05,0.30,0.50,0.70,0.95"` | 5 fractions across the clip. The endpoints are pulled in slightly (0.05/0.95) to dodge black lead-in / trailing frames. A cafe terrace's open sky, or a pet that | agents/openai_vision.py |
| `VLM_GROUNDING_FRAME_WIDTH` | `"1024"` | — | agents/openai_vision.py |
| `VLM_GROUNDING_IMG_DETAIL` | `"high"` | resolution is the binding constraint for small subjects — never ground off 'low'/thumbnails). ☐ FUTURE improvement (flag, not forced): switch the JSON contract  | agents/openai_vision.py |
| `VLM_GROUNDING_MAX_FRAMES` | `"10"` | in frame for ~2s falls BETWEEN the sampled frames, so no model (however big) can see him. Sample ~1 frame per SEC_PER_FRAME so longer clips get DENSER temporal  | agents/openai_vision.py |
| `VLM_GROUNDING_MIN_FRAMES` | `"6"` | in frame for ~2s falls BETWEEN the sampled frames, so no model (however big) can see him. Sample ~1 frame per SEC_PER_FRAME so longer clips get DENSER temporal  | agents/openai_vision.py |
| `VLM_GROUNDING_MODEL` | `"gpt-4o-mini"` | — | agents/cameraman.py, agents/openai_vision.py |
| `VLM_GROUNDING_MODEL_2` | `"gpt-4o-mini"` | — | agents/openai_vision.py |
| `VLM_GROUNDING_SEC_PER_FRAME` | `"2.0"` | in frame for ~2s falls BETWEEN the sampled frames, so no model (however big) can see him. Sample ~1 frame per SEC_PER_FRAME so longer clips get DENSER temporal  | agents/openai_vision.py |
| `VLM_GROUNDING_TIMEOUT` | `"90"` | Reuse the singleton OpenAI client (PD 2026-11-30 FD-leak root): a fresh client per grounding call leaked an httpx connection pool; grounding runs × cuts × frame | agents/openai_vision.py |
| `VLM_MAX_RETRIES` | `"4"` | with an empty slot (7/9 AV 08:00+18:00). The primary model itself is fine; this only guards the intermittent case. Mirror the tag_assets fallback: retry transie | agents/reviewer.py, scripts/tag_assets_vlm.py |
| `VLM_MODEL` | `"gemini-2.5-flash"` | PD 2026-06-07: bound the VLM call so a hung request can't freeze the whole render (a 57-min hang killed a shakedown). Timeout → raises → outer try returns "" (n | agents/cameraman.py, agents/cameraman_brain.py, agents/caption_salvage.py +9 |
| `VLM_TIMEOUT_MS` | `"90000"` | PD 2026-06-07: bound the VLM call so a hung request can't freeze the whole render (a 57-min hang killed a shakedown). Timeout → raises → outer try returns "" (n | agents/cameraman.py, agents/caption_salvage.py, agents/facecheck.py +4 |
| `VLM_WORKERS` | `"6"` | — | scripts/tag_assets_vlm.py |
| `WRITER_MAX_TOKENS` | `"4096"` | ────────────────────────────────────────────────────────────────────── LLM call ────────────────────────────────────────────────────────────────────── | agents/writer.py |
| `WRITER_MAX_TOKENS_CAP` | `"32000"` | the token ceiling and retry Anthropic, instead of cascading to fallbacks that are guaranteed to time out and then dump us into the legacy single-pass path. (PD  | agents/writer_director.py |
| `WRITER_MODEL` | `"claude-opus-4-7"` / `_models.ANTHROPIC_TEXT` / `—` | call LLM | agents/character_knowledge_builder.py, agents/set_knowledge_builder.py, agents/writer.py +1 |
| `YOUTUBE_AUTO_UPLOAD` | `"1"` | 9. AUTO-UPLOAD (PD 2026-06-07: 승인 후 자동 + 예약 공개). Only in the PD-approval flow (timeout_sec>0) — NOT /test (timeout=0). Schedules each episode public via publish | agents/launch.py, agents/launch_v2.py, agents/producer.py |
| `YOUTUBE_PUBLISH_HOUR` | `"18"` | ────────────────────────────────────────────────────────────────────── Main: daily_pipeline ──────────────────────────────────────────────────────────────────── | agents/producer.py |
