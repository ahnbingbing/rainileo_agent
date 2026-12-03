"""Launch batch self-heal (PD 2026-06-10).

After the launch batch runs its slots, find the FAILED / empty slots, classify
each failure, apply a safe remediation, and REGENERATE — up to N rounds (default 3).

The per-slot pipeline already self-corrects internally (Validator-block re-propose
×5, render-fail retry ×3, face-defect → real-clip swap, osxphotos serialize lock).
This OUTER loop re-runs slots that STILL fail after those, escalating the safe knobs
each round, and — for failures it cannot auto-fix — produces an LLM DIAGNOSIS
(root cause + the code file/function to fix) written to an artifact for the
agent/PD to apply.

SAFETY: this loop NEVER blind-edits source in an unattended run. Auto-applied
remediations are limited to safe env knobs (retry counts, re-propose width). A
genuine code bug is surfaced as a diagnosis artifact — the agent (or PD) reviews
and applies it, then re-runs. That is the "agent fixes the code" loop, kept safe.

CLI:
    .venv/bin/python -m agents.launch_selfheal --date 2026-06-11 --lane ai_vtuber --rounds 3
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
from pathlib import Path

log = logging.getLogger("agents.launch_selfheal")
ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "data" / "artifacts" / "selfheal"
KST = dt.timezone(dt.timedelta(hours=9))

# Ordered: first match wins. Patterns matched against the slot's captured log.
# render_error precedes giri_fail (PD 2026-07-05): the emptied-slot line is the generic
# "기리 미통과/렌더 실패 — 슬롯 비움" (both tokens, always emitted on empty), so keying
# giri_fail first mislabels a real render CRASH as giri_fail — which is TERMINAL (never
# retried), wrong for a likely-transient Seedance cut-miss. A render exception emits the
# CONCRETE "렌더 실패: <exc>" (colon) + the exception text ("cannot render", "missing
# animated mp4", …); those disambiguate a crash from a pure giri rejection. The bare
# "렌더 실패 —" of the generic line has no colon and won't match, so a genuine giri
# rejection still falls through to giri_fail.
# PD 2026-07-20 ("7/21 RF 예약이 하나도 없어"): a DETERMINISTIC content-quality gate that
# guts an episode below viability (RF coherence gate drops unrelated-outing cuts → too short;
# RF face gate drops face-leaking cuts → too few cuts) fails HARD, and self-heal used to answer
# with a futile SAME-concept re-render (render_error / asset_not_found paths) — the gate re-drops
# the identical cuts every round, so all 3 rounds die and the slot ships empty. Unlike a transient
# asset-download miss, retrying the same clips can NEVER recover; only a FRESH concept (different
# clips) can. So this class is matched FIRST and routed to the proven fresh-reroll path below.
CONTENT_GUTTED_PAT = (r"무관 outing 컷 드롭|컷간 일관성.*드롭|"
                      r"too few cuts left after dropping face-leaking|"
                      r"real_footage too short|refusing to publish a stub")
FAILURE_PATTERNS = [
    ("content_gutted",  CONTENT_GUTTED_PAT),
    ("asset_not_found", r"not found|Preprocessing photos.*failed|원본 재다운로드.*실패|No candidates"),
    ("validator_block", r"Validator blocked|건너뜀|블록"),
    ("face_defect",     r"얼굴 무결성|얼굴 왜곡|face[_ ]?defect|\borb\b"),
    ("render_error",    r"렌더 실패:|cannot render|missing animated mp4|direct render failed|Render attempt.*failed|Traceback|rc=1|EXC:"),
    ("giri_fail",       r"기리 미통과|수정 필요|폐기|미통과"),
    ("no_concept",      r"컨셉 없음|컨셉 실패"),
]


def classify_failure(logtext: str) -> str:
    for cat, pat in FAILURE_PATTERNS:
        if re.search(pat, logtext, re.IGNORECASE):
            return cat
    return "unknown"


# PD 2026-12-01: the self-heal terminal label used to say "풀 고갈"(pool exhausted) for ANY
# repeated RF failure — but the pool is ~3,669 usable clips (measured), so that label was FLAT
# WRONG and kept misleading diagnosis into "small pool" rabbit-holes. A repeated same-category
# failure means the GENERATOR keeps producing an unsatisfiable result, NOT that footage ran out.
# State the ACTUAL root per category so the log can't be misread.
_RF_FAIL_ROOT = {
    "content_gutted": "coherence 게이트가 비일관(다른 나들이) 컷을 드롭→stub(너무 짧음): 선택이 "
                      "한 나들이로 안 모임 (풀 크기 아님 — 가용 수천 클립)",
    "giri_fail":      "Giri 반려 반복(캡션↔footage 불일치 등 — 렌더물 품질)",
    "asset_not_found": "소스 클립 부재/다운로드 실패 반복",
    "face_defect":    "얼굴 무결성 게이트 반려 반복",
    "render_error":   "렌더 예외 반복",
    "no_concept":     "컨셉 생성 실패 반복",
}


def _rf_fail_root(cat: str) -> str:
    return _RF_FAIL_ROOT.get(cat, f"같은 실패({cat}) 반복")


def _remediate(category: str, round_no: int) -> str:
    """Apply a SAFE knob for the next round (no source edits). Returns a label.

    PD 2026-06-10 COST: remediation must NOT escalate Seedance spend. CHEAP failures
    (validator block / asset / no-concept — rejected BEFORE Seedance) get a wider
    re-propose. EXPENSIVE failures (render/giri/face — Seedance already spent) get
    NO retry bump — re-rendering them ×N compounded into the ~$100 runaway. They are
    left for the next self-heal round at the SAME (low) render budget. Cost across the
    self-heal run is bounded by the round count (R1/R2/R3) × AV_MAX_RETRIES=0 (one
    render per slot per round); the hard SEEDANCE_MAX_CALLS ceiling backstops each
    EPISODE render (PD 2026-07-23 the counter resets per render_card, so it no longer
    accumulates across rounds/slots — that accumulation used to let a passed slot's
    re-render starve a failed slot's budget and empty a good slot)."""
    if category == "content_gutted":
        # A deterministic content gate gutted the episode — the SAME clips will re-drop the
        # same way, so retrying this concept is futile. Widen re-propose AND (below) route to
        # a fresh-concept reroll. Cheap for RF; the whole point is different clips.
        os.environ["AV_BLOCK_REPROPOSE"] = str(min(8, 5 + round_no))
        return "결정론 게이트 gutting — 완전히 새 컨셉(다른 클립)으로 재제안 (같은 컨셉 재렌더 무의미)"
    if category in ("asset_not_found", "validator_block", "no_concept"):
        # cheap (pre-Seedance) — widen re-propose to find a renderable concept
        os.environ["AV_BLOCK_REPROPOSE"] = str(min(8, 5 + round_no))
        return f"재제안 폭 ↑ ({os.environ['AV_BLOCK_REPROPOSE']}) — 다른 자산/컨셉 (무비용)"
    if category in ("giri_fail", "render_error", "face_defect"):
        # EXPENSIVE — do NOT bump render retries (cost). Retry once at base budget.
        # PD 2026-06-11: a CAPTION-shaped giri_fail is already auto-salvaged INLINE
        # (producer rewrites captions on the existing render, $0, re-reviews) before
        # it ever reaches this outer loop — so a giri_fail arriving here is genuinely
        # NOT caption-fixable (structural: marking/face/render). Keep it terminal.
        # PD 2026-09-07: the day's 시의성(timely) AV slot forces an abstract hook Seedance often
        # can't render → giri_fail every round → 08:00 ships EMPTY (only 3/day, recurring). After
        # the timely concept has failed a couple renders, drop the timely requirement so the next
        # round proposes a NORMAL, renderable AV and the slot fills. Harmless to non-timely slots
        # (they never set require_timely). SELFHEAL_KEEP_TIMELY=1 reverts.
        if round_no >= 2 and os.getenv("SELFHEAL_KEEP_TIMELY") != "1":
            os.environ["SELFHEAL_DROP_TIMELY"] = "1"
            return ("Seedance 비용 발생 실패 — 시의성 강제 해제(렌더가능 일반 AV로 폴백) + "
                    "재시도 예산 유지(상향 금지)")
        return "Seedance 비용 발생 실패 — 재시도 예산 유지(상향 금지), 하드 ceiling 적용"
    return "일반 재시도"


def diagnose_failure(category: str, logtext: str, target: dt.date,
                     lane: str, slot: str) -> dict:
    """LLM diagnosis of a PERSISTENT failure → root cause + the code file/function
    to fix. Surfaced for the agent/PD to apply; never auto-edited here."""
    try:
        from agents.llm_cascade import call_text_cascade
        system = (
            "You are a senior engineer debugging a Python video-generation pipeline "
            "(agents/*.py, scripts/*.py). Given ONE failed launch slot's log, identify "
            "the ROOT CAUSE and the SPECIFIC code file + function to fix. Be concrete. "
            "Return ONLY JSON: {\"root_cause\":str, \"fix_file\":str, "
            "\"fix_function\":str, \"fix_summary\":str, \"risk\":\"low|med|high\"}.")
        user = (f"category={category}\nlane={lane} slot={slot} date={target}\n\n"
                f"LOG (tail):\n{logtext[-4000:]}")
        txt = call_text_cascade(system, user, max_tokens=1200).strip()
        txt = re.sub(r"^```(?:json)?\s*", "", txt)
        txt = re.sub(r"\s*```$", "", txt)
        d = json.loads(txt)
        d["category"] = category
        # PD 2026-07-23: the LLM diagnosis is a HINT, not ground truth — it confidently
        # hallucinates fix locations (07-25 12:30 RF: blamed a non-existent
        # `agents/real_footage/branding_cards.py` for what was actually a same-clip
        # collapse → too-short gutting; the real signal, "dropping branding asset", was
        # normal pool hygiene it latched onto). Verify the named file actually exists and
        # flag the diagnosis when it doesn't, so PD/the agent distrusts a fabricated path
        # instead of chasing it. Cheap deterministic check; never blocks.
        fix_file = str(d.get("fix_file") or "").strip()
        if fix_file:
            try:
                exists = (ROOT / fix_file).exists()
            except Exception:
                exists = False
            d["fix_file_exists"] = exists
            if not exists:
                d["low_confidence"] = True
                d["diag_warning"] = (
                    f"⚠️ 진단이 지목한 파일 `{fix_file}`이 저장소에 없음 — LLM 환각 가능성 "
                    f"높음. root_cause를 코드/로그로 재검증하고 지목 경로를 그대로 믿지 말 것.")
        # PD 2026-12-03: deterministic pool-exhaustion OVERLAY. For RF content/giri/no-concept
        # failures the LLM fix_file hallucinates (e.g. agents/real_footage_storyteller.py, which
        # does not exist). The REAL, measured bottleneck is almost always the cooldown/filter stack
        # over-thinning the eligible pool — and it is logged as explicit counters. Extract those
        # deterministically and, when present, override the guess with a REAL file + the measured
        # numbers so the escalation is actionable instead of a fabricated path. SELFHEAL_DETERMINISTIC_DIAG=0 reverts.
        if os.getenv("SELFHEAL_DETERMINISTIC_DIAG", "1") != "0" and category in (
                "content_gutted", "giri_fail", "no_concept"):
            parts, theme_hit = [], False
            for key, pat, label in (
                ("motif", r"ending motif.*?blocked (\d+) clips", "장면-모티프 쿨다운 {v}클립 차단"),
                ("clip", r"clip cooldown: seeded (\d+)", "클립 쿨다운 {v}제외"),
                ("avail", r"dropped (\d+) unavailable", "가용불가 {v}드롭"),
                ("tag", r"Done: 0 tagged, (\d+) errors", "신선 태깅 {v}실패(인입 고갈)"),
                ("theme", r"theme-cooldown → fail \(token=(\S+)", "구별-테마 쿨다운(token={v})"),
                ("floor", r"cooldown left only (\d+) clips", "쿨다운 후 {v}클립(<floor)"),
            ):
                m = re.search(pat, logtext)
                if m:
                    parts.append(label.format(v=m.group(1)))
                    theme_hit = theme_hit or key == "theme"
            if parts:
                d["measured_bottleneck"] = "; ".join(parts)
                d["root_cause"] = ("[측정] 신선/가용 풀이 쿨다운·필터로 과잉 축소 → 유효 컷 부족: "
                                   + "; ".join(parts) + ". (LLM 추정 fix_file 대신 로그 측정치)")
                d["fix_file"] = "agents/reviewer_macro.py" if theme_hit else "agents/launch.py"
                d["fix_function"] = ("distinctive_theme_cooldown / scene-motif·pool 고갈-인지 완화")
                d["fix_file_exists"] = True
                d["low_confidence"] = False
                d["deterministic"] = True
                d.pop("diag_warning", None)
        return d
    except Exception as e:
        return {"category": category, "root_cause": f"(LLM diagnose failed: {e})"}


def run_with_selfheal(target: dt.date, *, max_rounds: int = 3,
                      lane_filter: str | None = None, slot_filter: str | None = None,
                      do_upload: bool = True, progress_cb=None) -> dict:
    """Run the launch slots; re-run failed ones with remediation up to `max_rounds`.
    Returns {done, failed, diagnoses}."""
    from agents.launch import launch_pipeline, effective_assignments

    # Slack wiring (PD 2026-06-10): post to the workroom + open per-slot threads,
    # exactly like launch.main — without this the self-heal run was stdout-only and
    # nothing showed up in the Slack workroom.
    slack_client = slack_channel = None
    try:
        _ch = os.environ.get("SLACK_WORKROOM_CHANNEL")
        _tok = os.environ.get("SLACK_BOT_TOKEN")
        if _ch and _tok:
            from slack_sdk import WebClient
            slack_client = WebClient(token=_tok)
            slack_channel = _ch
            slack_client.chat_postMessage(
                channel=_ch,
                text=(f":wrench: *self-heal* {target.isoformat()} "
                      f"{lane_filter or ''} {slot_filter or ''} — 실패 슬롯 분석→재생성 "
                      f"(최대 {max_rounds}회, 슬롯별 쓰레드에서 진행상황·결과)"))
    except Exception as e:
        log.warning("self-heal slack wiring failed (stdout only): %s", e)

    # PD 2026-09-27: v2 senior-director 6-slot batch. When LAUNCH_MODEL=v2 the whole batch is
    # produced by launch_v2.run_v2_batch (produce-day 9RF+1AV → carry-day 4RF+2AV), which owns its
    # own render/schedule/carry-pin + summary. The 4-slot self-heal loop below is bypassed
    # entirely. A single-slot re-render (--lane/--slot) still uses the per-slot path (it works in
    # both models). Flag off → this branch is skipped and the live 4-slot path is byte-identical.
    try:
        from agents import launch_v2
        if launch_v2.active_for(target) and not lane_filter and not slot_filter:
            return launch_v2.run_v2_batch(
                target, do_upload=do_upload, progress_cb=progress_cb,
                slack_client=slack_client, slack_channel=slack_channel)
    except Exception as e:
        log.exception("launch_v2 branch failed — falling back to 4-slot self-heal: %s", e)

    def cap(m, buf=None):
        if buf is not None:
            buf.append(m)
        # PD 2026-10-01: drop granular pipeline STEP lines ("[3/6] Seedance …") from Slack —
        # they still feed buf (classifier) but don't spam the workroom. Milestones/warnings/
        # results still post. SLACK_VERBOSE=1 restores all.
        _noisy = bool(re.search(r"\[\d+[a-z]?/\d+\]", m)) and os.getenv("SLACK_VERBOSE", "0") != "1"
        if slack_client and slack_channel and not _noisy:
            try:
                slack_client.chat_postMessage(channel=slack_channel, text=m)
            except Exception:
                pass
        # Roadmap B: also stream milestones into PD's board thread when a board rerender
        # set BOARD_PROGRESS_* on the env (filtered to milestones inside the helper).
        try:
            from agents.board_progress import post_board_progress
            post_board_progress(m)
        except Exception:
            pass
        if progress_cb:
            progress_cb(m)

    assignments = effective_assignments(target)
    if lane_filter:
        assignments = [(l, h) for l, h in assignments if l == lane_filter]
    if slot_filter:
        assignments = [(l, h) for l, h in assignments if h == slot_filter]
    want = list(dict.fromkeys(assignments))  # ordered-unique (lane, slot)
    # PD 2026-07-24: DON'T re-make a slot that ALREADY has a video scheduled. The batch
    # rendered all 4 day_assignments blindly, so any slot already filled — by a prior batch,
    # a re-run, or a manual fill — got a SECOND video piled on the same timeslot (07-25 hit
    # 9 videos across 4 slots; 07-24 had 6). The schedule is ground truth: read the LIVE
    # YouTube schedule for the target day and drop already-filled slots so ONLY empty slots
    # are produced. Scoped to the unfiltered daily batch (the 03:00 cron) — an explicit
    # --slot/--lane redo is a deliberate replace and bypasses this. LAUNCH_SKIP_FILLED=0 reverts.
    if (os.getenv("LAUNCH_SKIP_FILLED", "1") != "0" and do_upload
            and not slot_filter and not lane_filter):
        try:
            from agents import reconcile as _rec
            from agents.producer import _db as _pdb
            from agents.slot_topup import slot_occupancy
            # YouTube truth incl. already-PUBLIC videos (list_scheduled_videos returned only
            # future-private ones, so a public-filled slot read as EMPTY and got piled on). Snap to
            # THIS target's grid (v2 branch already returned for v2-active dates, so here it's a
            # 4-slot date even when the flag is on — pass its 4-slot grid explicitly).
            _occ = slot_occupancy({target.isoformat()},
                                  slots=sorted({h for _, h in assignments}))
            with _pdb() as _con:
                _known_vids = _rec._card_video_ids(_con)
            _filled = set()
            _orphan_slots: list = []      # slots filled by a card-LESS video (재사용/수동 의심)
            for (_d, _slot), _info in _occ.items():
                if _d != target.isoformat():
                    continue
                if _info["video_id"] in _known_vids:
                    _filled.add(_slot)            # legit card-backed episode → skip (correct)
                else:
                    _orphan_slots.append((_slot, _info["video_id"], _info.get("title", "")))
            # PD 2026-08-02: a slot filled by a card-LESS ORPHAN (a reused/manual upload that
            # bypassed the card pipeline — clip-cooldown & dedup never ran on it) used to be
            # counted as a normal fill and SILENTLY skipped, so the orphan stayed live (8/3
            # 08:00 = a re-used swimming clip). Surface it LOUDLY so PD can veto and let the
            # next batch produce a proper episode. We still skip producing over it here (a
            # second video would double-book the slot) — but auto-vetoing is intentionally
            # NOT done, since a rare PD-placed manual video is also card-less and must not be
            # auto-deleted. `python -m agents.reconcile --veto` is the deliberate cleanup.
            for _sl, _vid, _tt in _orphan_slots:
                _filled.add(_sl)
                cap(f":rotating_light: {target.isoformat()} {_sl} 슬롯이 *카드 없는 orphan* "
                    f"영상으로 차 있음(재사용/수동 업로드 의심 — cooldown·중복가드 우회): "
                    f"`{_vid}` '{_tt[:40]}'. PD가 veto하면 다음 배치가 정상 영상으로 채웁니다 "
                    f"(`python -m agents.reconcile --veto`).")
            if _filled:
                _kept = [(l, h) for (l, h) in want if h not in _filled]
                if len(_kept) < len(want):
                    cap(f":information_source: {target.isoformat()} 이미 예약된 슬롯 "
                        f"{sorted(_filled)} 건너뜀 — 빈 슬롯 "
                        f"{[h for _, h in _kept] or '없음(전부 채워짐)'}만 생성 (중복 방지)")
                want = _kept
        except Exception as e:
            log.warning("slot-fill check failed (making all slots): %s", e)
    done: dict[tuple, dict] = {}
    diagnoses: list[dict] = []
    fail_info: dict[tuple, dict] = {}  # (lane,slot) → {cat, rem, terminal} for the final summary
    # PD 2026-06-10 COST: a slot whose failure already SPENT Seedance (rendered then
    # failed Giri / face gate) is TERMINAL — re-rendering it every round is what
    # compounded to ~$100. It's saved for PD review (save-AV) and NOT retried. Only
    # CHEAP failures (validator block / asset / no-concept — rejected before Seedance)
    # keep retrying across rounds.
    EXPENSIVE = {"giri_fail", "face_defect"}
    terminal: set = set()
    # PD 2026-07-14 ("왜 4개를 다 못 만들어"): an EXPENSIVE fail (rendered then failed Giri/face)
    # used to be immediately TERMINAL → the slot shipped EMPTY, so a batch routinely landed 2-3/4.
    # The cost rule that made it terminal was about not re-rendering the SAME broken concept every
    # round. So allow exactly ONE re-roll with a COMPLETELY FRESH concept (launch_pipeline re-
    # brainstorms; the failed concept is now in the exclude set, so the gag-dedup won't repeat it)
    # before giving up. One extra ~$50 AV render buys the 4th slot — PD's call. Kill: SELFHEAL_REROLL=0.
    rerolled: set = set()
    rf_reroll_count: dict = {}   # (lane,slot) → RF fresh-concept rerolls spent (cost cap)
    reroll_on = os.getenv("SELFHEAL_REROLL", "1") != "0"
    # PD 2026-07-23: real_footage renders are FREE (ffmpeg + Gemini, no Seedance $), so an RF
    # slot that fails Giri should keep rerolling FRESH concepts until one lands — the 3-round
    # cap that suits the PAID AV lane shipped a hard RF slot EMPTY after 3 tries (07-25 21:00
    # exhausted 3 rounds of 4-6/10 rejects). Give RF a higher round budget; the AV lane still
    # terminals out early on cost (EXPENSIVE below), so the extra rounds only exercise RF.
    # RF_SELFHEAL_ROUNDS=3 reverts to the old shared cap.
    # PD 2026-11-30 (비용 폭주): "RF renders are FREE" was HALF-true — the ffmpeg render is
    # free, but every RF reroll re-runs the Opus Writer/Director + VLM-grounding PROPOSE stack,
    # which is NOT free. A 6-round RF budget × the inner reviewer-rewrite loop re-proposed a
    # stubborn slot ~36× and still shipped it EMPTY (stubborn = the generator keeps producing the
    # same unsatisfiable concept, e.g. a coherence-gutted cross-outing mix — NOT pool size). Trim
    # 6→3; the per-slot
    # RF reroll CAP below is the structural stop. RF_SELFHEAL_ROUNDS raises it back if needed.
    _rounds = max(max_rounds, int(os.getenv("RF_SELFHEAL_ROUNDS", "3"))) \
        if any(l == "real_footage" for l, _ in want) else max_rounds

    import time as _t
    # HARD batch wall-clock cap (PD 2026-09-11 runaway): RF self-heal runs up to 6 rounds and
    # each RF attempt is a SLOW streamed re-write + render + Giri, so a batch of slots that keep
    # failing Giri ground for ~8h. Stop starting new rounds past the deadline — leave empty slots
    # for the next batch / manual fill rather than grind all day. SELFHEAL_MAX_SECONDS reverts.
    _batch_deadline = _t.time() + int(os.getenv("SELFHEAL_MAX_SECONDS", "5400"))
    for rnd in range(1, _rounds + 1):
        # Cooperative stop (PD 2026-09-04): honor a Slack "stop" between rounds so a bad
        # self-heal can be halted instead of grinding all its rounds. The in-flight render
        # finishes; we just don't start the next round.
        from agents.render_control import stop_requested, stop_reason
        if stop_requested():
            cap(f":octagonal_sign: [self-heal] STOP 요청 — 남은 라운드 중단"
                f"{(' ('+stop_reason()+')') if stop_reason() else ''}. `go`로 재개.")
            break
        if _t.time() > _batch_deadline:
            cap(f":alarm_clock: [self-heal] 배치 시간초과({os.getenv('SELFHEAL_MAX_SECONDS','5400')}s) "
                f"— 라운드 {rnd} 시작 안 함, 남은 빈 슬롯은 다음 배치/수동. (런어웨이 방지)")
            break
        pending = [(l, h) for (l, h) in want if (l, h) not in done and (l, h) not in terminal]
        if not pending:
            break
        cap(f":arrows_counterclockwise: [self-heal R{rnd}/{_rounds}] 대상 슬롯: "
            f"{', '.join(f'{h} {l}' for l, h in pending)}")
        for (lane, slot) in pending:
            if stop_requested():
                cap(":octagonal_sign: [self-heal] STOP — 남은 슬롯 중단. `go`로 재개.")
                break
            buf: list[str] = []
            try:
                # progress_cb → Slack workroom (cap) for humans; slot_log_cb → buf for
                # classify_failure. Both needed: with a Slack slot-thread active,
                # launch_pipeline's sp() posts to the thread and skips progress_cb, so the
                # PURE slot_log_cb sink is what actually feeds the failure classifier (else
                # every failure classifies "unknown" → blind retry). PD 2026-07-05.
                res = launch_pipeline(target, progress_cb=lambda m: cap(m, buf),
                                      slot_log_cb=buf.append,
                                      do_upload=do_upload, lane_filter=lane,
                                      slot_filter=slot, slack_client=slack_client,
                                      slack_channel=slack_channel,
                                      consolidate_videos=True)
            except Exception as e:
                log.exception("self-heal slot run failed (%s %s)", lane, slot)
                res = []
                buf.append(f"EXC: {e}")
            if res and res[0].get("output") and res[0].get("video_id"):
                done[(lane, slot)] = res[0]
                cap(f":white_check_mark: [self-heal] {slot} {lane} 성공 (R{rnd})")
            elif res and res[0].get("output"):
                # Rendered a valid mp4 but the upload/schedule step returned no video_id
                # → the slot would go live-empty (orphan). Surface it loudly; the concrete
                # reason is logged as [ORPHAN-SKIP] at the upload choke point
                # (_auto_upload_episode): no-card / rf-too-short / upload-exception.
                log.error("[ORPHAN] %s/%s rendered %s but video_id is None — upload/schedule "
                          "failed; grep [ORPHAN-SKIP] in this log for the reason",
                          lane, slot, res[0].get("output"))
                # PD 2026-08-09: an rf-too-short orphan (the gutted-stub guard REFUSED to schedule
                # a <16s RF episode) used to be marked done → the slot stayed permanently EMPTY,
                # even though a different concept would fill it. RF renders are FREE, so treat a
                # too-short/orphan RF render like content_gutted: reroll a FRESH concept (the stub's
                # card is now in the exclude set, so brainstorm won't repeat it) every remaining
                # round until one lands ≥ the guard. AV (paid) still surfaces the orphan and stops.
                # This closes the loop the pre-render footage gate can't (it estimates from raw
                # footage; caption-span / distinct-clip collapse can still shorten the render).
                # RF_ORPHAN_REROLL=0 reverts.
                _orphan_n = rf_reroll_count.get((lane, slot), 0)
                _orphan_cap = int(os.getenv("RF_SELFHEAL_REROLLS", "2"))
                if (lane == "real_footage" and reroll_on and rnd < _rounds
                        and _orphan_n < _orphan_cap
                        and os.getenv("RF_ORPHAN_REROLL", "1") == "1"):
                    # PD 2026-11-30: cap orphan rerolls too — each re-runs the (non-free) propose
                    # stack. An rf-too-short orphan that re-orphans keeps costing proposals.
                    rf_reroll_count[(lane, slot)] = _orphan_n + 1
                    cap(f":arrows_counterclockwise: [self-heal] {slot} {lane} 렌더OK·예약실패"
                        f"(고아: rf-too-short 등) — 신선 컨셉으로 재롤 "
                        f"({_orphan_n + 1}/{_orphan_cap}, R{rnd}→{rnd + 1})")
                    # do NOT mark done/terminal → next round re-proposes a fresh concept
                else:
                    done[(lane, slot)] = res[0]
                    cap(f":rotating_light: [self-heal] {slot} {lane} 렌더OK·예약실패(고아) — "
                        f"이유는 로그 `[ORPHAN-SKIP]` 참조")
            else:
                logtext = "\n".join(buf)
                cat = classify_failure(logtext)
                rem = _remediate(cat, rnd)
                cap(f":x: [self-heal] {slot} {lane} 실패 ({cat}) — 조치: {rem}")
                # An EXPENSIVE fail gets ONE fresh-concept re-roll (if rounds remain) before it's
                # terminal — so a Giri/face reject fills the slot on a new concept instead of
                # leaving it empty. The failed concept is now a card in the exclude set, so the
                # re-roll's brainstorm won't repeat it.
                # PD 2026-07-20: a content_gutted fail (deterministic gate over-drop → non-viable)
                # ALSO reroll to a fresh concept — but EVERY remaining round, not just once: the
                # concept is cheap to re-render and the ONLY recovery is different clips, so keep
                # cycling the pool until a coherent/face-clean concept lands (or rounds run out).
                # PD 2026-07-23: real_footage spends NO Seedance, so an RF failure of ANY kind
                # (giri_fail / content_gutted / …) is CHEAP — reroll a fresh concept every
                # remaining round, never cost-terminal. Only the AV lane keeps the EXPENSIVE
                # (Seedance-spent) terminal cap.
                _rf_free = (lane == "real_footage")
                # PD 2026-11-30: RF reroll is NOT free (re-runs the Opus+VLM propose stack). Cap it
                # per slot, and stop early when the SAME failure category repeats — that means the
                # GENERATOR keeps producing an unsatisfiable result (e.g. content_gutted = a cross-
                # outing incoherent selection the coherence gate guts), so another reroll fails the
                # same way. NOT pool exhaustion (the pool is ~3.6k usable clips — PD 2026-12-01).
                # Ships EMPTY either way; this stops paying ~36 proposals for the same empty.
                _rf_cap = int(os.getenv("RF_SELFHEAL_REROLLS", "2"))
                _rf_n = rf_reroll_count.get((lane, slot), 0)
                _same_cat_again = (fail_info.get((lane, slot), {}).get("cat") == cat)
                _rf_exhausted = _rf_free and (_rf_n >= _rf_cap or (_same_cat_again and _rf_n >= 1))
                _exp_reroll = (cat in EXPENSIVE and reroll_on
                               and (lane, slot) not in rerolled and rnd < _rounds)
                _content_reroll = (cat == "content_gutted" and reroll_on and rnd < _rounds
                                   and not _rf_free)  # RF content_gutted → capped _rf_reroll path
                _rf_reroll = (_rf_free and reroll_on and rnd < _rounds and not _rf_exhausted)
                _reroll_now = _exp_reroll or _content_reroll or _rf_reroll
                is_terminal = (not _reroll_now) and (
                    (cat in EXPENSIVE and not _rf_free) or _rf_exhausted)
                fail_info[(lane, slot)] = {"cat": cat, "rem": rem, "terminal": is_terminal}
                if _reroll_now:
                    rerolled.add((lane, slot))
                    if _rf_reroll:
                        rf_reroll_count[(lane, slot)] = _rf_n + 1
                    _why = ("결정론 게이트 gutting" if cat == "content_gutted"
                            else f"미통과(RF 재롤 {_rf_n + 1}/{_rf_cap})" if _rf_free else "비용 실패")
                    cap(f":game_die: [self-heal] {slot} {lane} {_why} → **완전히 새 컨셉으로 재롤** "
                        f"(같은 컨셉 재렌더 아님 — 다른 클립)")
                elif _rf_exhausted:
                    terminal.add((lane, slot))
                    cap(f":coin: [self-heal] {slot} {lane} RF 재롤 {_rf_n}회 후 중단 — "
                        f"{_rf_fail_root(cat)} (빈 슬롯은 다음 배치; 같은 결과에 제안비용 더 안 씀)")
                elif cat in EXPENSIVE and not _rf_free:
                    terminal.add((lane, slot))
                    cap(f":coin: [self-heal] {slot} {lane} 비용 발생 실패 → 재렌더 중단 "
                        f"(영상 저장됨, 추가 Seedance 안 씀)")
                if rnd == _rounds or (lane, slot) in terminal:
                    diag = diagnose_failure(cat, logtext, target, lane, slot)
                    diagnoses.append({"lane": lane, "slot": slot, **diag})
                    cap(f":mag: [self-heal] {slot} {lane} 진단: "
                        f"{diag.get('root_cause', '?')[:120]} "
                        f"→ {diag.get('fix_file', '?')}:{diag.get('fix_function', '?')}")
                    # PD 2026-12-02: feedback-learning loop. Record this terminal failure so the
                    # NEXT batch's proposer avoids the shape (soft, 1..N-1) — and when the SAME
                    # class recurs >= SELFHEAL_ESCALATE_AT times, STOP nudging and escalate LOUDLY
                    # that it needs a deterministic pipeline fix ("바로"), not another soft nudge.
                    if os.getenv("SELFHEAL_FEEDBACK", "1") != "0":
                        try:
                            from agents import selfheal_feedback as _shf
                            _rc = _shf.record(target, lane, slot, cat,
                                              root_cause=str(diag.get("root_cause") or ""))
                            _esc_at = int(os.getenv("SELFHEAL_ESCALATE_AT", "3"))
                            if _rc["count"] >= _esc_at:
                                _ln = ("AV" if lane == "ai_vtuber" else "RF")
                                cap(f":rotating_light: [self-heal] ‼️ **{_ln} `{cat}` 실패가 최근 "
                                    f"{_rc['count']}회 반복** — 소프트 회피로 안 풀린다. "
                                    f"**파이프라인 결정론 보강 필요(바로)**: "
                                    f"{diag.get('fix_file', '?')}:{diag.get('fix_function', '?')}. "
                                    f"self-heal은 이 클래스에 더 이상 소프트 넛지를 넣지 않음.")
                                try:
                                    from agents.progress_log import log_progress
                                    log_progress("selfheal", f"ESCALATION {_ln} {cat} ×{_rc['count']} "
                                                 f"(최근 {os.getenv('SELFHEAL_FEEDBACK_WINDOW_DAYS','14')}일) "
                                                 f"— 결정론 보강 필요: {diag.get('fix_file','?')}:"
                                                 f"{diag.get('fix_function','?')}")
                                except Exception:
                                    pass
                        except Exception as _se:
                            log.warning("selfheal_feedback record failed: %s", _se)

    failed = [(l, h) for (l, h) in want if (l, h) not in done]
    ap = None
    if diagnoses:
        ART.mkdir(parents=True, exist_ok=True)
        ap = ART / f"selfheal_{target.isoformat()}.json"
        ap.write_text(json.dumps(
            {"date": str(target), "rounds": _rounds,
             "failed": [f"{h} {l}" for l, h in failed], "diagnoses": diagnoses},
            ensure_ascii=False, indent=2), encoding="utf-8")

    # Consolidated end-of-batch summary to Slack (PD 2026-06-24): one digest with
    # successes, per-slot failure reasons, and the LLM diagnosis (root cause + the code
    # file/function to fix) for slots the auto re-work couldn't resolve.
    def _lbl(l):
        return "AV" if l == "ai_vtuber" else "RF"
    diag_by = {(d.get("lane"), d.get("slot")): d for d in diagnoses}
    lines = [f":checkered_flag: *배치 써머리* {target.isoformat()} — 성공 "
             f"{len(done)}/{len(want)}" + ("" if failed else " (전부 성공 🎉)")]
    # PD 2026-07-19: an EMPTY slot (self-heal exhausted → no video) used to be just one
    # line in the digest and got missed until PD spotted it by hand. Lead with a loud,
    # actionable alert naming the empty slots so a deficient batch can't slip by silently.
    if failed:
        _empties = ", ".join(f"{h} {_lbl(l)}" for (l, h) in failed)
        lines.insert(1, f":rotating_light: *빈 슬롯 {len(failed)}개 — 손수정 필요*: {_empties} "
                        f"(self-heal이 {_rounds}회 시도 후 junk 대신 비움)")
    # PD 2026-12-02: standing ESCALATIONS — failure classes that recurred past the threshold and
    # need a DETERMINISTIC pipeline fix (soft avoidance proven insufficient). Surfaced in EVERY
    # digest, not just the run that tipped it, so a chronic failure can't fade into one old line.
    if os.getenv("SELFHEAL_FEEDBACK", "1") != "0":
        try:
            from agents import selfheal_feedback as _shf
            _escs = _shf.escalations()
            for _e in _escs:
                _eln = "AV" if _e["lane"] == "ai_vtuber" else ("RF" if _e["lane"] == "real_footage" else _e["lane"])
                _thm = f" · 테마: {', '.join(_e['themes'])}" if _e.get("themes") else ""
                lines.insert(1 if not failed else 2,
                             f":rotating_light: *파이프라인 보강 필요* — `{_eln} {_e['category']}` "
                             f"최근 {_e['count']}회 반복(소프트 회피 중단). 결정론 게이트/스키마로 고쳐야 함"
                             + (f" — {_e['root_cause'][:120]}" if _e.get("root_cause") else "") + _thm)
        except Exception as _ee:
            log.warning("selfheal escalations surface failed: %s", _ee)
    for (l, h), v in done.items():
        lines.append(f"  ✅ {h} {_lbl(l)} — `{v.get('video_id', '-')}` "
                     f"(공개 {v.get('publish_at', '?')})")
    for (l, h) in failed:
        fi = fail_info.get((l, h), {})
        term = " · 비용발생→재렌더 중단(영상 저장됨)" if fi.get("terminal") else ""
        line = f"  ❌ {h} {_lbl(l)} — 실패: {fi.get('cat', '?')}{term}"
        d = diag_by.get((l, h))
        if d:
            line += (f"\n     🔍 원인: {str(d.get('root_cause', '?'))[:150]}"
                     f"\n     🛠 수정: {d.get('fix_file', '?')}:{d.get('fix_function', '?')} "
                     f"(risk {d.get('risk', '?')})")
            if d.get("diag_warning"):
                line += f"\n     {d['diag_warning']}"
        lines.append(line)
    if failed:
        lines.append("  → 자동 재작업(최대 %d회)으로 못 푼 슬롯이에요. 위 진단대로 코드 수정/재렌더 "
                     "필요" % _rounds + (f" — 상세 {ap.name}" if ap else "") + ".")
    if done:
        lines.append("  ↳ 아래 이 쓰레드에 오늘 영상 전부 올려요. 리뷰는 여기서 — 취소는 "
                     "`veto <파일명>` (예: `veto " + next(iter(done.values())).get("fname", "260705_RF2100")
                     + "`).")
    # PD 2026-07-22: audit the LIVE YouTube schedule against the DB and warn on ORPHANS
    # (scheduled-public but no card → they double-book a slot, invisible to arc/veto — the
    # 07-23 duplicate-slot root). The upload path now vetoes superseded ids on replace; this
    # is the safety net that surfaces any that still slip. Non-fatal.
    try:
        from agents.reconcile import orphan_report
        _orph = orphan_report()
        if _orph:
            lines.append(_orph)
    except Exception as _oe:
        log.warning("reconcile orphan_report failed (non-fatal): %s", _oe)
    # Consolidated review thread (PD 2026-07-04): post the summary as the thread PARENT,
    # then upload every produced mp4 as a reply under it — one place to review the whole
    # day. Each upload is labelled with its schedule name and registered so an in-thread
    # `veto <name>` cancels THAT video (multiple videos share this thread, so plain `veto`
    # is ambiguous — the label disambiguates).
    summary_ts = None
    if slack_client and slack_channel:
        try:
            r = slack_client.chat_postMessage(channel=slack_channel, text="\n".join(lines))
            summary_ts = r.get("ts")
        except Exception as e:
            log.warning("summary post failed: %s", e)
            cap("\n".join(lines))
    else:
        cap("\n".join(lines))
    if progress_cb:
        progress_cb("\n".join(lines))
    if summary_ts and slack_client and slack_channel:
        from agents.launch import record_batch_video
        from agents.producer import _db
        for (l, h), v in done.items():
            outp = v.get("output")
            if not outp or not Path(outp).exists():
                continue
            fname = v.get("fname") or f"{target.strftime('%y%m%d')}_{_lbl(l)}{h.replace(':', '')}"
            vid = v.get("video_id")
            cmt = f":movie_camera: *{fname}* — 공개 {v.get('publish_at', '?')}"
            if vid:
                cmt += f" · `{vid}` · 취소: `veto {fname}`"
            try:
                slack_client.files_upload_v2(
                    channel=slack_channel, thread_ts=summary_ts, file=str(outp),
                    title=f"{fname}.mp4", initial_comment=cmt)
            except Exception as e:
                log.warning("summary video upload failed (%s): %s", fname, e)
            # Register (batch thread, label) → video for in-thread veto-by-label.
            if vid:
                try:
                    con = _db()
                    record_batch_video(con, thread_ts=summary_ts, fname=fname,
                                       channel=slack_channel, video_id=vid, lane=l,
                                       slot=h, target=target,
                                       publish_at=v.get("publish_at"))
                    con.close()
                except Exception as e:
                    log.warning("record batch video failed (%s): %s", fname, e)
    return {
        "done": {f"{l}/{h}": v for (l, h), v in done.items()},
        "failed": [f"{h} {l}" for l, h in failed],
        "diagnoses": diagnoses,
    }


def main() -> int:
    import argparse
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                        format="%(name)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(
        description="Launch batch self-heal (analyze → remediate → regenerate ×N)")
    p.add_argument("--date", default=None, help="target date YYYY-MM-DD (default: tomorrow KST)")
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--lane", choices=["ai_vtuber", "real_footage"], default=None)
    p.add_argument("--slot", default=None, help="single HH:MM slot")
    p.add_argument("--no-upload", action="store_true")
    a = p.parse_args()
    # Lead time: the 03:00 cron builds a batch LAUNCH_LEAD_DAYS ahead (default 1 = tomorrow).
    # PD 2026-07-21: set to 2 so a batch is ready two days out, giving a full extra day for
    # PD spot-check/veto before it goes public. An explicit --date always wins.
    _lead = max(1, int(os.getenv("LAUNCH_LEAD_DAYS", "1")))
    target = (dt.date.fromisoformat(a.date) if a.date
              else (dt.datetime.now(KST) + dt.timedelta(days=_lead)).date())
    r = run_with_selfheal(target, max_rounds=a.rounds, lane_filter=a.lane,
                          slot_filter=a.slot, do_upload=not a.no_upload,
                          progress_cb=lambda m: print(m, flush=True))
    print(json.dumps(r, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
