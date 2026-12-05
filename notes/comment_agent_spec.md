# Comment Agent — spec (PD 2026-11-12)

> PD: "댓글 남기는 에이전트 필요해. 내가 댓글을 다 못달고 있어." Engagement (replies → watch-time
> + algorithm + audience loyalty) is a real growth lever the channel is leaving on the table
> because PD can't keep up manually.

## What it does (confirmed scope)

**Find the UN-REPLIED viewer comments and reply to them** (PD 2026-11-12: "내가 댓글을 못단
것들을 찾고 거기에 다는 거") — the backlog PD can't keep up with, NOT every new comment. A comment
is a target iff **none of its replies are from our channel** (check each top-level comment's
replies for our `authorChannelId`; if PD/channel already answered it → SKIP). Reply in the
channel's pet-parent / 함미하비 character voice, grounded in the video the comment is on.

- NOT commenting on other channels (growth/outreach) — explicitly out for now.
- NOT the pinned first-comment on our uploads — **TODO, later** (PD: "아직은 필요 없을 듯").

## Approval flow (public-facing → the load-bearing decision)

**Safe categories auto-post; everything else drafts for PD approval** (PD: "안전 범주만 자동,
나머지 승인"). So the agent MUST classify before acting:

- **Auto-post (safe):** praise ("너무 귀여워요"), emoji-only, simple thanks, obvious positive
  affection. Low risk of a wrong/controversial reply.
- **Draft → PD approval (everything else):** questions (factual — could hallucinate a pet fact),
  anything emotional/sensitive, criticism/complaints, ambiguous, anything mentioning real people
  (함미하비/엄마), monetization/health/advice. When unsure → approval, never auto. (Mirror the
  caption anti-fabrication discipline: a reply that invents a pet fact is the same failure class.)

## Build components (when implemented — a focused session, not a rushed add-on)

1. **Fetch + filter to UN-REPLIED** — YouTube Data API `commentThreads.list` (part=`snippet,replies`)
   per channel video. ⚠️ needs the `youtube.force-ssl` OAuth scope (current token may only
   have upload/manage — verify + re-auth if missing). Keep a comment ONLY if **no reply under it is
   from our channel** (our `authorChannelId`) — that's PD's backlog; drop ones already answered.
   Also track already-handled comment IDs in the DB so the agent never replies twice.
   **Scan the WHOLE public catalog, not a recent window** (PD 2026-12-01): viewers comment on the
   back-catalog and on popular older uploads, not just the newest few. The original `--max-videos 30`
   cap meant every un-replied comment on an older video was invisible forever — the agent looked dead
   (always "0 backlog") while real comments sat unanswered. `max_videos <= 0` = all public videos
   (now the default), and comments are **paginated per video** (the old single 50-result page dropped
   comments on busy videos). One `commentThreads.list` per video is ~1 quota unit, so a full-catalog
   sweep (~600 videos ×2/day ≈ 1.3k units) is cheap against the 10k/day quota.
2. **Classify** — safe-vs-needs-approval (cheap LLM or rules + LLM). Err toward approval.
3. **Generate reply** — character voice, grounded in THAT video's concept/captions (reuse the
   caption grounding + character facts so it can't invent traits). KO for KO comments, EN for EN.
4. **Act** — auto-post safe via `comments.insert`; queue the rest to Slack (board channel) with
   an approve/edit affordance (mirror the pd_reviewer veto-queue pattern).
5. **Schedule = BATCH poll, not real-time** (PD 2026-11-12: "답글은 배치로 돌던지"). A periodic
   cron (run_job.sh wrapper, same pattern as every other VM job), ~1–2×/day — frequent enough that
   fans aren't left waiting, rare enough to dodge spam/rate-limit. Each run processes the whole
   un-replied backlog in one pass: collect → classify → batch-post the safe ones → batch-append the
   rest to the approval queue. **Approval is batched too** — PD reviews the queued drafts together
   in Slack and approves in bulk (don't ping per comment). Per-run cap on auto-posts + queued items;
   log auto-posted vs queued counts. Kill-switch env (OFF until smoke + PD spot-check).

## Guardrails (carry the project's hard-won rules)

- **No fabrication** — a reply must not assert a pet fact not in CHARACTER_FACTS / the video.
  Unknown → approval or a safe non-committal reply, never a guess.
- **Idempotent** — never reply to the same comment twice (seen-set in DB).
- **Kill-switch** + OFF-by-default until smoke + PD spot-check (v2-rollback discipline).
- **Rate/cost caps** — bound replies per run; log what was auto-posted vs queued.

## Status

BUILT + cron-wired (PD 2026-11-23). `agents/comment_agent.py` finds the un-replied backlog on recent
PUBLIC uploads (orphans included), auto-posts the SAFE category, and batches the rest into ONE board-
channel approval digest. Idempotent via the `handled_comments` table (never replies twice, never re-
spams the same queue). Ran manually once 2026-11-13 (4 posted); now on crontab.vm at 08:30, 15:30 &
22:30 KST (`--post --slack`) — 3×/day (PD 2026-12-04, up from 2× because fans were left waiting up to
~12h between sweeps and the audience is SEA-majority so comments land round-the-clock; the 22:30 slot
overlaps SEA prime ~23:00 KST).

- **SAFE scope** (PD 2026-11-23, widened 2026-12-04): a SHORT, clearly-positive comment auto-posts.
  The positive vocab now covers the audience's real languages — KO/EN plus Indonesian/Malay
  ("lucu", "imut", "gemes", "bagus", "keren"), Vietnamese ("dễ thương", "đáng yêu"), Spanish/
  Portuguese ("lindo", "hermoso", "fofo"), Japanese ("かわいい"), and a few high-confidence Thai/
  Tagalog/Turkish/Arabic/Russian words — because the SEA-majority audience (Indonesia ~50%) wrote
  praise the old KO/EN-only vocab shunted to the approval queue (it "wasn't auto-replying"). The
  reply itself already speaks the commenter's language (`_SYS`), so only this gate was the gap.
  ★ Safety invariant: for EVERY language added to `_AFFECTION`, the matching negation/question/
  sensitive markers are added to `_NEGATIVE`/`_QUESTION`/`_SENSITIVE`, which are checked FIRST and
  short-circuit to approval — so "tidak lucu" / "không đẹp" / "no me gusta" / "かわいくない" never get
  a cheery auto-reply. Latin short words use `\b` to avoid substring hits ('suka' in 'sukar'). When
  unsure about a language, it's left out — the default is now AMBIGUOUS (emoji), see below.
- **Three lanes** (PD 2026-12-05, "애매한건 그냥 이모지로 답해"): `classify` now returns
  `safe` / `ambiguous` / `approval`.
  - `safe` — clear, SHORT (≤40) praise → warm LLM reply, auto-posted.
  - `ambiguous` — the non-risky residual (neutral chatter, long praise, a comment we can't read
    with confidence) → **emoji-only reply, auto-posted** (deterministic, no LLM → can't say anything
    wrong). This replaced the old behaviour where everything unclear waited on PD.
  - `approval` — PD must see it; NOTHING auto-posts, not even an emoji.
  ★ The risky gates (`_NEGATIVE` / `_QUESTION` / `_SENSITIVE`) are checked FIRST and force
  `approval`, so a complaint / question / health-death-money comment never gets an auto reply of ANY
  kind. Because emoji is now the default for the residual, `_SENSITIVE` was hardened for Korean
  conjugations the stem-only regex missed (`아파`/`아픈`/`슬퍼`/`다쳤`/`수술`) — otherwise a "the cat
  looks sick" comment would have leaked to an emoji instead of reaching PD.
- **Kill-switch**: auto-posting (both the LLM and emoji lanes) is gated on
  `COMMENT_AGENT_AUTOPOST_SAFE=1` in `/etc/rianileo/deploy.env` (see config.env.example). Absent →
  nothing posts, everything just queues to Slack. OFF by default (enable after a dry-run spot-check —
  v2-rollback discipline).
- **Full-catalog scan** (PD 2026-12-01): the agent was silently capped at the 30 newest uploads
  (`--max-videos 30`), so un-replied comments on older/popular videos were never seen — 8 real
  un-replied comments sat across 6 back-catalog videos (산책냥 ×3, 카페 탐방기, 아기 레오, 여름 낮잠
  대결, 겨울 강가…) while the log read "0 backlog" every run. Fix: `max_videos <= 0` = all public
  videos (default), comments paginated per video. The `total > len(replies)` conservative skip was NOT
  the cause (a full-catalog probe found `skipped_as_truncated=0`).
- **Deploy** (fixed 2026-12-01, ef03127): `pull_deploy.sh` now reinstalls the crontab automatically
  when `deploy/crontab.vm` changes in the pull (`crontab <file>`, non-fatal). So a cadence/flag edit to
  crontab.vm ships with a plain `git push` — no manual `crontab -u rianileo` step. (Before ef03127 only
  `bootstrap.sh` installed it, which stranded the comment-agent lines and the `--max-videos` default.)
- Still TODO: pinned first-comment on our own uploads (PD: "아직은 필요 없을 듯"); an interactive
  approve/edit affordance in Slack (v1 digest is read-only — PD acts out-of-band).

cf [[harness_pairing_and_fantasy_gate]] (anti-fabrication), pd_reviewer (approval-queue pattern),
youtube/upload.py + youtube/oauth.py (API/scope).
