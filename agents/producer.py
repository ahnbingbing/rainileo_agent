"""
agents/producer.py — Producer Agent (Phase 2).

Daily pipeline orchestrator:
  18:00  propose 3 mini-storyboard concepts → Slack
  18:00–20:00  wait for PD feedback in thread
  20:00  finalize concepts (apply PD edits or auto-approve)
  20:00  Writer generates 3 concept cards
  20:00–21:00  Cameraman renders 3 videos
  21:00  notify Slack for final review → upload

Run:
    python -m agents.producer                           # default: tomorrow
    python -m agents.producer --date 2026-05-22
    python -m agents.producer --dry-run                 # no Slack, no render
    python -m agents.producer --timeout 60              # 1min PD wait (test)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import re
import sqlite3
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

import anthropic
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
log = logging.getLogger("agents.producer")

DB_PATH = Path(os.getenv("DB_PATH", str(ROOT / "data" / "agent.db"))).resolve()
from agents import prompt_loader as _pl  # v2 diet A/B
from agents import era_mix  # shared era-mix span/token gate (generator ↔ checker lockstep)
PROPOSE_PROMPT_PATH = ROOT / "agents" / "prompts" / "producer_propose.md"
KST = ZoneInfo("Asia/Seoul")

ProgressCb = Callable[[str], None] | None

STYLE_EMOJI = {
    "real_footage": "\U0001f4f9",      # 📹
    "cartoon_sticker": "\U0001f3a8",   # 🎨
    "ai_vtuber": "\u2728",             # ✨
}

APPROVE_SIGNALS = {"ㅇㅇ", "ㅇ", "ok", "ㄱㄱ", "좋아", "굿", "ㅎㅎ", "넵", "네"}


# ──────────────────────────────────────────────────────────────────────
# DB
# ──────────────────────────────────────────────────────────────────────
_DB_LOCAL = threading.local()


def _db() -> sqlite3.Connection:
    # PD 2026-11-30 (FD-leak root of the self-heal spiral): `_db()` is called ~34× per
    # propose as throwaway inline args (`fetch_macro_context(_db())`, `_tiny_clip_ids(_db())`,
    # …), almost none closed — relying on GC. In the LONG-RUNNING VM bot across a self-heal
    # grind (thousands of proposes), those connections pile up faster than GC reclaims them →
    # [Errno 24] Too many open files → even open('realfootage_concept.md') fails → propose
    # fails → MORE self-heal → the spiral the diagnosis flagged. Reuse ONE connection per
    # THREAD (each launch slot already runs in its own thread; sqlite isn't cross-thread), so
    # FD use is bounded to 1/thread instead of ~34/propose-accumulating. A liveness probe
    # self-heals if a caller closed it (the 2 explicit .close() sites). PRODUCER_DB_REUSE=0 reverts.
    _reuse = os.getenv("PRODUCER_DB_REUSE", "1") != "0"
    if _reuse:
        con = getattr(_DB_LOCAL, "con", None)
        if con is not None:
            try:
                con.execute("SELECT 1")   # alive? (a .close() site may have closed it)
                return con
            except Exception:
                try:
                    con.close()
                except Exception:
                    pass
                _DB_LOCAL.con = None
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    # PD 2026-06-12: WAL + busy_timeout so concurrent readers/writers (sync, VLM
    # tagging, launch, status queries) don't fail instantly with "database is locked".
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA busy_timeout = 30000")
    if _reuse:
        _DB_LOCAL.con = con
    return con


# ──────────────────────────────────────────────────────────────────────
# Pool diversity sampling (PD 2026-06-13)
# ──────────────────────────────────────────────────────────────────────
# WHY: best_videos/best_photos used `ORDER BY captured_iso DESC LIMIT N`, which
# collapsed ~3,700 assets down to a recent-biased slice (videos: 96% 2026 / 64%
# home; photos: top-70 by quality+recency). The 170 outdoor clips and the entire
# 2015–2024 archive (122 clips of baby footage) never reached the Writer, so every
# RF concept converged on "집/실내 휴식" and the Macro Reviewer churned. The fix is
# to surface a DIVERSE slice: stratify across (location × year × activity) and
# round-robin so every cell contributes before any cell repeats, then skip
# vis_phash near-duplicates so visually identical clips don't both make the cut.
def _vphash_of(r) -> str | None:
    try:
        v = r["vis_phash"]
    except (IndexError, KeyError):
        return None
    return v or None


def _diversity_sample(rows: list, k: int, *, loc_col: str, act_col: str,
                      year_col: str | None = "captured_iso", near_dup: int | None = None) -> list:
    """Pick ≤k rows spread across (loc × year × activity) strata.

    `rows` MUST arrive in within-stratum preference order (e.g. both-pets first,
    flattering composition, quality DESC, recency DESC) — that order is preserved
    inside each stratum. Round-robin over strata gives breadth; vis_phash Hamming
    ≤ near_dup skips visual repeats. Missing vis_phash → never treated as a dup
    (best-effort; coverage grows as clips download).

    PD 2026-09-19: `year_col=None` DROPS the year axis (strata = loc × activity only).
    The recurring "empty RF slot" root: for the FRESH pool (available_videos) the year
    axis round-robins old years (2020/2021/…) into equal footing with the current year,
    so the ~556 recent usable clips got crowded down to ~26 in the k=100 sample — RF
    then starved and reached into stale footage. Memory-lane's OLD footage is served
    SEPARATELY by archive_videos (its own per-year spread), so the fresh pool must NOT
    year-flatten. Photos/other callers keep the year axis by leaving year_col set."""
    if k <= 0 or len(rows) <= k:
        return list(rows)
    from collections import OrderedDict
    from agents.visual_hash import hamming as _ham, NEAR_DUP as _NEAR_DUP
    if near_dup is None:
        near_dup = _NEAR_DUP
    strata: "OrderedDict[tuple, list]" = OrderedDict()
    for r in rows:
        key = ((str(r[loc_col] or "?"), str(r[act_col] or "?")) if year_col is None
               else (str(r[loc_col] or "?"), (str(r[year_col] or "?"))[:4], str(r[act_col] or "?")))
        strata.setdefault(key, []).append(r)
    queues = list(strata.values())
    picked: list = []
    picked_hashes: list[str] = []

    def _too_close(r) -> bool:
        h = _vphash_of(r)
        if not h:
            return False
        for ph in picked_hashes:
            d = _ham(h, ph)
            if d is not None and d <= near_dup:
                return True
        return False

    progressed = True
    while len(picked) < k and progressed:
        progressed = False
        for q in queues:
            if len(picked) >= k:
                break
            while q:
                r = q.pop(0)
                if _too_close(r):
                    continue  # visual near-dup of something already picked
                picked.append(r)
                h = _vphash_of(r)
                if h:
                    picked_hashes.append(h)
                progressed = True
                break
    # If near-dup skipping starved us below k, backfill from leftovers (ignore dups).
    if len(picked) < k:
        chosen = {id(r) for r in picked}
        for q in queues:
            for r in q:
                if id(r) not in chosen:
                    picked.append(r)
                    if len(picked) >= k:
                        break
            if len(picked) >= k:
                break
    return picked[:k]


# ──────────────────────────────────────────────────────────────────────
# Context gathering (reuse patterns from writer.py)
# ──────────────────────────────────────────────────────────────────────
def _clip_reuse_counts(con: sqlite3.Connection) -> dict:
    """asset_id → how many RF cards (published OR scheduled) already cast that clip.

    PD 2026-10-08 ("제외 안 해도 다양하게 선택해야지"): the candidate pool was recency-sorted and
    deterministic, so every batch surfaced — and the caster picked — the same newest clips. A hard
    exclude is a band-aid; the real fix is to make selection PREFER footage we've aired least, so the
    cast diversifies by construction. This counts reuse across every card carrying asset_ids so the
    pool can be ordered least-used-first."""
    import collections
    counts: "collections.Counter" = collections.Counter()
    try:
        for (pj,) in con.execute("SELECT payload_json FROM cards WHERE payload_json IS NOT NULL "
                                 "AND render_style='real_footage' AND uploaded=1"):
            try:
                p = json.loads(pj or "{}")
            except Exception:
                continue
            seen = set()
            for c in (p.get("cuts") or []):
                a = c.get("asset_id") if isinstance(c, dict) else None
                if a and a not in seen:
                    seen.add(a); counts[a] += 1
    except Exception as e:  # noqa: BLE001
        log.warning("_clip_reuse_counts failed: %s", e)
    return counts


def _clean_pd_notes(s: "str | None") -> str:
    """Strip the appended '  [맥락] …' Q&A so only the owner's authoritative direct description
    reaches the Writer. Shared impl in canon.clean_pd_notes (also used by cameraman + reviewer so
    all three grounding surfaces agree)."""
    from agents import canon as _c
    return _c.clean_pd_notes(s)


def _gather_context(con: sqlite3.Connection, target: dt.date) -> dict:
    # PD 2026-12-11: ensure the dup-footage column exists before any pool query filters on
    # it. The same clip can enter as >1 asset_id (iCloud original + Slack re-share); those
    # redundant copies carry dup_of=<canonical> and MUST be invisible to every selection
    # pool below, else the twin ships as two episodes' closers (identical thumbnails).
    try:
        from agents.asset_dedup import ensure_column as _dup_ensure_column
        _dup_ensure_column(con)
    except Exception as _e:
        log.warning("dup_of ensure_column skipped: %s", _e)
    # Recent tone history
    tones = [dict(r) for r in con.execute(
        "SELECT date, tone_primary, intensity FROM tone_history "
        "WHERE date >= date(?, '-7 days') ORDER BY date DESC",
        (target.isoformat(),),
    ).fetchall()]

    # Recent card themes
    themes = [dict(r) for r in con.execute(
        "SELECT date, theme, render_style, tone_primary FROM cards "
        "WHERE date >= date(?, '-7 days') ORDER BY date DESC",
        (target.isoformat(),),
    ).fetchall()]

    # Milestones for target date
    milestones = [dict(r) for r in con.execute(
        "SELECT * FROM milestones WHERE month=? AND day=?",
        (target.month, target.day),
    ).fetchall()]

    # Best available assets — compact summaries for LLM prompt.
    # PD 2026-06-02: scene_description truncation was 40 chars — too short for
    # Writer to ground actions in actual clip content (caused storyboard
    # hallucination: writer invented "glass table / water bowl / green ball"
    # for cuts that were just "Leo lying on floor"). Bumped to 200 chars.
    # Also: pd_notes (manual override via agents/tools/pd_correct_asset.py)
    # take precedence over VLM scene_description when present. Marked [PD] so
    # Writer knows this is authoritative ground truth.
    # GPS location grounding (PD 2026-11-25, root cause of the "첫 바닷가 수영" fabrication):
    # the VLM guesses location from pixels and hallucinates "바닷가" from water + foam. Apple's
    # offline reverse-geocode (agents/geo.py, ingested to geo_place/geo_water) is authoritative —
    # it fills `ocean` only near a real coastline. When the map says this clip is NOT ocean but
    # the VLM scene text calls it a beach/sea, SCRUB the fabricated locale so the Writer never
    # inherits it, and PREFIX the real place so it can ground captions on the truth instead.
    _geo_cache: dict = {}

    def _asset_geo(aid: "str | None"):
        if not aid:
            return None
        if aid not in _geo_cache:
            try:
                _geo_cache[aid] = con.execute(
                    "SELECT geo_place, geo_water, gps_alt FROM assets WHERE asset_id=?", (aid,)
                ).fetchone()
            except Exception:
                _geo_cache[aid] = None
        return _geo_cache[aid]

    # Detect an ocean/beach claim in free text (KO + a few EN) …
    _OCEAN_WORDS = ("바닷가", "바닷물", "바다", "해변", "해안", "모래사장", "백사장", "파도",
                    "beach", "ocean", "seaside", "seashore")
    # … and neutralise the KO tokens to inland-safe words (longest first to avoid partials).
    _OCEAN_SCRUB = (("바닷가", "물가"), ("바닷물", "물"), ("해안가", "물가"), ("해변", "물가"),
                    ("해안", "물가"), ("모래사장", "물가"), ("백사장", "물가"), ("파도", "물결"),
                    ("바다", "물가"))

    def _ground_truth_sc(r) -> str:
        pd_n = _clean_pd_notes(r["pd_notes"]) if "pd_notes" in r.keys() else ""
        if pd_n:
            return f"[PD] {pd_n[:280]}"
        sc = (r["scene_description"] or "")[:280]
        g = _asset_geo(r["asset_id"]) if "asset_id" in r.keys() else None
        if g and (g["geo_water"] in ("none", "inland_water")) and any(w in sc for w in _OCEAN_WORDS):
            for a, b in _OCEAN_SCRUB:
                sc = sc.replace(a, b)
            place = (g["geo_place"] or "").strip() or "내륙"
            sc = f"[지오: {place} · 바다 아님(맵)] {sc}"
        # PD 2026-12-07: stamp the deterministic WATER-PRESENCE fact per clip so the Writer can OPEN a
        # water-themed episode on a clip that actually SHOWS water and never captions a water feat over
        # a dry clip (the '물사랑 제목인데 첫컷 낙엽' defect, mSxzNYavfGU). SAME classifier the Giri
        # water gate uses (concept_brainstorm.water_signal_from_fields) → generator↔checker lockstep.
        # Positive tag only (water clips are the minority) + geo_water=inland_water never asserts water.
        try:
            from agents.concept_brainstorm import water_signal_from_fields as _water_sig
            _act = r["activity"] if "activity" in r.keys() else ""
            _gw = g["geo_water"] if g else None
            # classify on the RAW scene text (not the ocean-scrubbed `sc`, which could drop a water token)
            if _water_sig(r["scene_description"] or "", _gw, _act).get("verdict") == "water":
                sc = f"[물 보임] {sc}"
        except Exception:
            pass
        return sc[:300]

    def _extra_vlm(r) -> dict:
        """Pull the richer VLM fields (PD 2026-06-02 prompt rev) out of the
        notes JSON blob. Writer uses these to ground actions in observed
        micro-behavior / intent / looking-at, not invented narrative."""
        try:
            n = json.loads(r["notes"] or "{}")
        except Exception:
            n = {}
        out = {}
        for k in ("pet_intent", "looking_at", "micro_behaviors",
                  "contextual_props", "location_specific", "activity_notes"):
            v = n.get(k)
            if v:
                out[k] = v
        # PD 2026-06-30: content_desc = the grandmompapa description of WHAT this clip is
        # (WHO does WHAT). Two tiers, human first:
        #   1) pd_notes — the message the OWNER posted WITH the clip ("하비가 터그 놀이").
        #      This is ground truth; the VLM can't see it's grandpa-tug and mis-guessed
        #      "강아지가 돌아다니는 중" → wrong caption. The human description WINS.
        #   2) suggested_caption_ko — the VLM's guess, used only when no human note exists.
        human = _clean_pd_notes(r["pd_notes"]) if "pd_notes" in r.keys() else ""
        if human:
            out["content_desc"] = human
            out["content_desc_source"] = "owner"
        elif n.get("suggested_caption_ko"):
            out["content_desc"] = n["suggested_caption_ko"]
            out["content_desc_source"] = "vlm"
        if n.get("suggested_motion_prompt"):
            out["observed_motion"] = n["suggested_motion_prompt"]
        return out

    # PD 2026-06-13: diversity-sample photos too (was recent/quality LIMIT 70, so the
    # 2016 baby-Ryani/Leo archive never surfaced). Stratify across background × year ×
    # activity; vis_phash skips visual repeats.
    _photo_rows = con.execute(
        """
        SELECT asset_id, activity, subjects_csv, mood, background, scene_description, pd_notes,
               notes, captured_iso, location_type, vis_phash
        FROM assets
        WHERE vlm_analyzed_at IS NOT NULL AND kind='photo'
              AND quality_score >= 0.7 AND file_path NOT LIKE '%.heic'
              AND (decoration_level IS NULL OR decoration_level = 'none')
              AND dup_of IS NULL
        ORDER BY has_human ASC, quality_score DESC, captured_iso DESC
        """,
    ).fetchall()
    # photos have location_type populated (background is empty for photos); year spread
    # matters most here — 600 of the quality photos are 2016 baby-era.
    _photo_rows = _diversity_sample(_photo_rows, 70, loc_col="location_type",
                                    act_col="activity")
    best_photos = [
        {"id": r["asset_id"], "act": r["activity"] or "", "sub": _ground_subjects(r["subjects_csv"], r["captured_iso"]),
         "mood": r["mood"] or "", "bg": r["background"] or "",
         "sc": _ground_truth_sc(r),
         "date": (r["captured_iso"] or "")[:10],   # for the AV era-floor filter
         **_extra_vlm(r)}
        for r in _photo_rows
    ]

    # Group videos by date for continuity (same-day clips = one episode)
    # PD 2026-06-06: derive two flags the Writer needs to avoid incoherent
    # clip sets: `motion` (low-motion clips read as still photos) and `outing`
    # (harness/leash/cafe = a DIFFERENT place from home — must not be mixed).
    _LOW_MOTION_ACTS = {"sitting", "sleeping", "resting", "lying", "loaf_pose",
                        "watching", "looking", "being_held"}
    def _motion_level(r):
        return "low" if (r["activity"] or "").lower() in _LOW_MOTION_ACTS else "ok"
    def _outing_flag(r):
        sc = (_ground_truth_sc(r) or "")
        cues = ("하네스", "harness", "리쉬", "leash", "목줄", "끈", "카페", "cafe",
                "유리 테이블", "외출")
        return any(c in sc for c in cues)

    def _is_both(sub):
        s = (sub or "").lower()
        return ("ryani" in s and "leo" in s)
    def _tod(captured_iso):
        # PD 2026-06-09: "어둡다"는 루미넌스가 아니라 **찍힌 시간**으로 본다. 늦은 저녁/밤
        # 클립은 런칭 Day2부터("저녁엔 이래요!"), Day1은 낮/노멀 시점 우선.
        try:
            h = int((captured_iso or "")[11:13])
        except (ValueError, IndexError):
            return "?"
        if 7 <= h < 17:
            return "낮"        # daytime / normal
        if 17 <= h < 20:
            return "저녁"      # evening
        return "밤"            # late night / early morning
    # PD 2026-06-13: ensure the perceptual-hash column exists, then DIVERSITY-SAMPLE
    # (not recent-bias LIMIT) so the Writer sees outdoor/cafe/archive footage, not just
    # the last month of home-rest clips. SQL fetches ALL quality clips in preference
    # order (both-pets, flattering framing, quality, recency); _diversity_sample picks
    # 100 spread across location × year × activity + skips vis_phash near-dups.
    try:
        from agents.visual_hash import ensure_column as _vphash_ensure_column
        _vphash_ensure_column(con)
    except Exception as _e:
        log.warning("vis_phash ensure_column skipped: %s", _e)
    _video_rows = con.execute(
        """
        SELECT asset_id, activity, subjects_csv, mood, scene_description, pd_notes,
               duration_sec, captured_iso, location_type, notes, has_human, lighting,
               composition, focus_subject, vis_phash
        FROM assets
        WHERE vlm_analyzed_at IS NOT NULL AND kind='video' AND quality_score >= 0.7
              AND dup_of IS NULL
        ORDER BY
          CASE WHEN subjects_csv LIKE '%ryani%' AND subjects_csv LIKE '%leo%' THEN 0 ELSE 1 END,
          CASE WHEN lower(coalesce(composition,'')) IN ('overhead','wide','far') THEN 1 ELSE 0 END,
          quality_score DESC,
          captured_iso DESC
        """,
    ).fetchall()
    # PD 2026-10-08 → 2026-10-10: diversify selection BY CONSTRUCTION, and make that diversity
    # QUALITY-WEIGHTED. The rows arrive recency+quality DESC, so a deterministic sample kept surfacing
    # the same newest clips and the caster kept picking them (the overuse PD saw). Tiering by reuse so
    # unaired footage leads fixes the overuse — but a PURE shuffle within a tier made a calm nap and a
    # kinetic run equally likely to lead, so once overuse was fixed the cast fell onto whatever unused
    # clip happened to shuffle first, often a low-hook one (PD 2026-10-10 "교체본 훅이 약하다"). The
    # overused clips were never "the most vivid the director chose" — they were just the NEWEST the
    # buggy feeder surfaced; the real lever is to order each tier by how much HOOK the clip carries.
    # So: reuse_penalty (tier A unused → B used → C old) × quality_bonus (within a tier, order by a
    # cheap DB hook proxy), with a small date-seeded jitter so near-ties rotate day-to-day and two
    # batches don't re-collapse onto an identical head. The proxy leads with what actually makes a
    # channel winner — a SPECIFIC EVENT, not motion (view_data_concrete_hook_title: "로봇청소기 피난"
    # beats a kinetic-but-generic zoomies). A 10-day selection sim (PD 2026-10-10) proved a motion-
    # first score over-concentrated on one high-motion outing (4 swim clips) and surfaced note-less
    # generic play; so narrative-hook signals (an owner-described moment in pd_notes, a striking
    # observed micro-behavior) DOMINATE and kinetic motion is only a minor footage-fit tiebreak (pure
    # naps get a small penalty). Stay within a FRESH window (old footage is memory-lane, served by
    # archive_videos — year-flattening the fresh pool is what starved recent clips in 2026-09).
    # Result: the cast prefers unused, recent footage AND leads with the most HOOK-bearing of it
    # (every selected clip carried a described moment in the sim, vs 14/60 before), instead of the
    # first random one. The proxy is deliberately cheap (no clip decode — clip_motion_peak is too
    # expensive for a 100+ pool). Kill switch RF_HOOK_WEIGHTED=0 restores the old hook-blind shuffle.
    try:
        _reuse = _clip_reuse_counts(con)
        _recent_days = int(os.getenv("RF_DIVERSE_RECENT_DAYS", "150"))
        _cut = (target - dt.timedelta(days=_recent_days)).isoformat()
        def _fresh(r):
            return (r["captured_iso"] or "")[:10] >= _cut
        _HI_MOTION = ("run", "swim", "play", "jump", "chas", "zoomie", "dig",
                      "splash", "fetch", "pounce", "wrestl", "climb", "pull")
        def _hook_score(r):
            """Cheap DB-only proxy for how much HOOK a clip carries (no decode). The channel's
            winners are SPECIFIC EVENTS, not raw motion, so narrative-hook signals LEAD: an owner-
            described moment (pd_notes, weighted by specificity) and a striking observed behavior.
            Two-pet interaction + intimate framing add; kinetic motion is only a minor footage-fit
            tiebreak and a pure nap gets a small penalty (validated by a 10-day selection sim)."""
            s = 0.0
            _pdn = (r["pd_notes"] or "").strip()
            if len(_pdn) >= 12:
                s += 2.0                                   # a described specific moment — strongest
            elif _pdn:
                s += 1.0                                   # short note still = "owner found it notable"
            try:
                _n = json.loads(r["notes"] or "{}")
                if _n.get("micro_behaviors") or _n.get("pet_intent"):
                    s += 1.0                               # a striking observed behavior is a hook
            except Exception:
                pass
            if _is_both(r["subjects_csv"]):
                s += 0.6                                   # two-pet interaction = more engaging
            if (r["composition"] or "").lower() not in ("overhead", "wide", "far"):
                s += 0.3                                   # intimate framing (pet large/clear)
            act = (r["activity"] or "").lower()
            if any(k in act for k in _HI_MOTION):
                s += 0.5                                   # kinetic = minor footage-fit nudge
            elif act in _LOW_MOTION_ACTS:
                s -= 0.3                                   # pure nap = slight penalty
            # PD 2026-11-15: source-agnostic RECENCY bonus. The strongest signal above
            # (pd_notes, +2.0) comes ONLY from 함미하비 Slack descriptions — iCloud clips
            # carry it ~1% of the time (Nov iCloud: 0%). So the daily iCloud dump was
            # structurally outranked by older Slack footage in every tier and never aired
            # (PD: "icloud에 새로운 것 많은데 또 자주 썼던 것 반복 / 함미하비 슬랙방 내용만
            # 나온다"). This bonus rewards NEWNESS itself — which is independently what the
            # channel wants ("오늘 뭐해" freshness) — so a just-ingested clip competes with a
            # described-moment Slack clip regardless of source. It only reorders WITHIN the
            # fresh tiers (A/B are ≤RF_DIVERSE_RECENT_DAYS); memory-lane (C) is ~0 and still
            # served by archive_videos. Tuned to match, not wildly exceed, pd_notes so
            # owner-described hooks still surface (jitter + diversity_sample mix both).
            # Kill switch: RF_RECENCY_BONUS=0.
            if os.getenv("RF_RECENCY_BONUS", "1") != "0":
                try:
                    _d0 = dt.date.fromisoformat((r["captured_iso"] or "")[:10])
                    _age = (target - _d0).days
                    if _age <= 14:
                        s += float(os.getenv("RF_RECENCY_B14", "1.2"))
                    elif _age <= 30:
                        s += float(os.getenv("RF_RECENCY_B30", "0.6"))
                    elif _age <= 60:
                        s += float(os.getenv("RF_RECENCY_B60", "0.2"))
                except Exception:
                    pass
            return s
        import random as _rnd
        _A = [r for r in _video_rows if _fresh(r) and _reuse.get(r["asset_id"], 0) == 0]
        _B = [r for r in _video_rows if _fresh(r) and _reuse.get(r["asset_id"], 0) != 0]
        _C = [r for r in _video_rows if not _fresh(r)]
        if os.getenv("RF_HOOK_WEIGHTED", "1") != "0":
            _jit = float(os.getenv("RF_HOOK_JITTER", "0.5"))
            _rng = _rnd.Random(target.toordinal())
            # hook-first within each fresh tier; date-seeded jitter rotates near-ties per day so the
            # cast varies without letting a calm clip outrank a clearly kinetic one.
            _key = lambda r: _hook_score(r) + _rng.uniform(-_jit, _jit)
            _A.sort(key=_key, reverse=True)
            _B.sort(key=_key, reverse=True)
        else:
            _rnd.Random(target.toordinal()).shuffle(_A)    # legacy: reuse-tier, hook-blind shuffle
        _video_rows = _A + _B + _C
    except Exception as _e:  # noqa: BLE001
        log.warning("reuse-aware reorder skipped: %s", _e)
    # PD 2026-09-19: available_videos is the FRESH pool — sample by location × activity
    # only (year_col=None). Year-stratifying here starved recent clips (556 usable → ~26
    # in the sample) and emptied RF slots; archive_videos below carries the year-spread
    # memory-lane footage, so the fresh pool must stay recency-weighted.
    _video_rows = _diversity_sample(_video_rows, 100, loc_col="location_type",
                                    act_col="activity", year_col=None)
    # PD 2026-11-19: GUARANTEE fresh never-used clips survive the diversity sample. The loc×act
    # spread took only ~12 of 100+ recent never-used clips (recent footage clusters in a few
    # locations, so the sample fills mostly with older/archive buckets) → the slot read 'fresh
    # 0<8' and fell back to pre-Leo 2016 archive while 100+ fresh clips (incl. recent Leo) sat
    # unused in the pool. Re-add the top recent never-used clips the sample dropped, up to a
    # floor, so the fresh well is actually surfaced BEFORE the never-used-archive fallback fires.
    # (_A = fresh never-used, already hook-sorted above.) RF_FRESH_NEVERUSED_FLOOR=0 reverts.
    try:
        _floor = int(os.getenv("RF_FRESH_NEVERUSED_FLOOR", "30"))
        if _floor and _A:
            _have = {r["asset_id"] for r in _video_rows}
            _readd = [r for r in _A if r["asset_id"] not in _have][:_floor]
            if _readd:
                _video_rows = _readd + _video_rows
                log.info("RF pool: +%d fresh never-used clips guaranteed past diversity sample "
                         "(floor=%d)", len(_readd), _floor)
    except Exception as _e:  # noqa: BLE001
        log.warning("fresh never-used floor skipped: %s", _e)
    # PD 2026-11-20 (pool-build ROOT for both-pet directives): GUARANTEE fresh both-pet clips
    # survive the diversity sample. 392 fresh 2026 both-pet clips exist on the VM, but ~68%
    # cluster in the over-shot 'home' location — so the loc×act diversity sample undersamples
    # them AND the downstream over-used-location cap (_cap_overused_locations) strips 'home'
    # again. A both-pet directive then reaches the Writer with only archive baby-Leo to pull
    # (era-mix → Giri reject → empty slot: the 11/22 failure). This floor is directive-AGNOSTIC
    # — it only makes fresh both-pet AVAILABLE in the pool (does NOT force their use), so the
    # directive-gated both-pet floor in _propose_realfootage_singlepass has real, time-consistent
    # fresh material to lead with instead of archive. Mirrors the never-used floor above.
    # PD 2026-11-20 (VERIFIED, re-enabled): floor ON adds fresh 2026 both-pet to the pool
    # linearly (floor 0→12→24 : both_in_pool 28→39→51, all fresh, zero archive baby-Leo) and an
    # 11/22 proposal with the full both-pet stack ON yielded a clean both-pet episode citing 4
    # fresh 2026 both-pet clips + split_vertical — no era-mix. Default 12.
    try:
        _bpf = int(os.getenv("RF_FRESH_BOTHPET_FLOOR", "12"))
        if _bpf and _A:
            _have = {r["asset_id"] for r in _video_rows}
            # _A/_B are the fresh tiers, already hook-sorted; keep the both-pet the sample dropped.
            _fresh_both = [r for r in (_A + _B)
                           if _is_both(r["subjects_csv"]) and r["asset_id"] not in _have]
            _readd_bp = _fresh_both[:_bpf]
            if _readd_bp:
                _video_rows = _readd_bp + _video_rows
                log.info("RF pool: +%d fresh both-pet clips guaranteed past diversity sample "
                         "(floor=%d)", len(_readd_bp), _bpf)
    except Exception as _e:  # noqa: BLE001
        log.warning("fresh both-pet floor skipped: %s", _e)
    best_videos = [
        {"id": r["asset_id"], "act": r["activity"] or "", "sub": _ground_subjects(r["subjects_csv"], r["captured_iso"]),
         "mood": r["mood"] or "", "sc": _ground_truth_sc(r),
         "dur": r["duration_sec"], "date": (r["captured_iso"] or "")[:10],
         "loc": r["location_type"] or "",
         # PD 2026-06-06: surface has_human so the Writer can set crop_out to
         # frame a background person out (instead of letting them appear as an
         # unexplained surprise).
         "has_human": bool(r["has_human"]),
         "motion": _motion_level(r),     # "low" = looks like a still photo
         "outing": _outing_flag(r),      # True = cafe/outing, NOT home
         # PD 2026-06-09: surface togetherness + time-of-day (by capture time, NOT
         # luminance). Launch Day1 = 둘이 같이(`both`) + 낮(`tod`=낮) 우선; 저녁/밤 클립은
         # Day2+("저녁엔 이래요"). Reference ep 20260519_231625 = both together, daytime.
         "both": _is_both(r["subjects_csv"]),
         "tod": _tod(r["captured_iso"]),
         # PD 2026-06-09: surface framing signals so the Writer prefers shots where
         # Leo/Ryani look PRETTY — pet large/clear/engaging — over distant/cluttered
         # ones. comp=medium/close-up + focus=a pet + looking_at=camera = flattering.
         "comp": r["composition"] or "", "focus": r["focus_subject"] or "",
         **_extra_vlm(r)}
        for r in _video_rows
    ]

    # Show date clusters so LLM can pick same-day clips
    date_clusters = {}
    for v in best_videos:
        d = v.get("date", "unknown")
        date_clusters.setdefault(d, []).append(v["id"])
    video_date_summary = {d: len(ids) for d, ids in date_clusters.items() if len(ids) >= 2}

    # ── Archive (memory-lane) clips (PD 2026-06-07, first_month_plan §1b) ──
    # best_videos is the recent-20 only → character-intro / memory-lane episodes
    # had no PAST footage to do "입양 첫날 → 지금" past⇄present narration. Surface
    # a YEAR-STRATIFIED sample of older quality clips (excluding the recent-20),
    # each stamped with years_ago so captions can ground the time point.
    def _years_ago(iso: str) -> int | None:
        # PD 2026-08-14: WHOLE years only (0 for <1yr). A fractional value (0.6) leaked into
        # captions as the nonsensical "0.6년 전"; sub-year age is worded via time_ago_phrase
        # ("N개월 전"/"반년 전"), never a decimal year.
        try:
            d0 = dt.date.fromisoformat((iso or "")[:10])
            return int((target - d0).days // 365)
        except Exception:
            return None
    # also stamp recent clips with years_ago (0 for this year)
    for v in best_videos:
        v["years_ago"] = _years_ago(v.get("date", ""))
    # PD 2026-09-04: un-blind the long-clip / one-take filters. ~89% of ingested clips
    # carried NULL duration_sec (osxphotos gave none), so the dur>=12 gates dropped long,
    # usable footage and RF slots emptied while the pool looked "small". Probe the NULL
    # clips in the recent pool here (bounded) so their real length reaches the writer.
    if os.getenv("RF_DUR_PROBE", "1") != "0":
        try:
            _nfill = _backfill_pool_durations(
                best_videos, con, int(os.getenv("RF_DUR_PROBE_CAP", "40")))
            if _nfill:
                log.info("RF pool: probed+backfilled %d NULL-duration clips", _nfill)
        except Exception as _e:
            log.warning("RF pool duration probe skipped: %s", _e)
    _recent_ids = {v["id"] for v in best_videos}
    ARCHIVE_PER_YEAR = int(os.getenv("ARCHIVE_PER_YEAR", "8"))  # PD 2026-06-11: more old footage in the pool
    # PD 2026-11-19: "신선 = 최신뿐 아니라 '한번도 안 쓴 것'도 포함". The archive sample filled each
    # year's quota by quality/recency, so it surfaced mostly ALREADY-USED clips — leaving a fresh-
    # exhausted slot with ~9 usable clips while 3000+ NEVER-USED clips sat unseen in the deep
    # archive. Prioritize NEVER-USED clips within each year's quota (they ARE fresh to viewers →
    # repeat_ratio 0 → pass) so a depleted-recent slot has real material instead of grinding on
    # re-used footage. RF_ARCHIVE_NEVERUSED_FIRST=0 restores the plain quality/recency order.
    try:
        _ever_used_arch = (_recently_used_rf_assets(con)
                           if os.getenv("RF_ARCHIVE_NEVERUSED_FIRST", "1") != "0" else set())
    except Exception:
        _ever_used_arch = set()
    archive_videos: list[dict] = []
    _per_year: dict[str, int] = {}
    _arch_rows_by_year: dict[str, list] = {}
    for r in con.execute(
        """
        SELECT asset_id, activity, subjects_csv, mood, scene_description, pd_notes,
               duration_sec, captured_iso, location_type, notes, has_human
        FROM assets
        WHERE vlm_analyzed_at IS NOT NULL AND kind='video' AND quality_score >= 0.7
          AND captured_iso IS NOT NULL
          AND dup_of IS NULL
        ORDER BY quality_score DESC, captured_iso DESC
        """,
    ).fetchall():
        if r["asset_id"] in _recent_ids:
            continue
        yr = (r["captured_iso"] or "")[:4]
        if not yr:
            continue
        _arch_rows_by_year.setdefault(yr, []).append(r)
    # never-used lead each year's quota (stable → keeps the quality/recency order within a group)
    for yr, _rows in _arch_rows_by_year.items():
        _rows.sort(key=lambda rr: rr["asset_id"] in _ever_used_arch)
    for yr, _rows in _arch_rows_by_year.items():
      for r in _rows:
        if _per_year.get(yr, 0) >= ARCHIVE_PER_YEAR:
            continue
        _per_year[yr] = _per_year.get(yr, 0) + 1
        archive_videos.append({
            "id": r["asset_id"], "act": r["activity"] or "",
            "sub": _ground_subjects(r["subjects_csv"], r["captured_iso"]), "mood": r["mood"] or "",
            "sc": _ground_truth_sc(r), "dur": r["duration_sec"],
            "date": (r["captured_iso"] or "")[:10],
            "years_ago": _years_ago(r["captured_iso"] or ""),
            "loc": r["location_type"] or "", "has_human": bool(r["has_human"]),
            "motion": _motion_level(r), "outing": _outing_flag(r),
            **_extra_vlm(r)})
    archive_videos.sort(key=lambda v: v.get("date", ""))  # oldest → newest
    archive_year_summary = dict(sorted(_per_year.items()))

    # PD 2026-11-16: MILESTONE-ERA footage injection. When the target date is a registered
    # milestone, arc._milestone_directive FORCES the writer to cast first-day / past-era
    # footage — but the archive sampler above caps ~8/year by RECENCY, so for an adoption day it
    # surfaces that year's DECEMBER clips, not the actual arrival; the 2025-11-15 first-day set
    # (383 assets) sat unused while the directive asked for it (directive ≠ availability — the
    # milestone twin of D26). So when a milestone is active, GUARANTEE footage captured within
    # ±MILESTONE_POOL_DAYS of its month/day across PAST years into the pool (earliest year =
    # the arrival / first occurrence), bypassing the per-year cap. Kill switch MILESTONE_POOL=0.
    if os.getenv("MILESTONE_POOL", "1") != "0":
        try:
            # PD 2026-11-17: ±_md was 7, so the whole ±7-day window (e.g. 11-08..11-22 for the
            # 11-15 adoption day) got era footage force-injected — which pushed EVERY episode in
            # that fortnight toward old/unavailable nostalgia (the 11-17 "0컷" failure: injected
            # 2017-2022 photos not mirrored to GCS). The launch batch renders target=publish-day
            # (produced the day before), so a milestone episode is essentially never 2 days late;
            # ±1 keeps the day-of + a one-day late-render tolerance while excluding the polluting
            # tail. MILESTONE_POOL_DAYS overrides. Match the milestone by (month,day) proximity to
            # target, then center the footage window on the MILESTONE's date, not the target.
            _md = int(os.getenv("MILESTONE_POOL_DAYS", "1"))
            _near = []
            for _o in range(-_md, _md + 1):
                _dd = target + dt.timedelta(days=_o)
                _near.append((_dd.month, _dd.day))
            _mrow = None
            for _mm, _ddy in _near:
                _r = con.execute("SELECT tag, subjects_csv, month, day FROM milestones "
                                 "WHERE month=? AND day=? LIMIT 1", (_mm, _ddy)).fetchone()
                if _r:
                    _mrow = _r
                    break
            if _mrow:
                _mtag = (_mrow["tag"] or "")
                # The milestone's PET of interest = first token of the tag when it's a pet name
                # (leo_adoption → leo, ryani_birthday → ryani); channel/holiday tags → both pets.
                # Filter to that pet so an adoption/birthday surfaces THAT animal's first-day/baby
                # footage, not 11 years of the other pet's mid-November clips.
                _pet = _mtag.split("_", 1)[0] if _mtag.split("_", 1)[0] in ("leo", "ryani") else None
                _subj_sql = f" AND subjects_csv LIKE '%{_pet}%'" if _pet else ""
                _cap = int(os.getenv("MILESTONE_POOL_N", "16"))
                _ref = dt.date(2024, _mrow["month"], _mrow["day"])  # leap-safe, milestone-centered
                _window = sorted({(_ref + dt.timedelta(days=o)).strftime("%m-%d")
                                  for o in range(-_md, _md + 1)})
                _qm = ",".join("?" * len(_window))
                _have = _recent_ids | {v["id"] for v in archive_videos}
                _n_inj = 0
                for r in con.execute(
                    f"""SELECT asset_id, activity, subjects_csv, mood, scene_description, pd_notes,
                               duration_sec, captured_iso, location_type, notes, has_human
                        FROM assets
                        WHERE vlm_analyzed_at IS NOT NULL AND kind='video' AND quality_score >= 0.6
                          AND captured_iso IS NOT NULL
                          AND dup_of IS NULL
                          AND substr(captured_iso,6,5) IN ({_qm})
                          AND substr(captured_iso,1,4) < ?{_subj_sql}
                        ORDER BY captured_iso ASC LIMIT ?""",   # oldest (arrival/baby) first
                        _window + [str(target.year), _cap]).fetchall():
                    if r["asset_id"] in _have:
                        continue
                    _have.add(r["asset_id"])
                    archive_videos.append({
                        "id": r["asset_id"], "act": r["activity"] or "",
                        "sub": _ground_subjects(r["subjects_csv"], r["captured_iso"]),
                        "mood": r["mood"] or "", "sc": _ground_truth_sc(r),
                        "dur": r["duration_sec"], "date": (r["captured_iso"] or "")[:10],
                        "years_ago": _years_ago(r["captured_iso"] or ""),
                        "loc": r["location_type"] or "", "has_human": bool(r["has_human"]),
                        "motion": _motion_level(r), "outing": _outing_flag(r),
                        "milestone_era": True, **_extra_vlm(r)})
                    _n_inj += 1
                if _n_inj:
                    archive_videos.sort(key=lambda v: v.get("date", ""))
                    log.info("RF pool: injected %d milestone-era clips (±%dd of %02d-%02d)",
                             _n_inj, _md, _mrow[0], _mrow[1])
        except Exception as _e:  # noqa: BLE001
            log.warning("milestone-era pool injection skipped: %s", _e)

    # PD 2026-06-11: year-stratified OLD photos too — 2500+ photos exist but only the
    # recent ~50 reached the writer, so aged baby Ryani/Leo (2016~) was never usable
    # (the Ryani-intro needs exactly that). Same year-cap pattern as archive_videos.
    _recent_photo_ids = {p["id"] for p in best_photos}
    archive_photos: list[dict] = []
    _ppy: dict[str, int] = {}
    for r in con.execute(
        """
        SELECT asset_id, activity, subjects_csv, mood, background, scene_description,
               pd_notes, notes, captured_iso, has_human
        FROM assets
        WHERE vlm_analyzed_at IS NOT NULL AND kind='photo' AND quality_score >= 0.7
          AND captured_iso IS NOT NULL AND file_path NOT LIKE '%.heic'
          AND (decoration_level IS NULL OR decoration_level = 'none')
          AND dup_of IS NULL
        ORDER BY quality_score DESC, captured_iso DESC
        """,
    ).fetchall():
        if r["asset_id"] in _recent_photo_ids:
            continue
        yr = (r["captured_iso"] or "")[:4]
        if not yr or _ppy.get(yr, 0) >= ARCHIVE_PER_YEAR:
            continue
        _ppy[yr] = _ppy.get(yr, 0) + 1
        archive_photos.append({
            "id": r["asset_id"], "act": r["activity"] or "",
            "sub": _ground_subjects(r["subjects_csv"], r["captured_iso"]), "mood": r["mood"] or "",
            "bg": r["background"] or "", "sc": _ground_truth_sc(r),
            "date": (r["captured_iso"] or "")[:10],
            "years_ago": _years_ago(r["captured_iso"] or ""),
            "has_human": bool(r["has_human"]), **_extra_vlm(r)})
    archive_photos.sort(key=lambda v: v.get("date", ""))

    # Episode stories from #episode channel (least-used first)
    episode_stories = [
        {"text": r["text"], "use_count": r["use_count"]}
        for r in con.execute(
            "SELECT text, use_count FROM episode_stories ORDER BY use_count ASC, created_at DESC LIMIT 10"
        ).fetchall()
    ]

    # PD 2026-07-11: the grandparents' EXPLICIT recent asks — the [요청]/[컨셉]-tagged
    # rows the grandmompapa bot distilled from what they actually described — are the
    # story SPINE, but they were mixed indistinguishably into episode_stories with
    # generic chatter, so the writers (AV especially) didn't commit to them. Surface
    # them as their OWN recency-ordered field; both writer prompts require building on
    # one of these when present (ranking just below an explicit PD /concept directive).
    grandmompapa_recent = [
        {"text": r["text"], "date": (r["created_at"] or "")[:10]}
        for r in con.execute(
            "SELECT text, created_at FROM episode_stories "
            "WHERE (text LIKE '[요청]%' OR text LIKE '[컨셉]%') "
            "ORDER BY created_at DESC LIMIT 12"
        ).fetchall()
    ]

    # Object references from #references channel
    object_refs = []
    try:
        for r in con.execute(
            "SELECT name, description, category, subjects FROM object_refs ORDER BY created_at DESC LIMIT 20"
        ).fetchall():
            object_refs.append({
                "name": r["name"], "description": r["description"],
                "category": r["category"], "subjects": r["subjects"],
            })
    except Exception:
        pass  # table may not exist yet

    # Set library — grouped backgrounds from actual photos
    set_library = {}
    set_lib_path = ROOT / "data" / "set_library.json"
    if set_lib_path.exists():
        try:
            set_library = json.loads(set_lib_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    # Compact version for LLM context
    bg_refs = []
    for name, info in set_library.items():
        ref = {
            "set_id": name,
            "korean": info.get("korean", ""),
            "props": info.get("props_from_photos", info.get("props", "")),
            "photo_count": info.get("photo_count", 0),
            "window_directions": info.get("window_directions"),
            "window_size": info.get("window_size"),
            "window_note": info.get("window_note"),
        }
        # Phase A/C — pipe auto-synthesized knowledge through to Writer/Director.
        # These fields exist when set_knowledge_builder has been run on this set.
        for k in ("persistent_background", "recurring_items", "typical_actions",
                  "era_changes", "notable_details", "anti_stereotypes",
                  "pd_notes",  # pd_notes = PD-confirmed manual physical facts (highest authority)
                  "room_layout_3d",  # 3D anchor map — Director thinks in 3D first
                  "window_note"):
            if k in info:
                ref[k] = info[k]
        bg_refs.append(ref)

    # background_refs (PD-curated via #background Slack channel — table existed
    # since 2026-05-25 but was NEVER read until this fix on 2026-05-31).
    # Each row has space_name + a Veo-prompt-ready description of one specific
    # photo of one space. Multiple photos can describe the same space.
    try:
        bg_refs_pd = [
            {
                "id": r["id"],
                "space_name": r["space_name"],
                "file_path": r["file_path"],
                "description": r["description"],
            }
            for r in con.execute(
                "SELECT id, space_name, file_path, description FROM background_refs ORDER BY id"
            ).fetchall()
        ]
    except sqlite3.OperationalError:
        bg_refs_pd = []

    # set_objects rows (Phase B) — list of all known canonical objects per set.
    # Writer can reference these by name_ko; Director embeds the description in
    # motion_prompts so AI doesn't invent generic props.
    try:
        set_objects = [
            {
                "set_anchor": r["set_anchor"],
                "name_ko": r["name_ko"],
                "description": r["description"],
                "category": r["category"],
                "frequency": r["frequency"],
                "era": r["era"],
                "source": r["source"],
            }
            for r in con.execute(
                "SELECT set_anchor, name_ko, description, category, frequency, era, source "
                "FROM set_objects ORDER BY set_anchor, category, name_ko"
            ).fetchall()
        ]
    except sqlite3.OperationalError:
        # Table doesn't exist yet (migration not applied) — graceful fallback
        set_objects = []

    # Phase F: character_library (VLM-learned human cast appearance).
    # Loaded from data/character_library.json + character_objects DB rows.
    char_library: dict = {}
    char_lib_path = ROOT / "data" / "character_library.json"
    if char_lib_path.exists():
        try:
            char_library = json.loads(char_lib_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    character_knowledge = []
    for char_id, info in char_library.items():
        entry = {
            "character_id": char_id,
            "korean": info.get("korean", ""),
            "role": info.get("role", ""),
            "gender": info.get("gender"),
            "age_range": info.get("age_range"),
        }
        for k in ("appearance_summary", "recurring_outfits", "hair",
                  "accessories", "notable_details", "anti_stereotypes",
                  "uncertainty_notes", "pd_notes"):
            if k in info:
                entry[k] = info[k]
        character_knowledge.append(entry)

    try:
        character_objects = [
            {
                "character_id": r["character_id"],
                "name_ko": r["name_ko"],
                "description": r["description"],
                "category": r["category"],
                "frequency": r["frequency"],
                "era": r["era"],
                "source": r["source"],
            }
            for r in con.execute(
                "SELECT character_id, name_ko, description, category, frequency, era, source "
                "FROM character_objects ORDER BY character_id, category, name_ko"
            ).fetchall()
        ]
    except sqlite3.OperationalError:
        character_objects = []

    # PD 2026-11-17 ROOT FIX (gutted-render / "missing source" 슬롯 실패의 근본): the DB keeps
    # records for assets ingested on the Mac that never reached the VM and were pruned — ~3% of the
    # fresh pool is neither on local disk NOR in GCS. With no availability check at SELECTION, the
    # Writer builds a concept around one, it drops at render ("gutted render: only 1/2 cuts
    # survived — missing source"), the slot fails and self-heal re-rolls into the same landmines
    # (the session-long 0컷/gutted failures). Surface ONLY fetchable assets: local is instant, and
    # a GCS HEAD (gcs.exists — not a download) runs only for the non-local few. RF_AVAIL_FILTER=0 reverts.
    if os.getenv("RF_AVAIL_FILTER", "1") == "1":
        try:
            _pools = [best_photos, best_videos, archive_videos, archive_photos]
            _ids = {e.get("id") or e.get("asset_id")
                    for pool in _pools for e in pool
                    if isinstance(e, dict) and (e.get("id") or e.get("asset_id"))}
            if _ids:
                _fp = {r[0]: r[1] for r in con.execute(
                    "SELECT asset_id, file_path FROM assets WHERE asset_id IN "
                    f"({','.join('?' for _ in _ids)})", list(_ids)).fetchall()}
                from icloud import gcs as _gcs
                _seen: dict = {}

                def _avail(e) -> bool:
                    aid = e.get("id") or e.get("asset_id")
                    if aid in _seen:
                        return _seen[aid]
                    fp = _fp.get(aid)
                    ok = bool(fp and Path(fp).exists())
                    if not ok and fp:
                        try:
                            ok = bool(_gcs.enabled() and _gcs.exists(fp))
                        except Exception:
                            ok = False
                    _seen[aid] = ok
                    return ok

                _before = sum(len(p) for p in _pools)
                best_photos[:] = [e for e in best_photos if _avail(e)]
                best_videos[:] = [e for e in best_videos if _avail(e)]
                archive_videos[:] = [e for e in archive_videos if _avail(e)]
                archive_photos[:] = [e for e in archive_photos if _avail(e)]
                _dropped = _before - sum(len(p) for p in _pools)
                if _dropped:
                    log.info("RF avail-filter: dropped %d unavailable pool assets (local+GCS both missing)",
                             _dropped)
        except Exception as _e:
            log.warning("RF availability filter skipped: %s", _e)

    return {
        "target_date": target.isoformat(),
        "tone_history_7d": tones,
        "recent_themes_7d": themes,
        "milestones": milestones,
        "episode_stories": episode_stories,
        "grandmompapa_recent": grandmompapa_recent,  # 조부모 최근 명시 요청/제안 — spine 우선
        "object_references": object_refs,
        "set_library": bg_refs,
        "set_objects": set_objects,
        "pd_background_refs": bg_refs_pd,  # Slack #background PD-curated detailed descriptions
        "character_knowledge": character_knowledge,  # Phase F — VLM-learned human cast appearance
        "character_objects": character_objects,      # Phase G — recurring outfit/hair/accessory rows
        "available_photos": best_photos,
        "available_videos": best_videos,
        "archive_videos": archive_videos,          # PD 2026-06-07: past clips for memory-lane (years_ago stamped)
        "archive_photos": archive_photos,          # PD 2026-06-11: year-stratified OLD photos (baby Ryani/Leo)
        "archive_year_summary": archive_year_summary,
        "video_date_clusters": video_date_summary,
        "video_locations": {r[0]: r[1] for r in con.execute(
            "SELECT location_type, count(*) FROM assets WHERE kind='video' AND vlm_analyzed_at IS NOT NULL GROUP BY location_type"
        ).fetchall()},
    }


# ──────────────────────────────────────────────────────────────────────
# LLM: propose concepts
# ──────────────────────────────────────────────────────────────────────
def _propose_concepts_legacy(target: dt.date, context: dict, style_filter: str | None) -> list[dict]:
    """Single-pass fallback using producer_propose.md (the old behavior)."""
    system = _pl.load(PROPOSE_PROMPT_PATH)
    user_prompt = json.dumps(context, ensure_ascii=False, default=str)

    from agents.llm_cascade import call_text_cascade
    user_msg = user_prompt + (
        f"\n\nReturn ONLY a JSON array with EXACTLY 1 concept: {style_filter} only. No prose."
        if style_filter else
        "\n\nReturn ONLY a JSON array with EXACTLY 2 concepts: 1 ai_vtuber + 1 real_footage. No prose."
    )
    system_msg = system + "\n\nIMPORTANT: Output ONLY a JSON array. No explanation, no analysis, no markdown. Just the JSON array starting with [ and ending with ]."
    text = call_text_cascade(system_msg, user_msg, max_tokens=16000).strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()
    if not text:
        raise RuntimeError("LLM returned empty response for concept proposals")
    # strict=False tolerates raw control chars (unescaped newlines/tabs inside a
    # JSON string) that LLMs sometimes emit — otherwise a single stray newline in a
    # motion_prompt blew up the whole legacy fallback ("Invalid control character").
    try:
        return json.loads(text, strict=False)
    except json.JSONDecodeError:
        match = re.search(r'\[[\s\S]*\]', text)
        if match:
            return json.loads(match.group(0), strict=False)
        raise RuntimeError(f"No valid JSON array in LLM response (len={len(text)}): {text[:200]}")


def _av_era_floor() -> str:
    """Earliest capture date an ai_vtuber present-day concept may source from.

    PD 2026-06-23 (#1 generator grounding). The asset pool is dominated by ~6,600
    pre-Leo (2015-2018) photos/clips; the AV Writer kept pulling them for Leo
    episodes, so the render showed a pre-Leo stray tabby labelled "레오" (ep 034500)
    or cut a 4-month kitten Leo against an 8-month Leo as one moment (택배 v1) — the
    era-mix the deterministic gate then has to reject. Fixing the CHECKER isn't
    enough; the GENERATOR must not select those assets in the first place.

    Floor = Leo's 6-month mark (exists_from + 182d ≈ 2026-03-25): excludes ALL
    pre-Leo footage AND Leo's fast-changing 0-6mo kitten window. With the youngest
    sourced Leo always ≥6 months, the temporal gate's kitten rule can never fire on
    AV, and the >1yr rule can't either — AV concepts pass the era-mix gate by
    construction. Override via env AV_ERA_FLOOR (set "" to disable, e.g. for an
    explicit narrated memory-lane batch that intentionally uses archive footage)."""
    env = os.getenv("AV_ERA_FLOOR")
    if env is not None:
        return env
    try:
        from agents import canon as _canon
        ef = dt.date.fromisoformat(_canon.LEO["exists_from"])
        return (ef + dt.timedelta(days=182)).isoformat()
    except Exception:
        return "2026-03-25"


def _backfill_av_set_anchor(concept: dict, style_filter: str | None) -> dict:
    """Guarantee an ai_vtuber concept carries a `set_anchor` (PD 2026-07-11).

    An AV concept with no set_anchor makes the cameraman's `_resolve_scene_ref` miss the
    real-room reference in set_library and silently fall back to a GPT-invented generic
    room — the root of AV backgrounds drifting off the real home. If the Director left it
    empty, derive it deterministically from the cuts' most common `space`; if the cuts
    carry no space either, default to `home_livingroom` (the channel's home base). Never
    overwrites a set_anchor the Director did set. RF is unaffected (it renders real clips,
    not scene_ref stills)."""
    is_av = (style_filter == "ai_vtuber"
             or (concept.get("render_style") or "").strip() == "ai_vtuber")
    if not is_av or str(concept.get("set_anchor") or "").strip():
        return concept
    from collections import Counter
    spaces = [str(cu.get("space") or cu.get("set_anchor") or "").strip()
              for cu in (concept.get("cuts") or [])]
    spaces = [s for s in spaces if s and s != "?"]
    anchor = Counter(spaces).most_common(1)[0][0] if spaces else "home_livingroom"
    concept["set_anchor"] = anchor
    log.info("backfill AV set_anchor=%s (Director left it empty)", anchor)
    return concept


# PD 2026-08-31: the two-pet cast makes "서로의 역할/루틴을 바꿔보기" (role reversal / routine
# swap) an easy structure the AV Writer keeps re-landing on (8/22 '역할 반전 도전', 9/1 '루틴
# 체인지', 9/30 '자다가 우리 리듬이 바뀌어버렸다'+'서로 바뀐 밥 그릇'). The content-dedup gate misses
# it because differently-worded swap episodes share no content NOUNS — so detect the PREMISE itself.
# NOTE: this is a CHEAP lexical PRE-FILTER, not the authority — a regex can't cover every synonym
# ("리듬"↔"루틴", passive "바뀌"↔active "바꿔") and WILL keep leaking new phrasings. The real
# backstops are Giri's semantic 역할스왑 cap (reviewer.py) + the launch AV reroll (a leaked swap that
# reaches render is caught by Giri and re-rolled to a fresh concept). Widen it opportunistically when
# a new phrasing leaks (as 9/30 did), but don't rely on it alone. PD 2026-09-27: +리듬/생활패턴/페이스/
# 일과 synonyms, +passive 바뀌/뒤바뀌/뒤섞, +"서로 바뀐 <물건>"(밥그릇/자리/방석 swapped between the pets).
# incl. Korean passive-past surface forms 바뀐/뒤바뀐 (바뀌+ㄴ contracts to 바뀐 — a distinct
# string that "바뀌" doesn't cover); "바뀐" also matches inside "뒤바뀐".
_SWAP_VERB = r"(?:뒤바꾸|뒤바뀌|뒤바뀐|바꾸|바꿔|바뀌|바뀐|반전|체인지|체험|교체|교환|스왑|뒤섞|흉내)"
_AV_ROLESWAP_RX = re.compile(
    r"역할\s*(?:이|가|을|를)?\s*" + _SWAP_VERB + r"|"
    r"(?:루틴|리듬|생활\s*패턴|생활\s*리듬|일과|페이스|순서)\s*(?:이|가|을|를)?\s*" + _SWAP_VERB + r"|"
    r"서로\s*(?:의)?\s*(?:루틴|리듬|역할|습관|자리|입장|밥\s*그릇|그릇|방석|일과)\s*(?:이|가|을|를)?\s*" + _SWAP_VERB + r"|"
    r"(?:레오|랴니)\s*루틴\s*체험|"
    r"입장\s*바꿔|처지\s*바꿔|서로\s*(?:바꿔|바뀐|바뀌|뒤바뀐|뒤바뀌)"
)


def _av_role_swap_hit(concept: dict) -> "str | None":
    """The matched role/routine-swap phrase if this AV concept is built on the (overused)
    'two pets swap roles/routines' premise, else None. Scans theme, title, and each cut's
    action/captions — the premise surfaces in wording even when the content nouns differ
    episode-to-episode (which is exactly why the content-dedup gate can't catch it)."""
    blobs = [str(concept.get("theme") or ""), str(concept.get("title") or "")]
    for c in (concept.get("cuts") or []):
        blobs.append(str(c.get("action") or ""))
        cap = c.get("captions")
        if isinstance(cap, list):
            blobs += [(s.get("ko", "") if isinstance(s, dict) else str(s)) for s in cap]
    m = _AV_ROLESWAP_RX.search("\n".join(blobs))
    return m.group(0) if m else None


# PD 2026-08-31: AV concepts keep hiding behind a "fake device/AI observes-and-analyzes the pets"
# meta-framing (관찰카메라·시뮬레이터·분석 리포트·프로그램 v1.0) — a UI narrates while the pets just
# coexist doing separate things, so nothing actually HAPPENS and there is NO comedic kick ("이게 뭐야,
# 돈만 쓰고, kick이 없잖아"). It reads as filler and Seedance renders the fake overlays awkwardly. Detect
# the gimmick at the CONCEPT level and forbid it — the humor must come from a real event, not a popup.
_AV_KICKLESS_META_RX = re.compile(
    r"관찰\s*(?:카메라|일지)|관측\s*카메라|CCTV|"
    r"시뮬레이(?:터|션)|"
    r"분석\s*(?:카메라|리포트|프로그램|시스템|모드|중|일지)|"
    r"실험\s*(?:실|카메라|리포트)|"
    r"(?:AI|인공지능)\s*(?:카메라|관찰|분석|리포트)|"
    r"(?:프로그램|시스템)\s*v\s*\d"
)


def _av_kickless_meta_hit(concept: dict) -> "str | None":
    """The matched phrase if this AV concept is built on a 'fake device/AI observes/analyzes/
    simulates the pets' meta-framing — a gimmick that reliably has NO comedic kick (the pets just
    coexist while a UI narrates). Scans the CONCEPT frame (theme/title/narrative), NOT per-cut
    captions (a witty 'ERROR 404' caption line is fine; the concept BEING a fake analyzer is not)."""
    blob = "\n".join(str(concept.get(k) or "") for k in ("theme", "title", "narrative_oneliner"))
    m = _AV_KICKLESS_META_RX.search(blob)
    return m.group(0) if m else None


def _recent_theme_clusters(target: dt.date, days: int) -> dict:
    """PD 2026-12-02: {theme-cluster → most-recent theme string} for episodes that AIRED
    (scheduled/rendered/uploaded) in the last `days` days, STRICTLY before `target`. Used by
    the THEME-CLUSTER cooldown in both lanes — a cluster (water/…) that aired within the window
    is spaced out for `days` days, then welcome again. LANE-AGNOSTIC on purpose: to the viewer
    "또 수영이다" whether the prior water episode was RF or AV. Strictly-before-today so a day's
    own siblings don't false-trigger here (intra-batch dedup covers that).

    FOOTAGE-GROUNDED (PD 2026-12-02): an episode's cluster is read from what its CLIPS show
    (episode_theme_clusters → VLM scene_description + geo/activity over its cuts), not just the
    title — a 풀코스 pool episode the title keyword misses is still caught by its clips. Cheap
    (title + a per-card asset lookup over a ≤handful-of-cards window); no LLM."""
    from agents import concept_brainstorm as _cbt
    import json as _json
    out: dict = {}
    try:
        con = _db()
        for (_th, _pj, _d) in con.execute(
                "SELECT theme, payload_json, date FROM cards WHERE state!='archived' "
                "AND theme IS NOT NULL AND date >= ? AND date < ? "
                "AND (youtube_video_id IS NOT NULL OR output_video_path IS NOT NULL "
                "     OR uploaded=1) ORDER BY date DESC",
                ((target - dt.timedelta(days=max(1, days))).isoformat(),
                 target.isoformat())).fetchall():
            try:
                _pl = _json.loads(_pj or "{}")
            except Exception:
                _pl = {}
            for _cl in _cbt.episode_theme_clusters(con, _pl, title_text=_th):
                out.setdefault(_cl, _th)
        if os.getenv("PRODUCER_DB_REUSE", "1") == "0":
            con.close()
    except Exception as e:
        log.warning("recent-theme-cluster lookup failed: %s", e)
    return out


def propose_concepts(target: dt.date, context: dict, style_filter: str | None = None,
                     progress_cb: ProgressCb = None) -> list[dict]:
    """Generate 1-2 video concepts.

    Default flow (USE_WRITER_DIRECTOR != "0"): Writer (Opus 4.7, 3-pass) → Director
    (Opus 4.7, 1-pass). Story-first, then cinematography.

    Fallback: legacy single-pass using producer_propose.md (Sonnet 4.6).
    Triggers on writer_director failure or when USE_WRITER_DIRECTOR=0.
    """
    # PD 2026-06-05: real_footage uses its DEDICATED concept prompt
    # (realfootage_concept.md) — concept ideation + 쿠들습격 baseline + the
    # 3 quality axes PD demanded (caption wit/말맛, editing rhythm,
    # story depth/twist) + grounding + readability. ONE clean prompt,
    # then _render_realfootage_direct (no card-writer re-dramatization).
    # PD 2026-06-10 (a): reset LLM circuit breakers at the START of each proposal run
    # so a provider that recovered (OpenAI/Gemini back up) is re-probed instead of the
    # whole run staying routed to the last fallback (Anthropic) on stale-open circuits.
    try:
        from agents import circuit as _circuit
        _circuit.reset_all()
    except Exception:
        pass

    # PD 2026-06-13: MACRO Reviewer — fetch the channel macro context (recent episodes
    # + performance + audience comments) ONCE, inject it into the Writer, then after the
    # Writer drafts, review for freshness/audience-fit and rewrite up to N times. This
    # catches "too similar to what we already shipped" that Giri (single-episode) can't.
    from agents import reviewer_macro as _rv
    try:
        _macro = _rv.fetch_macro_context(_db())
        context["macro_context"] = _rv.macro_context_text(_macro)
    except Exception as e:
        log.warning("macro context fetch failed: %s", e)
        _macro = {}

    def _one_pass() -> list:
        if style_filter == "real_footage":
            return _propose_realfootage_singlepass(
                target, context, progress_cb,
                prior_feedback=context.get("reviewer_feedback", "")) or []
        # --- AV path (ai_vtuber) below ---
        # #1 generator grounding (PD 2026-06-23): restrict the asset pools the AV
        # Writer + brainstorm can pick from to the current era, so AV can't source a
        # pre-Leo cat or a kitten-era clip (root of the 034500 / 택배 era-mix). RF
        # already returned above and gets the full pool (memory-lane uses archive).
        # context here is a per-lane copy (launch passes dict(context)), so
        # reassigning the pool keys does not affect the RF call.
        _floor = _av_era_floor()
        if _floor:
            for _key in ("available_photos", "available_videos"):
                _pool = context.get(_key) or []
                _kept = [a for a in _pool if (a.get("date") or "") >= _floor]
                if len(_kept) != len(_pool):
                    log.info("AV era-floor %s: %s %d→%d (dropped %d pre-era)",
                             _floor, _key, len(_pool), len(_kept), len(_pool) - len(_kept))
                context[_key] = _kept
        if os.getenv("USE_WRITER_DIRECTOR", "1") == "0":
            return _propose_concepts_legacy(target, context, style_filter)
        # PD 2026-06-06: feed the UNIFIED arc into the ai_vtuber writer.
        try:
            from agents import arc as _arc
            context["series_so_far"] = _arc.series_so_far(_db(), n=10)
            context["arc_directive"] = _arc.next_directive(
                _db(), today=target.isoformat(), render_style="ai_vtuber")
        except Exception as e:
            log.warning("arc directive (av) failed: %s", e)
        # Same-batch concept-dedup: fold the sibling-slot exclusions INTO the arc
        # directive the Writer/Director always reads — so dedup holds whether or not
        # the (optional, sometimes-off) brainstorm stage runs. [[batch_concept_dedup_gate]]
        try:
            from agents import concept_brainstorm as _cb
            _xb = _cb._exclude_block(context)
            if _xb:
                context["arc_directive"] = (context.get("arc_directive") or "") + "\n" + _xb
        except Exception as e:
            log.warning("av exclude_concepts inject failed: %s", e)
        # PD 2026-12-02: self-heal feedback-learning — fold the AVOIDANCE note into the directive
        # the AV Writer/Director always reads, so recent recurring failures are avoided upfront.
        _sh_av = context.get("selfheal_avoidance")
        if _sh_av:
            context["arc_directive"] = (context.get("arc_directive") or "") + "\n\n" + str(_sh_av)
        # PD 2026-06-14: brainstorm storylines and let the reviewer (YouTube-audience lens)
        # pick the winner BEFORE the expensive render — the reviewer gates the IDEA, not the
        # finished $40-50 video. The winning storyline seeds the Writer. CONCEPT_BRAINSTORM=0
        # to disable.
        if os.getenv("CONCEPT_BRAINSTORM", "1") != "0":
            try:
                from agents import concept_brainstorm as _cb
                _brief = (context.get("arc_directive") or "").strip() \
                    or ("레오·랴니의 짧은 숏츠 — 참신한 상상/반사실/일상 과장 중 하나로. "
                        "장소·구조·계절은 이야기에 맞게 자유롭게(거실 현실→상상→현실은 한 옵션일 뿐).")
                _n = int(os.getenv("CONCEPT_BRAINSTORM_N", "5"))
                # Pass context so the brainstorm honors exclude_concepts — same-batch
                # concept-dedup (don't ship two near-identical concepts on one day).
                _res = _cb.best("ai_vtuber", _brief, _n, context=context)
                _win = _res.get("winner")
                if _win:
                    if progress_cb:
                        _rk = " | ".join(f"{c.get('audience_score')}:{c.get('title')}"
                                         for c in _res.get("ranking", [])[:_n])
                        progress_cb(f":brain: 컨셉 {_n}개 브레인스토밍 → 시청자 랭킹: {_rk}")
                        progress_cb(f":trophy: 승자({_win.get('audience_score')}/10): {_win.get('title')}")
                    _beats = _win.get("beats") or []
                    _beat_txt = " / ".join(str(b) for b in _beats) if isinstance(_beats, list) else str(_beats)
                    context["arc_directive"] = (
                        (context.get("arc_directive") or "")
                        + f"\n\n## ★리뷰어가 시청자 관점으로 선택한 스토리라인 (이걸로 전개):\n"
                        + f"제목: {_win.get('title')}\n로그라인: {_win.get('logline')}\n"
                        + f"상상 훅: {_win.get('imagination_hook')}\n비트: {_beat_txt}\n"
                        + "위 스토리라인을 충실히 컷으로 전개하라.")
            except Exception as e:
                log.warning("concept brainstorm gate failed (skipping): %s", e)
        # PD 2026-08-27: feed the AV Writer the lane-scoped POPULAR-concept signal (by views)
        # the way RF gets it via _rf_winning_signal — "AV 만들 때 최근 인기 컨셉 참고". The signal
        # is the performance/reviewer feedback (bandit + video_performance); set once, empty on
        # too-little-data. writer_director hoists it to recent_popular_concepts_by_views.
        if style_filter == "ai_vtuber" and not context.get("recent_winning_concepts"):
            try:
                from agents.channel_manager import portfolio_signal
                _av_sig = portfolio_signal(lane="ai_vtuber")
                if _av_sig:
                    context["recent_winning_concepts"] = _av_sig
            except Exception as _e:
                log.warning("AV winning-signal inject failed: %s", _e)
        try:
            from agents.writer_director import propose_concepts_v2
            concepts = propose_concepts_v2(
                target, context, style_filter=style_filter, progress_cb=progress_cb) or []
            good = [c for c in concepts if (c.get("cuts") or [])]
            if not good and concepts:
                if progress_cb:
                    progress_cb(":warning: 컨셉에 컷이 없음(LLM 불완전 출력) — 1회 재시도")
                retry = propose_concepts_v2(
                    target, context, style_filter=style_filter, progress_cb=progress_cb) or []
                good = [c for c in retry if (c.get("cuts") or [])]
            if concepts and not good and progress_cb:
                progress_cb(":x: 재시도 후에도 컷 없는 컨셉만 — LLM 불안정, 슬롯 비움(churn 방지)")
            good = [_backfill_av_set_anchor(c, style_filter) for c in good]
            # PD 2026-08-31: forbid the recurring role/routine-SWAP premise (AV only). PD:
            # "왜 자꾸 역할 바꾸기를 하냐 — 그만, 못하게 해." The content-dedup gate below can't see
            # it (swap episodes share no content nouns), so detect the premise and re-propose
            # ONCE with it named as forbidden. AV_ROLESWAP_GATE=0 reverts.
            if (good and style_filter == "ai_vtuber"
                    and os.getenv("AV_ROLESWAP_GATE", "1") == "1"):
                try:
                    _sw = [(c.get("title"), _av_role_swap_hit(c)) for c in good]
                    _sw = [(t, h) for t, h in _sw if h]
                    if _sw:
                        if progress_cb:
                            progress_cb(f":no_entry: AV 역할스왑 금지 게이트 — {len(_sw)}건 "
                                        f"(예: '{_sw[0][1]}') → 재작성")
                        context["arc_directive"] = (
                            (context.get("arc_directive") or "")
                            + "\n\n[역할스왑 금지] 위 컨셉은 두 펫이 '서로의 역할/루틴을 바꿔보는' "
                            "구조다(역할 반전·루틴 체인지·상대 흉내내기·입장 바꾸기). 이 premise는 "
                            "이미 여러 번 나와 식상하다 — 절대 다시 쓰지 마라. 레오와 랴니가 '각자의 "
                            "진짜 성격·습관' 그대로 부딪히거나 협력하는 새 사건으로 다시 짜라. 역할을 "
                            "바꾸지 말고, 둘의 '차이 그 자체'가 웃긴 상황을 만들어라.")
                        _rs = propose_concepts_v2(
                            target, context, style_filter=style_filter,
                            progress_cb=progress_cb) or []
                        _rsg = [c for c in _rs if (c.get("cuts") or [])]
                        if _rsg:
                            good = [_backfill_av_set_anchor(c, style_filter) for c in _rsg]
                except Exception as e:
                    log.warning("AV role-swap gate failed: %s", e)
            # PD 2026-08-31: forbid the kick-less "fake system observes/analyzes the pets" framing.
            # PD: "이게 뭐야, 돈만 쓰고, 재미도 없고, kick이 없잖아" (9/2 관찰카메라). AV_KICKLESS_META_GATE=0 reverts.
            if (good and style_filter == "ai_vtuber"
                    and os.getenv("AV_KICKLESS_META_GATE", "1") == "1"):
                try:
                    _km = [(c.get("title"), _av_kickless_meta_hit(c)) for c in good]
                    _km = [(t, h) for t, h in _km if h]
                    if _km:
                        if progress_cb:
                            progress_cb(f":no_entry: AV kick-부재 메타프레이밍 금지 — {len(_km)}건 "
                                        f"(예: '{_km[0][1]}') → 재작성")
                        context["arc_directive"] = (
                            (context.get("arc_directive") or "")
                            + "\n\n[kick 필수·가짜 관찰시스템 금지] 위 컨셉은 '관찰카메라/시뮬레이터/분석 "
                            "리포트' 같은 가짜 장치가 펫을 관찰·분석하는 틀이다 — 장치가 코멘트만 하고 정작 "
                            "아무 사건도 안 일어나 kick(빵 터지는 순간)이 없다. 이런 메타프레이밍은 절대 쓰지 "
                            "마라. 대신 레오·랴니 사이에 실제로 '벌어지는 한 방'(구체적 사건·반전·payoff — 누가 "
                            "무엇을 훔치고/덮치고/골탕먹이고, 예상 밖 반응이 터지는)이 중심인 컨셉으로 다시 짜라. "
                            "제목만 봐도 '무슨 일이 터지는지' 보여야 한다.")
                        _rk = propose_concepts_v2(
                            target, context, style_filter=style_filter, progress_cb=progress_cb) or []
                        _rkg = [c for c in _rk if (c.get("cuts") or [])]
                        if _rkg:
                            good = [_backfill_av_set_anchor(c, style_filter) for c in _rkg]
                except Exception as e:
                    log.warning("AV kickless-meta gate failed: %s", e)
            # PD 2026-08-02: deterministic AV concept-dedup (mirrors the RF gate at
            # _propose_realfootage_singlepass). exclude_concepts is injected only as an
            # LLM-advisory "diverge from these" note for AV — and the Writer re-treaded it
            # (8/4 0800AV ≈ 8/3 1230AV, both a 거실 밈 with the two pets). If a proposed AV
            # shares an excluded episode's core content nouns, re-propose ONCE with the
            # collision named (a concept re-run is an LLM call, not the $3 render). Semantic
            # near-dups the lexical gate can't see (밈 vs 무빙 밈) are caught by Giri's
            # cross-day cap. AV_DEDUP_GATE=0 reverts.
            if (good and os.getenv("AV_DEDUP_GATE", "1") == "1"
                    and (context.get("exclude_concepts") or [])
                    and "[재탕검증]" not in (context.get("arc_directive") or "")):
                try:
                    from agents import concept_brainstorm as _cbd
                    _excl = context["exclude_concepts"]
                    _dups = [(c.get("title"), _cbd._concept_lexical_collision(c, _excl))
                             for c in good]
                    _dups = [(t, v) for t, v in _dups if v.get("collision")]
                    if _dups:
                        if progress_cb:
                            progress_cb(f":recycle: AV 재탕검증 — 최근 회차와 컨셉 재탕 "
                                        f"{len(_dups)}건 → 재작성")
                        _vs = "; ".join(
                            f"'{t}' ↔ 기존 '{v['vs']}' (공유 소재: {', '.join(v['shared'])})"
                            for t, v in _dups)
                        context["arc_directive"] = (
                            (context.get("arc_directive") or "")
                            + "\n\n[재탕검증] 위 컨셉이 최근 공개된 회차와 사실상 같은 이야기(핵심 "
                            "소재·사건이 겹침)다. 장소·클립만 바꾼 재탕 금지 — 겹친 소재 자체를 피하고 "
                            "완전히 다른 사건·활동·앵글로 새로 짜라. 단, 겹친 소재가 그날의 footage "
                            "사정상 불가피하면(예: 둘 다 랴니 물놀이) 억지로 무관한 이야기로 틀지 말고 "
                            "뒷 슬롯을 앞 회차의 '다음 편'으로 명확히 이어라 — 시간·난이도·전개를 "
                            "진전시켜(아침 첫 도전 → 저녁 물개 마스터, 예고편 → 본편) 제목·캡션이 "
                            "'2탄/이어서' 결을 갖게 하라. 같은 순간의 평평한 재탕은 금지, 의도된 "
                            "연속 시리즈는 환영이다:\n" + _vs)
                        _retry = propose_concepts_v2(
                            target, context, style_filter=style_filter,
                            progress_cb=progress_cb) or []
                        _rg = [c for c in _retry if (c.get("cuts") or [])]
                        if _rg:
                            good = [_backfill_av_set_anchor(c, style_filter) for c in _rg]
                except Exception as e:
                    log.warning("AV concept-dedup gate failed: %s", e)
            # PD 2026-12-02: AV THEME-CLUSTER cooldown (same machinery as RF). The lexical gate
            # above compares surface tokens; a water/간식/etc. theme that recurs under a different
            # word slips it. Canonicalize to the theme cluster and re-propose once if it aired in
            # the LAST N DAYS (lane-agnostic: RF water yesterday also silences AV water today —
            # "또 수영이다"). Spacing for N days, not a ban. RF_THEME_COOLDOWN=0 reverts both.
            if (good and os.getenv("RF_THEME_COOLDOWN", "1") == "1"
                    and "[테마쿨다운]" not in (context.get("arc_directive") or "")):
                try:
                    from agents import concept_brainstorm as _cbt
                    _win = max(1, int(os.getenv("RF_THEME_COOLDOWN_DAYS", "3")))
                    _recent_cl = dict(_recent_theme_clusters(target, _win))
                    for _sib in (context.get("batch_sibling_concepts") or []):
                        for _scl in _cbt.theme_clusters(_sib.get("theme") or _sib.get("title") or "",
                                                        _sib.get("logline") or ""):
                            _recent_cl.setdefault(_scl, (_sib.get("theme") or _sib.get("title") or "") + " (오늘 배치)")
                    _tcd = []
                    if _recent_cl:
                        for c in good:
                            _cc = _cbt.theme_clusters(c.get("title") or c.get("theme") or "",
                                                      c.get("logline") or "")
                            _hit = _cc & set(_recent_cl)
                            if _hit:
                                _tcd.append((c.get("title"), sorted(_hit),
                                             _recent_cl[sorted(_hit)[0]]))
                    if _tcd:
                        if progress_cb:
                            _cls = sorted({cl for _t, cls, _v in _tcd for cl in cls})
                            progress_cb(f":ocean: AV 테마쿨다운 — 최근 {_win}일 내 나간 테마"
                                        f"({', '.join(_cls)}) {len(_tcd)}건 → 다른 테마로 재작성")
                        _vs = "; ".join(f"'{t}' ↔ 최근 '{v}' (같은 테마: {', '.join(cls)})"
                                        for t, cls, v in _tcd)
                        context["arc_directive"] = (
                            (context.get("arc_directive") or "")
                            + f"\n\n[테마쿨다운] 위 컨셉이 최근 {_win}일 안에 나간 회차와 같은 테마 묶음"
                            "(물놀이/수영/바다는 전부 '물' 한 테마)이다 — 이 테마는 최근 나갔으니 이번엔 "
                            f"다른 테마로 새로 짜라. 영구 금지가 아니라 {_win}일 간격만 두는 것:\n" + _vs)
                        _retry = propose_concepts_v2(
                            target, context, style_filter=style_filter,
                            progress_cb=progress_cb) or []
                        _rg = [c for c in _retry if (c.get("cuts") or [])]
                        if _rg:
                            good = [_backfill_av_set_anchor(c, style_filter) for c in _rg]
                except Exception as e:
                    log.warning("AV theme-cooldown gate failed: %s", e)
            return good
        except Exception as e:
            log.warning("writer_director failed (%s) — falling back to legacy", e)
            if progress_cb:
                progress_cb(f":warning: Writer+Director 실패 ({str(e)[:80]}) — legacy fallback")
            return _propose_concepts_legacy(target, context, style_filter)

    # PD 2026-11-30 (비용 폭주): this reviewer-rewrite loop re-ran the FULL propose stack
    # (Opus Writer/Director + VLM grounding) once per pass, and the self-heal loop wraps it
    # (REVIEWER_MAX_REWRITES × RF_SELFHEAL_ROUNDS = up to 36× for ONE stubborn RF slot that
    # ships empty anyway). Default trimmed 5→3; the real saver is the exhaustion stop below.
    max_rw = int(os.getenv("REVIEWER_MAX_REWRITES", "3"))
    concepts: list = []
    _seen_assets: set = set()      # all clips any pass has cast (RF exhaustion detector)
    for _attempt in range(max_rw + 1):
        concepts = _one_pass()
        # PD 2026-06-16: enforce the single-wink rule on BOTH generation paths.
        # The legacy fallback doesn't pass through writer_director's caption
        # finalize, so a Director/legacy wink embedded in a story beat + the
        # auto-appended closer would double-wink. _enforce_wink_empty_captions is
        # idempotent, so re-applying it here (after the writer_director path may
        # already have) is safe.
        try:
            from agents.writer_director import (
                _enforce_wink_empty_captions as _wink1,
                _looks_like_wink as _lw, _pick_wink_subject as _pws,
                _build_wink_cut as _bwc)
            for _c in (concepts or []):
                _wink1(_c)  # ≤1 wink: dedupe + strip embedded (safe no-op for RF)
                _cuts = _c.get("cuts") or []
                # …and ≥1 wink, but ONLY for ai_vtuber: the legacy fallback doesn't
                # append a closing wink, so add the canonical closer if none
                # survived. real_footage is REAL clips and must NEVER get an
                # AI-generated wink-ending appended.
                _lane = (_c.get("render_style") or _c.get("style") or style_filter or "")
                if _lane != "real_footage" and _cuts and not any(_lw(cu) for cu in _cuts):
                    _c["cuts"] = _cuts + [_bwc(_pws(_c), _cuts[-1])]
        except Exception as _e:
            log.warning("wink normalize (producer) failed: %s", _e)
        if not concepts:
            break
        verdict = _rv.run_reviewer(concepts, _macro, style_filter or "both", progress_cb)
        if verdict.get("pass") or _attempt >= max_rw:
            break
        # PD 2026-11-30 (재작성 조기중단): the reviewer's rejection is almost always "최근 업로드와
        # 차별화하라" — unsatisfiable when a rewrite keeps RE-PICKING THE SAME CLIPS (introduces no
        # new footage vs. the prior pass), so the verdict can't change and the remaining passes burn
        # for nothing. This is a GENERATOR convergence stall, NOT pool exhaustion — the pool is
        # ~3.6k usable clips (PD 2026-12-01); the Writer just isn't widening its selection. Stop
        # when a pass adds no new asset_id. RF-only (AV reuses asset_ids as generation refs, so
        # "no new asset" there isn't the same signal). RF_REWRITE_EXHAUSTION_STOP=0 reverts.
        if (style_filter == "real_footage"
                and os.getenv("RF_REWRITE_EXHAUSTION_STOP", "1") != "0"):
            _now = {a for _c in (concepts or []) for _cut in (_c.get("cuts") or [])
                    for _k in ("asset_id", "secondary_asset_id") if (a := _cut.get(_k))}
            if _now and _now <= _seen_assets:  # rewrite introduced NO new clip → won't converge
                if progress_cb:
                    progress_cb(":stop_sign: Reviewer 재작성 중단 — 같은 클립 재선택(새 클립 0), "
                                "더 돌려도 '너무 비슷' 반복 (풀은 수천 가용 — Writer가 선택을 안 넓힘).")
                break
            _seen_assets |= _now
        context["reviewer_feedback"] = (
            "[Reviewer 거시 피드백 — 최근 업로드와 차별화하라] "
            + (verdict.get("rewrite_directive") or ""))
        if progress_cb:
            progress_cb(f":repeat: Reviewer 재작성 {_attempt + 1}/{max_rw}")
    return concepts


REALFOOTAGE_SINGLEPASS_PROMPT = ROOT / "agents" / "prompts" / "realfootage_concept.md"
# PD 2026-06-13: editing/clip-selection JUDGMENT guide (one-take is occasional, tempo
# /trim/length serve the Writer-Director's original intent, captions match the EDITED
# screen, caption reading-time drives cut length). Injected into agent system prompts so
# the AGENTS decide interactively — NOT hardcoded into producer branches.
EDITING_DIRECTION_PROMPT = ROOT / "agents" / "prompts" / "editing_direction.md"
# Companion PALETTE: the menu of diverse editing techniques the agents choose from
# (one-take / rapid-montage / speed-ramp / day-compilation vlog / twist / slow-mo / …)
# so they don't default to one mode. editing_direction = judgment; techniques = options.
EDITING_TECHNIQUES_PROMPT = ROOT / "agents" / "prompts" / "editing_techniques.md"


def _editing_direction_block() -> str:
    out = ""
    for p in (EDITING_DIRECTION_PROMPT, EDITING_TECHNIQUES_PROMPT):
        try:
            out += "\n\n---\n" + p.read_text(encoding="utf-8")
        except Exception as e:  # never block proposal on a missing guide
            log.warning("editing guide unreadable (%s): %s", p.name, e)
    return out

# PD 2026-06-06: a clip used in a real_footage episode is on COOLDOWN for the
# next N episodes — don't reuse the same footage back-to-back.
RF_CLIP_COOLDOWN_EPISODES = int(os.getenv("RF_CLIP_COOLDOWN_EPISODES", "4"))


def _ensure_uploaded_column(con: sqlite3.Connection) -> None:
    """PD 2026-06-06: cooldown counts only UPLOADED episodes (test renders must
    NOT burn a clip's cooldown). Add an `uploaded` flag the future upload
    pipeline will set to 1. Until then nothing is uploaded → cooldown is inert."""
    try:
        cols = [r[1] for r in con.execute("PRAGMA table_info(cards)")]
        if "uploaded" not in cols:
            con.execute("ALTER TABLE cards ADD COLUMN uploaded INTEGER DEFAULT 0")
            con.commit()
            log.info("added cards.uploaded column")
    except Exception as e:
        log.warning("ensure uploaded column failed: %s", e)


def _ground_subjects(subjects_csv: "str | None", captured_iso: "str | None") -> str:
    """Strip temporally-impossible pets from a clip's VLM subjects (PD 2026-06-22).

    The VLM tagger labels ANY orange cat 'leo' even in footage that predates his
    ~2025-10 adoption (and any black animal 'ryani'), so old clips carry impossible
    subjects (a 2020 clip tagged 'leo,ryani'). The Writer trusts `sub` verbatim and
    captioned "5년 전 레오". canon.pet_exists_on is the single existence boundary; drop
    any pet that couldn't be in this clip's date so the Writer never names them."""
    if not subjects_csv:
        return ""
    from agents import canon
    kept = [s for s in (x.strip() for x in str(subjects_csv).split(","))
            if s and canon.pet_exists_on(s, captured_iso)]
    return ",".join(kept)


# Pet-name tokens for title/desc scanning + correction (PD 2026-10-29). KO + EN surface
# forms; the first entry of each is the canonical replacement form.
_PET_NAME_FORMS = {
    "leo":   {"ko": ["레오"],         "en": ["Leo"]},
    "ryani": {"ko": ["랴니", "라니"],  "en": ["Ryani", "Rani"]},
}


def _cast_pets_for_cuts(con: sqlite3.Connection, cuts: list) -> set[str]:
    """The pets ACTUALLY present in the cast clips, grounded by each clip's capture date and
    unioned over the cuts. Returns a subset of {'ryani','leo'}; EMPTY when no cut has a known
    subject (then the caller must not correct — it can't ground)."""
    pets: set[str] = set()
    for c in (cuts or []):
        aid = str((c or {}).get("asset_id") or "").strip()
        if not aid:
            continue
        try:
            row = con.execute(
                "SELECT subjects_csv, captured_iso FROM assets WHERE asset_id=?", (aid,)).fetchone()
        except Exception:
            row = None
        if not row:
            continue
        for tok in (x.strip().lower() for x in _ground_subjects(row[0], row[1]).split(",")):
            if tok in ("ryani", "leo"):
                pets.add(tok)
    return pets


def _title_named_pets(txt: str) -> set[str]:
    """Which pets a title/desc names, by KO token or whole-word EN name."""
    out: set[str] = set()
    for pet, nm in _PET_NAME_FORMS.items():
        # EN names use ASCII-letter boundaries (NOT \b) so a Korean particle right after the
        # name still counts (\b fails on "Leo와" — 와 is a Unicode word char) without matching
        # a longer word like "Leonardo".
        if (any(k in txt for k in nm["ko"])
                or any(re.search(rf"(?<![A-Za-z]){e}(?![A-Za-z])", txt) for e in nm["en"])):
            out.add(pet)
    return out


def _title_cast_subject_gate(title: str, desc: "str | None", cast: set[str]):
    """Correct a title/desc that NAMES a pet the footage never shows. The concept can imagine
    a premise about one pet (박쥐 '레오') while the clips actually cast are the OTHER pet (Ryani
    in the bat costume) — and TITLE_CAPTION_GUARD can't catch it because the captions inherited
    the same wrong name. Ground on the real CAST: if the title names exactly ONE pet and it
    isn't in the footage (cast is a single known pet), swap it to the pet that IS there. Names-
    both / cast-unknown stay as-is and are only FLAGGED (a restructure is riskier than a flag).
    Returns (title, desc, action) — action is 'leo→ryani' on a swap, 'flag:…' on an ambiguous
    mismatch, or None when nothing to do."""
    if not title or not cast or cast == {"ryani", "leo"}:
        return title, desc, None
    named = _title_named_pets(title)
    wrong = named - cast
    if not wrong:
        return title, desc, None
    if len(named) == 1 and len(cast) == 1:
        bad, good = next(iter(wrong)), next(iter(cast))
        good_ko, good_en = _PET_NAME_FORMS[good]["ko"][0], _PET_NAME_FORMS[good]["en"][0]
        nt, nd = title, (desc or "")
        for kb in _PET_NAME_FORMS[bad]["ko"]:
            nt, nd = nt.replace(kb, good_ko), nd.replace(kb, good_ko)
        for eb in _PET_NAME_FORMS[bad]["en"]:
            nt = re.sub(rf"(?<![A-Za-z]){eb}(?![A-Za-z])", good_en, nt)
            nd = re.sub(rf"(?<![A-Za-z]){eb}(?![A-Za-z])", good_en, nd)
        return nt, (nd or desc), f"{bad}→{good}"
    return title, desc, f"flag:named={sorted(named)} cast={sorted(cast)}"


def _recently_used_rf_assets(con: sqlite3.Connection,
                             n: int = RF_CLIP_COOLDOWN_EPISODES) -> set[str]:
    """asset_ids used in the last `n` UPLOADED real_footage episodes (from each
    card's payload_json cuts). PD 2026-06-06: only uploaded=1 counts — test
    renders don't trigger cooldown. RF doesn't populate card_assets → read
    payload_json. (Until the upload pipeline sets uploaded=1, this is empty.)"""
    used: set[str] = set()
    try:
        _ensure_uploaded_column(con)
        # PD 2026-07-04: a clip that has been in a PUBLISHED episode must not be reused
        # ("그동안 사용한 동영상 클립은 빼기로 했잖아"). The old last-`n`(=4)-episode window
        # aged clips out fast — a clip used 7 uploads / ~5 days ago (6/29) reappeared in a
        # 7/5 episode because it fell off the 4-episode window. Exclude EVERY uploaded RF
        # episode's clips (all-time); the pool is large (~1.7k videos) so fresh material
        # remains, and PD's rule is "reuse only if there's truly nothing else left".
        # RF_USED_CLIP_ALLTIME=0 reverts to the last-n window.
        _lim = 100000 if os.getenv("RF_USED_CLIP_ALLTIME", "1") == "1" else n
        rows = con.execute(
            "SELECT payload_json FROM cards WHERE render_style='real_footage' "
            "AND uploaded=1 "
            "ORDER BY created_at DESC LIMIT ?", (_lim,),
        ).fetchall()
        for r in rows:
            try:
                p = json.loads(r[0] or "{}")
            except Exception:
                continue
            for c in (p.get("cuts") or []):
                aid = c.get("asset_id") or (c.get("asset") or {}).get("asset_id")
                if aid:
                    used.add(aid)
    except Exception as e:
        log.warning("cooldown lookup failed: %s", e)
    # PD 2026-06-12: ALSO cool down clips used in RECENTLY PRODUCED cards regardless
    # of upload — a day of 미게시 test renders kept re-picking the SAME clip.
    # PD 2026-06-15: the 24h `updated_at` window was FRAGILE — a card rendered today
    # but whose updated_at was stamped yesterday (stale) fell off the window edge, so
    # two "랴니 산책" episodes shared clips (the 220044≈072626 dup). FIX: drop the time
    # window (count-based instead) and include 'draft' state (rendered-but-unpinned
    # cards like un-pinned dups). Cool the clips of the last K produced RF cards by
    # created_at — deterministic, no timestamp edge. RF_COOLDOWN_RECENT_CARDS=0 reverts.
    # PD 2026-06-16: the state filter was an ALLOWLIST that silently OMITTED 'approved'
    # — yet 'approved' is where every review-passed-but-not-uploaded RF draft sits (36
    # of them). So the same cafe clips (med_2025_11_21_113536/113742) used by two
    # 'approved' cafe drafts re-appeared in a fresh candidate ("이전거랑 똑같아"). Switch
    # to a DENYLIST: count EVERY produced RF card except explicitly-dead states, so a
    # new intermediate state can never silently fall through the cooldown again
    # (the same "label not rule" failure mode the channel keeps hitting).
    try:
        _k = int(os.getenv("RF_COOLDOWN_RECENT_CARDS", str(max(n, 8) * 3)))
    except Exception:
        _k = max(n, 8) * 3
    if _k > 0:
        try:
            rows2 = con.execute(
                "SELECT payload_json FROM cards WHERE render_style='real_footage' "
                "AND state NOT IN ('discarded','vetoed','failed','rejected') "
                "ORDER BY created_at DESC LIMIT ?",
                (_k,),
            ).fetchall()
            for r in rows2:
                try:
                    p = json.loads(r[0] or "{}")
                except Exception:
                    continue
                for c in (p.get("cuts") or []):
                    aid = c.get("asset_id") or (c.get("asset") or {}).get("asset_id")
                    if aid:
                        used.add(aid)
        except Exception as e:
            log.warning("recent-render cooldown lookup failed: %s", e)
    return used


_OUTING_DAY_RE = re.compile(r"^med_(\d{4}_\d{2}_\d{2})_")


def _expand_to_outings(con: sqlite3.Connection, asset_ids) -> set[str]:
    """Outing-aware dedup (PD 2026-11-12): once ANY clip of a capture-DAY is used,
    block that whole day's clips — two files from one nap/outing are ONE event.

    PD 2026-12-05: DEFAULT OFF. The reuse policy is now "3일 동안 그 동영상 내 사용된 트림만
    제외" — exclusion is the exact clip's used TRIM, NOT the whole 나들이(outing). Whole-day
    blocking over-shrank the pool (the nightly "(+같은 나들이) 하드 제외 → <6 relaxing → re-propose
    grind"). Set RF_OUTING_DEDUP=1 to restore whole-outing expansion (re-blocks same-day different
    clips, e.g. the 11-13 duplicate-nap)."""
    ids = set(asset_ids or [])
    if os.getenv("RF_OUTING_DEDUP", "0") != "1" or not ids:
        return ids
    keys = set()
    for a in ids:
        m = _OUTING_DAY_RE.match(a or "")
        if m:
            keys.add(m.group(1))
    for k in keys:
        try:
            for (aid,) in con.execute(
                    "SELECT asset_id FROM assets WHERE asset_id LIKE ?", (f"med_{k}_%",)):
                ids.add(aid)
        except Exception:
            pass
    return ids


def _live_published_rf_assets(con: sqlite3.Connection, days: int | None = None) -> set[str]:
    """asset_ids that are LIVE in a real_footage episode published in the last `days`
    (youtube_video_id set, not archived). This is the EXACT set the post-render reviewer's
    `_clip_reuse_gate` caps at ≤5 / 수정 필요 — so selection must hard-exclude it or every
    such pick is a guaranteed Giri fail (PD 2026-09-04: 52% of RF rejects were this, because
    the soft cooldown RELAXES when the pool is thin and re-admits exactly these clips). Single
    source of truth shared by the selection floor and the reviewer gate so the two never drift
    (the drift WAS the bug)."""
    used: set[str] = set()
    try:
        import datetime as _dt
        if days is None:
            days = int(os.getenv("RF_RECENT_PUBLISH_COOLDOWN_DAYS", "21"))
        since = (_dt.date.today() - _dt.timedelta(days=days)).isoformat()
        for (pj,) in con.execute(
            "SELECT payload_json FROM cards WHERE date >= ? AND youtube_video_id IS NOT NULL "
            "AND state!='archived'", (since,)).fetchall():
            try:
                for c in (json.loads(pj or "{}").get("cuts") or []):
                    aid = c.get("asset_id") or c.get("secondary_asset_id") \
                        or (c.get("asset") or {}).get("asset_id")
                    if aid:
                        used.add(aid)
            except Exception:
                continue
    except Exception as e:
        log.warning("live-published rf asset lookup failed: %s", e)
    return _expand_to_outings(con, used)


def _live_published_rf_segments(con: sqlite3.Connection, days: int | None = None) -> dict:
    """asset_id → [(start,end),...] trim WINDOWS used by RF episodes published/scheduled in the
    last `days` (youtube_video_id set). The SEGMENT twin of _live_published_rf_assets (SAME
    source), for segment-aware reuse (B, PD 2026-11-12): the SAME clip reused at a NON-overlapping
    window isn't a dup ("같은 영상 안 쓴 구간은 또 써도 되잖아"). NO outing-expand here — that's for
    DIFFERENT clips of one event (a dup); this is one clip's OWN used windows. Shared by the
    selection rescue AND the reviewer gate (gated together on RF_SEGMENT_RESCUE so they can't
    drift — the coupling the whole-clip version guards)."""
    segs: dict = {}
    try:
        import datetime as _dt
        if days is None:
            days = int(os.getenv("RF_RECENT_PUBLISH_COOLDOWN_DAYS", "21"))
        since = (_dt.date.today() - _dt.timedelta(days=days)).isoformat()
        for (pj,) in con.execute(
            "SELECT payload_json FROM cards WHERE date >= ? AND youtube_video_id IS NOT NULL "
            "AND state!='archived'", (since,)).fetchall():
            try:
                for c in (json.loads(pj or "{}").get("cuts") or []):
                    aid = (c.get("asset_id") or c.get("secondary_asset_id")
                           or (c.get("asset") or {}).get("asset_id"))
                    if not aid:
                        continue
                    st = float(c.get("trim_start") or 0)
                    d = float(c.get("duration_seconds") or c.get("trim_dur") or 0)
                    segs.setdefault(aid, []).append((st, st + d if d > 0 else st + 1e6))
            except Exception:
                continue
    except Exception as e:
        log.warning("live-published rf segments lookup failed: %s", e)
    return segs


def _scheduled_window_rf_assets(con: sqlite3.Connection, target: dt.date,
                                days: int = 3) -> set[str]:
    """asset_ids used by RF cards whose youtube_publish_at falls within ±`days` of
    `target` — i.e. the NEIGHBORING scheduled episodes on the calendar.

    PD 2026-08-23: the 08:00 RF shipped the EXACT same clip as the previous day's
    12:30 RF ("0800RF는 8/22 1230RF랑 동일한 영상이잖아"). Root: the soft cooldown
    (_recently_used_rf_assets) RELAXES wholesale when the fresh pool is thin, and the
    batch-dedup (_excl) only covers same-batch sibling slots — so a clip a neighbor
    DAY already scheduled slips back in. This set is the hard, never-relaxed backstop:
    it's tiny (a handful of neighbors), so excluding it can't starve the writer, and a
    slightly-less-ideal fresh clip always beats an exact dup of the episode next door.
    youtube_publish_at is stored UTC; the ±1-day slop absorbs the KST/UTC offset."""
    used: set[str] = set()
    try:
        lo = (target - dt.timedelta(days=days)).isoformat()
        hi = (target + dt.timedelta(days=days + 1)).isoformat()
        rows = con.execute(
            "SELECT payload_json FROM cards WHERE render_style='real_footage' "
            "AND youtube_publish_at IS NOT NULL "
            "AND substr(youtube_publish_at,1,10) BETWEEN ? AND ? "
            "AND state NOT IN ('discarded','vetoed','failed','rejected')",
            (lo, hi),
        ).fetchall()
        for r in rows:
            try:
                p = json.loads(r[0] or "{}")
            except Exception:
                continue
            for c in (p.get("cuts") or []):
                aid = c.get("asset_id") or (c.get("asset") or {}).get("asset_id")
                if aid:
                    used.add(aid)
    except Exception as e:
        log.warning("scheduled-window dedup lookup failed: %s", e)
    return used


# PD 2026-06-25: VISUAL cooldown. The exact-id (_recently_used_rf_assets) and
# session (_recently_used_rf_primary_sessions) cooldowns both key on asset_id /
# capture-date — neither knows what a clip LOOKS like. So RF kept shipping
# near-identical footage two ways the id/date keys can't catch: (1) once a clip's
# id-cooldown expires it returns looking identical to a twin still inside the
# window, and (2) a DIFFERENT asset_id from a different day that happens to look
# PD 2026-11-19: DEFAULT OFF. Cooldown is a FILE + TRIM concept, not a visual one — "무조건
# 쿨다운은 파일 및 트림 단위로 해야지 왜 visual 단위로". A DIFFERENT file is DIFFERENT content
# even if it looks similar, so a vis_phash gate wrongly blocks genuinely-unused footage: it
# dropped 72 fresh NEVER-USED clips (incl. recent Leo) in one slot, starving the fresh pool to
# 0 and forcing a pre-Leo 2016 archive fallback. The real dedup axes stay active and sufficient:
# the all-time FILE cooldown (_recently_used_rf_assets, RF_USED_CLIP_ALLTIME) never re-airs the
# same clip, and the TRIM/segment cooldown (_recently_used_rf_segments) stops re-using the same
# window of a clip. Visual dedup remains only INSIDE _diversity_sample (intra-pool spread), not as
# a reuse gate. Set RF_VISUAL_COOLDOWN=1 to restore the appearance-based gate.
RF_VISUAL_COOLDOWN = os.getenv("RF_VISUAL_COOLDOWN", "0") == "1"


def _recently_used_rf_vphashes(con: sqlite3.Connection,
                               n: int = RF_CLIP_COOLDOWN_EPISODES) -> list[str]:
    """vis_phash signatures of the clips shipped in the recent RF cooldown window
    (same card set as _recently_used_rf_assets). The visual companion to the exact-
    id cooldown: what recent footage LOOKS like, so an appearance-equal clip — a
    different file, or one returning after its id-cooldown lapsed while its twin is
    still in window — is cooled by look, not just id/date."""
    ids = _recently_used_rf_assets(con, n=n)
    if not ids:
        return []
    try:
        from agents.visual_hash import ensure_column as _vph_ensure
        _vph_ensure(con)
        rows = con.execute(
            f"SELECT vis_phash FROM assets WHERE asset_id IN "
            f"({','.join('?' for _ in ids)}) "
            f"AND vis_phash IS NOT NULL AND vis_phash!=''", list(ids)).fetchall()
        return [r[0] for r in rows if r and r[0]]
    except Exception as e:
        log.warning("rf visual-cooldown recent phash lookup failed: %s", e)
        return []


def _rf_visual_cooldown_ids(con: sqlite3.Connection, pool_ids,
                            recent_vphashes: list[str],
                            near_dup: "int | None" = None) -> set[str]:
    """asset_ids in `pool_ids` whose perceptual look is within near_dup Hamming of
    ANY recently-shipped clip's vis_phash = visual near-dups to cool. A missing
    vis_phash is never treated as a dup (best-effort, exactly like _diversity_sample
    — coverage grows as clips download). RF_VISUAL_COOLDOWN_NEARDUP overrides the
    threshold (defaults to visual_hash.NEAR_DUP, the same gap-calibrated value)."""
    if not RF_VISUAL_COOLDOWN or not recent_vphashes:
        return set()
    ids = [i for i in (pool_ids or ()) if i]
    if not ids:
        return set()
    try:
        from agents.visual_hash import hamming as _ham, NEAR_DUP as _ND
    except Exception as e:
        log.warning("rf visual-cooldown import failed: %s", e)
        return set()
    try:
        nd = int(os.getenv("RF_VISUAL_COOLDOWN_NEARDUP", str(_ND)))
    except Exception:
        nd = _ND
    if near_dup is not None:
        nd = near_dup
    cool: set[str] = set()
    try:
        rows = con.execute(
            f"SELECT asset_id, vis_phash FROM assets WHERE asset_id IN "
            f"({','.join('?' for _ in ids)}) "
            f"AND vis_phash IS NOT NULL AND vis_phash!=''", ids).fetchall()
    except Exception as e:
        log.warning("rf visual-cooldown pool phash fetch failed: %s", e)
        return set()
    for r in rows:
        aid, h = r[0], r[1]
        if not aid or not h:
            continue
        for ph in recent_vphashes:
            d = _ham(h, ph)
            if d is not None and d <= nd:
                cool.add(aid)
                break
    return cool


def _robust_json_parse(text: str, allow_llm_repair: bool = True):
    """PD 2026-06-09: parse possibly-malformed LLM JSON robustly. With Gemini
    timing out → Anthropic fallback, the RF singlepass hit 'Expecting , delimiter'
    and the whole slot failed. Steps: strip fences + extract the outermost array/
    object → plain loads → trailing-comma repair → an LLM repair round-trip ('fix
    this into valid JSON'). Raises only if all fail."""
    def _extract(t: str) -> str:
        t = (t or "").strip()
        if t.startswith("```"):
            t = t.split("\n", 1)[1] if "\n" in t else t[3:]
            if t.rstrip().endswith("```"):
                t = t.rstrip()[:-3]
        t = t.strip()
        m = re.search(r'\[[\s\S]*\]', t) or re.search(r'\{[\s\S]*\}', t)
        return m.group(0) if m else t

    # PD 2026-09-07: a prose preamble + Korean [브래킷] (e.g. "[컨셉]") broke the greedy
    # extractor below (it grabbed the prose "[" → parsed garbage → 'Expecting value char 1'
    # even when a valid JSON array sat later in the SAME response). Try string-aware balanced
    # slices from every "[" / "{" first — same fix as writer_director._parse_json_loose.
    #
    # PD 2026-09-21: returning the FIRST parseable slice was itself the 9/23 empty-batch root.
    # The grounding-heavy clip-reading prose writes trim ranges like "[0,8] only, 155s long",
    # so the first balanced "[" slice json-loaded to [0, 8] (a bare int list) — the concept
    # array sitting LATER in the same response was never reached. producer then filters to
    # dict-only → 0 concepts → no_concept → empty slot → self-heal runaway. A concept payload
    # is ALWAYS an object or an array containing objects — never a bare [int,int]. So collect
    # every parseable slice and pick the most concept-shaped one (cuts-bearing > structured >
    # anything), preferring the LARGEST such slice (the full concept array is bigger than any
    # stray object/range in the prose). Falls back to first-parseable only if nothing better.
    def _has_cuts(v) -> bool:
        if isinstance(v, dict):
            return bool(v.get("cuts"))
        if isinstance(v, list):
            return any(isinstance(x, dict) and x.get("cuts") for x in v)
        return False

    def _structured(v) -> bool:
        if isinstance(v, dict) and v:
            return True
        if isinstance(v, list):
            return any(isinstance(x, dict) for x in v)
        return False

    try:
        from agents.writer_director import _balanced_json_slice as _bal
        _t = (text or "").strip()
        if _t.startswith("```"):
            _t = _t.split("\n", 1)[1] if "\n" in _t else _t[3:]
            if _t.rstrip().endswith("```"):
                _t = _t.rstrip()[:-3]
        _cands: list[tuple[int, int, object]] = []  # (rank, source_len, value)
        _first = None
        for _op, _cl in (("[", "]"), ("{", "}")):
            _i = 0
            while True:
                _st = _t.find(_op, _i)
                if _st < 0:
                    break
                _fr = _bal(_t, _st, _op, _cl)
                if _fr:
                    for _c in (_fr, re.sub(r',\s*([}\]])', r'\1', _fr)):
                        try:
                            _v = json.loads(_c, strict=False)
                        except Exception:
                            continue
                        if _first is None:
                            _first = _v
                        _rank = 2 if _has_cuts(_v) else (1 if _structured(_v) else 0)
                        if _rank:
                            _cands.append((_rank, len(_c), _v))
                        break
                _i = _st + 1
        if _cands:
            _cands.sort(key=lambda x: (x[0], x[1]))  # cuts-bearing first, then largest
            return _cands[-1][2]
        if _first is not None:
            return _first
    except Exception:
        pass
    s = _extract(text)
    try:
        return json.loads(s)
    except Exception:
        pass
    # trailing commas before } or ]
    s2 = re.sub(r',\s*([}\]])', r'\1', s)
    try:
        return json.loads(s2)
    except Exception:
        pass
    if allow_llm_repair:
        try:
            from agents.llm_cascade import call_text_cascade
            fixed = call_text_cascade(
                "You repair malformed JSON. Output ONLY valid JSON — no prose, no "
                "code fences. Keep ALL content; correct only the syntax (quotes, "
                "commas, escapes, newlines inside strings).",
                "Fix this into valid JSON:\n\n" + s,
                max_tokens=8000).strip()
            return json.loads(_extract(fixed))
        except Exception as e:
            log.warning("JSON LLM-repair failed: %s", e)
    raise RuntimeError(f"_robust_json_parse: could not parse/repair (len={len(text or '')})")


def _onetake_today(target: dt.date) -> bool:
    """PD 2026-06-12: single-clip mode (one-take / intra-clip) is an OCCASIONAL editing
    option PER EPISODE, not per-day. The old per-DAY hash made EVERY slot on a 'one-take
    day' single-clip ("왜 또 다 원테이크"). Use a per-episode coin flip (~RF_ONETAKE_RATE,
    default 0.3) so only some episodes are single-clip and most are normal montage."""
    import random as _random
    rate = max(0.0, min(1.0, float(os.getenv("RF_ONETAKE_RATE", "0.3"))))
    return _random.random() < rate


def _should_onetake(target: dt.date, context: dict) -> dict:
    """PD 2026-06-13 (#1): the AGENT decides whether this RF episode is a single
    continuous ONE-TAKE — not a random coin flip ("자꾸 원테이크"). Given the long-clip
    candidates' actual content + the editing JUDGMENT guide (one-take is occasional;
    most RF should be a varied edit), it returns {one_take, clip_id, reason}. Defaults
    to NO unless a clip's continuous moment is itself the story. Fail-safe → NO."""
    longs = _rf_long_candidates(context)
    if not longs:
        return {"one_take": False, "reason": "no long clip available"}
    lines = "\n".join(
        f"- {c.get('id')} | {c.get('dur')}s | {(c.get('sc') or '')[:160]}"
        for c in longs[:8])
    system = (
        "You make ONE editing decision for a 'Ryani & Leo' real-footage YouTube "
        "Short: should this episode be a SINGLE CONTINUOUS ONE-TAKE (one clip, one "
        "unbroken moment played through) — or a normal VARIED edit (montage / several "
        "clips / different techniques)? One-take is an OCCASIONAL choice: pick it ONLY "
        "when ONE clip's continuous moment is ITSELF the whole story — a self-contained "
        "little arc that would lose its magic if cut up. Most episodes should NOT be "
        "one-take; DEFAULT TO false. Judge from the clips' real content below. Return "
        "ONLY JSON: {\"one_take\": true|false, \"clip_id\": \"<id or empty>\", "
        "\"reason\": \"<short>\"}." + _editing_direction_block())
    user = ("Long-clip candidates (longest first):\n" + lines +
            "\n\nDecide one_take true/false. If true, give the clip_id whose continuous "
            "moment best stands alone as the whole story.")
    try:
        from agents.llm_cascade import call_text_cascade
        txt = call_text_cascade(system, user, max_tokens=300).strip()
        txt = re.sub(r"^```(?:json)?\s*", "", txt)
        txt = re.sub(r"\s*```$", "", txt)
        d = json.loads(txt)
        ot = bool(d.get("one_take"))
        cid = (d.get("clip_id") or "").strip()
        if cid not in {c.get("id") for c in longs}:
            cid = longs[0].get("id")
        log.info("one-take decision: %s (clip=%s) — %s", ot, cid if ot else "-",
                 (d.get("reason") or "")[:140])
        return {"one_take": ot, "clip_id": cid, "reason": d.get("reason", "")}
    except Exception as e:
        log.warning("one-take decision failed (%s) → varied edit", e)
        return {"one_take": False, "reason": "decision error"}


def _recently_used_rf_segments(con: sqlite3.Connection,
                               n: int = RF_CLIP_COOLDOWN_EPISODES,
                               days: int = 0) -> dict:
    """asset_id → list of (start, end) trim windows used by RF episodes. Used to pick a
    DIFFERENT, non-overlapping window when a clip is reused AFTER its whole-clip cooldown
    ("사용한 트림 이외 다른 부분은 또 쓸 수 있어"). `days`>0 widens the lookback to that many
    days (the long history for window-diversity, distinct from the short whole-clip
    cooldown). Unknown duration → a large window (conservative)."""
    segs: dict = {}

    def _add(p):
        for c in (p.get("cuts") or []):
            aid = c.get("asset_id")
            if not aid:
                continue
            try:
                st = float(c.get("trim_start") or 0)
                d = float(c.get("duration_seconds") or c.get("trim_dur") or 0)
            except (TypeError, ValueError):
                st, d = 0.0, 0.0
            segs.setdefault(aid, []).append((st, st + d if d > 0 else st + 1e6))

    try:
        _ensure_uploaded_column(con)
        if days > 0:
            # Long history: every RF card touched in the last `days` days, for window
            # diversity on legitimate (post-cooldown) reuse.
            for r in con.execute(
                "SELECT payload_json FROM cards WHERE render_style='real_footage' "
                "AND (updated_at >= datetime('now', ?) OR created_at >= datetime('now', ?)) "
                "ORDER BY created_at DESC LIMIT 400",
                (f"-{days} days", f"-{days} days")).fetchall():
                try:
                    _add(json.loads(r[0] or "{}"))
                except Exception:
                    pass
            return segs
        for r in con.execute(
            "SELECT payload_json FROM cards WHERE render_style='real_footage' "
            "AND uploaded=1 ORDER BY created_at DESC LIMIT ?", (n,)).fetchall():
            try:
                _add(json.loads(r[0] or "{}"))
            except Exception:
                pass
        try:
            _hrs = int(os.getenv("RF_COOLDOWN_RECENT_HOURS", "24"))
        except Exception:
            _hrs = 24
        if _hrs > 0:
            for r in con.execute(
                "SELECT payload_json FROM cards WHERE render_style='real_footage' "
                "AND state IN ('rendered','published','archived') "
                "AND updated_at >= datetime('now', ?) "
                "ORDER BY updated_at DESC LIMIT ?",
                (f"-{_hrs} hours", max(n, 8) * 3)).fetchall():
                try:
                    _add(json.loads(r[0] or "{}"))
                except Exception:
                    pass
    except Exception as e:
        log.warning("segment cooldown lookup failed: %s", e)
    return segs


def _free_trim_start(clip_dur: float, used_segs: list, win: float,
                     seed: int = 0) -> "float | None":
    """Pick a [start, start+win] window inside [0, clip_dur] that does NOT overlap any
    recently-used segment. Seeded for variety. Returns the start, or None if the clip
    has no free window of length `win` (→ caller should skip the clip)."""
    def _overlaps(a, b):
        return any(a < e and s < b for (s, e) in (used_segs or []))
    slack = max(0.0, clip_dur - win)
    if slack <= 1.0:
        return 0.0 if not _overlaps(0.0, min(win, clip_dur)) else None
    steps = 12
    cands = [round(slack * (i / (steps - 1)), 2) for i in range(steps)]
    off = seed % len(cands)
    for s in cands[off:] + cands[:off]:
        if not _overlaps(s, s + win):
            return s
    return None


def _rf_segment_reuse_overlaps(concept: dict, used_segs: dict,
                               min_overlap: float = 1.0) -> list:
    """Flag cuts whose (asset_id, trim window) overlaps a recently-used segment of the
    SAME clip by >= `min_overlap` seconds → "동일 구간 반복" across episodes. The one-take
    path already avoids this via `_free_trim_start`; this brings the SAME segment-level
    freshness to the normal singlepass path (which previously only had whole-clip
    cooldown — once that expired, any/overlapping trim of a reused clip was allowed).
    Returns human-readable lines for the re-write feedback; empty = clean."""
    out: list = []
    for c in (concept.get("cuts") or []):
        aid = c.get("asset_id")
        wins = used_segs.get(aid)
        if not aid or not wins:
            continue
        try:
            st = float(c.get("trim_start") or 0)
            d = float(c.get("duration_seconds") or c.get("trim_dur") or 0)
        except (TypeError, ValueError):
            continue
        if d <= 0:
            continue
        en = st + d
        for (s, e) in wins:
            ov = min(en, e) - max(st, s)
            if ov >= min_overlap:
                tag = c.get("tag") or c.get("beat") or "cut"
                out.append(
                    f"- {tag}: 클립 {aid}의 {st:.1f}–{en:.1f}s 구간이 최근 사용 구간 "
                    f"{s:.1f}–{e:.1f}s 와 {ov:.1f}s 겹친다 → 겹치지 않는 다른 trim_start로 "
                    f"바꾸거나 다른 클립을 써라(동일 구간 반복 금지).")
                break
    return out


# PD 2026-06-13 (options 2+3): the channel BUMPER itself (assets/branding/intro_bumper.mp4
# = a "Ryani & Leo · cozy moments" collage) also lives in PD's photo library, so it synced
# into the source pool and got picked as a cut → the bumper duplicated mid-episode. Fix:
# exclude ONLY assets PD marked as channel BRANDING (pd_notes contains '[BRANDING]') — a
# generic memory collage stays usable. PD also keeps branding out of the synced album (3).
def _branding_asset_ids(con) -> set:
    """Asset ids to DROP from every candidate pool (both lanes).

    Two PD markers, both via pd_notes:
    - [BRANDING] — the channel bumper/promo collage (synced into the library, else it
      gets picked as a cut and duplicates mid-episode).
    - [EXCLUDE] — footage that is NOT our content and must never be selected: stray
      cats/dogs, other people's pets, clips with none of our pets. (PD 2026-07-05: a
      2020 winter-street stray black+orange cat scene kept surfacing as an RF concept —
      it grounds fine because it never CLAIMS to be Leo/Ryani, but the channel is Ryani
      + Leo, so a stray-animal clip has no place in the pool at all.)
    """
    try:
        return {r[0] for r in con.execute(
            "SELECT asset_id FROM assets WHERE pd_notes LIKE '%[BRANDING]%' "
            "OR pd_notes LIKE '%[EXCLUDE]%'")}
    except Exception as e:
        log.warning("pool-exclude asset lookup failed: %s", e)
        return set()


def _rf_location_key(sc: str) -> str:
    """PD 2026-06-13 (#3): a coarse LOCATION signature from a clip's scene_description so
    a PAST clip can be matched to a CURRENT clip at the SAME spot (past↔present bridge).
    Keyword search alone missed it (소파 vs 쿠션 synonyms, photo vs video). Normalize
    seating synonyms + a dominant color so '파란 쿠션'(past) and '파란 소파'(present) group."""
    s = (sc or "").lower()
    if not s:
        return ""
    if any(k in s for k in ("카페", "cafe", "café")):
        place = "cafe"
    elif any(k in s for k in ("소파", "쇼파", "sofa", "쿠션", "cushion", "벤치", "bench", "방석")):
        place = "seating"
    elif any(k in s for k in ("침대", "bed", "이불", "베개")):
        place = "bed"
    elif any(k in s for k in ("창", "window", "창가", "창턱", "선반")):
        place = "window"
    elif any(k in s for k in ("카운터", "counter", "주방", "kitchen", "싱크")):
        place = "kitchen"
    elif any(k in s for k in ("옥상", "rooftop", "현관", "발코니", "베란다", "마당", "산책", "밖")):
        place = "outdoor"
    elif any(k in s for k in ("바닥", "마루", "floor", "러그", "rug")):
        place = "floor"
    else:
        return ""
    color = next((c for c in ("파란", "블루", "blue", "초록", "녹색", "green",
                              "회색", "grey", "gray", "베이지", "흰", "white")
                  if c in s), "")
    return f"{place}:{color}" if color else place


def _rf_location_groups(pool: list) -> dict:
    """Group candidate assets by location_key → {key: [asset_ids]} (only keys with ≥2
    assets = a real same-spot match exists). Injected so the writer can build a visual
    past↔present bridge from the SAME location."""
    groups: dict = {}
    for v in (pool or []):
        if not isinstance(v, dict):
            continue
        k = _rf_location_key(v.get("sc") or "")
        if k and v.get("id"):
            groups.setdefault(k, []).append(v.get("id"))
    return {k: ids for k, ids in groups.items() if len(ids) >= 2}


def _rf_event_clusters(pool: list, min_clips: int = 2, max_outings: int = 12) -> list[dict]:
    """PD 2026-06-17 (RF req #6 — coherent OUTING primitive): group candidate VIDEO
    clips into real events = same capture DATE + same LOCATION. The diversity pool
    scatters same-day clips across (location×year×activity) strata, so the Writer never
    SEES a coherent "one outing" bundle and stitches unrelated clips across years into a
    fake single event ('각자의 방식'). Surfacing the clusters lets the Writer build a
    video-first episode from ONE real outing (PD's own method when hand-picking the
    6/17 cafe day): DIVERSITY BETWEEN outings, COHERENCE WITHIN one.

    Returns the richest outings (most clips → most story material) first, newest as the
    tiebreak. Each outing carries its clip_ids + per-clip scene/activity so the Writer
    can compose 처음→중간→끝 from real footage of that single event."""
    groups: dict = {}
    for v in (pool or []):
        if not isinstance(v, dict):
            continue
        vid = v.get("id")
        date = (v.get("date") or "")[:10]
        if not vid or not date:
            continue
        loc = (v.get("loc") or "unknown") or "unknown"
        groups.setdefault((date, loc), []).append(v)
    outings: list[dict] = []
    for (date, loc), clips in groups.items():
        if len(clips) < min_clips:
            continue
        acts = sorted({c.get("act") for c in clips if c.get("act")})
        ya = next((c.get("years_ago") for c in clips
                   if c.get("years_ago") is not None), None)
        # PD 2026-06-17: rank by EVENT-WORTHINESS, not clip count. Richness ≠ a story.
        # A 3-clip cafe OUTING (arrive→explore→settle) is a better single event than a
        # 13-clip home day of each-pet-doing-its-own-thing (that drifts back to the
        # '각자의 방식' eventless coexistence PD vetoed). A real outing = a trip OUT
        # (cafe/park/outdoor/mom's, the `outing` flag or non-home loc); activity variety
        # within the day signals an arc (탐방+나란히+낮잠) vs a static blob (rest+rest).
        is_outing = any(c.get("outing") for c in clips) or (loc not in ("home", "unknown", ""))
        event_score = ((2 if is_outing else 0)
                       + min(len(acts), 3)
                       + (1 if len(clips) >= 4 else 0))
        outings.append({
            "date": date,
            "location": loc,
            "years_ago": ya,
            "n_clips": len(clips),
            "is_outing": is_outing,
            "activities": acts,
            "clip_ids": [c.get("id") for c in clips],
            "scenes": [(c.get("sc") or "")[:110] for c in clips],
            "_score": event_score,
        })
    # Most event-worthy first (real trips + activity arc), then richer, then newer.
    # Diversity is BETWEEN outings; the Writer picks ONE and stays inside it.
    outings.sort(key=lambda o: (o.get("_score") or 0, o.get("n_clips") or 0,
                                o.get("date") or ""), reverse=True)
    for o in outings:
        o.pop("_score", None)
    return outings[:max_outings]


def _drop_branding(items: list, branding_ids: set) -> list:
    """Remove PD-marked channel branding assets (bumper/promo) from a candidate pool."""
    if not branding_ids:
        return list(items or [])
    out = []
    for v in (items or []):
        vid = v.get("id") if isinstance(v, dict) else v
        if vid in branding_ids:
            log.info("RF pool: dropping branding asset %s", vid)
            continue
        out.append(v)
    return out


def _rf_concept_photos(con, query: str, k: int = 40) -> list:
    """RAG: photos whose VLM scene matches THIS episode's story (location/time/subject).

    PD 2026-11-10: the RF photo pool was a concept-BLIND diversity sample — the Writer got
    the same 70 recent photos whether the episode was "소파 낮잠" or "눈 산책". The embedding
    index (asset_embed) retrieves the right photos by meaning (verified: "소파에서 함께 낮잠"→
    0.92 the actual couch-nap photo), so weave story-relevant photos into the pool, placed
    FIRST, on top of the diversity sample. Returns best_photos-shaped dicts (relevance order).
    Empty query or no index → []. Kill-switch handled at the call site (RF_PHOTO_RAG).
    """
    q = (query or "").strip()
    if not q:
        return []
    try:
        from agents import asset_embed
        hits = asset_embed.find_similar(q, k=k, kind="photo")
    except Exception as e:
        log.warning("RF concept-photo RAG failed (%s) — falling back to diversity pool", e)
        return []
    ids = [h["asset_id"] for h in hits if h.get("asset_id")]
    if not ids:
        return []
    order = {a: i for i, a in enumerate(ids)}
    ph = ",".join("?" * len(ids))
    rows = con.execute(
        f"""SELECT asset_id, activity, subjects_csv, mood, background, scene_description,
                   pd_notes, notes, captured_iso, location_type
            FROM assets
            WHERE asset_id IN ({ph}) AND kind='photo' AND vlm_analyzed_at IS NOT NULL
                  AND quality_score >= 0.7 AND file_path NOT LIKE '%.heic'
                  AND (decoration_level IS NULL OR decoration_level = 'none')""",
        ids,
    ).fetchall()

    def _sc(r):
        pd_n = (r["pd_notes"] or "").strip() if "pd_notes" in r.keys() else ""
        return f"[PD] {pd_n[:280]}" if pd_n else (r["scene_description"] or "")[:280]

    def _extra(r):
        try:
            n = json.loads(r["notes"] or "{}")
        except Exception:
            n = {}
        out = {}
        for kk in ("pet_intent", "looking_at", "micro_behaviors",
                   "contextual_props", "location_specific", "activity_notes"):
            if n.get(kk):
                out[kk] = n[kk]
        human = (r["pd_notes"] or "").strip() if "pd_notes" in r.keys() else ""
        if human:
            out["content_desc"] = human; out["content_desc_source"] = "owner"
        elif n.get("suggested_caption_ko"):
            out["content_desc"] = n["suggested_caption_ko"]; out["content_desc_source"] = "vlm"
        return out

    out = [
        {"id": r["asset_id"], "act": r["activity"] or "",
         "sub": _ground_subjects(r["subjects_csv"], r["captured_iso"]),
         "mood": r["mood"] or "", "bg": r["background"] or "", "sc": _sc(r),
         "date": (r["captured_iso"] or "")[:10], "rag": True, **_extra(r)}
        for r in rows
    ]
    out.sort(key=lambda p: order.get(p["id"], 1e9))  # preserve relevance order
    return out


# PD 2026-07-23: iOS Live-Photo / burst captures ingest as sub-second "videos" (burst_*
# ids, 0.07–0.7s) — they are effectively stills, not clips. When one became the sole
# material for an RF concept (writer sliced a 0.7s clip into 4 "segment" cuts →
# _collapse_rf_same_clip_segments merged them back to one 0.7s cut → the episode gutted
# to 5.2s → too-short guard emptied the slot), the failure only surfaced at burn time and
# the self-heal LLM then hallucinated a bogus root. Drop clips whose ACTUAL duration is
# known and below the floor from the candidate pool, so a fragment can never be picked as
# an RF cut. Unknown-duration clips are kept (can't judge) — the pre-render footage gate
# in the concept loop is the second net. RF_MIN_CLIP_SECONDS=0 reverts.
def _tiny_clip_ids(con, min_sec: float) -> set:
    """Video asset ids whose known duration_sec is a fragment (< min_sec) — unusable as a cut."""
    if min_sec <= 0:
        return set()
    try:
        return {r[0] for r in con.execute(
            "SELECT asset_id FROM assets WHERE kind='video' "
            "AND duration_sec IS NOT NULL AND duration_sec > 0 AND duration_sec < ?",
            (min_sec,))}
    except Exception as e:
        log.warning("tiny-clip asset lookup failed: %s", e)
        return set()


def _probe_clip_seconds(asset_id: str | None, con: sqlite3.Connection) -> float | None:
    """Actual video duration for a clip whose assets.duration_sec is NULL — fetch it
    (GCS on-demand) + ffprobe, and BACKFILL the DB. The footage-sufficiency gate was BLIND
    to unknown-length clips: a cut whose clip has NULL duration_sec was credited its full
    requested seconds (8/5 18:00 root — a 6.3s clip credited its 43s request → cleared the
    floor → gutted stub). Best-effort: returns None if the clip can't be fetched/probed
    (caller then keeps the requested estimate; the pre-upload floor remains the final net)."""
    if not asset_id:
        return None
    try:
        row = con.execute("SELECT file_path, source_uuid FROM assets WHERE asset_id=?",
                          (asset_id,)).fetchone()
        if not row:
            return None
        from agents.cameraman import _ensure_local
        import subprocess as _sp
        local = _ensure_local(row[0], row[1] if len(row) > 1 else None)
        if not local or not Path(local).exists():
            return None
        dur = float((_sp.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(local)],
            capture_output=True, text=True, timeout=20).stdout or "").strip() or 0)
        if dur > 0:
            try:
                con.execute("UPDATE assets SET duration_sec=? WHERE asset_id=? AND "
                            "(duration_sec IS NULL OR duration_sec<=0)", (dur, asset_id))
                con.commit()
            except Exception:
                pass
            return dur
    except Exception as e:
        log.debug("clip-duration probe failed for %s: %s", asset_id, e)
    return None


def _backfill_pool_durations(pool: list, con: sqlite3.Connection, cap: int) -> int:
    """Probe NULL-duration clips in an RF candidate pool so the long-clip / one-take
    filters (which require a KNOWN dur>=12) can SEE them. Ingestion left ~89% of clips
    with NULL duration_sec, so those gates silently dropped long, usable footage
    (16~109s clips) and RF slots emptied while the pool looked "small". Ingest-time
    ffprobe + scripts.backfill_durations clear the bulk; this is the per-run net for
    anything still unprobed (e.g. just-imported clips). Bounded + recent-first to keep
    concept generation fast. Mutates each item's 'dur' in place (so avail_videos /
    long_clip_candidates, which share these dict refs, see the value); returns count
    filled. RF_DUR_PROBE=0 disables; RF_DUR_PROBE_CAP tunes the ceiling."""
    if cap <= 0:
        return 0
    targets = [v for v in (pool or []) if isinstance(v, dict) and not v.get("dur")]
    targets.sort(key=lambda v: v.get("date", "") or "", reverse=True)  # freshest first
    n = 0
    for v in targets[:cap]:
        dur = _probe_clip_seconds(v.get("id"), con)
        if dur and dur > 0:
            v["dur"] = dur
            n += 1
    return n


def _drop_tiny_clips(items: list, tiny_ids: set) -> list:
    """Remove sub-floor fragment clips (iOS burst captures) from a candidate pool."""
    if not tiny_ids:
        return list(items or [])
    out = []
    for v in (items or []):
        vid = v.get("id") if isinstance(v, dict) else v
        if vid in tiny_ids:
            log.info("RF pool: dropping fragment clip %s (sub-floor duration)", vid)
            continue
        out.append(v)
    return out


def _clip_capture_seconds(asset_id: "str | None") -> "float | None":
    """Absolute capture time (epoch seconds) parsed from a med_YYYY_MM_DD_HHMMSS asset id, so two
    clips seconds apart can be recognized as the same moment. None if the id has no timestamp."""
    import re as _re
    import datetime as _dt2
    m = _re.search(r"med_(\d{4})_(\d{2})_(\d{2})_(\d{2})(\d{2})(\d{2})", asset_id or "")
    if not m:
        return None
    try:
        y, mo, d, h, mi, s = (int(x) for x in m.groups())
        return _dt2.datetime(y, mo, d, h, mi, s, tzinfo=_dt2.timezone.utc).timestamp()
    except Exception:
        return None


def _slot_time_of_day(hhmm: "str | None") -> "str | None":
    """The slot's time-of-day bucket (낮/저녁/밤), matching _tod's clip buckets, from 'HH:MM'."""
    if not hhmm:
        return None
    try:
        h = int(str(hhmm).split(":")[0])
    except (ValueError, IndexError):
        return None
    if h < 16:
        return "낮"          # 08:00 / 12:30 lunch slots read as daytime
    if h < 20:
        return "저녁"        # 18:00
    return "밤"              # 21:00


def _tod_mismatch(clip_tod: "str | None", slot_tod: "str | None") -> int:
    """0 = fine (match / unknown), 1 = adjacent (저녁↔낮/밤), 2 = jarring (밤 clip in a 낮 slot or
    a bright 낮 clip in a 밤 slot). Used to rank, never to drop — a mismatch still beats empty."""
    if not clip_tod or not slot_tod or clip_tod == "?" or clip_tod == slot_tod:
        return 0
    if {clip_tod, slot_tod} == {"낮", "밤"}:
        return 2
    return 1


def _action_trim_start(clip_id: str, dur: float, win: float):
    """PD 2026-11-10: aim the one-take trim WINDOW at the clip's SALIENT ACTION (the
    Gemini action layer, assets.action_moments) so the trimmed segment actually SHOWS
    the story the caption will describe — not a random 'unused' window that misses the
    moment (하비 said 'Leo climbs on Ryani' but the trim showed a different part). Returns
    None when the clip has no stored action moments → caller falls back to _free_trim_start.
    RF_ACTION_TRIM=0 disables."""
    import os as _os
    if _os.getenv("RF_ACTION_TRIM", "1") == "0":
        return None
    try:
        from agents import clip_actions as _ca
        moments = _ca.actions_for(_db(), clip_id)
    except Exception:
        return None
    if not moments:
        return None
    def _score(m):
        actor = str(m.get("actor") or "").lower()
        pet = 1 if any(k in actor for k in ("leo", "ryani", "\ub808\uc624", "\ub7b4\ub2c8")) else 0
        length = float(m.get("end") or 0) - float(m.get("start") or 0)
        return (pet, length)
    try:
        best = max(moments, key=_score)
        a_start = float(best.get("start") or 0.0)
    except Exception:
        return None
    lead = min(0.8, win * 0.2)   # small lead-in so the action's START is inside the window
    ts = max(0.0, min(a_start - lead, max(0.0, dur - win)))
    return round(ts, 2)


def _rf_long_candidates(context: dict) -> list[dict]:
    """The 12s+ original clips available to RF, longest-first (id/dur/sc/date).
    PD 2026-06-12: honor the BATCH dedup (context['exclude_asset_ids'], per slot) so
    two same-day slots don't grab the identical clip+segment. But do NOT apply the
    cross-day upload cooldown here — a long clip has lots of unused footage and CAN be
    reused another day with a DIFFERENT segment ("같은 동영상이더라도 사용하지 않은 구간은
    향후 사용해도 되잖아"); the one-take picks a varied trim_start so re-use differs."""
    _min = float(os.getenv("RF_ONETAKE_MIN_SEC", "12"))
    _win = float(os.getenv("RF_ONETAKE_MAX_SEC", "16"))
    _excl = set(context.get("exclude_asset_ids") or [])  # same-batch dedup = whole clip
    # PD 2026-06-13 (#2 fix): NO back-to-back same clip. A continuous single-action clip's
    # "other window" looks IDENTICAL ("어제 영상에 자막만 바꾼 것"), so the recent cooldown
    # excludes the WHOLE clip. Per-segment reuse applies only AFTER the clip exits cooldown
    # ("향후 다른 구간"): a long history (RF_SEGMENT_HISTORY_DAYS) then picks an UNUSED
    # window so the legitimate re-use isn't the same seconds. RF_ONETAKE_COOLDOWN=0 disables.
    used_segs: dict = {}
    if os.getenv("RF_ONETAKE_COOLDOWN", "1") != "0":
        try:
            _excl |= _recently_used_rf_assets(_db())  # whole-clip: no back-to-back
            used_segs = _recently_used_rf_segments(
                _db(), days=int(os.getenv("RF_SEGMENT_HISTORY_DAYS", "60")))
        except Exception as e:
            log.warning("one-take cooldown lookup failed: %s", e)
    _branding = _branding_asset_ids(_db())
    # PD 2026-07-23: also drop sub-second burst fragments (see _drop_tiny_clips) so a
    # Live-Photo capture can't be picked as a one-take clip.
    _tiny = _tiny_clip_ids(_db(), float(os.getenv("RF_MIN_CLIP_SECONDS", "1.5")))
    pool = _drop_tiny_clips(
        _drop_branding((context.get("available_videos") or [])
                       + (context.get("archive_videos") or []), _branding), _tiny)
    # PD 2026-06-25: a one-take's whole clip can also look identical to recent footage
    # without sharing its id — exclude visual near-dups of recently-shipped clips so the
    # single chosen clip isn't a look-alike of yesterday's ("비슷하게"). Same vis_phash
    # signal as the singlepass visual cooldown. RF_VISUAL_COOLDOWN=0 reverts.
    if RF_VISUAL_COOLDOWN:
        try:
            _con = _db()
            _pool_ids = {v.get("id") for v in pool if v.get("id")}
            _excl |= _rf_visual_cooldown_ids(
                _con, _pool_ids, _recently_used_rf_vphashes(_con))
        except Exception as e:
            log.warning("one-take visual cooldown lookup failed: %s", e)
    # PD 2026-08-11 ROOT FIX for the recurring empty RF slot: a one-take is a SINGLE clip,
    # so it has NO redundancy — if that clip carries a human, the render-time face gate drops
    # the whole cut and the episode guts to empty (8/12 12:30: reroll burned all 6 rounds on
    # single-long-clip concepts whose only clip was face-leaking). The pool is ~76% human-free,
    # so a one-take must be drawn from a CLEAN clip; a human clip still serves the MULTI-clip
    # montage path, where other cuts survive a face drop. Excluding human clips here routes the
    # fragile case to the robust path instead of gutting. RF_ONETAKE_EXCLUDE_HUMAN=0 reverts.
    _excl_human = os.getenv("RF_ONETAKE_EXCLUDE_HUMAN", "1") != "0"
    longs = [{"id": v.get("id"), "dur": float(v.get("dur") or 0),
              "sc": (v.get("sc") or "")[:240], "date": v.get("date"), "tod": v.get("tod")}
             for v in pool
             if isinstance(v.get("dur"), (int, float)) and v.get("dur") >= _min
             and v.get("id") not in _excl
             and not (_excl_human and bool(v.get("has_human")))]
    # PD 2026-07-16: match footage time-of-day to the slot's time-of-day (a 밤 clip must not lead
    # a 12:30 lunch slot). Soft ordering, not a hard drop — a mismatched clip still beats an empty
    # slot, so we rank time-appropriate clips first, then longest. RF_TOD_MATCH=0 disables.
    _slot_tod = _slot_time_of_day(context.get("slot_hhmm")) if os.getenv("RF_TOD_MATCH", "1") != "0" else None
    longs.sort(key=lambda v: (_tod_mismatch(v.get("tod"), _slot_tod), -(v.get("dur") or 0)))
    # de-dup by id; attach a free (non-overlapping) trim_start, skip if fully used.
    import hashlib as _hl
    seen, out = set(), []
    for v in longs:
        if not v["id"] or v["id"] in seen:
            continue
        seen.add(v["id"])
        segs = used_segs.get(v["id"], [])
        win = min(v["dur"], _win)
        seed = int(_hl.sha1(v["id"].encode()).hexdigest(), 16)
        ts = _action_trim_start(v["id"], v["dur"], win)   # PD 2026-11-10: aim at the action moment
        if ts is None:
            ts = _free_trim_start(v["dur"], segs, win, seed)
        if segs and ts is None:
            continue  # every window of this clip was recently used → skip
        v["trim_start"] = ts if ts is not None else 0.0
        v["used_segments"] = segs
        out.append(v)
    # PD 2026-07-16: two clips captured seconds apart are the SAME moment — the batch grabbed a
    # 22:54:59 wall clip for one slot and a 22:55:02 one for another as if different events (the
    # asset-id cooldown only excluded the exact id, not its 3-seconds-later sibling). Drop any pool
    # clip within ~2 min of an already-kept OR already-USED(_excl) clip's capture time, so a moment
    # that shipped in one slot can't reappear from a neighbouring second. RF_MOMENT_DEDUP=0 disables.
    if os.getenv("RF_MOMENT_DEDUP", "1") != "0":
        kept = []
        kept_secs = [s for s in (_clip_capture_seconds(a) for a in _excl) if s is not None]
        for v in out:
            s = _clip_capture_seconds(v["id"])
            if s is not None and any(abs(s - k) <= 120 for k in kept_secs):
                continue
            kept.append(v)
            if s is not None:
                kept_secs.append(s)
        out = kept
    return out


def _onetake_time_phrase(date_iso: str | None) -> str:
    """Natural Korean '촬영 시점' phrase for a clip date — '' if recent (<~45d)."""
    if not date_iso:
        return ""
    try:
        d0 = dt.date.fromisoformat(str(date_iso)[:10])
        days = (dt.datetime.now(KST).date() - d0).days
    except Exception:
        return ""
    if days < 45:
        return ""
    if days < 365:
        return f"{max(1, round(days / 30.0))}개월 전"
    return f"{round(days / 365.25)}년 전"


def _vlm_clip_timeline(asset_id: str, win: float, n: int = 6, trim_start: float = 0.0,
                       progress_cb: ProgressCb = None) -> str:
    """PD 2026-06-11: VLM-sample frames ACROSS a clip's [0,win] window and describe
    what UNFOLDS over time (beginning→middle→end), so a one-take's captions match the
    real story (e.g. Leo sneaking the table food while Ryani waits) instead of a static
    one-frame guess. Downloads the clip on demand. Empty string on any failure."""
    api_key = os.environ.get("GOOGLE_API_KEY")
    if not api_key or not asset_id:
        return ""
    try:
        from agents.cameraman import _ensure_local
        con = _db()
        row = con.execute("SELECT file_path, source_uuid FROM assets WHERE asset_id=?",
                          (asset_id,)).fetchone()
        if not row:
            return ""
        fp, uuid = row[0], (row[1] if len(row) > 1 else None)
        if fp and not os.path.isabs(fp):
            fp = str(ROOT / fp)
        local = _ensure_local(fp, uuid)
        if not local or not Path(local).exists():
            return ""
        import subprocess as _sp, tempfile as _tf
        from google import genai as _g
        from google.genai import types as _gt
        client = _g.Client(api_key=api_key, http_options=_gt.HttpOptions(
            timeout=int(os.getenv("VLM_TIMEOUT_MS", "90000"))))
        parts = []
        with _tf.TemporaryDirectory() as td:
            for i in range(n):
                t = trim_start + win * (i + 0.5) / n
                jpg = Path(td) / f"t{i}.jpg"
                _sp.run(["ffmpeg", "-y", "-nostats", "-loglevel", "error",
                         "-ss", f"{t:.2f}", "-i", str(local), "-frames:v", "1",
                         str(jpg)], check=False, timeout=20)
                if jpg.exists() and jpg.stat().st_size > 1000:
                    parts.append(_gt.Part.from_bytes(data=jpg.read_bytes(),
                                                     mime_type="image/jpeg"))
            if len(parts) < 2:
                return ""
            parts.append(
                f"These {len(parts)} frames are evenly sampled across one {win:.0f}s "
                "pet clip (in order, earliest first). Describe in 2-4 Korean sentences "
                "what HAPPENS over time — the ACTION and any CHANGE between frames "
                "(who does what, who moves/eats/sneaks/waits), not just a static scene. "
                "고양이=레오, 강아지=랴니. Ground-truth observer; mention only what you see.")
            resp = client.models.generate_content(
                model=os.getenv("VLM_MODEL", "gemini-2.5-flash"),
                contents=parts,
                config=_gt.GenerateContentConfig(
                    thinking_config=_gt.ThinkingConfig(thinking_budget=0)))
            out = (resp.text or "").strip()
            if out and progress_cb:
                progress_cb(f":mag: 원테이크 타임라인 분석: {out[:60]}…")
            return out
    except Exception as e:
        log.warning("one-take VLM timeline failed: %s", e)
        return ""


def _propose_realfootage_onetake(target: dt.date, context: dict,
                                 long_clip: dict, progress_cb: ProgressCb = None,
                                 prior_feedback: str = "") -> list[dict]:
    """PD 2026-06-11: DETERMINISTIC long-original one-take. The montage writer
    ignored every prompt-level instruction to use a long clip whole (still made a
    6-cut montage with a 75s clip sitting in the pool). So when a long clip exists,
    bypass that writer: take ONE long clip as a single cut, and have the LLM write
    only the NARRATOR caption track distributed across its timeline — the STRUCTURE
    (1 clip, one-take) is fixed in code, the LLM only does captions. RF_FORCE_ONETAKE
    gates this; RF_ONETAKE_MAX_SEC trims the window to a Shorts length."""
    from agents.llm_cascade import call_text_cascade
    cid = long_clip.get("id")
    clip_dur = float(long_clip.get("dur") or 0)
    win = min(clip_dur, float(os.getenv("RF_ONETAKE_MAX_SEC", "16")))
    sc = long_clip.get("sc") or ""
    when = long_clip.get("date") or ""
    # PD 2026-06-12: a long clip has lots of footage — DON'T always use the same
    # [0,win] front segment (the 6/13 dup both showed the first 24s). Pick a VARIED
    # window: deterministic offset seeded by date+clip so a re-use shows a DIFFERENT,
    # so-far-unused part of the clip. (Story still completes within `win`.)
    # PD 2026-06-13 (#2): prefer the segment-aware trim_start computed by
    # _rf_long_candidates (avoids recently-used windows). Fall back to a date-seeded
    # offset for variety only if none was attached.
    if long_clip.get("trim_start") is not None:
        trim_start = float(long_clip["trim_start"])
    else:
        import hashlib as _hl
        _slack = max(0.0, clip_dur - win)
        if _slack > 1.0:
            _seed = int(_hl.sha1(f"{target.isoformat()}|{cid}".encode()).hexdigest(), 16)
            trim_start = round((_seed % 1000) / 1000.0 * _slack, 2)
        else:
            trim_start = 0.0
    if progress_cb:
        progress_cb(f":clapper: 긴 원테이크 모드 — {cid[-12:] if cid else '?'} "
                    f"({clip_dur:.0f}s 원본 → {trim_start:.0f}~{trim_start+win:.0f}s 구간)")
    # PD 2026-06-11/12: the static `sc` describes one frame and MISSED the actual story
    # (the cafe clip = Leo secretly eating the table food while Ryani waits). VLM-sample
    # frames across the CHOSEN [trim_start, trim_start+win] window for a beginning→
    # middle→end timeline to ground the captions on what really happens.
    timeline = _vlm_clip_timeline(cid, win, trim_start=trim_start,
                                  progress_cb=progress_cb) or ""
    _ground = (f"TIMELINE (what unfolds over the clip, beginning→end): {timeline}\n"
               if timeline else "") + f"static scene tags: {sc}"
    _time_phrase = _onetake_time_phrase(long_clip.get("date"))
    # PD 2026-06-12: the STORY must finish before the clip ends ("이야기가 채 끝나기도
    # 전에 동영상 종료됨"). Cap captions so they fit the window at a readable pace AND
    # leave a ~1.2s tail (여운) so the last line lands inside the video.
    _cap_win = max(2.6, win - 1.2)
    n_caps = max(3, min(8, int(_cap_win / 2.8)))
    system = (
        "You are the narrator-script writer for the 'Ryani & Leo' pet Shorts "
        "(랴니=11살 암컷 프렌치불독·꼬리 없음, 레오=사춘기(어린) 수컷 오렌지 고양이). You are given "
        "ONE continuous real clip and must write a casual KOREAN vlog NARRATOR caption "
        "track that rides over it as a SINGLE one-take. CRITICAL: the captions must "
        "follow the TIMELINE of what ACTUALLY happens — the beginning beat, the change "
        "in the middle, the ending — NOT a generic mood. If the timeline says one pet "
        "does something sneaky/funny while the other waits, THAT is the story; tell it. "
        "Build a coherent little arc with a soft ending (여운); add the pets' inner "
        "voice / gentle wit, not flat description. Rules: each caption Korean line + "
        "English line; NO parentheses, no emoji, no speaker labels (랴니:/레오:); never "
        "swap ages/species; "
        + (f"this footage is from {_time_phrase} — you MAY open with that. "
           if _time_phrase else "this footage is recent — do NOT invent a '○년 전'. ")
        + f"distribute exactly {n_caps} captions evenly across the {win:.1f}s timeline "
        "(first starts ~0.2s, ≥2.5s read each, gap-free). Return ONLY JSON: "
        "{\"title\":\"\",\"oneliner\":\"\",\"captions\":[{\"start\":0.2,\"end\":3.0,"
        "\"ko\":\"\",\"en\":\"\"}]}."
        + _editing_direction_block())
    user = (f"clip_id: {cid}\nclip_duration_used: {win:.1f}s\n"
            f"촬영 시점: {_time_phrase or '최근'}\n{_ground}\n"
            + (f"\n[수정 피드백] {prior_feedback}\n" if prior_feedback else "")
            + "\n위 한 클립의 TIMELINE을 따라 흐르는 원테이크 narrator 캡션을 써라.")
    import json as _json
    title, oneliner, caps = "", "", []
    for _ in range(2):
        try:
            txt = call_text_cascade(system, user, max_tokens=1400).strip()
            txt = re.sub(r"^```(?:json)?\s*", "", txt); txt = re.sub(r"\s*```$", "", txt)
            d = _json.loads(txt)
            caps = d.get("captions") or []
            title = (d.get("title") or "").strip()
            oneliner = (d.get("oneliner") or "").strip()
            if caps:
                break
        except Exception as e:
            log.warning("one-take caption gen failed: %s", e)
    if not caps:
        return []
    # PD 2026-06-12: distribute captions within _cap_win (leaving the 여운 tail) so the
    # last line FINISHES before the video ends — never spill past the clip.
    caps = caps[:n_caps]
    n = len(caps)
    for j, s in enumerate(caps):
        s["start"] = round(0.2 if j == 0 else j * _cap_win / n, 2)
        s["end"] = round((j + 1) * _cap_win / n if j < n - 1
                         else max(_cap_win, s["start"] + 1.0), 2)
    concept = {
        "title": title or "랴니와 레오의 한 장면",
        "narrative_oneliner": oneliner or title,
        "render_style": "real_footage",
        "episode_format": "one_take",
        "editing_concept": "long_take",
        "tone": "casual_vlog",
        "subjects": ["ryani", "leo"],
        "duration_target_sec": int(win) + 6,
        "cuts": [{
            "tag": "cut1_onetake",
            "beat": "onetake",
            "who": "both",
            "asset_id": cid,
            "edit_effect": "none",
            "action": sc,
            "duration_seconds": round(win, 1),
            "trim_start": trim_start,
            "captions": caps,
        }],
        "_onetake": True,
    }
    if progress_cb:
        progress_cb(f":white_check_mark: 원테이크 컨셉 — 1컷 {win:.0f}s, 캡션 {len(caps)}개")
    return [concept]


def _vlm_clip_segments(asset_id: str, clip_dur: float, n_frames: int = 9,
                       progress_cb: ProgressCb = None) -> list[dict]:
    """PD 2026-06-12 (intra-clip montage): VLM-scan a LONG clip and pick 2-4 distinct
    INTERESTING segments (start/end seconds + what happens), so we can edit several
    moments FROM ONE clip into a story ("동영상 내 일부 구간들만 모아서 이야기 전개").
    Returns [{start, end, what}] sorted by start; [] on failure / too few."""
    api_key = os.environ.get("GOOGLE_API_KEY")
    if not api_key or not asset_id or clip_dur < 8:
        return []
    try:
        from agents.cameraman import _ensure_local
        con = _db()
        row = con.execute("SELECT file_path, source_uuid FROM assets WHERE asset_id=?",
                          (asset_id,)).fetchone()
        if not row:
            return []
        fp, uuid = row[0], (row[1] if len(row) > 1 else None)
        if fp and not os.path.isabs(fp):
            fp = str(ROOT / fp)
        local = _ensure_local(fp, uuid)
        if not local or not Path(local).exists():
            return []
        import subprocess as _sp, tempfile as _tf, json as _json
        from google import genai as _g
        from google.genai import types as _gt
        client = _g.Client(api_key=api_key, http_options=_gt.HttpOptions(
            timeout=int(os.getenv("VLM_TIMEOUT_MS", "90000"))))
        stamps, parts = [], []
        with _tf.TemporaryDirectory() as td:
            for i in range(n_frames):
                t = clip_dur * (i + 0.5) / n_frames
                jpg = Path(td) / f"s{i}.jpg"
                _sp.run(["ffmpeg", "-y", "-nostats", "-loglevel", "error", "-ss",
                         f"{t:.2f}", "-i", str(local), "-frames:v", "1", str(jpg)],
                        check=False, timeout=20)
                if jpg.exists() and jpg.stat().st_size > 1000:
                    stamps.append(round(t, 1))
                    parts.append(_gt.Part.from_bytes(data=jpg.read_bytes(),
                                                     mime_type="image/jpeg"))
            if len(parts) < 3:
                return []
            _maxseg = float(os.getenv("RF_SEGMENT_MAX_SEC", "6"))
            prompt = (
                f"These {len(parts)} frames are sampled from ONE {clip_dur:.0f}s pet "
                f"clip at these timestamps (seconds): {stamps}. 고양이=레오, 강아지=랴니. "
                "Pick the 2-4 MOST interesting, DISTINCT moments to build a short story "
                "(a beginning, a beat, an ending) — each a short segment (≤"
                f"{_maxseg:.0f}s). For each give start/end seconds (within the clip) and "
                "a 1-line Korean description of what happens. Segments must be in time "
                "order and not overlap. Return ONLY JSON: {\"segments\":[{\"start\":0.0,"
                "\"end\":4.0,\"what\":\"\"}]}.")
            resp = client.models.generate_content(
                model=os.getenv("VLM_MODEL", "gemini-2.5-flash"),
                contents=list(parts) + [prompt],
                config=_gt.GenerateContentConfig(
                    response_mime_type="application/json",
                    thinking_config=_gt.ThinkingConfig(thinking_budget=0)))
            d = _json.loads((resp.text or "{}").strip())
            segs = []
            for s in (d.get("segments") or []):
                try:
                    st = max(0.0, float(s.get("start")))
                    en = min(clip_dur, float(s.get("end")))
                    if en - st >= 1.5:
                        segs.append({"start": round(st, 1),
                                     "end": round(min(en, st + _maxseg), 1),
                                     "what": str(s.get("what", "")).strip()})
                except (TypeError, ValueError):
                    continue
            segs.sort(key=lambda x: x["start"])
            if progress_cb and segs:
                progress_cb(f":scissors: 인트라-클립 구간 {len(segs)}개 발견")
            return segs[:4]
    except Exception as e:
        log.warning("intra-clip segment scan failed: %s", e)
        return []


def _propose_realfootage_intraclip(target: dt.date, context: dict, long_clip: dict,
                                   progress_cb: ProgressCb = None,
                                   prior_feedback: str = "") -> list[dict]:
    """PD 2026-06-12: intra-clip multi-segment montage — collect several moments FROM
    ONE long clip and edit them into a story. A third RF editing option beside one-take
    (single continuous segment) and multi-clip montage. Falls back to [] (→ one-take)
    when fewer than 2 good segments are found."""
    from agents.llm_cascade import call_text_cascade
    cid = long_clip.get("id")
    clip_dur = float(long_clip.get("dur") or 0)
    segs = _vlm_clip_segments(cid, clip_dur, progress_cb=progress_cb)
    if len(segs) < 2:
        return []
    _time_phrase = _onetake_time_phrase(long_clip.get("date"))
    seg_lines = "\n".join(f"  segment {i+1} [{s['start']}~{s['end']}s]: {s['what']}"
                          for i, s in enumerate(segs))
    system = (
        "You write the casual KOREAN vlog NARRATOR captions for a 'Ryani & Leo' Short "
        "(랴니=11살 암컷 프렌치불독·꼬리 없음, 레오=사춘기(어린) 수컷 오렌지 고양이) that is edited "
        "from SEVERAL moments of ONE clip. Given the ordered segments below, write ONE "
        "caption per segment that together tell a coherent little story with a soft "
        "ending (여운) — follow what each segment ACTUALLY shows, add the pets' inner "
        "voice/wit. Each: Korean line + English line; NO parentheses, no emoji, no "
        "speaker labels; never swap ages/species; "
        + (f"footage from {_time_phrase} — may open with it. " if _time_phrase
           else "recent footage — no '○년 전'. ")
        + "Return ONLY JSON: {\"title\":\"\",\"oneliner\":\"\",\"captions\":[\"ko||en\","
        "...]} with EXACTLY one entry per segment, in order.")
    user = (f"clip_id: {cid}\n촬영 시점: {_time_phrase or '최근'}\nsegments:\n{seg_lines}\n"
            + (f"\n[수정 피드백] {prior_feedback}\n" if prior_feedback else "")
            + "\n각 구간에 1개씩, 순서대로 이어지는 narrator 캡션을 써라.")
    import json as _json
    title, oneliner, lines = "", "", []
    for _ in range(2):
        try:
            txt = call_text_cascade(system, user, max_tokens=1200).strip()
            txt = re.sub(r"^```(?:json)?\s*", "", txt); txt = re.sub(r"\s*```$", "", txt)
            d = _json.loads(txt)
            lines = d.get("captions") or []
            title = (d.get("title") or "").strip()
            oneliner = (d.get("oneliner") or "").strip()
            if lines:
                break
        except Exception as e:
            log.warning("intra-clip caption gen failed: %s", e)
    if not lines:
        return []
    cuts = []
    for i, s in enumerate(segs):
        dur = round(max(1.5, s["end"] - s["start"]), 1)
        ko, en = "", ""
        if i < len(lines) and isinstance(lines[i], str) and "||" in lines[i]:
            ko, en = (p.strip() for p in lines[i].split("||", 1))
        elif i < len(lines):
            ko = str(lines[i]).strip()
        cuts.append({
            "tag": f"cut{i+1}_seg",
            "beat": ("intro" if i == 0 else "closer" if i == len(segs) - 1 else "develop"),
            "who": "both",
            "asset_id": cid,
            "edit_effect": "none",
            "action": s["what"],
            "duration_seconds": dur,
            "trim_start": s["start"],
            "captions": [{"start": 0.1, "end": max(dur - 0.1, 1.0), "ko": ko, "en": en}],
        })
    concept = {
        "title": title or "랴니와 레오의 순간들",
        "narrative_oneliner": oneliner or title,
        "render_style": "real_footage",
        "episode_format": "intra_clip_montage",
        "editing_concept": "intra_clip_montage",
        "tone": "casual_vlog",
        "subjects": ["ryani", "leo"],
        "duration_target_sec": int(sum(c["duration_seconds"] for c in cuts)) + 6,
        "cuts": cuts,
        "_intraclip": True,
    }
    if progress_cb:
        progress_cb(f":white_check_mark: 인트라-클립 몬타주 — {len(cuts)}구간 "
                    f"(한 클립에서 추출)")
    return [concept]


def _recent_la_usage(con, days: int = 7):
    """PD 2026-06-13 (writer-side): how heavily each (location_type, activity) and each
    location has been used by recent real_footage uploads. Returns
    (freq Counter[(loc,act)], overused set[(loc,act)], overused_loc set[loc]). Drives
    BOTH the pool reorder (under-used clips lead) and the writer's avoid-list, so the
    Writer steers away from over-shot setups from the FIRST draft instead of being
    rejected after. Thresholds mirror reviewer_macro (0.15 pair / 0.40 location)."""
    from collections import Counter
    ids: list[str] = []
    try:
        rows = con.execute(
            "SELECT payload_json FROM cards WHERE created_at >= datetime('now', ?) "
            "AND render_style='real_footage' AND uploaded=1 ORDER BY created_at DESC LIMIT 40",
            (f"-{days} days",)).fetchall()
        for r in rows:
            try:
                pl = json.loads((r[0] if not isinstance(r, sqlite3.Row) else r["payload_json"]) or "{}")
            except Exception:
                continue
            ids += [c.get("asset_id") for c in (pl.get("cuts") or []) if c.get("asset_id")]
    except Exception as e:
        log.warning("recent_la_usage card fetch failed: %s", e)
        return Counter(), set(), set()
    if not ids:
        return Counter(), set(), set()
    try:
        q = con.execute(
            f"SELECT location_type, activity FROM assets WHERE asset_id IN "
            f"({','.join('?' for _ in ids)})", ids).fetchall()
    except Exception as e:
        log.warning("recent_la_usage asset fetch failed: %s", e)
        return Counter(), set(), set()
    la = [(r[0], r[1]) for r in q if r[0] and r[1]]
    freq = Counter(la)
    tot = sum(freq.values()) or 1
    overused = {k for k, n in freq.items() if n / tot >= 0.15}
    locf = Counter(loc for loc, _ in la)
    overused_loc = {loc for loc, n in locf.items() if n / tot >= 0.40}
    # PD 2026-11-23: track ACTIVITY alone too, independent of location. The (loc,act) pair
    # above silently DROPS any clip whose location_type is NULL (`if r[0] and r[1]`), so a
    # recently-aired activity on null-location clips (e.g. a "담요 꿀잠"/sleeping clip with no
    # location_type) was invisible to the freshness gate and re-aired freely — the exact
    # "same activity category reprised" defect Giri rejects post-render. Counting activity on
    # its own (ANY location, incl. null) surfaces it so the Writer steers off a reprised nap/
    # walk/cafe from the first draft. Threshold mirrors the pair rule.
    actf = Counter(r[1] for r in q if r[1])
    act_tot = sum(actf.values()) or 1
    overused_act = {a for a, n in actf.items() if n / act_tot >= 0.25}
    return freq, overused, overused_loc, overused_act


def _lead_with_underused(rows: list, freq, overused_loc,
                         protect_ids: "set | None" = None) -> list:
    """Stable-sort a dict pool (each has 'loc'/'act') so UNDER-represented clips lead:
    over-used locations sink, then higher (loc,act) frequency sinks. Ties keep the
    incoming (diversity-sampled) order. The Writer anchors on whatever is at the top,
    so leading with fresh footage is the cheapest way to make it actually use it.

    PD 2026-06-17 (outing-unit freshness): `protect_ids` = clips that form a RICH unused
    OUTING (same day+place, already past cooldown = never shipped as an event). They are
    fresh AS AN EVENT even if their location is over-represented in aggregate — the
    repetition unit is the event, not the location — so they are NOT sunk for that."""
    protect_ids = protect_ids or set()
    def _key(v):
        loc, act = v.get("loc"), v.get("act")
        # un-groundable location (NULL/unknown/other) is not a useful lead — sink it.
        no_loc = 1 if (not loc or loc in ("unknown", "other")) else 0
        over = 0 if v.get("id") in protect_ids else (1 if loc in overused_loc else 0)
        # PD 2026-06-13: prefer FACE-SAFE clips within each freshness tier. The cap pushes
        # toward fresh locations, but cafe is human-heavy (12/16 have a bystander) and its
        # face-crop kept failing the no-human HARD RULE → render blocked. mom (8/9) and
        # outdoor (115/170) have plenty of no-human clips, so demoting has_human within a
        # tier surfaces face-safe fresh footage first without sacrificing freshness.
        human = 1 if v.get("has_human") else 0
        return (no_loc, over, human, freq.get((loc, act), 0))
    return sorted(rows, key=_key)


def _cap_overused_locations(rows: list, overused_loc, cap_frac: float = 0.34,
                            floor: int = 10, protect_ids: "set | None" = None) -> list:
    """Scarcity, not just ordering: cap over-used-location clips to ≤ cap_frac of the
    pool the Writer sees, so it CANNOT fill an episode with home/outdoor even though it
    keeps trying to. Reordering alone failed — the diverse sample is still ~44% home,
    so the Writer (which likes cozy home-rest) just picks from the plentiful tail. With
    a hard cap it runs out of home clips and must use the fresh ones. The over-used set
    refreshes daily, so the forced location rotates (cafe→mom→outdoor…) = variety ACROSS
    episodes. `rows` must be fresh-first (post _lead_with_underused). Keeps ≥ floor.

    PD 2026-06-17 (outing-unit freshness): `protect_ids` clips (a rich unused outing) count
    as fresh — never cap a coherent never-shipped event down to unusable just because its
    location is over-represented. Variety is "a different OUTING each episode", not a banned
    location, so a never-shipped 11-clip home day must survive intact and pickable."""
    if not overused_loc:
        return rows
    protect_ids = protect_ids or set()
    fresh = [v for v in rows if v.get("loc") not in overused_loc or v.get("id") in protect_ids]
    over = [v for v in rows if v.get("loc") in overused_loc and v.get("id") not in protect_ids]
    if not fresh:
        return rows  # nothing fresh to lean on — don't starve the Writer
    allowed = int(len(fresh) * cap_frac / max(1e-6, 1.0 - cap_frac))
    kept = fresh + over[:max(0, allowed)]
    if len(kept) < floor:  # safety: add over-used back until we reach the floor
        kept += over[max(0, allowed):max(0, allowed) + (floor - len(kept))]
    return kept


def _rf_body_budget() -> float:
    """RF body-length budget (sum of cut durations, bumpers excluded). One source for the
    Writer prompt, the pre-render structure gate and the render-time cap, so the Writer is
    told the same number the cap enforces.

    PD 2026-11-10: raised 18→50. The 18s cap (10/29, to stop 32-44s compilations dragging)
    was ALSO gutting legitimate multi-moment memory mixes — it dropped a 4-6 beat story to
    1-2 cuts (see _rf_cap_cuts). PD: length is fine as long as the Shorts episode stays under
    60s. So the budget is now a runaway BOUND (body 50s → ~54s episode after bumpers, safely
    <60s), not a tight retention cap; _rf_cap_cuts still SHRINKS (not drops) if a story exceeds it."""
    return float(os.getenv("RF_BODY_MAX_SEC", "50"))


def _autocompose_rf_split(concept: dict, progress_cb=None) -> int:
    """PD 2026-11-30 ("발동 조건이 왔으면 해봐야지"): when a two-pet CONTRAST concept has no split,
    DETERMINISTICALLY merge its distinct clips into ONE N-pane split cut — actually DO the split,
    don't nudge the Writer (who defaults to cross-cutting → 0 splits) and don't re-propose (that
    was the churn root). Pane count scales with the available distinct clips: 2=상하 motion-wipe,
    3=트립틱, 4=쿼드 (PD "4컷도 있고 더 다양해야"). Kept an ACCENT: the episode must retain ≥1 other
    cut for length, so a split needs ≥3 cuts. Returns the pane count composed (0 = none).
    RF_SPLIT_AUTOCOMPOSE=0 reverts to leaving it cross-cut."""
    if os.getenv("RF_SPLIT_AUTOCOMPOSE", "1") == "0":
        return 0
    cuts = concept.get("cuts") or []
    # SELF-GATING (PD 2026-11-30): only compose when the concept READS as a two-pet contrast and
    # has no split yet. Carried inside the function so it is safe to call at the pre-render
    # chokepoint too (the editor/Giri re-propose rebuilds cur_concept, dropping a split composed
    # earlier — so we re-apply on the FINAL concept that actually renders, not only at propose).
    _whos = {(c.get("who") or "").lower() for c in cuts}
    _both = ("leo" in _whos and "ryani" in _whos) or "both" in _whos
    _txt = (str(concept.get("title", "")) + " "
            + str(concept.get("narrative_oneliner", ""))).lower()
    _contrast = any(k in _txt for k in
                    ("대비", "각자", "동시", "vs", "반면", "는데", "따로", "반대", "한쪽", "달라", "둘 다",
                     "딴 세상", "딴세상", "서로"))
    _has_split = any((c.get("edit_effect") or "").startswith("split") for c in cuts)
    if not (_both and _contrast and not _has_split):
        return 0
    # distinct clips in cut order (the Writer usually alternates leo/ryani → natural contrast order)
    seen: set = set()
    distinct = []
    for c in cuts:
        aid = c.get("asset_id")
        if aid and aid not in seen and not (c.get("edit_effect") or "").startswith("split"):
            seen.add(aid)
            distinct.append(c)
    # Need ≥3 distinct clips: merge up to (len-1) into the split and LEAVE ≥1 distinct as a normal
    # cut for episode length (a lone ~5s split is too short for an 18s RF episode). A pure 2-clip
    # leo+ryani concept has no footage to spare → cross-cut is better for length; skip (가능하면).
    if len(distinct) < 3:
        return 0
    _maxp = int(os.getenv("RF_SPLIT_MAX_PANES", "4"))
    panes = min(_maxp, len(distinct) - 1)   # leave ≥1 distinct clip as a standalone cut
    if panes < 2:
        return 0
    picks = distinct[:panes]
    # PD 2026-12-04 (AKC_Dj41oH8): a split must MEAN something — the same subject in varied
    # compositions, or the two pets genuinely juxtaposed. Jamming two UNRELATED solo moments into a
    # split (there: Ryani-tug ⟂ Leo-roll, different actions) reads as filler, and the caption can't
    # frame what the panels share. The deterministic composer must honour the SAME bar the manual
    # Director path already states (director_realfootage.md: "compose a split ONLY when the two clips
    # genuinely belong on screen together"). When no coherent pairing exists, DON'T split — PD:
    # "이럴거면 분할 안 하고 한 컷씩 넘기는 게 낫지." RF_SPLIT_MEANINGFUL_GATE=0 restores the old force.
    if os.getenv("RF_SPLIT_MEANINGFUL_GATE", "1") == "1":
        _pw = [(c.get("who") or "").lower() for c in picks]
        _ps = [(c.get("space") or "").lower() for c in picks]
        _same_subject = len({w for w in _pw if w and w != "both"}) == 1   # one pet, many comps
        _two_pet = ("leo" in _pw and "ryani" in _pw) or "both" in _pw
        _one_place = len({s for s in _ps if s}) <= 1                      # same spot → reads intentional
        if not (_same_subject or (_two_pet and _one_place)):
            return 0
    primary, extras = picks[0], picks[1:]
    primary["edit_effect"] = {2: "split_vertical", 3: "split_triptych",
                              4: "split_quad"}[panes]
    primary["secondary_asset_id"] = extras[0].get("asset_id")
    if len(extras) > 1:
        primary["split_asset_ids"] = [e.get("asset_id") for e in extras[1:]]
    # The split now REPLACES the merged standalone cuts, so give it enough screen time to read
    # all panels and to keep the episode's length (a 5s panel-packed split is too brief). Absorb
    # the merged cuts' duration, floored at the primary's own, capped so it never goes static-long.
    try:
        _merged_dur = sum(float(e.get("duration_seconds") or 0) for e in extras)
        _cur = float(primary.get("duration_seconds") or 0)
        _cap = float(os.getenv("RF_SPLIT_MAX_DUR", "8"))
        primary["duration_seconds"] = round(min(_cap, max(_cur, _cur + _merged_dur * 0.6)), 2)
    except Exception:
        pass
    # PD 2026-12-04 (AKC_Dj41oH8): the split caption MUST address EVERY panel. The old compose kept
    # only the primary (top) clip's caption, so the bottom panel went undescribed ("위에 분할만 설명
    # 하고 아래는 설명도 안 하고"). Mirror the manual Director path (writer_director split_caption):
    # install a caption that narrates each panel's subject in turn across the split's span, so the
    # juxtaposition reads and no panel is silent. Lead line per merged clip (its own grounded copy).
    # RF_SPLIT_PANEL_CAPTION=0 keeps the legacy top-only caption.
    if os.getenv("RF_SPLIT_PANEL_CAPTION", "1") == "1":
        def _lead_cap(c):
            caps = c.get("captions") or []
            return caps[0] if caps and isinstance(caps[0], dict) else None
        _panel_caps = [lc for lc in (_lead_cap(p) for p in picks) if lc
                       and (lc.get("ko") or "").strip()]
        if len(_panel_caps) >= 2:
            _pend = float(primary.get("duration_seconds") or 5.0)
            _span = max(0.1, (_pend - 0.6) / len(_panel_caps))
            primary["captions"] = [
                {"start": round(0.3 + i * _span, 2),
                 "end": round(0.3 + (i + 1) * _span, 2),
                 "ko": (pc.get("ko") or "").strip(),
                 "en": (pc.get("en") or "").strip()}
                for i, pc in enumerate(_panel_caps)]
    # drop the merged extras' standalone cuts (now panels inside the split); primary stays in place
    _merged = {e.get("asset_id") for e in extras}
    concept["cuts"] = [c for c in cuts
                       if c is primary or c.get("asset_id") not in _merged]
    if progress_cb:
        progress_cb(f":heavy_division_sign: split 자동구성 — 두 펫 대비를 {panes}컷 "
                    f"{'상하' if panes == 2 else '트립틱' if panes == 3 else '쿼드'} split으로 "
                    "동시에 (재제안 없이 바로)")
    return panes


def _rf_structure_issues(c: dict) -> list[str]:
    """Structural defects the render would otherwise 'fix' destructively: a clip reused in
    NON-adjacent cuts (the collapse would drag the later cut's captions — often the closer —
    into the earlier slot) and a body over budget (the cap would drop the trailing kick/
    closer). Returned as Writer-facing feedback lines; empty = structurally sound."""
    cuts = c.get("cuts") or []
    issues: list[str] = []
    seen: dict = {}
    for i, cut in enumerate(cuts):
        aid = cut.get("asset_id")
        if not aid:
            continue
        if aid in seen and seen[aid] != i - 1:
            issues.append(f"cut{i + 1}({cut.get('beat') or '-'})이 cut{seen[aid] + 1}과 같은 클립 "
                          f"{aid}를 다시 쓴다 → 다른 클립을 골라라")
        seen[aid] = i
    total = sum(float(x.get("duration_seconds") or x.get("trim_dur") or 4) for x in cuts)
    budget = _rf_body_budget()
    if total > budget:
        issues.append(f"본문 합계 {total:.0f}s > 예산 {budget:.0f}s → 컷을 줄이거나 짧게 해서 "
                      "킥·마지막 컷까지 예산 안에 넣어라")
    return issues


def _rf_cap_cuts(cuts: list, cap: float) -> tuple[list, float]:
    """Fit the body to the length cap while PRESERVING distinct beats.

    PD 2026-11-10: the old logic DROPPED cuts to fit (reserve the ending, fill from the front),
    which collapsed a multi-moment memory mix toward 1 cut — e.g. [10,5,9]=24s kept only cut1
    because cut1(10)+ending(9)=19 already exceeded the 18s cap. A multi-moment story's value IS
    its beats, so SHRINK durations to fit (keep every cut) and drop a beat only when even the
    readable floor (~2.5s per caption, producer line 2387) can't fit them all. When a drop IS
    forced, the opening and ending are kept last. Shrinking never goes below a cut's caption
    floor, so captions are never truncated."""
    dur = lambda c: float(c.get("duration_seconds") or c.get("trim_dur") or 4)  # noqa: E731
    if not cuts:
        return [], 0.0
    _floor = float(os.getenv("RF_CUT_MIN_SEC", "2.5"))

    def _cmin(c):  # a cut's minimum legible length = one readable beat per caption
        caps = c.get("captions") or c.get("scenes") or []
        n = len(caps) if isinstance(caps, list) else 1
        return max(_floor, (n or 1) * _floor)

    total = sum(dur(c) for c in cuts)
    if total <= cap:
        return list(cuts), total

    # Choose which beats survive: admit by priority (opening, then ending, then middles in order)
    # while the cumulative legibility floor stays within the cap — keeps the MOST beats that can
    # still be read, instead of collapsing to one.
    prio = [0]
    if len(cuts) > 1:
        prio.append(len(cuts) - 1)
    prio += [i for i in range(len(cuts)) if i not in prio]
    keep_idx, acc = set(), 0.0
    for i in prio:
        fm = _cmin(cuts[i])
        if acc + fm <= cap:
            keep_idx.add(i); acc += fm
    if not keep_idx:
        keep_idx = {0}
    kept = [dict(cuts[i]) for i in sorted(keep_idx)]

    # Shrink the survivors proportionally (by each cut's slack above its floor) to hit the cap.
    ktot = sum(dur(c) for c in kept)
    if ktot > cap:
        floors = [_cmin(c) for c in kept]
        shrinkable = sum(dur(c) - f for c, f in zip(kept, floors))
        if shrinkable > 0:
            ratio = min(1.0, (ktot - cap) / shrinkable)
            for c, f in zip(kept, floors):
                c["duration_seconds"] = round(dur(c) - (dur(c) - f) * ratio, 2)
    return kept, sum(dur(c) for c in kept)


def _collapse_rf_same_clip_segments(c: dict, progress_cb: ProgressCb = None) -> int:
    """PD 2026-06-12: real_footage cuts must each be a DISTINCT clip. If the writer
    reused the SAME asset_id across cuts (slicing one clip into segments) those
    re-trim the same footage → "동일 구간 반복" (the cafe-loop). Merge same-asset cuts
    into ONE cut that plays the clip from its earliest trim_start for the COMBINED
    duration, captions re-spaced as time-scenes — the clip plays ONCE instead of
    restarting per cut. Returns how many cuts were collapsed."""
    cuts = c.get("cuts") or []
    if len(cuts) < 2:
        return 0
    # Group consecutive cuts on one clip into runs. Only an ADJACENT run is merged (one
    # play-through, no re-trim restarts). A clip reused in NON-adjacent runs is a Writer
    # defect the structure gate re-proposes; if it survives, keep ONE run — the final run
    # when it holds the last cut (the ending is what the story can't lose), else the first —
    # and drop the others. Merging across the gap would drag the later cut's captions (often
    # the closer) into the earlier slot and scramble the arc.
    runs: list = []
    for cut in cuts:
        aid = cut.get("asset_id")
        if runs and aid and runs[-1][0].get("asset_id") == aid:
            runs[-1].append(cut)
        else:
            runs.append([cut])
    keep_run: dict = {}
    for ri, run in enumerate(runs):
        aid = run[0].get("asset_id")
        if aid and (aid not in keep_run or ri == len(runs) - 1):
            keep_run[aid] = ri
    new_cuts: list = []
    collapsed = 0
    for ri, run in enumerate(runs):
        aid = run[0].get("asset_id")
        if aid and keep_run[aid] != ri:
            collapsed += len(run)
            continue
        caps = [cap for g in run for cap in (g.get("captions") or [])
                if isinstance(cap, dict) and ((cap.get("ko") or "").strip() or (cap.get("en") or "").strip())]
        base = dict(run[0])
        if len(run) > 1:
            collapsed += len(run) - 1
            total = round(sum(float(g.get("duration_seconds") or g.get("trim_dur") or 5)
                              for g in run), 1)
            base["trim_start"] = min(float(g.get("trim_start") or 0) for g in run)
            base["duration_seconds"] = total
            base.pop("trim_dur", None)
            if caps:
                seg = total / len(caps)
                for i, cap in enumerate(caps):
                    cap["start"] = round(i * seg + 0.2, 1)
                    cap["end"] = round((i + 1) * seg - 0.1, 1)
        base["captions"] = caps
        new_cuts.append(base)
    if len(new_cuts) == len(cuts) and all(len(r) == 1 for r in runs):
        c["cuts"] = new_cuts   # only empty-caption cleanup happened
        return 0
    if collapsed:
        c["cuts"] = new_cuts
        log.info("RF distinct-clip: collapsed %d same-clip segment cut(s) → %d cut(s)",
                 collapsed, len(new_cuts))
        if progress_cb:
            progress_cb(f":scissors: 같은 클립 segment {collapsed}개 합침 → "
                        f"{len(new_cuts)}개 distinct 컷 (반복 제거)")
    return collapsed


_RF_LOC_CAPTION_HINTS = {
    "outdoor": ["산책", "산책길", "산책로", "공원", "들판", "풀밭", "흙길", "오솔길", "그늘 아래"],
    "cafe": ["카페", "진열장", "디저트", "카운터", "테라스"],
    "home": ["거실", "소파", "주방", "식탁", "집 안", "방 안", "마루", "베란다"],
}


def _rf_loc_category(loc: str) -> str:
    loc = (loc or "").lower()
    if any(k in loc for k in ("outdoor", "park", "street", "walk", "garden", "야외")):
        return "outdoor"
    if "cafe" in loc or "카페" in loc:
        return "cafe"
    if any(k in loc for k in ("home", "living", "kitchen", "bedroom", "집", "거실")):
        return "home"
    return ""


def _rf_location_contradictions(concept: dict, con) -> list[str]:
    """PD 2026-06-12: use each clip's location_type to catch captions that
    CONTRADICT the clip (a cafe/home clip captioned as a "산책/그늘" outdoor walk —
    "말도 안 되는 내용"). NOT a location-coherence check: diverse locations are fine;
    only a caption whose implied place conflicts with the clip's actual place is
    flagged. Returns human-readable contradiction lines for the re-write feedback."""
    out: list[str] = []
    for i, cut in enumerate(concept.get("cuts") or []):
        aid = cut.get("asset_id")
        if not aid:
            continue
        try:
            r = con.execute("SELECT location_type FROM assets WHERE asset_id=?",
                            (aid,)).fetchone()
        except Exception:
            r = None
        loc_cat = _rf_loc_category(r[0] if r else "")
        if not loc_cat:
            continue
        caps = cut.get("captions") or []
        text = " ".join((c.get("ko") or "") for c in caps if isinstance(c, dict)) \
            or (cut.get("action") or "")
        implied = [k for k, ws in _RF_LOC_CAPTION_HINTS.items() if any(w in text for w in ws)]
        if implied and loc_cat not in implied:
            out.append(f"cut{i+1}: 캡션이 '{'/'.join(implied)}'를 말하는데 클립은 실제 "
                       f"'{loc_cat}' — 캡션을 이 클립의 위치/내용에 맞춰 다시 써라")
    return out


# PD 2026-06-16: present-age framing tokens (Ryani is 11) — wrong when slapped on a
# montage that is mostly ARCHIVAL footage ("11년차의 리듬" over 2016~2021 clips).
_RF_PRESENT_AGE_TOKENS = ("11년차", "11년 차", "11년째", "11살", "열한 살", "열한살",
                          "11년 동안", "11년을", "11년의")
# A caption/title carries a TIME ANCHOR when it names a past point or an explicit year.
# Presence of an anchor = the time shift is acknowledged (STEP 1.4 satisfied).
_RF_TIME_ANCHOR_TOKENS = ("년 전", "개월 전", "그때", "그 시절", "아기", "어릴", "어린",
                          "옛날", "처음", "첫날", "갓 왔", "막 왔", "그 시절",
                          "2016", "2017", "2018", "2019", "2020", "2021", "2022",
                          "2023", "2024", "2025")


def _rf_clip_year(aid: str) -> "int | None":
    """Year a clip was filmed, parsed from its asset_id (med_YYYY_MM_DD_…)."""
    m = re.match(r"med_(\d{4})_\d{2}_\d{2}", aid or "")
    return int(m.group(1)) if m else None


def _rf_session_key(aid: str) -> "str | None":
    """Shoot-SESSION key = the capture DATE (YYYY_MM_DD) from the asset_id.
    PD 2026-06-16: cooldown was exact-asset_id, so two clips from the SAME outing
    (med_2019_05_25_115132 vs …_115456 — same day, same waterside, ~3 min apart)
    both passed and the episode looked like a re-run of one already scheduled
    (water_peppy). Clips from the same day are almost always the same session for
    this footage; cooling the whole session kills the 'different id, same video' dup."""
    m = re.match(r"med_(\d{4}_\d{2}_\d{2})", aid or "")
    return m.group(1) if m else None


def _rf_cooldown_sessions(cooldown: "set[str]") -> "set[str]":
    """The shoot-session keys (capture dates) of every recently-used clip — so the
    whole session, not just the exact clip, is cooled."""
    return {k for k in (_rf_session_key(a) for a in cooldown) if k}


def _recently_used_rf_primary_sessions(con: sqlite3.Connection,
                                       n: int = RF_CLIP_COOLDOWN_EPISODES) -> "set[str]":
    """Shoot-sessions (capture dates) that were the PRIMARY outing of a recently
    PRODUCED RF card — defined as that card drawing >=2 cuts from that session.

    This is the reconciliation of two opposite past bugs:
      • 2026-06-17: cooling a whole session whenever ANY one clip of it was used was
        too coarse — a past episode that used a single flash from a rich outing locked
        the Writer out of ever building a proper montage from that outing.
      • 2026-06-22: cooling only the EXACT asset_id was too loose — a second episode
        (카페 fXIY) reused the SAME 2025-11-21 cafe outing as an earlier one via
        DIFFERENT files, so it looked like a re-run.
    Cooling only PRIMARY (>=2-cut) sessions of already-produced cards kills the
    same-outing re-run while leaving incidentally-touched and brand-new outings fully
    pickable. Counts produced drafts too (denylist state filter), so unuploaded
    same-outing dups are caught without depending on the published-only reviewer."""
    out: set[str] = set()
    try:
        _k = int(os.getenv("RF_COOLDOWN_RECENT_CARDS", str(max(n, 8) * 3)))
    except Exception:
        _k = max(n, 8) * 3
    if _k <= 0:
        return out
    try:
        rows = con.execute(
            "SELECT payload_json FROM cards WHERE render_style='real_footage' "
            "AND state NOT IN ('discarded','vetoed','failed','rejected') "
            "ORDER BY created_at DESC LIMIT ?", (_k,)).fetchall()
        for r in rows:
            try:
                p = json.loads(r[0] or "{}")
            except Exception:
                continue
            counts: dict[str, int] = {}
            for c in (p.get("cuts") or []):
                aid = c.get("asset_id") or (c.get("asset") or {}).get("asset_id")
                sk = _rf_session_key(aid) if aid else None
                if sk:
                    counts[sk] = counts.get(sk, 0) + 1
            out.update(sk for sk, ct in counts.items() if ct >= 2)
    except Exception as e:
        log.warning("primary-session cooldown lookup failed: %s", e)
    return out


def _rf_is_cooled(v: dict, cooldown: "set[str]", sessions: "set[str]",
                  vis_ids: "set[str] | None" = None) -> bool:
    """Cooled if the clip's EXACT asset_id was recently used.

    PD 2026-06-22: `sessions` is now the set of PRIMARY (>=2-cut) outings of already-
    produced cards (see _recently_used_rf_primary_sessions), NOT every touched session.
    Cool a clip if its exact id was used OR its outing was the primary subject of a past
    episode — this stops the same-outing re-run (카페 fXIY reused the 2025-11-21 cafe via
    different files) WITHOUT the 2026-06-17 over-coarseness (a single past flash no longer
    locks out a whole rich outing the Writer wants to build from fresh). The call site's
    >=6 relax still protects the Writer from being starved.

    PD 2026-06-25: `vis_ids` (from _rf_visual_cooldown_ids) cools clips that LOOK like
    recently-shipped footage — a different asset_id / different day whose appearance is a
    near-dup, which the id+session keys can't see. Same OR semantics: any one match cools."""
    vid = v.get("id") or v.get("asset_id")
    if bool(vid) and vid in cooldown:
        return True
    if vis_ids and bool(vid) and vid in vis_ids:
        return True
    sk = _rf_session_key(vid) if vid else None
    return bool(sk) and sk in sessions


def _rf_temporal_coherence(concept: dict, target_year: int) -> list[str]:
    """PD 2026-06-16: deterministic TEMPORAL-coherence gate (mirrors the location
    gate). The NON-NEGOTIABLE STEP 1.4 rule — when an episode mixes clips from
    different time periods, every period must be time-anchored and you must NOT
    frame an archival montage as the present — kept being IGNORED (a 2016~2021 clip
    jumble titled "11년차의 리듬"; PD: "과거잖아, 11년이 뭐야 … 시점이 뒤죽박죽"). Catch it
    post-write and force a rewrite. Two high-signal violations:
      A) PRESENT-AGE framing on a mostly-archival montage ("11년차/11살" + ≥2 past cuts).
      B) A multi-period jump (year span ≥2) with NO time anchor anywhere in the script.
    Clip year comes from asset_id (the date is encoded), so it works even when the
    Writer drops years_ago from the cut payload."""
    cuts = concept.get("cuts") or []
    out: list[str] = []
    from agents import canon as _canon_e

    def _cut_date(aid):
        m = re.match(r"med_(\d{4})_(\d{2})_(\d{2})", aid or "")
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None

    # E) PD 2026-06-28 (카페편 "2024년 신참 탐험가 레오"): a cut whose clip PREDATES a pet's
    #    existence must not name that pet. Leo was born 2025-09, so a 2024 clip captioned
    #    "레오" is a factual lie — the tabby in pre-Leo footage is a different cat, and that
    #    era's footage is Ryani-only or a pre-Leo stray. canon.pet_exists_on is the single
    #    existence boundary (the same one the VLM tagger + subject grounding use). Runs even
    #    on a single-era episode (one 2024 clip mislabeled "레오" is still wrong), so it sits
    #    ABOVE the multi-year span checks below.
    _pet_names = (("leo", ("레오", "leo")), ("ryani", ("랴니", "ryani")))
    for i, c in enumerate(cuts):
        cdate = _cut_date(c.get("asset_id"))
        if not cdate:
            continue
        cap = (c.get("title") or "") + " " + " ".join(
            ((s.get("ko") or "") + " " + (s.get("en") or ""))
            for s in (c.get("captions") or []) if isinstance(s, dict))
        capl = cap.lower()
        for pet, names in _pet_names:
            if any(n in capl for n in names) and not _canon_e.pet_exists_on(pet, cdate):
                out.append(
                    f"cut{i+1}: {cdate} 클립인데 캡션이 '{pet}'를 부른다 — 그 시점엔 아직 "
                    f"존재하지 않았다(레오 2025-09 출생). 그 시절 클립의 동물은 다른 개체이거나 "
                    f"랴니 단독이다. 그 펫 이름을 빼고 실제 촬영 시점에 맞게 다시 써라.")
                break
    # F) Title declares an explicit year while naming a pet that didn't exist then
    #    ("2024년 … 레오의 첫 미션") — the episode-level era claim itself is the lie.
    _title = concept.get("title") or ""
    _ty = re.search(r"(20\d{2})\s*년", _title)
    if _ty:
        _ty_iso = f"{_ty.group(1)}-06-01"
        for pet, names in _pet_names:
            if any(n in _title.lower() for n in names) and not _canon_e.pet_exists_on(pet, _ty_iso):
                out.append(
                    f"제목이 '{_ty.group(1)}년'을 말하며 '{pet}'를 등장시키는데 그 해엔 아직 "
                    f"태어나지 않았다(레오 2025-09 출생) — 제목의 연도나 등장 펫을 실제와 맞춰라.")
                break

    years = [y for y in (_rf_clip_year(c.get("asset_id")) for c in cuts) if y]
    if len(years) < 2:
        return out
    archival = [y for y in years if target_year - y >= 1]
    text = (concept.get("title") or "") + " " + " ".join(
        (cap.get("ko") or "")
        for c in cuts for cap in (c.get("captions") or []) if isinstance(cap, dict))
    if len(archival) >= 2:
        hit = next((t for t in _RF_PRESENT_AGE_TOKENS if t in text), None)
        if hit:
            out.append(
                f"제목/캡션이 현재 나이 프레이밍('{hit}')을 쓰는데 클립 다수가 과거"
                f"({min(years)}~{max(years)}년)다 — 과거 몽타주를 현재 나이로 부르지 마라. "
                f"제목·캡션을 실제 촬영 시점('○년 전 [계절]의 랴니')으로 바꿔라.")
    if (max(years) - min(years) >= 2
            and not any(t in text for t in _RF_TIME_ANCHOR_TOKENS)):
        out.append(
            f"여러 시기({min(years)}~{max(years)}년) 클립이 섞였는데 시점 표시가 전혀 없다 — "
            f"'같은 날'인 척 금지(갑툭튀). 첫·끝 컷에 시점 앵커('○년 전'·'지금도')를 넣어라.")
    # C) PD 2026-06-16: a clip MONTHS older than the rest, inside a present-framed
    #    episode, whose OWN caption doesn't say when → a baby/past clip masquerading as
    #    today ("아기 레오 나왔을 때는 아기레오라고 해줘야지"). Leo is 8mo, so his 2025 baby
    #    clips are only ~6 months back — the year-span gate (B) misses them. Work in
    #    MONTHS from the asset_id and flag the specific cut.
    def _midx(aid):
        m = re.match(r"med_(\d{4})_(\d{2})", aid or "")
        return int(m.group(1)) * 12 + int(m.group(2)) if m else None
    midx = [_midx(c.get("asset_id")) for c in cuts]
    valid = [m for m in midx if m]
    if len(valid) >= 2:
        newest = max(valid)
        recent_ct = sum(1 for m in valid if newest - m <= 3)
        # only when the episode is MAJORITY-present (a "today" episode with a stray old
        # clip) — a real past↔present memory-lane (mostly old, anchored) is left alone.
        if recent_ct >= max(2, (len(valid) + 1) // 2):
            for i, c in enumerate(cuts):
                m = midx[i]
                if not m or newest - m < 6:
                    continue
                cap = " ".join((s.get("ko") or "")
                               for s in (c.get("captions") or []) if isinstance(s, dict))
                if not any(t in cap for t in _RF_TIME_ANCHOR_TOKENS):
                    out.append(
                        f"cut{i+1}: {_rf_clip_year(c.get('asset_id'))}년 클립(현재 회차에 섞인 "
                        f"과거/아기 시절)인데 그 컷 캡션에 시점 표시가 없다 — '아기 레오'·'○개월 "
                        f"전'·'그때'처럼 이 컷에서 시점을 밝혀라.")
    # D) PD 2026-06-17: a multi-PERIOD episode (year span ≥2) framed as ONE unfolding
    #    EVENT ("그날 저녁의 귀가", "문이 열리자", "만남 1초 전", "이제 곧 집") is fabricated
    #    continuity — different-time clips stitched as a single moment. PD (repeated):
    #    시점을 교차하려면 '하루 안 브이로그'(같은 날 클립) 또는 '그때는 이랬는데 지금은 이렇다'
    #    비교여야지 한 사건인 척 금지. Flag when year span ≥2 AND single-event continuity
    #    phrases appear. (Same-day multi-location transitions use span<2, so no conflict.)
    if max(years) - min(years) >= 2:
        _ev = next((p for p in ("문이 열리자", "문 앞", "1초 전", "만남", "이제 곧",
                                "곧이어", "그날 저녁", "그날 밤", "그날 아침", "방금",
                                "이윽고", "마침내", "한 테이블", "한자리에", "한 자리에",
                                "둘이 모였", "함께 모였", "다 같이")
                    if p in text), None)
        if _ev:
            out.append(
                f"여러 해({min(years)}~{max(years)}년) 클립을 '{_ev}'처럼 한 사건이 이어지는 "
                f"것으로 엮었다 — 시기가 다른 클립을 한 순간인 척 금지. 같은 날 클립만으로 '하루 "
                f"브이로그'를 쓰거나, '그때는 이랬는데 지금은 이렇다' 비교 구조로 다시 써라.")
    return out


def _rf_winning_signal() -> str:
    """RF-lane popularity signal for the single-pass writer: which recent CONCEPTS won
    (by views/retention). Thin wrapper over channel_manager.portfolio_signal so the RF
    storyteller learns the winning 결, not just per-slot numbers. Empty on too-little-data
    or any error (never blocks concept generation)."""
    try:
        from agents.channel_manager import portfolio_signal
        return portfolio_signal(lane="real_footage") or ""
    except Exception:
        return ""


def _rf_trends_hint(target: dt.date) -> str:
    """Optional current-trend framing for RF (PD 2026-10-01). RF rides a trend ONLY when the
    footage already fits it — so this is a HINT, never a mandate. Empty when no live trends
    (the trend_feed cron keeps the table fresh; a stale/empty table → no hint, unchanged RF)."""
    try:
        from agents.writer import active_trends
        rows = active_trends(_db(), target)
    except Exception:
        rows = []
    items = "; ".join(str(r.get("title") or "") for r in (rows or [])[:5] if r.get("title"))
    if not items:
        return ""
    return ("\n\n## 오늘의 트렌드 (선택적 프레이밍)\n"
            f"지금 뜨는 것: {items}.\n"
            "이 중 하나가 **네가 고른 클립이 이미 보여주는 것과 맞으면** 그 앵글로 훅/제목/첫 캡션을 잡아 "
            "시의성을 한 끗 더해라. 맞는 게 없으면 무시 — footage에 없는 걸 지어내 트렌드를 억지로 붙이지 "
            "마라(그건 거짓이 된다). 트렌드는 선택이지 의무가 아니다.")


def _apply_rf_split_compose(concept: dict, progress_cb: ProgressCb = None) -> None:
    """Clean/validate split-screen cuts in an RF concept so the editing-variety capability
    actually renders (PD 2026-11-17). The Writer puts two clips in one frame by setting a cut's
    edit_effect=split_horizontal/vertical + secondary_asset_id (cameraman materializes these into
    the split prerender). Two safeties: (1) RF_SPLIT_COMPOSE=0 strips splits back to flat cuts
    (revert). (2) the paired 'secondary' clip must appear ONCE — if it ALSO stands alone as its
    own cut the viewer sees it twice, so drop that standalone; and a split cut whose
    secondary_asset_id is missing/self/invalid is downgraded to a normal effect so the render
    never half-applies a split with nothing to compare against."""
    cuts = concept.get("cuts") or []
    if not isinstance(cuts, list) or not cuts:
        return
    # N-pane (PD 2026-11-30): triptych/quad are splits too. startswith is the robust test.
    def _is_split_eff(c):
        return (c.get("edit_effect") or "").startswith("split_")
    if os.getenv("RF_SPLIT_COMPOSE", "1") == "0":
        for c in cuts:
            if isinstance(c, dict) and _is_split_eff(c):
                c["edit_effect"] = "static"
                c.pop("secondary_asset_id", None)
                c.pop("split_asset_ids", None)
        return
    standalone = {c.get("asset_id") for c in cuts
                  if isinstance(c, dict) and c.get("asset_id")}
    consumed: set = set()
    for c in cuts:
        if not isinstance(c, dict) or not _is_split_eff(c):
            continue
        sec = c.get("secondary_asset_id")
        if not sec or sec == c.get("asset_id"):
            c["edit_effect"] = "static"          # no valid pair → not a real split
            c.pop("secondary_asset_id", None)
            c.pop("split_asset_ids", None)
            continue
        # absorb every panel clip (secondary + the 3/4-pane extras) that also stands alone
        for _pa in [sec] + list(c.get("split_asset_ids") or []):
            if _pa and _pa != c.get("asset_id") and _pa in standalone:
                consumed.add(_pa)
    if consumed:
        concept["cuts"] = [c for c in cuts
                           if not (isinstance(c, dict)
                                   and c.get("asset_id") in consumed
                                   and not _is_split_eff(c))]
        if progress_cb:
            progress_cb(f":scissors: split 페어링 — 중복 standalone {len(consumed)}컷 흡수")


_RF_CAPTION_VOICES = ("따뜻한 공감 관찰", "1인칭 캐릭터 시트콤", "밈·드립")


def _rf_caption_voice(target: dt.date) -> str:
    """Which caption VOICE this episode writes in. PD 2026-11-17: captions must be fun in
    CONTENT (not styling — the handwriting burn is fine), and the three voices must ROTATE so
    the channel doesn't sound the same every day ("세 개가 돌아가면서 나와야"). Deterministic by
    date so it cycles; the voices themselves are defined in realfootage_concept.md. RF_CAPTION_
    VOICE overrides to pin one (testing)."""
    pin = os.getenv("RF_CAPTION_VOICE", "")
    if pin in _RF_CAPTION_VOICES:
        return pin
    return _RF_CAPTION_VOICES[target.toordinal() % len(_RF_CAPTION_VOICES)]


def _directive_wants_both_pets(directive: "str | None") -> bool:
    """True when the active showrunner/PD directive calls for a BOTH-PET episode —
    both pets named, or an explicit together/contrast/split cue.

    PD 2026-11-19 (B #1): a both-pet directive is unexecutable if the clip pool handed
    to the Writer has been stripped of both-pet footage (the cooldown + over-used-location
    cap removes the 'home' clips where both pets cluster), so the Writer drifts to a
    single-pet memory-lane and Giri rubber-stamps it. Detecting the intent here lets us
    guarantee a both-pet clip floor before the pool reaches the Writer.
    """
    d = (directive or "").lower()
    if not d:
        return False
    has_leo = ("레오" in d) or ("leo" in d)
    has_ry = ("랴니" in d) or ("ryani" in d) or ("라니" in d)
    if has_leo and has_ry:
        return True
    cues = ("둘 다", "두 펫", "두 마리", "두 캐릭터", "both", "split", "함께")
    return any(c in d for c in cues)


def _v_shows_both(v: dict) -> bool:
    """Whether a pool clip genuinely shows BOTH pets. Prefers the time-grounded `sub`
    (which drops a pet that didn't exist yet at capture, e.g. Leo in a 2015 clip
    mis-tagged 'leo,ryani') over the raw `both` flag so the both-pet floor can't be
    filled by archive clips that only show one pet."""
    sub = (v.get("sub") or "").lower()
    if sub:
        return ("leo" in sub) and (("ryani" in sub) or ("라니" in sub))
    return bool(v.get("both"))


def _prepend_cut_ko(cut: dict, prefix: str) -> bool:
    """Prepend a short KO marker to a cut's FIRST caption (captions/scenes array ko, or flat ko).
    No-op (returns True) if the marker's lead word is already present. Returns False if the cut
    has no caption field to mark."""
    prefix = (prefix or "").strip()
    if not prefix:
        return False
    _lead = prefix.split()[0].rstrip(",")
    for key in ("captions", "scenes"):
        arr = cut.get(key)
        if isinstance(arr, list) and arr and isinstance(arr[0], dict):
            ko = str(arr[0].get("ko") or "")
            if _lead and _lead in ko:
                return True
            arr[0]["ko"] = f"{prefix} {ko}".strip()
            return True
    if cut.get("ko") is not None:
        ko = str(cut.get("ko") or "")
        if _lead and _lead in ko:
            return True
        cut["ko"] = f"{prefix} {ko}".strip()
        return True
    return False


def _autolabel_era_mix(concept: dict, db_path) -> bool:
    """Deterministically turn an un-narrated era-mix into a LABELED memory-lane: prepend a time
    marker to the OLDEST cut's first caption ('아기 레오 시절,' when the oldest is a Leo kitten clip,
    else 'N개월 전,' / 'N년 반 전,' from canon.human_elapsed_phrase — guaranteed to carry a temporal
    token) and '지금은' to the NEWEST. PD 2026-11-23: Leo (born 2025-09) grew fast, so his fresh
    both-pet footage spans baby→grown — a both-pet episode is ALMOST ALWAYS an era-mix, and the
    Writer can't reliably self-label it, so the era structure gate ground forever. Enforce the
    label deterministically (no LLM reliance) → captions_narrate_era passes, the episode reads as
    an honest '그때 vs 지금' instead of fusing two ages into one moment. Mutates the concept in place;
    returns True if a marker was added."""
    import sqlite3 as _sql
    from agents import canon as _c
    cuts = concept.get("cuts") or []
    dated: list = []
    try:
        con = _sql.connect(str(db_path))
        try:
            for i, cut in enumerate(cuts):
                aid = cut.get("asset_id") or cut.get("secondary_asset_id")
                if not aid:
                    continue
                r = con.execute("SELECT captured_iso FROM assets WHERE asset_id=?", (aid,)).fetchone()
                if r and r[0]:
                    try:
                        dated.append((i, dt.date.fromisoformat(str(r[0])[:10])))
                    except ValueError:
                        pass
        finally:
            if os.getenv("PRODUCER_DB_REUSE", "1") == "0":
                con.close()   # thread-local shared conn: keep open across propose (reuse mode)
    except Exception:
        return False
    if len(dated) < 2:
        return False
    dated.sort(key=lambda x: x[1])
    _oi, _od = dated[0]
    _ni, _nd = dated[-1]
    if _oi == _ni:
        return False
    _leo_born = dt.date(2025, 9, 25)
    _age = (_od - _leo_born).days
    if 0 <= _age < 183:
        _mark = "아기 레오 시절,"                       # a Leo-kitten clip reads best this way
    else:
        _mark = f"{_c.human_elapsed_phrase((dt.date.today() - _od).days)},"
    _added = _prepend_cut_ko(cuts[_oi], _mark)
    _prepend_cut_ko(cuts[_ni], "지금은")
    return _added


def _propose_realfootage_singlepass(target: dt.date, context: dict,
                                     progress_cb: ProgressCb = None,
                                     prior_feedback: str = "") -> list[dict]:
    """PD 2026-06-04: dedicated lean real_footage storyteller. ONE LLM call
    that reads the clip ground truth and writes a flowing narrative grounded
    in what the clips actually show (쿠들습격 style, but honest).

    PD 2026-06-06: `prior_feedback` carries the Giri review's findings from a
    failed attempt so this re-proposal fixes them (the Giri-driven retry loop).
    """
    # PD 2026-12-21: HARD daily ceiling on this (expensive, ~176k-tok) RF propose — the
    # MASTER cost clamp. The per-slot caps (GIRI/editor/reroll) bound ONE slot, but
    # rounds×rerolls×slots is what multiplied into the overnight auto-recharge runaway. Count
    # today's propose calls in the shared ledger (survives the self-heal subprocess boundary)
    # and STOP once the ceiling is hit — leave the slot EMPTY rather than grind (빈 슬롯 < grind,
    # the established principle). This bounds total propose regardless of how rounds/rerolls
    # multiply. RF_PROPOSE_DAILY_MAX=0 disables.
    try:
        _dmax = int(os.getenv("RF_PROPOSE_DAILY_MAX", "16"))
        if _dmax > 0:
            import sqlite3 as _sq
            from agents import api_ledger as _led
            _lc = _sq.connect(str(_led.DB_PATH), timeout=10)
            try:
                _today_n = _lc.execute(
                    "SELECT COUNT(*) FROM api_calls WHERE stage=? AND "
                    "substr(datetime(ts,'+9 hours'),1,10)=substr(datetime('now','+9 hours'),1,10)",
                    ("producer._propose_realfootage_singlepass",)).fetchone()[0]
            finally:
                _lc.close()
            if _today_n >= _dmax:
                log.warning("RF propose daily ceiling hit (%d ≥ %d) — leaving slot empty "
                            "(빈슬롯<grind)", _today_n, _dmax)
                if progress_cb:
                    progress_cb(f":octagonal_sign: RF propose 하루 천장 {_dmax}콜 도달 — "
                                f"이 슬롯 비움(grind 방지)")
                return []
    except Exception as _e:  # noqa: BLE001
        log.warning("RF propose daily-ceiling check skipped: %s", _e)
    # PD 2026-06-13 (#1): one-take is ONE editing OPTION, not the RF default. The
    # decision is made by the AGENT (_should_onetake) reading the clips' content + the
    # editing JUDGMENT guide — NOT a random/деterministic coin flip ("자꾸 원테이크").
    # one-take is chosen only when a single clip's continuous moment is itself the
    # story; most episodes go to the normal montage writer below. RF_FORCE_ONETAKE=1
    # forces it (testing); =never disables.
    _ot_mode = os.getenv("RF_FORCE_ONETAKE", "auto")
    # PD 2026-12-21: memoize the one-take decision per slot (like arc.next_directive). This
    # function is re-entered on every re-proposal, and `_should_onetake` is an OpenAI call —
    # so it re-ran once PER ATTEMPT (ledger: ~1:1 with propose, 111 calls this week), the same
    # per-attempt leak the directive had. The decision (does a single clip's continuous moment
    # make the story) depends only on target+context, which don't change across a slot's
    # re-proposals → compute once, reuse. context is the same object across the recursion.
    if _ot_mode == "1":
        _ot_decision = {"one_take": True, "clip_id": None}
    elif _ot_mode == "never":
        _ot_decision = {"one_take": False}
    else:
        _ot_decision = context.get("_ot_decision_cached")
        if _ot_decision is None:
            _ot_decision = _should_onetake(target, context)
            context["_ot_decision_cached"] = _ot_decision
    if _ot_decision.get("one_take"):
        _longs = _rf_long_candidates(context)
        if _longs:
            # Route to the agent-chosen clip (fallback: longest available).
            _pick = next((c for c in _longs
                          if c.get("id") == _ot_decision.get("clip_id")), _longs[0])
            # PD 2026-06-12: on a long-clip day, pick a single-clip editing option —
            # one-take (one continuous segment) OR intra-clip montage (several segments
            # from the same clip). Deterministic ~50/50; if the preferred one yields
            # nothing (e.g. intra-clip found <2 segments) fall back to the other, then
            # to the normal montage writer below.
            import hashlib as _hl
            # PD 2026-06-12: intra-clip montage slices ONE clip into several
            # segment-cuts (all same asset_id) — on a near-static clip (e.g. a cafe
            # table shot) that reads as "동일 구간 무한 반복". PD: "반복으로 동영상을 짜르는게
            # 문제". DISABLE it by default; only one-take (ONE continuous segment, not
            # repeated) remains as the occasional single-clip option. Re-enable with
            # RF_INTRACLIP=1.
            _intra_on = os.getenv("RF_INTRACLIP", "0") == "1"
            _prefer_intra = (int(_hl.sha1(f"intra|{target.isoformat()}".encode())
                                 .hexdigest(), 16) % 2 == 0)
            if not _intra_on:
                _order = [_propose_realfootage_onetake]
            elif _prefer_intra:
                _order = [_propose_realfootage_intraclip, _propose_realfootage_onetake]
            else:
                _order = [_propose_realfootage_onetake, _propose_realfootage_intraclip]
            for _fn in _order:
                try:
                    res = _fn(target, context, _pick, progress_cb, prior_feedback)
                    if res:
                        return res
                except Exception as e:
                    log.warning("long-clip path %s failed: %s", _fn.__name__, e)
    if progress_cb:
        msg = ":pencil: real_footage 단일-패스 스토리텔러 (grounded flowing)"
        if prior_feedback:
            # Name the REAL reason for the rewrite. prior_feedback carries one of these
            # internal-validator sentinels (material length / segment-dup / structure /
            # reuse) OR, from the outer Giri retry loop, raw Giri findings (no sentinel).
            # Labeling everything "기리 피드백" hid thin-pool material churn as a Giri
            # problem and sent debugging down the wrong path (2026-11-09). Be truthful.
            _reasons = {
                "[재료검증]": "재료 부족(실현 길이)",
                "[구간중복]": "구간중복(이미 쓴 구간)",
                "[구조검증]": "구조검증",
                "[재탕검증]": "재탕(최근 회차와 겹침)",
            }
            _hit = [v for k, v in _reasons.items() if k in prior_feedback]
            _why = " · ".join(_hit) if _hit else "기리 피드백"
            msg += f" — {_why} 반영 재작성"
        progress_cb(msg)
    system = _pl.load(REALFOOTAGE_SINGLEPASS_PROMPT) + _editing_direction_block()
    # The static TEMPLATE head (prompt + editing rules, ~22k tok) is byte-identical across
    # EVERY propose call — every slot, every retry, every day. Hand it to call_text_cached as
    # its own cache breakpoint so it is cache-READ batch-wide, even when the per-slot pool
    # appended below forces a fresh write (PD 2026-12-20: fixes the ~0% cache hit-ratio). Keep
    # this capture BEFORE any per-day / per-slot system += (trends/exclude/voice) so the prefix
    # stays truly common across slots.
    _cache_prefix = system
    # PD 2026-10-01: let RF ride a CURRENT trend too (not just AV) — but ONLY when the real
    # footage already fits it; never force a trend the clips don't show. Optional framing hint.
    try:
        system += _rf_trends_hint(target)
    except Exception as _te:
        log.debug("rf trends hint skipped: %s", _te)
    # PD 2026-10-29: RF was repeating its FRAMING across days/batches ("랴니 나간 사이
    # 레오가 ~" shipped twice on 10/30, Leo-centric every slot = "항상 똑같은 이야기"). RF
    # had only CLIP-level dedup — two episodes with different clips but the same story/frame
    # passed. AV already diverges via these two blocks; RF never got them. Inject BOTH so the
    # RF proposer must pick a distinct premise/frame from recent concepts AND rotate a format
    # that's been overused (e.g. "펫A 없는 사이 펫B가 ~"). Advisory steering at the generator;
    # exclude_concepts is seeded from the last 80 cards (launch.py), so this spans days/batches.
    try:
        from agents import concept_brainstorm as _cb
        system += _cb._exclude_block(context) + _cb._overused_format_block()
    except Exception as _xe:
        log.debug("rf concept-dedup/format block skipped: %s", _xe)
    # PD 2026-11-17: assign THIS episode's caption VOICE (rotates daily). The three voices are
    # defined in the prompt; here we tell the Writer which one to write in, so captions stay
    # fun-in-CONTENT and vary across days instead of flattening to description ("그루밍 삼매경").
    try:
        _voice = _rf_caption_voice(target)
        system += (f"\n\n## ★이번 회차 캡션 보이스 = 「{_voice}」\n"
                   f"모든 캡션을 이 보이스로 써라(프롬프트의 '캡션 보이스 로테이션' 정의 참조). 핵심은 글씨가 아니라 "
                   f"말의 '내용'을 재밌게 — 설명조('…삼매경', '…하고 있어요')에 머물지 말고 이 보이스의 위트/캐릭터/"
                   f"공감 한 방을 넣어라. 단 footage에 실제로 있는 것만, 도사체·억지 영리함·페르소나 라벨 남발은 금지.")
        if progress_cb:
            progress_cb(f":speech_balloon: 캡션 보이스: {_voice}")
    except Exception as _ve:
        log.debug("caption voice inject skipped: %s", _ve)
    # Feed both videos (Tier 1) and photos (Tier 2). PD 2026-06-06: photos are
    # NOT dropped anymore — every photo cut is animated via Seedance photo_i2v
    # so the writer can use a photo for the payoff/closer and still get motion.
    # The writer must mark photo cuts with source_hint="photo_i2v" + a
    # motion_prompt grounded in the photo.
    # PD 2026-06-06: exclude clips used in the last N real_footage episodes so
    # the same footage isn't reused back-to-back (4-episode cooldown).
    # PD 2026-06-13: drop PD-marked channel branding assets (bumper/promo) from the pool.
    _branding = _branding_asset_ids(_db())
    # PD 2026-07-23: also drop sub-second burst fragments so a Live-Photo capture can't
    # become an RF cut / sole material (the 07-25 0.7s-clip → gutted-slot root).
    _tiny = _tiny_clip_ids(_db(), float(os.getenv("RF_MIN_CLIP_SECONDS", "1.5")))
    avail_videos = _drop_tiny_clips(
        _drop_branding(context.get("available_videos", []), _branding), _tiny)
    # PD 2026-06-11: MERGE old/archive footage into the main candidate pool. It used
    # to be a separate "memory-lane only" field, so RF kept re-using the same recent
    # ~28 clips (med_2026_05_25_144138 appeared in ALL 4 last episodes = "재탕") and
    # NEVER touched the years of older footage (2015/16 baby Ryani etc. — perfect for
    # the Ryani-intro). Merging gives a much bigger pool, so the cooldown can exclude
    # reused clips without starving (no more "relax → reuse"), and old footage becomes
    # a first-class pick. years_ago is already stamped for time-grounded captions.
    _arch = _drop_tiny_clips(_drop_branding(context.get("archive_videos", []), _branding), _tiny)
    # PD 2026-08-11 ROOT FIX (broad — the multi-clip counterpart to _rf_long_candidates' one-take
    # exclusion): a has_human clip whose face survives the crop is DROPPED whole by the render-time
    # face gate (cameraman.py:_rf_face_gate). When a directive steers the writer to human-heavy
    # footage (a 산책/나들이 concept off owner-filmed clips), EVERY cut face-leaks → the episode guts
    # to empty, and the self-heal reroll can't escape it because the directive keeps re-selecting the
    # same human clips (8/13 08:00 burned all 6 rounds this way). So drop human clips from the pool
    # the writer builds from. The RF pool is ~76% human-free, so this almost never starves; a fallback
    # keeps human clips ONLY if excluding them would leave too few to build an episode — RF is
    # pet-observation and almost never NEEDS the owner in frame (owner interaction is the AV lane).
    # The existing _lead_with_underused soft-demotion couldn't stop this: a walk directive overrides
    # a sort order. RF_EXCLUDE_HUMAN=0 reverts; RF_CLEAN_POOL_MIN tunes the fallback floor.
    if os.getenv("RF_EXCLUDE_HUMAN", "1") != "0":
        _cav = [v for v in avail_videos if not v.get("has_human")]
        _car = [v for v in _arch if not v.get("has_human")]
        if len(_cav) + len(_car) >= int(os.getenv("RF_CLEAN_POOL_MIN", "8")):
            avail_videos, _arch = _cav, _car
    _seen = {v.get("id") for v in avail_videos if v.get("id")}
    avail_videos = avail_videos + [v for v in _arch if v.get("id") and v.get("id") not in _seen]
    # HARD neighbor-dedup (PD 2026-08-23): never reuse a clip a NEIGHBORING scheduled RF
    # episode already uses. The soft cooldown below RELAXES wholesale under a thin fresh
    # pool, which is exactly how yesterday's 12:30 clip reappeared as today's 08:00. This
    # set is tiny, so it can't starve the writer; apply it only if it leaves ≥1 clip.
    _neighbor_excl: set[str] = set()
    try:
        _neighbor_excl = _scheduled_window_rf_assets(_db(), target)
    except Exception as _e:
        log.warning("neighbor-dedup lookup failed: %s", _e)
    if _neighbor_excl:
        _hardkept = [v for v in avail_videos
                     if (v.get("id") or v.get("asset_id")) not in _neighbor_excl]
        if _hardkept:
            if len(_hardkept) < len(avail_videos) and progress_cb:
                progress_cb(f":no_entry: 이웃 예약편 클립 {len(avail_videos) - len(_hardkept)}개 "
                            f"하드 제외(중복 방지)")
            avail_videos = _hardkept
    cooldown: set[str] = set()
    _cool_sessions: set[str] = set()
    _visual_cool: set[str] = set()
    _pool_exhausted = False  # set when the cooldown safety-floor relax fires (genuine starvation)
    try:
        _con = _db()
        cooldown = _recently_used_rf_assets(_con)
        # PD 2026-06-22: cool the PRIMARY outing of past episodes (>=2 cuts), not every
        # touched session — re-run prevention without 6/17 over-coarseness.
        _cool_sessions = _recently_used_rf_primary_sessions(_con)
        # PD 2026-06-25: VISUAL cooldown — cool any clip in ANY pool (videos+archive+
        # photos) that LOOKS like recently-shipped footage, so a fresh-id / different-day
        # near-dup ("쿨타임 지난 영상 자꾸 비슷하게") can't slip past the id+session keys.
        # Computed once over the union of every pool the Writer can pick from.
        if RF_VISUAL_COOLDOWN:
            _recent_vph = _recently_used_rf_vphashes(_con)
            _vis_pool_ids: set[str] = set()
            for _src in (avail_videos, context.get("archive_videos", []),
                         context.get("available_photos", []),
                         context.get("archive_photos", [])):
                for _v in (_src or []):
                    _id = _v.get("id") or _v.get("asset_id")
                    if _id:
                        _vis_pool_ids.add(_id)
            _visual_cool = _rf_visual_cooldown_ids(_con, _vis_pool_ids, _recent_vph)
        before = len(avail_videos)
        # PD 2026-11-19: the VISUAL cooldown must NOT drop NEVER-USED clips. A clip we've never
        # aired is fresh content to viewers even if it LOOKS like something we aired; dropping all
        # its look-alikes (measured: 72 in one slot) starved the fresh pool to 0 and forced the
        # pre-Leo 2016 archive fallback while 100+ fresh never-used clips (incl. recent Leo) sat
        # look-alike-blocked. So the visual gate applies only to clips we've actually USED (avoid
        # re-airing a near-dup of aired footage); never-used clips pass it (id/session cooldown
        # still apply = none, since they're never-used). RF_VISUAL_COOLDOWN_NEVERUSED_EXEMPT=0 reverts.
        _vu_exempt = os.getenv("RF_VISUAL_COOLDOWN_NEVERUSED_EXEMPT", "1") != "0"

        # PD 2026-11-23: TRIM-LEVEL file cooldown. The all-time FILE cooldown above burns a clip
        # WHOLE once any window aired — but a long clip's UNUSED windows are still fresh, and the
        # reviewer is ALREADY segment-aware (a non-overlapping reuse is NOT a violation,
        # reviewer._clip_reuse_gate), so selection over-excluded vs the reviewer. Don't flag a whole
        # file as used — keep an aired clip if it still has a FREE (non-overlapping) window ≥ min;
        # the Writer is handed its used windows (recently_used_segments) and picks a fresh one.
        # "used" = UPLOADED windows only (reconcile to YouTube reality, not failed attempts — the
        # days=0 path filters uploaded=1). Only the FILE cooldown is overridden; the outing-session
        # and visual cooldowns (separate axes) still hold. RF_TRIM_LEVEL_COOLDOWN=0 → whole-file.
        _trim_cool = os.getenv("RF_TRIM_LEVEL_COOLDOWN", "1") != "0"
        _cool_min_win = float(os.getenv("RF_REUSE_MIN_WINDOW", "6"))
        _cool_segs: dict = {}
        if _trim_cool:
            try:
                _cool_segs = _recently_used_rf_segments(_con, n=100000, days=0)
            except Exception as _e:  # noqa: BLE001
                log.warning("trim-level cooldown segs failed: %s", _e)
                _trim_cool = False

        def _has_free_window(v):
            try:
                _d = float(v.get("dur") or 0)
            except (TypeError, ValueError):
                _d = 0.0
            if _d < _cool_min_win:
                return False  # too short / unknown dur → can't carve a guaranteed-fresh window
            _wins = _cool_segs.get(v.get("id") or v.get("asset_id")) or []
            return _free_trim_start(_d, _wins, _cool_min_win, seed=target.toordinal()) is not None

        def _pool_cooled(v):
            _id = v.get("id") or v.get("asset_id")
            if _vu_exempt and _id not in cooldown and _id not in _cool_sessions:
                return False  # never-used → exempt from the visual-lookalike gate
            if not _rf_is_cooled(v, cooldown, _cool_sessions, _visual_cool):
                return False
            # aired FILE with a free window → re-airable (trim-level), UNLESS also visual- or
            # outing-session-cooled (those axes aren't relaxed by trim-level).
            if _trim_cool and _has_free_window(v):
                _vis = bool(_visual_cool) and _id in _visual_cool
                _sess = _rf_is_cooled(v, set(), _cool_sessions, None)  # True iff session-cooled
                if not _vis and not _sess:
                    return False
            return True
        filtered = [v for v in avail_videos if not _pool_cooled(v)]
        # PD 2026-09-11: recency-aware relax (the "쿨다운 얇으면 자동완화"). The all-time
        # cooldown (RF_USED_CLIP_ALLTIME) excludes recently-USED clips — which are exactly the
        # FRESHEST ones (just shipped). The pool overall stays large (archive is years deep), so
        # the wholesale >=6 relax below never fires; yet the FRESH window the writer is TOLD to
        # prefer ("available_videos는 신선한 클립부터") quietly collapses. A fresh/home directive
        # then can't cast enough recent clips → "footage insufficient" → re-propose hang (the
        # 09-13 empty-slot root, surfaced once the asset_id writeback [db71e3d] correctly
        # populated the exact-id cooldown). Fix: keep the all-time exclusion for OLD footage, but
        # if too few fresh clips survive the cooldown, re-admit the cooled FRESH ones only — so
        # the fresh window is replenished without reopening the whole archive to reuse.
        _fresh_days = int(os.getenv("RF_FRESH_RELAX_DAYS", "75"))
        _fresh_min = int(os.getenv("RF_FRESH_RELAX_MIN", "8"))

        def _is_fresh(_v: dict) -> bool:
            try:
                return (target - dt.date.fromisoformat((_v.get("date") or "")[:10])).days <= _fresh_days
            except Exception:
                return False
        _fresh_surviving = [v for v in filtered if _is_fresh(v)]
        if len(_fresh_surviving) < _fresh_min:
            # PD 2026-11-19: when FRESH is exhausted, go to the PAST — do NOT re-surface
            # recently-USED clips. The old re-admit pulled cooled (recently-shipped) FRESH clips
            # back to the head of the fresh-first pool, so the Writer anchored on them and the
            # macro-reviewer rejected the episode as same-footage reuse (repeat_ratio 0.5–1.0) —
            # 8 retry rounds, then timeout → EMPTY slot. The channel has a deep archive of OLD
            # UNUSED clips, ALREADY in `filtered` (not cooled, repeat_ratio 0 → reviewer passes).
            # So prefer fresh, then degrade to old-unused; re-admit recently-used clips ONLY as a
            # last resort, when even the archive can't fill an episode. RF_STALE_FALLBACK=0 restores
            # the old "re-admit recent" behavior.
            _stale_unused = len(filtered) - len(_fresh_surviving)  # old + not cooled, already kept
            if os.getenv("RF_STALE_FALLBACK", "1") != "0" and len(filtered) >= 6:
                if progress_cb:
                    progress_cb(f":hourglass_flowing_sand: 신선 클립 소진({len(_fresh_surviving)}<"
                                f"{_fresh_min}) → 과거 미사용 클립 {_stale_unused}개로 폴백 "
                                f"(최근 사용분 재사용 안 함 — 중복 반려·빈 슬롯 회피)")
            else:
                _readmit = [v for v in avail_videos
                            if _is_fresh(v)
                            and _rf_is_cooled(v, cooldown, _cool_sessions, _visual_cool)]
                if _readmit:
                    filtered = filtered + _readmit  # last resort: recent reuse beats an empty slot
                    if progress_cb:
                        progress_cb(f":ocean: 신선·아카이브 모두 부족({len(filtered)}) — 최근 "
                                    f"{_fresh_days}일 사용클립 {len(_readmit)}개 재-admit(최후수단)")
        # Safety: don't starve the writer. If the cooldown leaves too few clips
        # for a full episode, relax it (still prefer fresh, but allow reuse).
        if len(filtered) >= 6:
            avail_videos = filtered
            if (cooldown or _visual_cool) and progress_cb:
                _vmsg = f" + 비슷한 룩 {len(_visual_cool)}개" if _visual_cool else ""
                _cool_lbl = ("이미 쓴" if os.getenv("RF_USED_CLIP_ALLTIME", "1") == "1"
                             else f"최근 {RF_CLIP_COOLDOWN_EPISODES}편 사용")
                progress_cb(f":snowflake: {_cool_lbl} 클립 "
                            f"{before - len(filtered)}개 제외 (쿨다운{_vmsg})")
        else:
            _pool_exhausted = True
            log.warning("cooldown left only %d clips (<6) — relaxing", len(filtered))
            if progress_cb:
                progress_cb(f":warning: 쿨다운 후 클립 부족({len(filtered)}개) — 완화 적용")
    except Exception as e:
        log.warning("cooldown filter failed: %s", e)
    # PD 2026-09-04 / 2026-12-05: NON-relaxable reuse floor, now SEGMENT-granular. The soft
    # cooldown above relaxes when the pool is thin and can re-admit a clip LIVE in a published
    # episode — which the reviewer's _clip_reuse_gate then caps at ≤5 (수정 필요). Selection and
    # the reviewer must agree, so the exact reused TRIM is excluded here, never relaxed. PD's
    # granularity rule ("3일 동안 그 동영상 내 사용된 트림만 제외"): block only the used window of the
    # SAME clip within RF_SEGMENT_COOLDOWN_DAYS — NOT the whole clip, NOT the whole 나들이(outing),
    # NOT 21 days. The old whole-clip/outing floor over-shrank the pool below the writer's floor
    # (the nightly "40개 하드 제외 → <6 relaxing → re-propose grind" that burned the Opus stack).
    # PD 2026-12-02: snapshot the pool BEFORE the same-outing + batch-dup exclusions, so the
    # both-pet floor log can report the TRUE pre-exclusion both-pet count — a bare "both-pet 2개"
    # read as fresh-EXHAUSTION and sent self-heal into a reject→re-propose grind, when the real
    # cause is the exclusions whole-blocking clips that still have UNUSED segments (the segment
    # fix is RF_SEGMENT_RESCUE, now on). Honest logging kills the stale-log misdiagnosis.
    _avail_preexcl = list(avail_videos)
    try:
        # PD 2026-12-05: reuse-exclusion is SEGMENT-ONLY within a short window — "3일 동안 그
        # 동영상 내 사용된 트림만 제외". For RF_SEGMENT_COOLDOWN_DAYS (default 3) after an episode
        # goes live, block ONLY the exact trim window of the SAME clip it used; the clip's UNUSED
        # footage AND different clips of the same day (outing-mates) stay fully available, and
        # after the window nothing is blocked. The old 21-day WHOLE-clip + "같은 나들이"(outing)
        # expansion over-shrank the pool below the writer's floor — the "(+같은 나들이) N개 하드
        # 제외" → batch-dedup "<6 relaxing" → reject/re-propose grind that burned the Opus propose
        # stack nightly (202 propose calls / night). Kill: RF_SEGMENT_RESCUE=0 restores the legacy
        # 21-day whole-clip/outing exclusion.
        if os.getenv("RF_SEGMENT_RESCUE", "1") == "1":
            _seg_days = int(os.getenv("RF_SEGMENT_COOLDOWN_DAYS",
                                      os.getenv("RF_SEGMENT_RESCUE_MIN_AGE_DAYS", "3")))
            _live_seg = _live_published_rf_segments(_db(), days=_seg_days)
            if _live_seg:
                _bk = len(avail_videos)
                _excluded = 0
                _kept2 = []
                for v in avail_videos:
                    _vid = v.get("id") or v.get("asset_id")
                    _w = _live_seg.get(_vid)
                    if not _w:
                        _kept2.append(v)      # never aired in-window (or >window ago) → free
                        continue
                    _vdur = v.get("dur") or 0
                    if (_vdur and _free_trim_start(
                            float(_vdur), list(_w), min(float(_vdur), 6.0)) is not None):
                        v["used_segments"] = [[round(s, 1), round(e, 1)] for (s, e) in _w]
                        _kept2.append(v)      # SAME clip, reuse an UNUSED window (trim auto-shifts)
                    else:
                        _excluded += 1        # whole clip used up in-window → block
                avail_videos = _kept2
                if _excluded and progress_cb:
                    progress_cb(f":lock: 최근 {_seg_days}일 내 쓴 트림만 제외 — 소진된 클립 "
                                f"{_excluded}개 (안 쓴 구간·다른 날 클립은 유지)")
        else:
            _live_kill = _live_published_rf_assets(_db())
            if _live_kill:
                _bk = len(avail_videos)
                avail_videos = [v for v in avail_videos
                                if (v.get("id") or v.get("asset_id")) not in _live_kill]
                if len(avail_videos) < _bk and progress_cb:
                    progress_cb(f":lock: 최근 공개본(+같은 나들이) 클립 {_bk - len(avail_videos)}개 "
                                f"하드 제외 (legacy whole-clip/outing)")
    except Exception as _e:
        log.warning("live-published segment exclude skipped: %s", _e)
    # PD 2026-06-10: exclude clips already used by an EARLIER slot in THIS batch so
    # two same-day RF episodes don't come out near-identical (6/11 bug: both RF used
    # the exact same 7 photos). Best-effort — relax if it would starve the writer.
    # neighbor-dedup (above) also covers the photo/archive pools so a neighbor's clip
    # can't re-enter through a non-video candidate list.
    _excl = _expand_to_outings(_db(), set(context.get("exclude_asset_ids") or []) | _neighbor_excl)
    if _excl:
        _kept = [v for v in avail_videos
                 if v.get("id") not in _excl and v.get("asset_id") not in _excl]
        if len(_kept) >= 6:
            if len(_kept) < len(avail_videos) and progress_cb:
                progress_cb(f":twisted_rightwards_arrows: 배치 내 중복 회피 — 이미 쓴 클립 "
                            f"{len(avail_videos) - len(_kept)}개 제외")
            avail_videos = _kept
        else:
            log.warning("batch-dedup left only %d clips (<6) — relaxing", len(_kept))
    # PD 2026-06-11: merge OLD photos into the photo pool too (2500+ photos exist;
    # the recent ~50 + year-stratified old ones), and pass MANY more to the writer
    # (was [:10]) so RF actually has a big diverse library (video+photo, all years)
    # instead of re-using the same recent handful.
    _photos = _drop_branding(list(context.get("available_photos", [])), _branding)
    _pseen = {p.get("id") for p in _photos if p.get("id")}
    _photos += [p for p in _drop_branding(context.get("archive_photos", []), _branding)
                if p.get("id") and p.get("id") not in _pseen]
    # PD 2026-11-10: pull STORY-RELEVANT photos (location/time/subject) for THIS episode via the
    # embedding RAG and place them FIRST — the diversity sample is concept-blind, so without this
    # the Writer wove the same recent photos regardless of the day's theme. Query = the directive
    # the Writer is actually writing to (arc/PD concept + recent theme). Kill-switch RF_PHOTO_RAG=0.
    if os.getenv("RF_PHOTO_RAG", "1") == "1":
        # arc_directive already folds in the PD /concept (highest-priority directive).
        _rag_q = "\n".join(s for s in [
            str(context.get("arc_directive") or ""),
            " ".join(str(t.get("theme") or "") for t in (context.get("recent_themes_7d") or [])[:2]),
        ] if s.strip())
        try:
            _rag_ph = _rf_concept_photos(_db(), _rag_q, k=int(os.getenv("RF_PHOTO_RAG_K", "40")))
        except Exception as _e:
            log.warning("RF concept-photo RAG merge skipped (%s)", _e); _rag_ph = []
        _rag_ph = _drop_branding(_rag_ph, _branding)
        _new = [p for p in _rag_ph if p.get("id") and p.get("id") not in _pseen]
        if _new:
            # story-matching photos LEAD the pool (Writer anchors on the list head); mark the
            # existing diversity/archive photos as the tail fallback.
            _photos = _new + _photos
            if progress_cb:
                progress_cb(f":frame_with_picture: 이야기 맞춤 사진 {len(_new)}장 RAG 검색 (장소/시간/주제 매칭)")
    # PD 2026-06-11: the exclude (batch-dedup) MUST also cover the PHOTO pool and
    # the separately-passed archive_videos field — the 6/12 RF 18:00 reused two
    # RF 08:00 clips because they re-entered as photo / raw-archive candidates that
    # the video-only filter above never touched (재탕 누수). Apply _excl to every
    # pool the writer can pick from, but never starve it (keep ≥6).
    # PD 2026-06-16: the recent-episode cooldown (whole-clip) must cover EVERY pool the
    # Writer can pick from — not just available_videos. It was applied to avail_videos
    # alone, so a cooled clip that ALSO lives in the archive/photo pool re-entered through
    # archive_videos, and the next episode reused water_peppy's exact 2018 water clip
    # (near-dup, caught only by the reviewer). Mirror the _excl treatment for cooldown:
    # exclude both from photos AND archive_videos. (Same leak class as the 6/12 _excl fix
    # — _excl got extended to every pool then, cooldown did not.)
    # PD 2026-06-16: cooldown is SESSION-aware (same-day outing), so apply it via
    # _rf_is_cooled to every pool; _excl (batch-dedup) stays exact-id.
    def _pool_excluded(v):
        if v.get("id") in _excl or v.get("asset_id") in _excl:
            return True
        return _rf_is_cooled(v, cooldown, _cool_sessions, _visual_cool)
    if _excl or cooldown or _visual_cool:
        _pk = [p for p in _photos if not _pool_excluded(p)]
        # keep ≥6 vs the BATCH-dedup floor only; cooled photos may shrink below that
        # (they're supplementary) but never empty the pool entirely.
        if len(_pk) >= 6 or (_pk and not _excl):
            _photos = _pk
    _arch_field = [v for v in context.get("archive_videos", [])
                   if not _pool_excluded(v)]
    # PD 2026-06-11: RF default = long-original ONE-TAKE. The writer kept ignoring
    # the prompt rule and montaging 6-9s trims even when 38s/75s clips sat in the
    # pool — a "label not rule" miss. So PRE-COMPUTE the long candidates and inject
    # them explicitly + sorted (longest first) so they can't be missed; the prompt
    # treats a non-empty list as a near-mandate to build a 1-2 cut one-take.
    # PD 2026-06-13 (writer-side): the diverse pool (A) only helps if the Writer USES
    # it — and the Writer anchors on whatever leads the list, which was the biggest
    # (home/resting) stratum. REORDER so UNDER-represented footage leads, and hand the
    # Writer an explicit avoid-list of over-shot (location, activity) setups. Together
    # these stop the "집-휴식으로 회귀" churn at the source instead of via reviewer reject.
    # PD 2026-11-19 (B #1): fetch the showrunner/PD directive ONCE here — it drives the
    # both-pet clip floor below AND the prompt injection further down. next_directive() is
    # the showrunner LLM, so it must not be called twice (cost + non-determinism).
    # Memoize per-slot into context: this function is RE-ENTERED on every re-proposal
    # (the retread/structure/etc. gates recurse), and next_directive() is the showrunner
    # LLM — so without this it ran once PER ATTEMPT (ledger 2026-12-21: 42 OpenAI
    # arc.next_directive calls ≈ 42 propose attempts = $8/day, grind-multiplied), exactly
    # the "cost + non-determinism" the note above warns of. The directive is the high-level
    # steer for THIS slot; a gate rejecting a retread doesn't change it, so one stable fetch
    # per slot is correct AND removes a churn source (a re-fetched directive could drift and
    # send the Writer chasing a moving target). context is the same object across the
    # recursion, so this reuses across attempts; each slot has its own context.
    _rf_directive = context.get("_rf_directive_cached")
    if _rf_directive is None:
        _rf_directive = ""
        try:
            from agents import arc as _arc_bp
            _rf_directive = _arc_bp.next_directive(
                _db(), today=target.isoformat(), render_style="real_footage") or ""
        except Exception as _e:  # noqa: BLE001
            log.warning("early arc directive fetch failed: %s", _e)
        context["_rf_directive_cached"] = _rf_directive
    _want_both = _directive_wants_both_pets(_rf_directive)
    try:
        _la_freq, _la_over, _loc_over, _act_over = _recent_la_usage(_db())
        # PD 2026-06-17 (outing-unit freshness): protect clips that form a RICH coherent
        # outing (same day+place, already past cooldown = never shipped as an event) from the
        # over-used-location demotion/cap. Variety comes from picking a DIFFERENT outing each
        # episode, not from banning a location — so a never-shipped 11-clip home day must stay
        # intact & near the top even though "home" is over-represented in aggregate.
        _protect_ids: set = set()
        if os.getenv("RF_EVENT_CLUSTERS", "1") == "1":
            _rich_min = int(os.getenv("RF_OUTING_RICH_MIN", "4"))
            for _o in _rf_event_clusters((avail_videos or []) + (_arch_field or [])):
                if (_o.get("n_clips") or 0) >= _rich_min:
                    _protect_ids.update(_o.get("clip_ids") or [])
        avail_videos = _lead_with_underused(avail_videos, _la_freq, _loc_over, _protect_ids)
        _photos = _lead_with_underused(_photos, _la_freq, _loc_over)
        # Hard scarcity cap so the Writer can't fill with over-used locations (reorder
        # alone wasn't enough — it kept picking home). Only when there's a real fresh
        # pool to fall back on; the floor keeps ≥6 usable. Rich unused outings are exempt.
        _cap = float(os.getenv("RF_OVERUSED_LOC_CAP", "0.34"))
        _before_cap = len(avail_videos)
        # PD 2026-11-19 (B #1): keep the PRE-CAP pool so the both-pet floor can re-admit the
        # FRESH both-pet clips the over-used-location cap just removed (both pets cluster in the
        # over-shot 'home', so the cap strips exactly them) — preferring fresh over the archive
        # top-up, which otherwise pulls OLD both-pet (baby-Leo) clips and causes an era-mix.
        _avail_precap = list(avail_videos)
        avail_videos = _cap_overused_locations(avail_videos, _loc_over, cap_frac=_cap,
                                               protect_ids=_protect_ids)
        _avoid_overused = {
            "over_used_locations": sorted(_loc_over),
            "over_used_location_activity": sorted(f"{l}/{a}" for (l, a) in _la_over),
            "over_used_activity": sorted(_act_over),
            "note": ("최근 real_footage 업로드가 위 장소/활동에 과도하게 쏠려 있다. 단, "
                     "candidate_outings의 풍부한 묶음(같은 날·장소의 안 써본 사건)은 그 장소가 "
                     "과대표집이어도 우선 골라라 — 반복의 단위는 *장소*가 아니라 *이벤트*다. "
                     "고를 만한 풍부한 나들이가 없을 때만 다른 장소/활동(야외/카페/옛 영상)으로 "
                     "분산하라. 풀은 신선한 것부터 정렬돼 있다. 특히 over_used_activity의 활동"
                     "(예: 낮잠·산책)은 최근 회차가 이미 그걸로 나갔으니, 그 활동을 *회차의 중심*으로 "
                     "삼지 마라 — 다른 활동/사건을 주연으로."),
        }
        if progress_cb and (_loc_over or _la_over):
            _capmsg = (f", 풀 {_before_cap}→{len(avail_videos)} 캡"
                       if len(avail_videos) < _before_cap else "")
            progress_cb(f":compass: 과대표집 회피 — 장소 {sorted(_loc_over)} 신선 우선{_capmsg}")
        # PD 2026-11-19 (B #1): both-pet directive → guarantee a both-pet clip FLOOR at the
        # front of the pool. The over-used-location cap above strips 'home' clips — which is
        # exactly where BOTH pets cluster — so a "둘 다 대비" directive is handed a solo/archive
        # pool and the Writer drifts to a single-pet memory-lane. Surface both-pet clips first,
        # topping up from the archive pool if the usable count is short. RF_BOTHPET_FLOOR=0 off.
        # PD 2026-11-20 (priority, FRESH-ONLY): surface fresh both-pet to the front when the
        # directive wants both. Re-admit source is the PRE-CAP FRESH pool ONLY (_avail_precap) —
        # NOT the archive. Topping up from _arch_field (multi-year-old clips, incl. the predecessor
        # black-white cat '원두' mislabeled as Leo) was forcing 3.8–5.6yr era-mix to the FRONT →
        # the Writer anchored on it → Giri temporal gate 2/10 (era-mix w/o time markers) + identity
        # loss. Per "both-pet is a PRIORITY not a requirement", if fresh both-pet is short for this
        # slot we simply surface fewer (or none) and let the concept go solo — we do NOT reach into
        # the archive to hit a count. The context-stage RF_FRESH_BOTHPET_FLOOR already seeds fresh
        # both-pet into the pool. RF_BOTHPET_FLOOR=0 disables this front-surfacing entirely.
        _bp_floor = int(os.getenv("RF_BOTHPET_FLOOR", "12"))
        if _bp_floor and _want_both:
            _have_ids = {v.get("id") for v in avail_videos}
            _have_both = [v for v in avail_videos if _v_shows_both(v)]
            _readd = []
            if len(_have_both) < _bp_floor:
                # FRESH-ONLY re-admit: both-pet the location-cap dropped from the pre-cap pool.
                # Never the archive — era-mix is worse than fewer both-pet. Newest first.
                _seen_readd = set(_have_ids)
                _cands = []
                for v in _avail_precap:
                    _vid = v.get("id")
                    if _vid and _vid not in _seen_readd and _v_shows_both(v):
                        _seen_readd.add(_vid)
                        _cands.append(v)
                _readd = sorted(
                    _cands, key=lambda v: (v.get("date") or ""), reverse=True
                )[: _bp_floor - len(_have_both)]
            _both_front = _readd + _have_both
            if _both_front:
                _rest = [v for v in avail_videos if not _v_shows_both(v)]
                avail_videos = _both_front + _rest
                if progress_cb:
                    # Honest count: report the TRUE fresh both-pet pool, not just what survived the
                    # exclusions — a bare "both-pet 2개" read as exhaustion when the pool had hundreds.
                    _pool_bp = sum(1 for v in _avail_preexcl if _v_shows_both(v))
                    progress_cb(
                        f":busts_in_silhouette: both-pet 디렉티브 — both-pet {len(_both_front)}개 "
                        f"선두(+{len(_readd)} 재admit; 배제전 풀 신선 both-pet {_pool_bp}개)")
    except Exception as e:
        log.warning("writer-side underused reorder failed: %s", e)
        _avoid_overused = {}
    # PD 2026-12-06 (determinism refactor Stage 3a): THEME-COOLDOWN by POOL CONSTRUCTION — the FINAL
    # pool mutation, after the over-used-location cap AND the both-pet floor re-admit (so neither can
    # re-introduce a cooled clip this strips). A cooled theme cluster (e.g. water aired < N days ago)
    # only registers as THIS episode's theme when ≥ FOOTAGE_CLUSTER_MIN_HITS(2) cuts show it
    # (episode_theme_clusters). So if the pool SURFACED to the Writer holds < min_hits clips of a
    # cooled cluster, the Writer cannot build a cooled episode — title AND footage come out
    # non-cooled by construction, with no title↔footage desync and no Opus re-run (the "code hands
    # the LLM a cooldown-safe set", 선택↔작성 분리 light). Cap each cooled cluster to (min_hits-1) in
    # the surfaced pool; floor-guarded like the location cap — never drop usable below 6, so a genuine
    # water-only day keeps its clips and ships via the downstream exhaustion-waive instead of starving.
    # both-pet is a priority-not-requirement, so deferring a cooled both-pet clip (→ fewer both-pet)
    # is acceptable. The [테마쿨다운] gate downstream stays a bounded (1×) backstop for the residual
    # title-only case. RF_THEME_POOL_CAP=0 reverts.
    if os.getenv("RF_THEME_POOL_CAP", "1") == "1":
        try:
            from agents import concept_brainstorm as _cbp
            _tw = max(1, int(os.getenv("RF_THEME_COOLDOWN_DAYS", "3")))
            _cooled = set(_recent_theme_clusters(target, _tw))
            for _sib in ((context or {}).get("batch_sibling_concepts") or []):
                _cooled |= _cbp.theme_clusters(_sib.get("theme") or _sib.get("title") or "",
                                               _sib.get("logline") or "")
            if _cooled:
                _cap_n = max(0, int(os.getenv("FOOTAGE_CLUSTER_MIN_HITS", "2")) - 1)
                _ccon = _db()
                _cl_cache: dict = {}

                def _cooled_hit(_v):
                    _aid = _v.get("asset_id") or _v.get("id")
                    if not _aid:
                        return set()
                    if _aid not in _cl_cache:
                        try:
                            _cl_cache[_aid] = _cbp.footage_theme_clusters(_ccon, [_aid]) & _cooled
                        except Exception:
                            _cl_cache[_aid] = set()
                    return _cl_cache[_aid]

                _kept, _deferred, _seen = [], [], {}
                for _v in avail_videos:  # fresh-first order → the freshest cooled clip is kept
                    _hit = _cooled_hit(_v)
                    if _hit and all(_seen.get(_c, 0) >= _cap_n for _c in _hit):
                        _deferred.append(_v)
                    else:
                        for _c in _hit:
                            _seen[_c] = _seen.get(_c, 0) + 1
                        _kept.append(_v)
                if _deferred and len(_kept) >= 6:
                    avail_videos = _kept
                    if progress_cb:
                        progress_cb(f":ocean: 테마쿨다운 풀캡 — 최근 {_tw}일 테마"
                                    f"({', '.join(sorted(_cooled))}) 초과 클립 {len(_deferred)}개 "
                                    f"이번 풀서 보류(제목·footage 모두 비쿨다운 유도)")
                elif _deferred:
                    log.info("theme pool-cap waived (floor<6): kept=%d deferred=%d cooled=%s",
                             len(_kept), len(_deferred), sorted(_cooled))
        except Exception as _e:
            log.warning("theme pool-cap failed: %s", _e)
    # PD 2026-06-14: bring SEGMENT-level freshness to the normal singlepass path. The
    # one-take path already picks a non-overlapping trim (_free_trim_start); singlepass
    # had ONLY whole-clip cooldown, so once that expired a reused clip could come back
    # with the same/overlapping trim ("동일 구간 반복"). Surface the recently-used windows
    # to the Writer (pick a different trim) and gate on it post-write below.
    try:
        _used_segs = _recently_used_rf_segments(
            _db(), days=int(os.getenv("RF_SEGMENT_HISTORY_DAYS", "60")))
    except Exception as e:
        log.warning("RF segment history lookup failed: %s", e)
        _used_segs = {}
    _pool_ids = {v.get("id") for v in (avail_videos + _arch_field) if v.get("id")}
    _reuse_segs = {aid: [[round(s, 1), round(e, 1)] for (s, e) in wins]
                   for aid, wins in _used_segs.items()
                   if aid in _pool_ids and wins}
    # PD 2026-06-17 (RF req #6): coherent OUTING bundles from the usable pool.
    _outings = (_rf_event_clusters((avail_videos or []) + (_arch_field or []))
                if os.getenv("RF_EVENT_CLUSTERS", "1") == "1" else [])
    if _outings and progress_cb:
        _top = _outings[0]
        progress_cb(f":busts_in_silhouette: 나들이 묶음 {len(_outings)}개 — "
                    f"최대 {_top['date']}/{_top['location']} {_top['n_clips']}컷")
    _LONG_MIN = float(os.getenv("RF_ONETAKE_MIN_SEC", "12"))
    _long = sorted(
        ({"id": v.get("id"), "dur": v.get("dur"),
          "sc": (v.get("sc") or "")[:160], "date": v.get("date")}
         for v in (avail_videos + _arch_field)
         if isinstance(v.get("dur"), (int, float)) and v.get("dur") >= _LONG_MIN),
        key=lambda v: -(v.get("dur") or 0))[:12]
    # PD 2026-12-01 (Director-led roundtable): the Cameraman is the FRONT, shared source of
    # footage truth. Two layers, both kill-switchable:
    #  · step 2 — EXISTENCE MAP (RF_EXISTENCE_MAP, default on): the beat-level "무엇이 실존
    #    하는가" the Writer composes FROM (clip + observed VLM beats). PD's correction of the
    #    step-1 voice ("앞단으로 나와 있는지 없는지를 말하고, Writer가 같은 소스를 참조").
    #  · step 1 — footage-reality VOICE (RF_CAMERAMAN_VOICE): outings/era/reuse/feasibility/
    #    grounding as composition framing. The existence map SUPERSEDES it (it embeds the same
    #    facts as its header) — the voice is the fallback when the map is off.
    # notes/director_led_roundtable_design.md.
    _cam_voice = ""
    _cam_brief: dict = {}
    _cam_is_map = False  # existence map → prepend as FRONT authority; step-1 voice → append
    if os.getenv("RF_EXISTENCE_MAP", "1") != "0":
        try:
            from agents.cameraman import footage_existence_map
            _map_struct, _cam_voice = footage_existence_map(
                avail_videos, _arch_field, _outings, _reuse_segs, _avoid_overused)
            _cam_brief = (_map_struct or {}).get("header") or {}
            _cam_is_map = bool(_cam_voice)
        except Exception as e:
            log.warning("cameraman existence map failed (falling back to step-1 voice): %s", e)
            _cam_voice = ""
    if not _cam_voice and os.getenv("RF_CAMERAMAN_VOICE", "1") != "0":
        try:
            from agents.cameraman import footage_reality_brief
            _cam_brief, _cam_voice = footage_reality_brief(
                avail_videos, _arch_field, _outings, _reuse_segs, _avoid_overused)
        except Exception as e:
            log.warning("cameraman voice brief failed (falling back to legacy hints): %s", e)
            _cam_voice = ""
    # PD 2026-12-01: verified "첫" milestones — so the Writer can claim "첫 눈/첫 드라이브" ONLY
    # when this pool holds that milestone clip (our record is the truth), not as an unverifiable
    # superlative. Front-source fact alongside the existence map. RF_MILESTONES=0 disables.
    if _cam_voice and os.getenv("RF_MILESTONES", "1") != "0":
        try:
            from agents import milestones as _ms
            _mblock = _ms.milestones_block(_db())
            if _mblock:
                _cam_voice = _cam_voice + "\n\n" + _mblock
        except Exception as e:
            log.warning("milestones block inject failed: %s", e)
    # PD 2026-12-01 (step 2 leadership): the Director LEADS from the SAME existence map — makes the
    # framing call (central arc, cut1=the title's hook, honest title, coherence, era-labelling)
    # BEFORE the Writer composes, fixing the hook-buried / title-over-promise / un-labelled-era
    # defects at the framing layer. Computed ONCE per propose (cached in context across the Giri
    # retry loop so it's not re-paid each attempt); injected as an authoritative lead the Writer
    # composes under. RF_DIRECTOR_LEAD=0 reverts to no lead.
    if _cam_voice and os.getenv("RF_DIRECTOR_LEAD", "1") != "0":
        _framing = context.get("rf_director_framing")
        if _framing is None:
            try:
                from agents.writer_director import run_rf_director_lead
                _framing = run_rf_director_lead(
                    _cam_voice, str(context.get("arc_directive") or _rf_directive or ""),
                    progress_cb=progress_cb) or {}
            except Exception as e:
                log.warning("RF director lead failed: %s", e)
                _framing = {}
            context["rf_director_framing"] = _framing
        if _framing:
            _lead = ["## 🎬 감독 리드(framing) — 아래는 감독이 존재맵 위에서 정한 이 회차의 방향이다. "
                     "작가는 이 framing 아래서 작곡하라(존재맵 사실은 그대로 지키되, 어떻게 엮을지는 이 결정이 상위다):"]
            for k, lbl in (("central_arc", "중심 아크"), ("title_direction", "제목 방향(제목=아크)"),
                           ("cut1_hook", "cut1 훅(제목의 사건을 앞세워라 — 회고/정적 오프닝 금지)"),
                           ("coherence", "응집 프레이밍"), ("era_labeling", "시점 라벨"),
                           ("tone", "톤"), ("cut_budget", "컷 수"), ("notes_to_writer", "감독 노트")):
                _v = _framing.get(k)
                if _v not in (None, "", "none", []):
                    _lead.append(f"- {lbl}: {_v}")
            _cam_voice = _cam_voice + "\n\n" + "\n".join(_lead)
    # Serialize only the NON-redundant synthesized facts into the prompt — outings / reuse /
    # freshness / per-clip motion already live in candidate_outings / recently_used_segments /
    # avoid_overused_setups / available_videos; the narrated voice carries the composition
    # guidance. (The full struct the builder returns is kept for future machine consumers.)
    _cam_brief_compact = {
        "era": _cam_brief.get("era"),
        "inland_nonocean_clips": (_cam_brief.get("grounding") or {}).get("inland_nonocean_clips"),
    } if _cam_brief else {}
    rf_context = {
        "target_date": target.isoformat(),
        # PD 2026-12-01: the Cameraman's structured footage-reality brief (compact; narrated
        # voice appended to the prompt). Present only when RF_CAMERAMAN_VOICE != 0.
        **({"cameraman_brief": _cam_brief_compact} if _cam_brief_compact.get("era") else {}),
        # PD 2026-11-10: rich long-original clips (12s+) as INFORMATION, not a mandate. If ONE
        # of these tells the whole story, use it whole (don't fragment it into fake montage cuts);
        # otherwise the story decides the cut count (1→N, incl. a photo+video memory mix). The
        # blanket "default to one-take" was an over-correction — the real guard against slicing
        # one clip into fake cuts is _rf_structure_issues + _collapse_rf_same_clip_segments.
        "long_clip_candidates": _long,
        "available_videos": avail_videos,
        # PD 2026-06-13: photos ARE usable — a real photo as a ken-burns still has NO
        # drift (drift came only from Seedance photo_i2v GENERATION, now off by default
        # via RF_PHOTO_MODE=kenburns in cameraman). So keep photos in the pool — they're
        # essential for same-location past↔present bridges. RF_PHOTO_MODE=off bans them.
        # PD 2026-09-07 (token cost): photos are the SECONDARY, video-first pool — used only for
        # occasional same-location past↔present ken-burns bridges, rarely more than 1-2/episode.
        # 100 photos was ~24k tokens (a quarter of the RF prompt) for a pool the writer barely
        # taps. Cap at RF_PHOTO_POOL_MAX (default 40) — plenty for bridges, ~15k tokens lighter.
        "available_photos": [] if os.getenv("RF_PHOTO_MODE", "kenburns").lower() == "off"
                            else _photos[:int(os.getenv("RF_PHOTO_POOL_MAX", "40"))],
        # PD 2026-06-07: archive (older) clips for past⇄present memory-lane /
        # character-intro episodes. Each has years_ago — if you use one, the
        # caption MUST state the time point ("○년 전", "입양 첫날", "그때는…").
        "archive_videos": _arch_field,
        "archive_year_summary": context.get("archive_year_summary", {}),
        "video_date_clusters": context.get("video_date_summary", {}),
        # PD 2026-06-17 (RF req #6): coherent OUTING bundles — clips that are the SAME
        # day + SAME location = one real event. The Writer DEFAULTS to building a
        # video-first episode from ONE outing (처음→중간→끝) instead of stitching
        # unrelated cross-year clips into a fake single event ('각자의 방식'). Built from
        # the USABLE pool (post-cooldown/cap) so a surfaced outing is actually pickable.
        # Diversity lives BETWEEN outings; coherence WITHIN. RF_EVENT_CLUSTERS=0 reverts.
        "candidate_outings": _outings,
        # PD 2026-06-13: MACRO context (recent episodes + performance + audience comments)
        # so the writer AVOIDS repeating what we just shipped, from the very first draft.
        "macro_context_recent_uploads": context.get("macro_context", ""),
        # PD 2026-08-21: which CONCEPTS actually performed (by views/retention), RF-lane-scoped.
        # macro_context only carries per-slot numbers; this surfaces the WINNING 결 (theme-level)
        # so the RF writer can lean into what the audience liked — parity with the brainstorm path
        # (portfolio_signal), which the single-pass writer previously never saw.
        "recent_winning_concepts": _rf_winning_signal(),
        # PD 2026-06-13 (writer-side): over-shot setups to AVOID + pool is pre-sorted
        # fresh-first. The Writer should pick from the top / away from these.
        "avoid_overused_setups": _avoid_overused,
        # PD 2026-06-13 (#3): same-LOCATION groups (past↔present pairing). If a past clip
        # and a current clip share a key (e.g. "seating:파란"), pair them for a visual
        # "그때 그 자리 → 지금" bridge — the system surfaces the match so the writer/PD
        # doesn't have to hunt for it.
        "same_location_groups": _rf_location_groups(
            (avail_videos or []) + (_photos or []) + (_arch_field or [])),
        # PD 2026-06-14: asset_id → [[start,end], ...] trim windows already used by
        # recent RF episodes. If you reuse one of these clips, pick a NON-overlapping
        # trim_start; overlapping reuse is rejected post-write (동일 구간 반복 방지).
        "recently_used_segments": _reuse_segs,
    }
    # PD 2026-12-01: when the EXISTENCE MAP is on, the per-clip VLM BEATS it carries would be a
    # verbatim duplicate of the same fields inside available_videos — ~17k redundant tokens. The
    # map is now the authoritative "what each clip shows", so SLIM those beat fields out of the
    # pool JSON (keep sc + the mechanical fields the Writer needs: asset_id/dur/trim/loc/comp/
    # motion/outing/both/era). Net token-neutral (shift, not add); render path is unaffected
    # (it looks clips up by asset_id, not from this prompt text).
    if _cam_is_map:
        _MAP_BEATS = ("micro_behaviors", "pet_intent", "observed_motion", "looking_at",
                      "content_desc", "content_desc_source", "contextual_props",
                      "activity_notes", "location_specific")
        for _k in ("available_videos", "archive_videos"):
            _lst = rf_context.get(_k)
            if isinstance(_lst, list):
                rf_context[_k] = [{kk: vv for kk, vv in v.items() if kk not in _MAP_BEATS}
                                  if isinstance(v, dict) else v for v in _lst]
    # PD 2026-12-06 (determinism refactor Stage 2): stamp per-clip `valid_pets` DETERMINISTICALLY
    # from each clip's capture date so the Writer is constrained UP FRONT — it must not name a pet
    # that did not exist when the clip was shot (a pre-Leo cat is NOT 레오). This is the upstream
    # primary enforcement; canon.correct_preleo_pet_names_text stays as the $0 verify-only backstop.
    # Root of the "고양이 고양이" doubling: Writer named 레오 on a pre-Leo clip → backstop rewrote
    # 레오→고양이 beside an existing 고양이 label. pet_exists_on returns True on missing date (never
    # over-constrains). RF_VALID_PET_NAMES=0 reverts to backstop-only.
    if os.getenv("RF_VALID_PET_NAMES", "1") != "0":
        try:
            from agents import canon as _canon_vpn
            def _vpn(_date):
                return [n for (k, n) in (("ryani", "랴니"), ("leo", "레오"))
                        if _canon_vpn.pet_exists_on(k, _date)]
            for _k in ("available_videos", "archive_videos", "long_clip_candidates",
                       "available_photos"):
                _lst = rf_context.get(_k)
                if isinstance(_lst, list):
                    for _v in _lst:
                        if isinstance(_v, dict) and _v.get("date"):
                            _v["valid_pets"] = _vpn(_v.get("date"))
        except Exception as _e:
            log.warning("valid_pets stamp failed: %s", _e)
    user = json.dumps(rf_context, ensure_ascii=False, default=str)
    # PD 2026-12-01: the EXISTENCE MAP stands at the FRONT (앞단) — the Writer reads "무엇이
    # 실존하는가" BEFORE the mechanical pool, and composes FROM it. Prepend, then consume
    # _cam_voice so the step-1-fallback append below doesn't double-inject. (When the map is
    # off, _cam_is_map is False and the step-1 voice appends at its original spot below.)
    if _cam_is_map and _cam_voice:
        user = (_cam_voice +
                "\n\n## 아래는 자산 풀/컨텍스트(JSON) — asset_id·길이·trim·comp 등 기계값. "
                "'무엇이 실존하는가'는 위 존재맵이 ground truth다:\n" + user)
        _cam_voice = ""
    # PD 2026-12-02: self-heal feedback-learning — prepend the AVOIDANCE note (recent recurring
    # terminal failures) so the Writer steers away from the failing shape from its first draft.
    _sh_av = (context or {}).get("selfheal_avoidance")
    if _sh_av:
        user = str(_sh_av).strip() + "\n\n" + user
    # PD 2026-06-06: feed the showrunner directive (rolling ~1-month season plan
    # + what already aired across BOTH lanes) so the writer BUILDS the unified
    # arc. NOTE: arc is a POST-UPLOAD concern — arc.py functions no-op while
    # ARC_ENABLED != 1, so these calls add no cost until enabled.
    # PD 2026-06-07: inject authoritative character facts + PD-learned facts so
    # the writer doesn't invent traits (and asks via knowledge_questions instead).
    try:
        from agents import arc as _arc2, knowledge as _kn
        _facts = _arc2.CHARACTER_FACTS + _kn.facts_block(_db())
        try:
            from agents import pet_profile as _pp
            _facts += _pp.profile_block(_db())
        except Exception:
            pass
        if _facts:
            user += ("\n\n" + _facts +
                     "\n위 사실에 어긋나는 캐릭터 묘사 금지. 필요한데 모르는 건 "
                     "knowledge_questions에 적어라(추측 금지).")
    except Exception as e:
        log.warning("character facts injection (rf) failed: %s", e)
    # PD 2026-06-15: inject the PD-taste digest so CLIP/CUT SELECTION reflects PD's
    # accumulated choices (PD: "선택은 PD 과거 선택을 학습해서"). This is what stops the
    # 풀먹방→낮잠사진 drift at the selection point — the writer must pick clips PD's way.
    try:
        from agents import pd_taste as _pt
        _taste = _pt.taste_digest(_db(), lane="real_footage",
                                  kinds=(_pt.K_CLIP, _pt.K_CUT, _pt.K_CAPTION, _pt.K_TONE))
        if _taste:
            user += ("\n\n" + _taste +
                     "\n위 PD 취향을 클립/컷 선택과 캡션에 그대로 반영하라 — 특히 지정 컨셉을 "
                     "관련 실제 영상으로 채우고(다른 활동 사진으로 패딩 금지), 영상이 부족하면 컨셉을 바꿔라.")
    except Exception as e:
        log.warning("pd_taste injection (rf) failed: %s", e)
    _dir = ""
    try:
        from agents import arc as _arc
        _series = _arc.series_so_far(_db(), n=10)
        # PD 2026-11-19 (B #1): reuse the directive already fetched for the both-pet floor
        # — next_directive() is the showrunner LLM and must not be called twice per proposal.
        _dir = _rf_directive
        if _series or _dir:
            user += "\n\n" + _series
            if _dir:
                user += ("\n\n## 오늘의 showrunner 디렉티브 (시즌 플랜 기반):\n" + _dir)
            user += ("\n위 시리즈/디렉티브를 이어받아라: 이미 한 소개/스토리 반복 금지, "
                     "열린 떡밥은 잇거나 회수, 이번 회차의 시리즈상 진전을 의식. "
                     "단 자산에 실제 있는 것만 — 디렉티브가 자산과 안 맞으면 자산 우선.")
    except Exception as e:
        log.warning("arc directive injection failed: %s", e)
    # PD 2026-06-16: RF concept-brainstorm was added to break the "각자의 방식" sameness, but
    # PD 2026-06-17 found it pushed the Writer into forced/dramatized concepts ("매복의 달인",
    # "침묵의 엄마") that don't fit the clips → captions fabricate, RF "산으로 갔다". PD's call:
    # turn the RF brainstorm OFF and go back to the writer-direct path (the "예전" good RF),
    # keeping the validated gates (subject-prominence, temporal, cooldown, photo-majority).
    # OFF by default now; RF_CONCEPT_BRAINSTORM=1 re-enables for experimentation.
    if (os.getenv("RF_CONCEPT_BRAINSTORM", "0") == "1"
            and not context.get("rf_storyline_seed")):
        try:
            from agents import concept_brainstorm as _cb
            _brief = (_dir or "").strip() or (
                "레오·랴니의 실제 보유 클립으로 만드는 짧은 일상/메모리레인 숏츠 — "
                "사건/주제가 뚜렷한 회차로(장소만 바꾼 '각자의 방식' 공존 관찰 금지).")
            _n = int(os.getenv("CONCEPT_BRAINSTORM_N", "5"))
            _res = _cb.best("real_footage", _brief, _n, context=context)
            _win = _res.get("winner")
            if _win:
                if progress_cb:
                    _rk = " | ".join(f"{c.get('audience_score')}:{c.get('title')}"
                                     for c in _res.get("ranking", [])[:_n])
                    progress_cb(f":brain: RF 컨셉 {_n}개 브레인스토밍 → 시청자 랭킹: {_rk}")
                    progress_cb(f":trophy: RF 승자({_win.get('audience_score')}/10): {_win.get('title')}")
                _beats = _win.get("beats") or []
                _beat_txt = " / ".join(str(b) for b in _beats) if isinstance(_beats, list) else str(_beats)
                context["rf_storyline_seed"] = (
                    "\n\n## ★리뷰어가 시청자 관점으로 고른 이번 회차 스토리라인 (이 앵글로 전개):\n"
                    f"제목: {_win.get('title')}\n로그라인: {_win.get('logline')}\n"
                    f"비트: {_beat_txt}\n"
                    "위 앵글을 실제 클립으로 충실히 전개하라. 단 자산에 실제 있는 것만 — "
                    "스토리라인이 보유 클립과 안 맞으면 클립 우선으로 가장 가까운 사건을 잡아라.")
        except Exception as e:
            log.warning("RF concept brainstorm failed (skipping): %s", e)
    if context.get("rf_storyline_seed"):
        user += context["rf_storyline_seed"]
    # Same-batch concept-dedup — works even though RF brainstorm is off by default
    # (RF_CONCEPT_BRAINSTORM=0). The singlepass Writer reads this directly.
    try:
        from agents import concept_brainstorm as _cb
        user += _cb._exclude_block(context)
    except Exception as e:
        log.warning("RF exclude_concepts inject failed: %s", e)
    # Per-attempt DYNAMIC tail (Giri feedback) — held OUT of `user` so the static
    # prefix (system + pool + rules) stays a cacheable unit across re-proposals.
    _fb = ""
    if prior_feedback:
        _fb = (
            "\n\n## ⚠️ 이전 시도가 기리(Giri) 검수를 통과하지 못했다. 아래 지적을 "
            "반드시 고쳐서 다시 써라 (같은 실수 반복 금지):\n" + prior_feedback +
            "\n위 문제를 해결한 새 컨셉을 작성하라. 필요하면 컷 구성/자산/캡션을 바꿔라."
        )
    user += ("\n\nWrite ONE real_footage concept as a JSON array of length 1. "
             "Work through the STEPs silently — they are how to think, not what to "
             "write. Every caption must be grounded in the clip's actual sc. Flowing "
             "narrative, not dry list. Output ONLY the final JSON array, once, "
             "starting with '['."
             f"\n\n본문 길이 예산: 모든 컷 duration_seconds 합 ≤ {_rf_body_budget():.0f}초 "
             "(모든 컷은 서로 다른 asset_id).")
    # PD 2026-12-01 (Director-led roundtable, Phase 1): the Cameraman's consolidated voice
    # REPLACES the three scattered outing/freshness/reuse hints — same content, one coherent
    # footage-reality brief, plus clip-id-anchored era/feasibility/grounding facts stated as
    # FRAMING CHOICES (different outings → compilation, not a drop). RF_CAMERAMAN_VOICE=0
    # restores the legacy per-aspect hints below.
    if _cam_voice:
        user += "\n\n" + _cam_voice
    else:
        if _outings:
            user += ("\n\n⭐ 나들이 우선(candidate_outings): 각 항목은 같은 날·같은 장소의 클립 묶음 "
                     "= 하나의 실제 사건이고, 모두 최근에 *이벤트로 쓰지 않은* 것이다(쿨다운 통과). "
                     "기본값은 이 중 ONE 나들이(되도록 컷이 많은 풍부한 것)를 골라 그 안의 영상들로 "
                     "처음→중간→끝 video-first 에피소드를 짜는 것 — 서로 다른 날/해의 무관한 클립을 "
                     "이어 붙여 '하나의 사건'인 척하지 마라('각자의 방식' 금지). 그 나들이의 장소가 "
                     "avoid_overused_setups에 있어도 우선해도 된다 — 반복의 단위는 *장소*가 아니라 "
                     "*이벤트*다(같은 home이라도 안 써본 다른 날의 사건이면 새 콘텐츠). 여러 날을 "
                     "섞는 건 명시적 '그때 vs 지금' 비교일 때만 하고, 그때는 각 컷의 시점을 캡션에 라벨하라.")
        if (_avoid_overused.get("over_used_locations") or _avoid_overused.get("over_used_location_activity")
                or _avoid_overused.get("over_used_activity")):
            user += ("\n\n⚠️ 신선도: available_videos는 신선한(덜 쓴) 클립부터 정렬돼 있다. "
                     "avoid_overused_setups의 장소/활동은 최근 과도하게 반복됐으니, 고를 만한 풍부한 "
                     "나들이가 없을 때는 컷의 과반을 그쪽으로 채우지 말고 야외/카페/옛 영상 등 다른 "
                     "장소·활동을 우선 골라라. (단 위 ⭐나들이 우선이 상위 규칙 — 풍부한 안 써본 "
                     "나들이가 있으면 그 장소가 과대표집이어도 그걸 골라라.) ★over_used_activity의 활동"
                     "(낮잠·산책 등)은 최근 회차가 이미 그 활동으로 나갔다 — 그 활동을 이번 회차의 "
                     "*중심 컨셉/제목*으로 삼지 말고, 쓰더라도 조연 한 컷 이하로.")
        if _reuse_segs:
            user += ("\n\n⚠️ 구간 재사용: recently_used_segments는 최근 에피소드가 이미 쓴 "
                     "(클립별) 구간이다. 같은 클립을 다시 쓰려면 그 구간과 겹치지 않는 다른 "
                     "trim_start를 골라라 — 겹치는 구간 재사용은 거부된다(동일 구간 반복 방지).")
    from agents.llm_cascade import call_text_cascade, call_text_cached
    if os.getenv("RF_PROMPT_CACHE", "1") != "0":
        # HEAVY prompt (~80-180k tok). Two cache breakpoints (PD 2026-12-20, fixes the
        # measured ~0-7% hit-ratio): `cache_prefix` = the static template head (common to
        # EVERY slot → cache-READ batch-wide); the full system+user is the second breakpoint
        # (identical within one slot's re-proposals → cache-READ across that slot's retries).
        # Only the per-attempt Giri feedback (_fb) stays in the fresh, un-cached `user`. The
        # earlier single-block form cache-WROTE the whole ~176k every call (the per-slot pool
        # busts a single key) and paid the +25% write penalty with ~0 reads — net-NEGATIVE.
        text = call_text_cached(system + "\n\n" + user, _fb, max_tokens=12000,
                                cache_prefix=_cache_prefix).strip()
    else:
        text = call_text_cascade(system, user + _fb, max_tokens=12000).strip()  # PD 2026-06-09: avoid truncation
    concepts = _robust_json_parse(text)
    # Guard (PD 2026-09-10): _robust_json_parse can hand back a bare dict (single
    # concept) or a list holding a non-dict element (a stray int/str when the LLM
    # emits a malformed array). The stamping loop below item-assigns
    # c["render_style"]=…, which crashed the ENTIRE RF propose with "'int' object does
    # not support item assignment" — uncaught, so the slot emptied (self-heal burned 6
    # rounds and the diagnosis LLM then hallucinated a non-existent fix file). Normalize
    # to a list and keep only well-formed concept dicts, so a partly-malformed response
    # still yields its valid concepts instead of taking the whole slot down.
    if isinstance(concepts, dict):
        concepts = [concepts]
    concepts = [c for c in (concepts or []) if isinstance(c, dict)]
    # Structure gate: a clip reused across non-adjacent cuts, or a body over the length
    # budget, is "fixed" downstream only destructively (collapse scrambles the arc, cap drops
    # the ending). Re-propose ONCE with the exact defects so the Writer chooses what to cut;
    # if it persists, the collapse/cap below still keep the ending. RF_STRUCTURE_GATE=0 reverts.
    if os.getenv("RF_STRUCTURE_GATE", "1") == "1" and concepts:
        _issues = _rf_structure_issues(concepts[0])
        # Era-mix gate (PD 2026-11-11): clips from very different capture dates cut as one
        # present moment (baby-Leo + grown, puppy-Ryani + now) read as "레오가 갑자기 작아짐".
        # Giri already caps this POST-render (reviewer._temporal_grounding_gate), but the Writer
        # never learned so rerolls didn't converge. Catch it here, pre-render, with the SAME shared
        # rule (agents.era_mix): either unify the era or narrate the time-distance. RF_ERA_GATE=0 reverts.
        _era_violation = False
        if os.getenv("RF_ERA_GATE", "1") == "1":
            _fire = era_mix.era_span_fire(concepts[0].get("cuts") or [], DB_PATH)
            if _fire and not era_mix.captions_narrate_era(concepts[0].get("cuts") or []):
                # PD 2026-11-23: ENFORCE the era label deterministically instead of only
                # re-proposing. Leo's fresh both-pet footage spans baby→grown, so a both-pet
                # episode is almost always an era-mix the Writer can't self-label → the gate
                # ground forever. Auto-insert the time marker (아기 레오 시절 / N개월 전 … 지금은) so it
                # reads as an honest memory-lane; only fall back to a re-propose if that fails.
                # RF_ERA_AUTOLABEL=0 reverts to re-propose-only.
                _labeled = False
                if os.getenv("RF_ERA_AUTOLABEL", "1") == "1":
                    try:
                        _autolabel_era_mix(concepts[0], DB_PATH)
                        _labeled = era_mix.captions_narrate_era(concepts[0].get("cuts") or [])
                    except Exception as _e:  # noqa: BLE001
                        log.warning("era autolabel failed: %s", _e)
                if _labeled:
                    if progress_cb:
                        progress_cb(":label: era-mix 자동 시점 라벨 삽입 → 메모리레인 전환(재제안 생략)")
                else:
                    _era_violation = True
                    _issues = list(_issues) + [
                        f"[시대혼합] {_fire['reason']} — 그런데 캡션이 시점(그때/N년 전/아기 시절)을 "
                        "전혀 안 밝혀 다른 시기 footage를 한 순간처럼 이었다. 같은 시기 클립으로 통일하거나, "
                        "과거↔현재를 캡션에 명시해 memory-lane으로 narration하라 (아기 레오+지금을 섞으려면 시점 명시 필수)"]
        # PD 2026-11-17 split nudge: two-pet contrast is split-screen's home, but the Writer
        # defaults to cross-cutting the two pets (허용≠행동 — permission alone didn't move it:
        # "랴니는 뛰고 레오는 버팅기고" shipped as sequential cuts, 0 splits). When the concept
        # READS as a contrast (title/oneliner signal) AND shows both pets AND has no split yet,
        # nudge a split on the re-proposal (the Writer still picks the pair). RF_SPLIT_NUDGE=0 off.
        if os.getenv("RF_SPLIT_NUDGE", "1") == "1":
            _c0 = concepts[0] if concepts else {}
            _cuts0 = _c0.get("cuts") or []
            _has_split = any((cut.get("edit_effect") or "").startswith("split") for cut in _cuts0)
            _whos = {(cut.get("who") or "").lower() for cut in _cuts0}
            _both = ("leo" in _whos and "ryani" in _whos) or "both" in _whos
            _txt = (str(_c0.get("title", "")) + " " + str(_c0.get("narrative_oneliner", ""))).lower()
            _contrast = any(k in _txt for k in
                            ("대비", "각자", "동시", "vs", "반면", "는데", "따로", "반대", "한쪽", "달라", "둘 다"))
            if _both and _contrast and not _has_split and len(_cuts0) >= 2:
                # PD 2026-11-30: when the two-pet contrast condition FIRES, actually DO the split
                # ("발동 조건이 왔으면 해봐야지") — but NEVER by re-propose. Re-proposing was the
                # dominant RF-churn root (17 of 32 structure-gate rejections in the 11-29 blowup
                # were this nudge; the Writer defaults to cross-cutting so it never converged →
                # grind → cost runaway). Instead COMPOSE the split deterministically here: merge
                # the distinct clips into one N-pane cut (2 상하 / 3 트립틱 / 4 쿼드, "4컷도 더
                # 다양해야"). No Writer dependency, no grind. Kept an accent (needs ≥3 cuts so a
                # normal cut remains for length). RF_SPLIT_ENFORCE=1 restores the old re-propose.
                if os.getenv("RF_SPLIT_ENFORCE", "0") == "1":
                    _issues = list(_issues) + [
                        "[split] 두 펫 대비가 훅인데 split을 안 썼다 — 레오/랴니 대비 beat를 번갈아 자르지 말고 "
                        "한 컷을 edit_effect=split_vertical + secondary_asset_id로 두 클립을 동시에 보여줘라 "
                        "(대비는 '동시에 보일 때' 터진다; 비슷한 샷 크기끼리 짝지어라)."]
                else:
                    _autocompose_rf_split(concepts[0], progress_cb)
        # PD 2026-11-19 (B #2): the directive asked for BOTH pets but the concept came out
        # single-pet — the exact drift the pool floor (#1) targets, caught here post-write as
        # the backstop. The split-nudge above only fires when the concept is ALREADY both-pet;
        # this catches the solo-memory-lane drift the nudge misses. Re-propose demanding both
        # pets, with extra tries so a both-pet directive actually lands. RF_BOTHPET_ENFORCE=0 off.
        # PD 2026-11-20 (clarification): both-pet is a PRIORITY, NOT a requirement — a solo
        # episode is perfectly acceptable. So the priority lives in the pool floor alone
        # (RF_FRESH_BOTHPET_FLOOR supplies + RF_BOTHPET_FLOOR surfaces both-pet so the Writer is
        # BIASED toward it), and this hard enforce re-propose is OFF: forcing both-pet re-writes
        # per slot caused the 90-min grind/timeout that left slots empty, and "must fill the slot"
        # outranks "must be both-pet." If the concept lands solo, ship it. RF_BOTHPET_ENFORCE=1 re-arms.
        _bp_violation = False
        if os.getenv("RF_BOTHPET_ENFORCE", "0") == "1" and _want_both:
            _c0 = concepts[0] if concepts else {}
            _cuts0 = _c0.get("cuts") or []
            _whos = {(cut.get("who") or "").lower() for cut in _cuts0}
            _subj = {str(s).lower() for s in (_c0.get("subjects") or [])}
            _shows_both = (("leo" in _whos and "ryani" in _whos) or "both" in _whos
                           or ("leo" in _subj and "ryani" in _subj) or "both" in _subj)
            if not _shows_both:
                _bp_violation = True
                _issues = list(_issues) + [
                    "[both-pet] 디렉티브가 두 펫(레오+랴니) 대조를 지시했는데 한 마리만 나오는 솔로로 "
                    "썼다 — 풀 선두에 신선한 both-pet 클립이 있다. 레오와 랴니가 둘 다 실제로 등장하는 "
                    "클립으로 다시 쓰고, 대비 beat는 split_vertical로 동시에 보여줘라 (과거 솔로 "
                    "메모리레인으로 빠지지 말 것)."]
        _struct_max = int(os.getenv("RF_STRUCTURE_MAX_TRIES", "1"))
        if _bp_violation:
            _struct_max = max(_struct_max, int(os.getenv("RF_BOTHPET_MAX_TRIES", "3")))
        # PD 2026-11-23: an un-narrated era-mix is the single biggest RF render→Giri reject
        # (temporal gate 2/10) and the cheapest to fix PRE-render — a re-propose (~30s) beats a
        # wasted render + Giri + whole-slot self-heal (~12min). The default 1 try let a still-mixed
        # concept through to render; give the era case the same extra pre-render tries as both-pet
        # so the Writer (now prompted on the 3 era structures) converges before we pay for a render.
        if _era_violation:
            _struct_max = max(_struct_max, int(os.getenv("RF_ERA_MAX_TRIES", "3")))
        if _issues and prior_feedback.count("[구조검증]") < _struct_max:
            # PD 2026-12-07 (determinism refactor Stage 4): a PURE structure defect (same clip across
            # cuts, length over budget) has a DETERMINISTIC fallback below — `_collapse_rf_same_clip_
            # segments` (5004) folds segment-repeats and the length cap trims the body, both running
            # regardless. So the Opus re-propose for pure-structure is optional churn → verify-only.
            # But an ERA-mix whose auto-label FAILED (_era_violation) or a both-pet violation has NO
            # clean deterministic fix and would otherwise ship a guaranteed Giri fail + an expensive
            # OUTER self-heal reroll — those KEEP the (bounded) re-propose. RF_STRUCTURE_GATE_VERIFY_ONLY=0 restores.
            _struct_only = not _era_violation and not _bp_violation
            if _struct_only and os.getenv("RF_STRUCTURE_GATE_VERIFY_ONLY", "1") == "1":
                log.info("RF structure gate (verify-only, collapse/cap fallback handles): %s", _issues)
                if progress_cb:
                    progress_cb(f":triangular_ruler: 구조검증 {len(_issues)}건 — collapse/길이cap "
                                f"결정론 폴백에 위임 (재제안 생략)")
            else:
                if progress_cb:
                    progress_cb(f":triangular_ruler: 구조검증 — {len(_issues)}건 (클립 재사용/길이·시대/both) → 재작성")
                log.info("RF structure gate: %s", _issues)
                _fb = ("[구조검증] 아래 구조 문제를 고쳐서 다시 써라 (이야기·캡션 품질은 유지):\n- "
                       + "\n- ".join(_issues)
                       + (("\n\n[이전 피드백]\n" + prior_feedback) if prior_feedback else ""))
                return _propose_realfootage_singlepass(target, context, progress_cb, prior_feedback=_fb)
    # PD 2026-06-05: NO cut cap — script decides length.
    # PD 2026-06-06: stamp the single-pass author so the render pipeline can
    # SKIP the VLM post-render caption rewrite. The single-pass captions are
    # already grounded in clip ground truth; letting the Caption Agent rewrite
    # them downstream silently overwrote every prompt fix (the 3-day root cause).
    for c in concepts:
        c["render_style"] = "real_footage"
        c["author"] = "realfootage_singlepass"
        # PD 2026-11-19 (B #2): stamp whether the active directive demanded a both-pet
        # episode, so Giri (post-render) can deterministically cap a solo that slipped past
        # the pool floor + structure gate — without re-invoking the showrunner LLM.
        c["_directive_wants_both"] = bool(_want_both)
        # PD 2026-06-12: ROOT FIX for the cafe-loop. The writer sometimes takes ONE
        # clip and slices it into N "segment" cuts (different trim_start of the SAME
        # asset_id) — on a near-static clip that reads as "동일 구간 무한 반복". RF cuts
        # must each be a DISTINCT clip; same-clip segment cuts are collapsed into a
        # SINGLE continuous-playthrough cut (captions re-spaced), so the clip plays
        # once instead of restarting per cut. PD: "반복으로 동영상을 짜르는게 문제".
        _collapse_rf_same_clip_segments(c, progress_cb)
        # PD 2026-11-17: materialize/clean split-screen cuts (editing variety). The Writer may
        # pair two clips into one frame via edit_effect=split_* + secondary_asset_id; keep the
        # pair clean (the secondary must not ALSO stand alone) and honour the kill-switch.
        _apply_rf_split_compose(c, progress_cb)
        # PD 2026-06-08: do NOT force finale=video. A photo_i2v finale / Ryani
        # zoom is fine WHEN the quality (marking accuracy) is good — the quality
        # gate decides, not a blanket rule. (Earlier blanket auto-swap removed.)
    # PD 2026-07-23: deterministic PRE-RENDER footage-sufficiency gate. An RF concept whose
    # chosen clips can't fill the minimum episode length used to be DISCOVERED only at burn
    # time (cameraman's too-short guard emptied the slot) — wasting a self-heal round and
    # yielding a confusing content_gutted the diagnosis LLM then misrooted (07-25 12:30:
    # 4 cuts all sliced from ONE 0.7s Live-Photo burst → collapsed to a single 0.7s cut →
    # 5.2s stub). Estimate achievable CONTENT seconds up front — each cut capped by its
    # clip's ACTUAL duration when known — and re-propose ONCE if a concept can't reach the
    # floor. Pairs with the pool-level fragment drop (_drop_tiny_clips). "[재료검증]" bounds
    # the retry; the burn-time guard remains the final net. RF_FOOTAGE_GATE=0 reverts.
    if os.getenv("RF_FOOTAGE_GATE", "1") == "1":
        # Evaluate footage sufficiency on EVERY pass (bounded by RF_FOOTAGE_MAX_TRIES below):
        # re-propose a different RF concept up to N times, then fall back to AV. (Was once-only.)
        # Floor must clear the RENDER minimum, not sit below it: the burn-time guard fails an
        # assembled RF episode under RF_MIN_SECONDS (16s incl. ~4.5s bumpers), so the CONTENT
        # floor is ~RF_MIN_SECONDS − bumpers + margin. A floor of 8 passed concepts that then
        # rendered to 12.4/12.6s and failed — the gate was looser than the guard it front-ran.
        # 8/6: floor 11 let an 11.5s single clip through → a 15.5s episode PD called "너무 짧아".
        # Recent RF episodes are 17–61s (median 36, 0% under 16s), so raising the floor to 13
        # (=16 − ~4.5 + margin) pushes the rare thin single-clip concept to re-select a longer
        # clip from the rich pool WITHOUT rejecting any normal concept. RF_MIN_CONTENT_SECONDS.
        _floor = float(os.getenv("RF_MIN_CONTENT_SECONDS", "13"))
        # The raw-duration estimate OVERCOUNTS: the deterministic render drops chunks a concept's
        # clips won't survive. The biggest such drop is FACE-LEAK — a cut whose owner-face can't
        # be cropped is removed whole (7/30 18:00/21:00 lost 6 self-heal rounds to "dropping
        # face-leaking cuts (0)"). So DISCOUNT a has_human cut's usable seconds: it biases the
        # ONE re-proposal toward no-human clips (which also matches the pool's has_human demotion)
        # without hard-blocking a croppable human clip. RF_HUMAN_DISCOUNT=1.0 reverts.
        _human_disc = float(os.getenv("RF_HUMAN_DISCOUNT", "0.6"))
        _thin: list = []
        try:
            _acon = _db()
            _aids = {cut.get("asset_id") for c in concepts for cut in (c.get("cuts") or [])
                     if cut.get("asset_id")}
            _adur: dict = {}
            if _aids:
                _q = ",".join("?" * len(_aids))
                for r in _acon.execute(
                        f"SELECT asset_id, duration_sec, has_human, kind FROM assets WHERE asset_id IN ({_q})",
                        list(_aids)):
                    _adur[r[0]] = (float(r[1]) if r[1] and float(r[1]) > 0 else None,
                                   bool(r[2]), (r[3] or "video"))
            for c in concepts:
                # SAME-CLIP COLLAPSE simulation (PD 2026-09-04): the render MERGES cuts that
                # reuse one asset_id into a SINGLE cut, and that cut can't exceed the clip's real
                # length. Crediting each same-clip cut its own request overcounts wildly — 5 cuts ×
                # 4s on a 12.5s clip estimates 20s but collapses to a 12.5s body → gutted stub →
                # empty slot (the #1 "too short" cause; face-leak was a misdiagnosis). Group cuts by
                # asset and cap each asset's summed request at its clip duration, so a concept that
                # only really has <floor of distinct footage is re-proposed BEFORE a wasted render.
                _per_asset: dict = {}
                for cut in (c.get("cuts") or []):
                    _aid = cut.get("asset_id")
                    _req = float(cut.get("duration_seconds") or cut.get("trim_dur") or 4)
                    _meta = _adur.get(_aid)
                    _act, _human, _kind = _meta if _meta is not None else (None, False, "video")
                    # A PHOTO is a ken-burns STILL — its achievable length is whatever duration the
                    # Writer assigns, NOT its file "duration". ffprobe returns ~0.04s for a JPEG
                    # (one frame), which min()-capped every woven photo beat to ~0s → a photo-
                    # inclusive memory mix fell under the floor → false "실현 길이 부족" churn that
                    # forced the episode back to video-only/one-take (the hidden photo-mix killer,
                    # found 11-10). Credit photos their full requested seconds; only probe VIDEOS.
                    if _kind != "photo" and _act is None:
                        _act = _probe_clip_seconds(_aid, _acon)
                        if _aid:
                            _adur[_aid] = (_act, _human, _kind)
                    _e = _per_asset.setdefault(_aid or id(cut), [0.0, _act, _human, _kind])
                    _e[0] += _req
                _got = 0.0
                for _sum_req, _act, _human, _kind in _per_asset.values():
                    # photo (still) → full request; video → capped at real clip length
                    _use = _sum_req if _kind == "photo" else (
                        min(_sum_req, _act) if _act is not None else _sum_req)
                    if _human:
                        _use *= _human_disc
                    _got += _use
                if _got < _floor:
                    _thin.append((c.get("title", ""), round(_got, 1)))
        except Exception as e:
            log.warning("RF footage-sufficiency check failed: %s", e)
            _thin = []
        if _thin:
            # PD 2026-09-04: give RF up to 3 DIFFERENT concepts to reach the floor with distinct
            # footage (each re-propose is cheap — no render). If all 3 still can't, this slot has
            # no RF story to tell, so make it AV instead of shipping a gutted stub / empty slot
            # (footage-first: no story → AV). RF_FOOTAGE_MAX_TRIES / RF_AV_FALLBACK tune/revert.
            _tries = prior_feedback.count("[재료검증]")
            _max_tries = int(os.getenv("RF_FOOTAGE_MAX_TRIES", "3"))
            if _tries < _max_tries:
                if progress_cb:
                    progress_cb(f":film_frames: 재료검증 — 실현 길이 부족 {len(_thin)}건 "
                                f"(< {_floor:.0f}s content) → 재작성 ({_tries + 1}/{_max_tries})")
                _vs = "; ".join(f"'{t}' (실현 ~{s}s)" for t, s in _thin)
                _fb = ("[재료검증] 아래 컨셉은 고른 클립의 실제 길이로는 최소 분량을 못 채운다(자투리·버스트 "
                       "클립을 잘라 여러 컷으로 쓴 경우 포함). 각 컷은 서로 다른, 충분히 긴 클립이어야 하고, "
                       f"전체 content가 최소 {_floor:.0f}s 이상 되게 짜라:\n" + _vs
                       + (("\n\n[이전 피드백]\n" + prior_feedback) if prior_feedback else ""))
                return _propose_realfootage_singlepass(target, context, progress_cb,
                                                       prior_feedback=_fb)
            if os.getenv("RF_AV_FALLBACK", "1") == "1":
                log.info("RF footage insufficient after %d tries → AV fallback for %s",
                         _tries, target.isoformat())
                if progress_cb:
                    progress_cb(f":sparkles: RF 소재로 {_max_tries}회 시도했으나 최소 분량 미달 "
                                f"— 이 슬롯을 AV로 전환(footage-first: 스토리 없으면 AV)")
                try:
                    return propose_concepts(target, context, style_filter="ai_vtuber")
                except Exception as _avf:
                    log.warning("AV fallback failed (%s) — keeping the last RF concept", _avf)
            # RF_AV_FALLBACK off (or AV failed): fall through with the last RF concept.
    # PD 2026-07-02: deterministic CONCEPT-DEDUP gate. exclude_concepts (sibling slots +
    # last-14d public uploads, seeded by launch) is injected into the Writer prompt as a
    # "diverge from these" note (_exclude_block) — but that is LLM-advisory and the Writer
    # re-treaded it anyway: a '단단한 간식 앞에서, 랴니의 분투' RF shipped that duplicated a
    # 6-days-prior upload of the SAME premise (footage-freshness passed because the clips
    # differed; there was no concept-vs-past-upload check). Deterministically reject a
    # concept sharing an excluded episode's core content nouns and re-propose ONCE.
    # "[재탕검증]" bounds the retry. RF_DEDUP_GATE=0 reverts.
    if (os.getenv("RF_DEDUP_GATE", "1") == "1"
            and "[재탕검증]" not in prior_feedback):
        _excl = (context or {}).get("exclude_concepts") or []
        _dups: list = []
        if _excl:
            try:
                from agents import concept_brainstorm as _cbd
                for c in concepts:
                    v = _cbd._concept_lexical_collision(c, _excl)
                    if v.get("collision"):
                        _dups.append((c.get("title", ""), v))
            except Exception as e:
                log.warning("RF concept-dedup check failed: %s", e)
        if _dups:
            if progress_cb:
                progress_cb(f":recycle: 재탕검증 — 최근 회차와 컨셉 재탕 {len(_dups)}건 → 재작성")
            _vs = "; ".join(f"'{t}' ↔ 기존 '{v['vs']}' (공유 소재: {', '.join(v['shared'])})"
                            for t, v in _dups)
            _fb = ("[재탕검증] 아래 컨셉이 최근 공개된 회차와 사실상 같은 이야기(핵심 소재·사건이 "
                   "겹침)다. 장소·클립만 바꾼 재탕은 금지 — 겹친 소재 자체를 피하고 완전히 다른 "
                   "사건·활동·앵글로 새로 짜라:\n" + _vs
                   + (("\n\n[이전 피드백]\n" + prior_feedback) if prior_feedback else ""))
            return _propose_realfootage_singlepass(target, context, progress_cb,
                                                   prior_feedback=_fb)
    # PD 2026-12-02: deterministic THEME-CLUSTER cooldown. The dedup gate above compares
    # SURFACE tokens, so water concepts that say 수영장 vs 바다 vs 계곡 물놀이 share no token
    # and sail through — water RF shipped 12-01 "수영장 탐험" then 12-02 "수영장 입수 풀코스"
    # (back-to-back), and 11-11 ran THREE water episodes in one day. realfootage_concept.md's
    # "물놀이·수영 모티프 피하라" is a SOFT rule the Writer ignores (소프트룰은 샌다). So
    # canonicalize to the THEME CLUSTER and SPACE it by a SHORT recency window: block a cluster
    # only if it aired in the LAST N DAYS (PD 2026-12-02: "물을 아예 막으면 안 돼 — 3일 동안만").
    # NOT the coarse exclude_concepts set (that spans weeks → near-ban). After the window the
    # theme is welcome again (seasonal revisits are fine). "[테마쿨다운]" bounds the retry.
    # RF_THEME_COOLDOWN=0 reverts; RF_THEME_COOLDOWN_DAYS (default 3) sets the window.
    if (os.getenv("RF_THEME_COOLDOWN", "1") == "1"
            and "[테마쿨다운]" not in prior_feedback):
        _win = max(1, int(os.getenv("RF_THEME_COOLDOWN_DAYS", "3")))
        _tc_dups: list = []
        try:
            from agents import concept_brainstorm as _cbt
            # Cross-day: themes aired in the last N days (date < today). Same-day: this batch's
            # sibling concepts (clusters), which the date window can't see — 11-11 ran 3 water
            # episodes in ONE batch. Both feed the one cooldown with a provenance label.
            _recent_cl = dict(_recent_theme_clusters(target, _win))  # cluster → recent title
            for _sib in ((context or {}).get("batch_sibling_concepts") or []):
                for _scl in _cbt.theme_clusters(_sib.get("theme") or _sib.get("title") or "",
                                                _sib.get("logline") or ""):
                    _recent_cl.setdefault(_scl, (_sib.get("theme") or _sib.get("title") or "") + " (오늘 배치)")
            if _recent_cl:
                _cc_con = _db()
                for c in concepts:
                    # FOOTAGE-GROUNDED: read the candidate's cluster from its CUTS' clips
                    # (scene_description + geo/activity), not just the title — a pool episode is
                    # caught even if the title keyword is ambiguous. Title still supplements.
                    _cc = _cbt.episode_theme_clusters(
                        _cc_con, c, title_text=c.get("title") or c.get("theme") or "")
                    _hit = _cc & set(_recent_cl)
                    if _hit:
                        _tc_dups.append((c.get("title", ""), sorted(_hit),
                                         _recent_cl[sorted(_hit)[0]]))
        except Exception as e:
            log.warning("RF theme-cooldown check failed: %s", e)
            _tc_dups = []
        if _tc_dups and _pool_exhausted and os.getenv("RF_THEME_COOLDOWN_EXHAUST_WAIVE", "1") != "0":
            # Exhaustion demote (PD 2026-12-03): the eligible pool was already relaxed to its
            # floor (<6 fresh clips). Forcing a theme-rewrite here just re-proposes into the SAME
            # depleted pool → same theme back, burning the batch clock and ending in a weak Giri
            # render or an empty slot. A same-theme spacing violation beats an empty slot, so under
            # genuine starvation demote the cooldown to ADVISORY and let the concept through,
            # stamping it so the macro-reviewer (checker) waives in lockstep. RF_THEME_COOLDOWN_EXHAUST_WAIVE=0 reverts.
            _cls = sorted({cl for _t, cls, _v in _tc_dups for cl in cls})
            log.info("RF theme-cooldown WAIVED under pool exhaustion (clusters=%s) — advisory only", _cls)
            if progress_cb:
                progress_cb(f":ocean: 테마쿨다운 완화(풀 고갈) — 최근 {_win}일 테마({', '.join(_cls)})이나 "
                            f"신선 풀 부족으로 이번만 통과(빈 슬롯 방지)")
            for _c in concepts:
                _c["_pool_exhausted"] = True
        elif _tc_dups:
            _cls = sorted({cl for _t, cls, _v in _tc_dups for cl in cls})
            if progress_cb:
                progress_cb(f":ocean: 테마쿨다운 — 최근 {_win}일 내 나간 테마({', '.join(_cls)}) "
                            f"{len(_tc_dups)}건 → 다른 테마로 재작성")
            _vs = "; ".join(f"'{t}' ↔ 최근 '{v}' (같은 테마: {', '.join(cls)})"
                            for t, cls, v in _tc_dups)
            _fb = (f"[테마쿨다운] 아래 컨셉이 최근 {_win}일 안에 이미 나간 회차와 **같은 테마 묶음**"
                   "(예: 물놀이/수영/바다/계곡은 전부 '물' 한 테마다 — 장소·단어만 달라도 시청자에겐 "
                   f"또 수영이다)이다. 이 테마는 **최근 {_win}일 안에** 나갔으니 이번엔 **다른 테마**"
                   "(간식·장난·나들이·낮잠·새 물건 탐험·상호작용 등)로 새로 짜라. 영구 금지가 아니라 "
                   f"{_win}일 간격만 두는 것 — 이 테마 소재밖에 없는 날이 아니면 피하라:\n" + _vs
                   + (("\n\n[이전 피드백]\n" + prior_feedback) if prior_feedback else ""))
            return _propose_realfootage_singlepass(target, context, progress_cb,
                                                   prior_feedback=_fb)
    # PD 2026-07-04: deterministic EVENTLESS-COEXISTENCE gate. The "각자의 방식 / 평행 동행 /
    # 따로 또 같이 / 집에서 각자 노는" template — two pets coexisting with NO event — has been
    # banned in the Writer prompt for weeks, yet the Writer keeps re-emitting it (a prompt
    # ADVISORY the LLM ignores, exactly like the dedup soft-note). Every recurrence had to be
    # hand-fixed per episode; the generator never stopped producing it. Enforce deterministically:
    # if a concept's title/oneliner/beats match the eventless-coexistence signature, reject and
    # re-propose demanding a CONCRETE single event. "[사건없음]" bounds it. RF_EVENTLESS_GATE=0 reverts.
    if (os.getenv("RF_EVENTLESS_GATE", "1") == "1"
            and "[사건없음]" not in prior_feedback):
        _banned_phr = ["각자의 방식", "각자 노는", "각자논다", "각자의 자리", "각자만의", "제각각",
                       "평행 동행", "평행동행", "따로 또 같이", "따로또같이", "each their own",
                       "parallel", "side by side", "루틴의 작은 변화"]
        _evtless = []
        for _cc in concepts:
            _blob = " ".join(str(_cc.get(k, "") or "") for k in
                             ("title", "theme", "narrative_oneliner", "logline"))
            for _b in (_cc.get("beats") or _cc.get("cuts") or []):
                _blob += " " + (" ".join(str(v) for v in _b.values()) if isinstance(_b, dict) else str(_b))
            _bl = _blob.lower()
            hit = next((p for p in _banned_phr if p.lower() in _bl), None)
            if hit:
                _evtless.append((_cc.get("title", ""), hit))
        if _evtless:
            if progress_cb:
                progress_cb(f":no_entry: 사건없음검증 — 무사건 공존 템플릿 {len(_evtless)}건 → 재작성")
            _vs = "; ".join(f"'{t}'(→'{p}')" for t, p in _evtless)
            _fb = ("[사건없음] 아래 컨셉이 '사건 없는 공존 관찰'(각자의 방식/평행 동행/따로 또 같이/"
                   "각자 노는/막연한 루틴)이다 — 이건 금지다(수없이 반복돼 왔다). 반드시 **구체적 사건 "
                   "1개**로 다시 짜라: 놀이/장난·간식 사건·나들이·물놀이·목욕·새 물건 탐험·한쪽이 다른 쪽에게 "
                   "하는 구체 상호작용(쫓기·핥기·자리 뺏기) 등, 클립에 실제로 있는 하나의 사건. '두 마리가 "
                   "각자 뭐한다'는 나열 금지:\n" + _vs
                   + (("\n\n[이전 피드백]\n" + prior_feedback) if prior_feedback else ""))
            return _propose_realfootage_singlepass(target, context, progress_cb,
                                                   prior_feedback=_fb)
    # PD 2026-06-12: deterministic location-CONTRADICTION gate. Use each clip's
    # location_type to catch captions that contradict the clip (a cafe/home clip
    # captioned as a "산책/그늘" outdoor walk — episode 193447). This is NOT a
    # coherence check — diverse locations are fine; only a caption whose implied
    # place conflicts with the clip's actual place is flagged. On contradiction,
    # re-write ONCE with the specifics as feedback ("[위치검증]" sentinel bounds it).
    if "[위치검증]" not in prior_feedback:
        try:
            _con_chk = _db()
            _contras: list = []
            for c in concepts:
                _contras += _rf_location_contradictions(c, _con_chk)
            if os.getenv("PRODUCER_DB_REUSE", "1") == "0":
                _con_chk.close()   # thread-local shared conn: don't close mid-propose (reuse mode)
        except Exception as e:
            log.warning("RF location-contradiction check failed: %s", e)
            _contras = []
        if _contras:
            if progress_cb:
                progress_cb(f":mag: 위치검증 — 캡션이 클립 위치와 모순 {len(_contras)}건 → 재작성")
            _fb = ("[위치검증] 아래 컷의 캡션이 클립의 실제 위치/내용과 모순된다. 각 캡션을 "
                   "그 클립이 실제 보여주는 위치·내용에 맞춰 다시 써라(장소가 바뀌면 전환을 "
                   "캡션에 명시):\n" + "\n".join(_contras)
                   + (("\n\n[이전 피드백]\n" + prior_feedback) if prior_feedback else ""))
            return _propose_realfootage_singlepass(target, context, progress_cb,
                                                   prior_feedback=_fb)
    # PD 2026-06-16: deterministic TEMPORAL-coherence gate. The NON-NEGOTIABLE STEP 1.4
    # rule (mixed-period clips MUST be time-anchored; never frame an archival montage as
    # the present) kept being ignored — a 2016~2021 jumble titled "11년차". Catch it and
    # re-write ONCE ("[시점검증]" sentinel bounds the retry). RF_TEMPORAL_GATE=0 reverts.
    if (os.getenv("RF_TEMPORAL_GATE", "1") == "1"
            and "[시점검증]" not in prior_feedback):
        try:
            _tcon: list = []
            for c in concepts:
                _tcon += _rf_temporal_coherence(c, target.year)
        except Exception as e:
            log.warning("RF temporal-coherence check failed: %s", e)
            _tcon = []
        if _tcon:
            if progress_cb:
                progress_cb(f":mag: 시점검증 — 시점/나이 프레이밍 모순 {len(_tcon)}건 → 재작성")
            _fb = ("[시점검증] 아래 문제를 고쳐 다시 써라. 과거(다른 해) 클립을 쓰면 그 컷의 "
                   "시점을 실제 촬영 시기로 명시하고, 전체를 현재 나이('11년차' 등)로 부르지 "
                   "마라. 시점이 뒤섞이면 첫·끝 컷에 시점 앵커를 넣어 '같은 날'인 척하지 마라:\n"
                   + "\n".join(_tcon)
                   + (("\n\n[이전 피드백]\n" + prior_feedback) if prior_feedback else ""))
            return _propose_realfootage_singlepass(target, context, progress_cb,
                                                   prior_feedback=_fb)
    # PD 2026-06-28: false-first-water gate, PRE-RENDER. Ryani is a lifelong water-maniac
    # (canon), so a '첫 수영/첫 입수/물 매니아의 시작' hook on old pool footage is a lie the
    # Writer keeps inventing despite the canon prohibition. The same patterns are also
    # enforced post-render in reviewer._false_first_water_gate, but catching it BEFORE the
    # render avoids burning a Seedance/assemble pass on a script we already know is wrong.
    # Reuse the reviewer's pattern list (single source of truth) + force one rewrite toward
    # the canon-correct progression ('처음엔 서툴렀는데 이젠 완벽 적응'). "[물첫경험]" bounds it.
    if "[물첫경험]" not in prior_feedback:
        try:
            from agents.reviewer import _FALSE_FIRST_WATER_PATTERNS as _wpat
            _whits: set = set()
            for c in concepts:
                _blob = [(c.get("title") or ""), (c.get("narrative_oneliner") or "")]
                for cc in (c.get("cuts") or []):
                    for s in (cc.get("captions") or []):
                        if isinstance(s, dict):
                            _blob += [str(s.get("ko", "")), str(s.get("en", ""))]
                _btext = " ".join(_blob).lower()
                _whits |= {p for p in _wpat if p.lower() in _btext}
        except Exception as e:
            log.warning("RF false-first-water pre-gate failed: %s", e)
            _whits = set()
        if _whits:
            if progress_cb:
                progress_cb(f":ocean: 물첫경험 검증 — '첫 수영' 거짓 프레이밍 {len(_whits)}건 → 재작성")
            _fb = ("[물첫경험] 캡션/제목이 랴니의 물놀이를 '첫/처음'으로 단정한다("
                   + ", ".join(sorted(_whits)) + "). 랴니는 평생 물 매니아·펠프스급 수영선수라 "
                   "'첫 수영/첫 입수'는 사실이 아니다(옛 2016 클립도 마찬가지). '처음엔 서툴렀는데 "
                   "이젠 완벽 적응 / 물에서 안 나오려 함' 진행형으로 다시 써라:\n"
                   + (("\n[이전 피드백]\n" + prior_feedback) if prior_feedback else ""))
            return _propose_realfootage_singlepass(target, context, progress_cb,
                                                   prior_feedback=_fb)
    # PD 2026-11-12 (A): DETERMINISTIC trim diversity — the root of the "구간중복 재작성" thrash.
    # best_videos gives the Writer NO 'where to trim' guidance (only dur), and the recently-used
    # windows sit buried in a huge context, so the Writer lands on the FRONT (trim_start≈0) and
    # reused clips collide on the same window — even though the clip has unused middle/end footage
    # (PD: "항상 영상 앞만 쓰면서... 영상 전체 단위로 봐서"). WHERE to cut is a MECHANICAL concern =
    # Python's job (the one-take path already shifts via _action/_free_trim_start). Shift any
    # overlapping cut to a free, non-overlapping window HERE, so the clip's other segments get used
    # instead of the gate thrashing the Writer into rewrites. RF_AUTO_TRIM_SHIFT=0 reverts.
    if os.getenv("RF_AUTO_TRIM_SHIFT", "1") == "1" and _used_segs:
        try:
            import hashlib as _hl2
            _dur_by_id = {v["id"]: v.get("dur") for v in (avail_videos + _arch_field) if v.get("id")}
            _shifted = 0
            for _c0 in concepts:
                for _cut in (_c0.get("cuts") or []):
                    _aid = _cut.get("asset_id")
                    _wins = _used_segs.get(_aid)
                    _cdur = _dur_by_id.get(_aid)
                    if not _aid or not _wins or not _cdur:
                        continue
                    try:
                        _d = float(_cut.get("duration_seconds") or _cut.get("trim_dur") or 0)
                        _st = float(_cut.get("trim_start") or 0)
                    except (TypeError, ValueError):
                        continue
                    if _d <= 0 or not any(min(_st + _d, _e) - max(_st, _s) >= 1.0 for (_s, _e) in _wins):
                        continue  # clean (no overlap) — leave it
                    _seed = int(_hl2.sha1(_aid.encode()).hexdigest(), 16)
                    _ts = _action_trim_start(_aid, float(_cdur), _d)
                    if _ts is None:
                        _ts = _free_trim_start(float(_cdur), [(_s, _e) for (_s, _e) in _wins], _d, _seed)
                    if _ts is not None and abs(_ts - _st) > 0.3:
                        _cut["trim_start"] = round(_ts, 2)
                        _shifted += 1
            if _shifted and progress_cb:
                progress_cb(f":scissors: 트림 자동 분산 — 겹치는 {_shifted}컷을 클립의 안 쓴 구간으로 이동")
        except Exception as e:
            log.warning("RF auto trim-shift failed: %s", e)
    # PD 2026-06-14: SEGMENT-reuse gate (singlepass parity with the one-take path).
    # If a cut reuses a clip on a window that overlaps a recently-used segment of the
    # SAME clip → "동일 구간 반복"; re-write ONCE with the specifics ("[구간중복]" sentinel
    # bounds the retry). Toggle via RF_SEGMENT_GATE_NORMAL=0. Now a BACKSTOP — the auto
    # trim-shift above resolves most overlaps deterministically, so this rarely fires.
    if (os.getenv("RF_SEGMENT_GATE_NORMAL", "1") == "1"
            and "[구간중복]" not in prior_feedback and _used_segs):
        try:
            _overlaps2: list = []
            for c in concepts:
                _overlaps2 += _rf_segment_reuse_overlaps(c, _used_segs)
        except Exception as e:
            log.warning("RF segment-reuse check failed: %s", e)
            _overlaps2 = []
        if _overlaps2:
            # PD 2026-12-06 (determinism refactor Stage 1): VERIFY-ONLY. A segment overlap is a
            # DETERMINISTIC constraint already enforced UPSTREAM by RF_AUTO_TRIM_SHIFT (above) AND
            # re-applied at render time by the cameraman segment-shift (cameraman ~1544, free-window
            # relocation + persist), with reviewer._clip_reuse_gate as the $0 post-render lockstep
            # net. Re-running the Opus Writer here was a redundant inner re-propose — a code-checkable
            # constraint forcing an LLM re-run, the grind root. A residual overlap is a no-free-window
            # remnant the render-shift still resolves; log and proceed, do NOT re-propose.
            # RF_SEGMENT_GATE_VERIFY_ONLY=0 restores the legacy re-write.
            if os.getenv("RF_SEGMENT_GATE_VERIFY_ONLY", "1") != "0":
                log.info("segment-reuse residual (verify-only, no re-propose): %s", _overlaps2[:3])
                if progress_cb:
                    progress_cb(f":mag: 구간중복 잔여 {len(_overlaps2)}건 — 렌더 트림-시프트+Giri 위임"
                                f" (재제안 안 함)")
            else:
                if progress_cb:
                    progress_cb(f":mag: 구간중복 — 같은 클립의 이미 쓴 구간 재사용 "
                                f"{len(_overlaps2)}건 → 재작성")
                _fb = ("[구간중복] 아래 컷이 최근 에피소드에서 이미 쓴 클립 구간과 겹친다. 같은 "
                       "클립을 쓰려면 겹치지 않는 다른 trim_start로 바꾸거나 다른 클립으로 교체하라:\n"
                       + "\n".join(_overlaps2)
                       + (("\n\n[이전 피드백]\n" + prior_feedback) if prior_feedback else ""))
                return _propose_realfootage_singlepass(target, context, progress_cb,
                                                       prior_feedback=_fb)
    # PD 2026-06-06: persist the stage artifact so we can trace WHERE a
    # problem (e.g. subject/object reversal) was introduced.
    try:
        art_dir = ROOT / "data" / "output" / "artifacts"
        art_dir.mkdir(parents=True, exist_ok=True)
        ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        art = art_dir / f"realfootage_{target.isoformat()}_{ts}.json"
        art.write_text(json.dumps({
            "stage": "realfootage_singlepass",
            "target_date": target.isoformat(),
            "input_videos": rf_context.get("available_videos"),
            "raw_llm_text": text,
            "parsed_concepts": concepts,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        log.info("artifact saved: %s", art.name)
    except Exception as e:
        log.warning("artifact save failed: %s", e)
    if progress_cb:
        n = len(concepts[0].get("cuts", [])) if concepts else 0
        progress_cb(f":white_check_mark: 단일-패스 완료 — {n} cuts (artifact 저장)")
    return concepts


# ──────────────────────────────────────────────────────────────────────
# Slack: post proposal
# ──────────────────────────────────────────────────────────────────────
def format_proposal_message(proposals: list[dict], target: dt.date) -> str:
    lines = [f"*내일({target.isoformat()}) 영상 제안 (2편)*\n"]
    for i, p in enumerate(proposals, 1):
        emoji = STYLE_EMOJI.get(p.get("render_style", ""), "🎬")
        title = p.get("title")
        title = title.get("ko") if isinstance(title, dict) else (title or "?")
        lines.append(f"{emoji} *{i}편 — {title}* ({p.get('render_style', '?')})")
        for cut in p.get("cuts", []):
            beat = cut.get("beat") or cut.get("tag") or "cut"
            desc = cut.get("description") or cut.get("action") or ""
            caps = cut.get("captions") or []
            if not desc and caps:
                desc = caps[0].get("ko", "")
            lines.append(f"  {beat}: {desc}")
        tone = p.get("tone", "")
        bgm = p.get("bgm_mood", "")
        lines.append(f"  톤: {tone} | BGM: {bgm}")
        lines.append("")
    lines.append("✏️ 수정/추가는 이 스레드에 답글. 2시간 내 응답 없으면 이대로 갑니다.")
    return "\n".join(lines)


def post_revised_proposal(thread_ts: str, proposals: list[dict],
                          target: dt.date, round_no: int) -> None:
    """PD 2026-06-07: re-post the REVISED concept into the same thread so PD can
    confirm or steer again (the propose→direction→update→re-confirm loop)."""
    try:
        from slack_sdk import WebClient
        client = WebClient(token=os.environ["SLACK_BOT_TOKEN"])
        channel = os.environ.get("SLACK_WORKROOM_CHANNEL")
        if not channel:
            return
        msg = (f":pencil2: *수정안 v{round_no+1}* (피드백 반영)\n\n"
               + format_proposal_message(proposals, target)
               + "\n다른 방향 있으면 또 알려주세요. 없으면 이대로 진행합니다.")
        client.chat_postMessage(channel=channel, text=msg, thread_ts=thread_ts)
    except Exception as e:
        log.warning("post_revised_proposal failed: %s", e)


def post_proposal(proposals: list[dict], target: dt.date) -> str | None:
    """Post proposal to Slack workroom. Returns thread_ts."""
    from slack_sdk import WebClient
    client = WebClient(token=os.environ["SLACK_BOT_TOKEN"])
    channel = os.environ.get("SLACK_WORKROOM_CHANNEL")
    if not channel:
        log.warning("SLACK_WORKROOM_CHANNEL not set, skipping Slack post")
        return None
    msg = format_proposal_message(proposals, target)
    resp = client.chat_postMessage(channel=channel, text=msg)
    return resp["ts"]


# ──────────────────────────────────────────────────────────────────────
# Slack: wait for PD feedback
# ──────────────────────────────────────────────────────────────────────
def wait_for_pd(thread_ts: str, timeout_sec: int = 7200,
                poll_interval: int = 60,
                progress_cb: ProgressCb = None,
                seen_ts: set | None = None) -> list[str]:
    """Poll Slack thread for PD replies. Returns list of reply texts.
    PD 2026-06-07: pass a persistent `seen_ts` across revision rounds so each
    round only catches NEW replies (the propose→revise→re-confirm loop)."""
    from slack_sdk import WebClient
    client = WebClient(token=os.environ["SLACK_BOT_TOKEN"])
    channel = os.environ["SLACK_WORKROOM_CHANNEL"]
    bot_user_id = client.auth_test()["user_id"]

    deadline = time.time() + timeout_sec
    if seen_ts is None:
        seen_ts = {thread_ts}
    else:
        seen_ts.add(thread_ts)
    replies: list[str] = []

    while time.time() < deadline:
        try:
            resp = client.conversations_replies(channel=channel, ts=thread_ts)
            for msg in resp.get("messages", []):
                ts = msg["ts"]
                if ts in seen_ts:
                    continue
                seen_ts.add(ts)
                # Skip bot's own messages
                if msg.get("user") == bot_user_id or msg.get("bot_id"):
                    continue
                text = (msg.get("text") or "").strip()
                if text:
                    replies.append(text)
                    log.info("PD reply: %s", text[:100])
                    # Check for immediate approval signals
                    if text.lower() in APPROVE_SIGNALS:
                        if progress_cb:
                            progress_cb(":white_check_mark: PD 즉시 승인!")
                        return replies

            # Check for emoji reactions on the proposal (👍 = approve)
            for msg in resp.get("messages", []):
                if msg["ts"] == thread_ts:
                    reactions = msg.get("reactions", [])
                    for r in reactions:
                        if r["name"] in ("+1", "thumbsup", "white_check_mark"):
                            if progress_cb:
                                progress_cb(f":white_check_mark: PD 리액션 승인 (:{r['name']}:)")
                            return replies

        except Exception as e:
            log.warning("Poll error: %s", e)

        if replies:
            # Got feedback, return it
            return replies

        remaining = int(deadline - time.time())
        if progress_cb and remaining > 0:
            progress_cb(f":hourglass: PD 대기 중... ({remaining // 60}분 남음)")
        time.sleep(poll_interval)

    if progress_cb:
        progress_cb(":robot_face: 타임아웃 — 자동 승인으로 진행합니다.")
    return replies


# ──────────────────────────────────────────────────────────────────────
# LLM: finalize concepts with PD feedback
# ──────────────────────────────────────────────────────────────────────
def finalize_concepts(proposals: list[dict], pd_feedback: list[str]) -> list[dict]:
    """If PD gave feedback, use LLM to apply edits. Otherwise return as-is."""
    if not pd_feedback:
        return proposals

    # Filter out pure approval signals
    real_feedback = [f for f in pd_feedback if f.lower() not in APPROVE_SIGNALS]
    if not real_feedback:
        return proposals

    from agents.llm_cascade import call_text_cascade
    system_msg = (
        "You are the Producer for Ryani & Leo channel. "
        "Apply the PD's feedback to modify the video concept proposals. "
        "Return the updated JSON array (same format as input). "
        "Keep concepts the PD didn't mention unchanged. "
        "Output JSON only, no commentary."
    )
    user_msg = json.dumps({
        "original_proposals": proposals,
        "pd_feedback": real_feedback,
    }, ensure_ascii=False)
    text = call_text_cascade(system_msg, user_msg, max_tokens=4096).strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text[3:]
    if text.endswith("```"):
        text = text[:-3]
    return json.loads(text)


# ──────────────────────────────────────────────────────────────────────
# Produce: Writer batch → Cameraman render
# ──────────────────────────────────────────────────────────────────────
def _writeback_rf_asset_ids(con: sqlite3.Connection, card_id: str) -> int:
    """Persist the clip each RF cut ACTUALLY rendered from back into the card's
    payload cuts[].asset_id.

    PD 2026-09-10 root: the single-pass / story-first RF concept binds NO clip — the
    cameraman selects it at render time — so the card payload keeps cuts[] with
    asset_id=None. But EVERY RF dedup gate (`_recently_used_rf_assets`,
    `_scheduled_window_rf_assets`, `_recently_used_rf_primary_sessions`) keys on
    `cuts[].asset_id`, so they were BLIND to what a story-first episode used, and the
    same clip shipped two slots the same day (12:30 + 18:00 both used
    med_2026_08_16_125328). The cameraman already records the per-cut clip in the
    workdir's sources.json (in cut order); write it back onto the card cuts by index so
    the dedup gates can finally see it. Fills only MISSING asset_id — clip-first RF
    (which already carries asset_id) is untouched."""
    try:
        from agents.caption_salvage import _find_work_dir
        wd = _find_work_dir(card_id)
        if not wd:
            return 0
        srcs = json.loads((wd / "sources.json").read_text(encoding="utf-8"))
        ordered = [v for k, v in srcs.items() if not k.startswith("_")]
        row = con.execute("SELECT payload_json FROM cards WHERE card_id=?", (card_id,)).fetchone()
        if not row:
            return 0
        p = json.loads(row[0] or "{}")
        cuts = p.get("cuts") or []
        n = 0
        for i, c in enumerate(cuts):
            if c.get("asset_id"):
                continue
            src = ordered[i] if i < len(ordered) else None
            aid = (src or {}).get("asset_id")
            if aid:
                c["asset_id"] = aid
                n += 1
        if n:
            con.execute("UPDATE cards SET payload_json=? WHERE card_id=?",
                        (json.dumps(p, ensure_ascii=False), card_id))
            con.commit()
        return n
    except Exception as e:
        log.warning("RF asset_id writeback failed (%s): %s", card_id, e)
        return 0


def _render_realfootage_direct(concept: dict, target: dt.date,
                                con: sqlite3.Connection,
                                progress_cb: ProgressCb = None) -> Path | None:
    """Branch D (PD 2026-06-04): build a card directly from the single-pass
    real_footage concept (NO card-writer LLM, NO validator gauntlet) and
    render it. Preserves the grounded flowing captions verbatim."""
    import uuid
    from agents.writer import persist_card
    from agents.cameraman import render_card

    def _str(v):
        return v.get("ko") if isinstance(v, dict) else (v or "")

    title = _str(concept.get("title")) or "real_footage"
    cuts = concept.get("cuts") or []
    if not cuts:
        if progress_cb:
            progress_cb(":x: 단일-패스 컨셉에 cuts 없음")
        return None, None, None

    # PD 2026-10-29: HARD body-length cap. RF had crept to 32-44s (themed_compilation
    # over-stitching many clips with no total bound) — ~2× the ~20s Shorts format, so the
    # episodes dragged and killed retention ("내용 퀄 낮음"). Every RF technique funnels
    # through here, so cap ONCE at the chokepoint. PD 2026-11-10: _rf_cap_cuts now SHRINKS
    # durations to fit (preserving every beat down to the ~2.5s/caption legibility floor) and
    # drops a beat only when they genuinely can't all fit — the old drop-to-fit collapsed a
    # multi-moment memory mix toward 1 cut ([10,5,9]=24s kept only cut1). Cap = 18s body →
    # ~20-22s episode after the 1.5+2.5s bumpers: tight for Shorts, yet above the 16s
    # RF_MIN_SECONDS stub floor. Tunable via RF_BODY_MAX_SEC / RF_CUT_MIN_SEC.
    _body_cap = _rf_body_budget()
    _kept, _tot = _rf_cap_cuts(cuts, _body_cap)
    if len(_kept) < len(cuts):
        if progress_cb:
            progress_cb(f":scissors: 길이 컷: {len(cuts)}→{len(_kept)}컷 "
                        f"({_tot:.0f}s ≤ {_body_cap:.0f}s cap)")
        cuts = _kept
        concept = {**concept, "cuts": cuts}   # render_card(use_brain=False) reads concept['cuts']

    # PD 2026-12-21: AMPLIFIER FIX for the call-count inflation. An unavailable clip (orphan/
    # ghost, or a GCS-fetch miss) used to surface at render as asset_not_found → the episode
    # gutted → self-heal rerolled a WHOLE NEW concept, re-running the Writer/Director LLM stack
    # ("무비용"-labelled but each reroll is an LLM call). PD: "유령을 고르면 그냥 다른 걸 하면
    # 되잖아 — 왜 콜수를 늘리나." A missing clip is a CLIP-level problem, so give it a CLIP-level
    # response: pre-flight each cut and DROP the ones whose clip isn't renderable (not local AND
    # not on GCS), then render the SAME concept with the survivors — captions stay grounded (a
    # dropped cut takes its own caption, no mismatch), ZERO LLM. Only if NOTHING renders do we
    # fall through to the existing reroll. (content_gutted — coherence dropping cross-outing cuts
    # — is a CONCEPT-level defect and correctly still rerolls; this touches only missing files.)
    # RF_RENDER_CLIP_PREFLIGHT=0 reverts.
    if os.getenv("RF_RENDER_CLIP_PREFLIGHT", "1") != "0" and cuts:
        try:
            from pathlib import Path as _P
            from icloud import gcs as _pgcs
            _gon = _pgcs.enabled()
            _aids = [c.get("asset_id") for c in cuts
                     if isinstance(c, dict) and c.get("asset_id")]
            _fpmap = {}
            if _aids:
                _q = "(" + ",".join("?" * len(_aids)) + ")"
                for _a, _fp in con.execute(
                        f"SELECT asset_id, file_path FROM assets WHERE asset_id IN {_q}", _aids):
                    _fpmap[_a] = _fp

            def _cut_renderable(c) -> bool:
                _a = c.get("asset_id") if isinstance(c, dict) else None
                if not _a:
                    return True  # generated/non-asset cut — leave for render to handle
                _fp = _fpmap.get(_a)
                if _fp and _P(_fp).exists():
                    return True
                try:
                    return bool(_gon and _fp and _pgcs.exists(_fp))
                except Exception:
                    return False

            _rc = [c for c in cuts if _cut_renderable(c)]
            if len(_rc) < len(cuts):
                _dropped = len(cuts) - len(_rc)
                if progress_cb:
                    progress_cb(f":open_file_folder: 렌더 전 가용성 — 파일 없는 {_dropped}컷 드롭, "
                                f"같은 컨셉 유지 (재제안 없이); 남은 {len(_rc)}컷")
                log.info("RF render pre-flight: dropped %d unavailable-clip cut(s), kept %d "
                         "(same concept, no re-propose)", _dropped, len(_rc))
                cuts = _rc
                concept = {**concept, "cuts": cuts}
                if not cuts:
                    if progress_cb:
                        progress_cb(":x: 모든 컷의 클립이 가용 불가 — 재제안으로 폴백")
                    return None, None, None
        except Exception as _e:  # noqa: BLE001
            log.warning("RF render clip pre-flight skipped: %s", _e)

    tone = concept.get("tone")
    if isinstance(tone, str):
        tone = {"primary": tone, "intensity": 0.6}
    elif not isinstance(tone, dict):
        tone = {"primary": "warm", "intensity": 0.6}

    card = {
        "card_id": str(uuid.uuid4()),
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "author": "realfootage_singlepass",
        "card_type": "daily",
        "date": target.isoformat(),
        "theme": title,
        "title": title,
        "narrative_oneliner": _str(concept.get("narrative_oneliner")) or title,
        "render_style": "real_footage",
        "episode_format": "short",
        "tone": tone,
        "subjects": concept.get("subjects", ["leo"]),
        "duration_target_sec": sum(int(c.get("duration_seconds") or 4) for c in cuts) + 6,
        "writer_confidence": 0.85,
        "ask_pd": False,
        "cuts": cuts,
        "draft": {
            "title": title,
            "description": _str(concept.get("narrative_oneliner")) or title,
            "hashtags": ["#랴니", "#레오", "#일상"],
            "caption_burnin": title,
        },
    }

    run_cur = con.execute("INSERT INTO runs (agent, status) VALUES ('cameraman', 'running')")
    con.commit()
    persist_card(con, card, run_cur.lastrowid)
    con.execute("UPDATE cards SET state='approved', updated_at=datetime('now') WHERE card_id=?",
                (card["card_id"],))
    con.commit()

    if progress_cb:
        progress_cb(f":movie_camera: real_footage 렌더 시작: {title}")
    # use_brain=False — use the concept's cuts/asset_ids directly, no re-planning.
    from agents import stage_timing as _st
    import time as _t
    _render_t0 = _t.perf_counter()
    out = render_card(card["card_id"], progress_cb=progress_cb, use_brain=False,
                      concept=concept)

    # Persist the clips the cameraman actually selected back onto the card so the RF
    # dedup gates (which key on cuts[].asset_id) stop being blind to story-first
    # episodes (PD 2026-09-10 same-clip-two-slots root — see _writeback_rf_asset_ids).
    if out:
        _n_aid = _writeback_rf_asset_ids(con, card["card_id"])
        if _n_aid and progress_cb:
            progress_cb(f":link: 클립 dedup 기록: {_n_aid}컷 asset_id 저장")

    # PD 2026-06-06: real_footage was bypassing the Giri review gate entirely
    # (it goes through render_card directly, not render_with_retry). Run Giri on
    # the rendered episode, surface the verdict, persist the report. The retry
    # wrapper (_render_realfootage_with_retry) decides whether to re-generate.
    report = None
    if out:
        _giri_t0 = _t.perf_counter()
        report = _giri_review_realfootage(out, concept, target, progress_cb)
        _giri_s = _t.perf_counter() - _giri_t0
        _render_s = _t.perf_counter() - _render_t0 - _giri_s
        if _st.ENABLED:
            msg = (f":stopwatch: attempt split: render_card {_render_s:.0f}s · "
                   f"giri-review {_giri_s:.0f}s")
            log.info(msg)
            if progress_cb:
                progress_cb(msg)
    # #3: surface the Editor's intent↔footage verdict (persisted in render_meta) so the
    # retry wrapper can do an upstream re-propose on a `different_clip` mismatch.
    try:
        from agents.caption_salvage import _find_work_dir
        wd = _find_work_dir(card["card_id"])
        if wd:
            ep = json.loads((wd / "render_meta.json").read_text(
                encoding="utf-8")).get("_edit_plan")
            if ep:
                if isinstance(report, dict):
                    report["_edit_plan"] = ep
                elif report is None:
                    report = {"_edit_plan": ep}
    except Exception as e:
        log.warning("edit_plan surface failed: %s", e)
    return out, report, card["card_id"]


# Giri verdicts that count as "passed" (mirror reviewer.main exit logic).
GIRI_PASS_VERDICTS = ("업로드", "소폭 수정 후 업로드")


def _giri_feedback_to_text(report: dict) -> str:
    """Condense a Giri report into actionable Korean feedback for the writer."""
    if not report:
        return ""
    lines = []
    verdict = report.get("판정", "?")
    score = report.get("점수", "?")
    lines.append(f"기리 판정: {verdict} ({score}/10)")
    for m in (report.get("caption_vs_clip_mismatches") or [])[:6]:
        cn = m.get("cut_number", "?")
        cap = m.get("caption_text", "")
        real = m.get("what_clip_actually_shows", "")
        lines.append(f"- cut{cn} 캡션-클립 불일치: 캡션「{cap}」인데 실제로는 「{real}」")
    for key in ("개선점", "문제점", "이유", "총평"):
        v = report.get(key)
        if isinstance(v, list):
            for item in v[:5]:
                lines.append(f"- {key}: {item}")
        elif isinstance(v, str) and v.strip():
            lines.append(f"- {key}: {v.strip()[:200]}")
    return "\n".join(lines)


def _render_realfootage_with_retry(concept: dict, target: dt.date,
                                   con: sqlite3.Connection,
                                   context: dict,
                                   progress_cb: ProgressCb = None,
                                   max_attempts: int | None = None) -> Path | None:
    """PD 2026-06-06: real_footage MUST pass the Giri gate — if it fails, retry.
    Each retry re-runs the single-pass writer with the Giri feedback injected,
    then re-renders. Loops UNTIL it passes — PD does NOT tolerate low quality, so
    there is no small fixed cap (10, 100, however many it takes). A high safety
    ceiling (env RF_GIRI_MAX_ATTEMPTS, default 100) only prevents a true infinite
    loop / runaway cost if Giri can never be satisfied."""
    if max_attempts is None:
        # PD 2026-06-08: sane cap (was 100 — an unfixable Giri verdict looped for
        # hours and blocked the whole day's batch with 0 published).
        max_attempts = int(os.getenv("RF_GIRI_MAX_ATTEMPTS", "3"))
    cur_concept = concept
    last_out = None
    last_card_id = ""
    best_out = None
    best_card_id = ""
    best_key = (-1, -1)  # (intro_satisfied, score)
    attempt_outs: list = []   # PD 2026-06-08: every attempt writes episode_rf_*.mp4;
                              # delete the rejected ones so retries don't flood episodes/.
    out_to_card: dict = {}    # PD 2026-09-28: which card owns each attempt's mp4 — so _finish can
                              # repoint the WINNING card to the chosen file (see below).
    _editor_loops = 0         # #3: bounded (≤EDITOR_MAX_LOOPS) editor-driven re-proposes
                              # when the Editor says the CLIP can't deliver the intent.

    def _finish(chosen):
        # PD 2026-09-28: repoint the chosen file's card to it BEFORE cleanup. Root of the
        # recurring RF [ORPHAN-SKIP] no-card-for-output (9/29 21:00): salvage repoints card A to
        # …_salvaged.mp4, but when the loop then ships a DIFFERENT (pre-salvage) attempt of the
        # SAME card A as best_out, card A points at the salvaged file, not the chosen one →
        # _auto_upload_episode's lookup-by-output_video_path misses → slot ships empty. One card
        # can only point at one path; force it to the chosen path so the upload choke finds it.
        if chosen is not None:
            _cid = out_to_card.get(str(chosen))
            if _cid:
                try:
                    con.execute("UPDATE cards SET output_video_path=?, "
                                "updated_at=datetime('now') WHERE card_id=?", (str(chosen), _cid))
                    con.commit()
                except Exception as e:
                    log.warning("_finish: could not repoint card %s → %s: %s", _cid, chosen, e)
        for p in attempt_outs:
            try:
                if chosen is None or str(p) != str(chosen):
                    Path(p).unlink(missing_ok=True)
            except Exception:
                pass
        return chosen

    def _score_of(report) -> int:
        try:
            return int(report.get("점수") or report.get("score") or 0)
        except (TypeError, ValueError):
            return 0

    # PD 2026-06-08: on launch intro days the writer drifted to an outdoor-walk
    # story instead of a self-intro. Enforce: an intro day's concept MUST read as
    # a self-introduction (1인칭 자기소개 captions), else re-propose.
    intro_day = False
    try:
        from agents import arc as _arcchk
        intro_day = _arcchk._launch_intro_directive(target.isoformat(), "real_footage") is not None
    except Exception:
        pass

    def _is_self_intro(c: dict) -> bool:
        import re as _re
        blob = " ".join(
            (cap.get("ko", "") or "")
            for cut in (c.get("cuts") or []) for cap in (cut.get("captions") or []))
        # self-intro markers: greeting + first-person + age/identity
        pats = ["안녕", "나는", "저는", "소개", "예요", "이에요", "랴니예요", "레오예요"]
        hits = sum(1 for p in pats if p in blob)
        has_age = bool(_re.search(r"\d+\s*(살|개월)", blob))
        return hits >= 2 or (hits >= 1 and has_age)

    def _arc(card_id):
        # PD 2026-06-06: record the actually-rendered concept into the unified
        # arc ledger so the next directive (av+rf) builds on it.
        try:
            from agents import arc as _arcmod
            title = cur_concept.get("title")
            title = title.get("ko") if isinstance(title, dict) else (title or "real_footage")
            _arcmod.record_episode(con, card_id=card_id or "", date=target.isoformat(),
                                   render_style="real_footage", title=title,
                                   concept=cur_concept)
        except Exception as e:
            log.warning("arc record (rf) failed: %s", e)

    import time as _time
    _slot_deadline = _time.time() + int(os.getenv("RF_SLOT_MAX_SECONDS", "900"))
    for attempt in range(1, max_attempts + 1):
        # HARD wall-clock cap (PD 2026-09-11 runaway): each RF attempt is a SLOW streamed
        # Anthropic re-write + render + Giri, so a slot that keeps failing Giri can grind for
        # hours (the 8h batch: ~5 attempts × 3 RF slots × 3 self-heal rounds of slow attempts).
        # Past the per-slot deadline, STOP retrying and ship the best attempt so far (or leave
        # empty) — a mediocre/empty slot beats an all-day batch runaway. RF_SLOT_MAX_SECONDS reverts.
        if attempt > 1 and _time.time() > _slot_deadline:
            # PD 2026-11-17 junk-gate (same rule as exhaustion): on timeout, don't ship a
            # sub-floor best-effort — an empty slot beats a Giri-failed episode.
            _to_best = best_out or last_out
            if _to_best and float(best_key[1] or 0) < float(os.getenv("RF_BESTEFFORT_FLOOR", "7")):
                if progress_cb:
                    progress_cb(f":alarm_clock: RF 슬롯 시간초과 · 최고 {best_key[1]}/10 < floor — 슬롯 비움(junk 금지)")
                return _finish(None)
            if progress_cb:
                progress_cb(f":alarm_clock: RF 슬롯 시간초과 — 재시도 중단, 최고 결과 사용(시도 {attempt-1})")
            return _finish(_to_best)
        if progress_cb:
            progress_cb(f":repeat: real_footage 시도 {attempt}/{max_attempts}")
        # PD 2026-11-30: compose the two-pet split on the FINAL concept that actually renders.
        # The editor/Giri re-propose above rebuilds cur_concept, dropping a split composed at
        # propose time — so re-apply here (self-gated: no-op unless it reads as a both-pet
        # contrast with no split yet) so "조건 오면 해봐야지" survives to the render.
        _autocompose_rf_split(cur_concept, progress_cb)
        out, report, card_id = _render_realfootage_direct(cur_concept, target, con, progress_cb)
        last_out = out or last_out
        last_card_id = card_id or last_card_id
        if out:
            attempt_outs.append(out)
            if card_id:
                out_to_card[str(out)] = card_id
        # track best-scoring attempt so we ship the best after the cap (not last).
        # NEVER track a face-violating attempt as best — a human face must not ship.
        intro_ok = (not intro_day) or _is_self_intro(cur_concept)
        # best key = (intro-satisfied, score) so on intro days a self-intro always
        # beats a non-intro, but a non-intro is still kept as last-resort.
        if out and not (report or {}).get("_face_violation"):
            key = (1 if intro_ok else 0, _score_of(report or {}))
            if key > best_key:
                best_key, best_out, best_card_id = key, out, card_id
        verdict = (report or {}).get("판정", "")
        # #3 upstream loop: if the Editor judged the CLIP itself can't deliver the
        # intent (different_clip), exclude that asset + re-propose with the editor's
        # note — BEFORE accepting/salvaging this render. Bounded to EDITOR_MAX_LOOPS.
        _mm = ((report or {}).get("_edit_plan") or {}).get("intent_mismatch") or {}
        if (str(_mm.get("suggestion", "")).startswith("different_clip")
                and _editor_loops < int(os.getenv("EDITOR_MAX_LOOPS", "1"))
                and attempt < max_attempts):
            _editor_loops += 1
            _bad = _mm.get("asset_id") or ""
            if _bad:
                context.setdefault("exclude_asset_ids", [])
                if _bad not in context["exclude_asset_ids"]:
                    context["exclude_asset_ids"].append(_bad)
            _enote = (f"[편집자 피드백] 이 클립({_bad})로는 의도를 담을 수 없다. 화면은 "
                      f"실제로 「{_mm.get('what_footage_shows','')}」인데 의도는 "
                      f"「{_mm.get('what_intent_said','')}」였다. 다른 클립으로 다시 써라.")
            if progress_cb:
                progress_cb(f":scissors: 편집자: 클립 부적합 → 다른 클립 재제안 "
                            f"({_editor_loops}/{os.getenv('EDITOR_MAX_LOOPS','1')})")
            try:
                new_concepts = _propose_realfootage_singlepass(
                    target, context, progress_cb, prior_feedback=_enote)
                if new_concepts:
                    cur_concept = new_concepts[0]
            except Exception as e:
                log.warning("editor re-propose failed: %s", e)
            continue  # render the new concept on the next attempt
        if not report:
            # Review unavailable (e.g., no API key) — don't loop blindly.
            log.warning("Giri report unavailable — accepting attempt %d", attempt)
            _arc(card_id)
            return _finish(out)
        if verdict in GIRI_PASS_VERDICTS and intro_ok:
            if progress_cb:
                progress_cb(f":white_check_mark: 기리 통과 (시도 {attempt}): {verdict}")
            _arc(card_id)
            return _finish(out)
        if verdict in GIRI_PASS_VERDICTS and not intro_ok and progress_cb:
            progress_cb(":repeat: 기리는 통과했지만 자기소개 회차가 아님 — 재생성")
        # PD 2026-06-11 캡션-salvage: a caption-shaped Giri fail does NOT need a full
        # re-render. Rewrite the captions on THIS already-rendered episode (VLM ground-
        # truth, no Seedance) and re-review before spending another render attempt.
        if out and intro_ok and verdict not in GIRI_PASS_VERDICTS:
            try:
                from agents import caption_salvage as _csv
                if _csv.is_caption_fixable(report):
                    salv = _csv.salvage(card_id, report, progress_cb=progress_cb)
                    if salv and Path(salv).exists():
                        attempt_outs.append(salv)
                        out_to_card[str(salv)] = card_id
                        srep = _giri_review_realfootage(salv, cur_concept, target, progress_cb)
                        sverdict = (srep or {}).get("판정", "")
                        if sverdict in GIRI_PASS_VERDICTS:
                            if progress_cb:
                                progress_cb(f":white_check_mark: 캡션-salvage 후 기리 통과: {sverdict}")
                            _arc(card_id)
                            return _finish(salv)
                        if srep and not srep.get("_face_violation"):
                            skey = (1 if intro_ok else 0, _score_of(srep))
                            if skey > best_key:
                                best_key, best_out, best_card_id = skey, salv, card_id
            except Exception as e:
                log.warning("caption salvage attempt (rf) failed: %s", e)
        if attempt >= max_attempts:
            # Never ship a face-violating episode — if every attempt had a face,
            # best_out is None → skip this slot entirely (no episode > a face).
            if best_out is None:
                if progress_cb:
                    progress_cb(f":no_entry: {max_attempts}회 모두 얼굴 노출/렌더 실패 — 슬롯 비움(발행 안 함)")
                log.warning("real_footage: all %d attempts face-violating/failed — skipping slot",
                            max_attempts)
                return _finish(None)
            # PD 2026-11-17 junk-gate: reaching exhaustion means NO attempt passed Giri
            # (a passing verdict returns early above). The old code still shipped the
            # best-SCORING fail — that is exactly how a 3-4/10 fabrication went public
            # (호수 풍경에 "랴니가 물 좋아해요" 4/10, 위글 컨셉≠가을산책 footage 3/10). "junk
            # 금지": only ship a best-effort that clears a quality floor; below it leave the
            # slot EMPTY (빈 슬롯 > 검수 실패본 — selfheal/다음 배치가 다시 채운다).
            # RF_BESTEFFORT_FLOOR=0 restores the old always-ship behavior.
            _floor = float(os.getenv("RF_BESTEFFORT_FLOOR", "7"))
            _best_score = float(best_key[1] or 0)
            if _best_score < _floor:
                if progress_cb:
                    progress_cb(f":no_entry: 기리 미통과 {max_attempts}회 · 최고 {best_key[1]}/10 < {_floor:.0f} — 슬롯 비움(junk 금지)")
                log.warning("real_footage: best %.0f/10 < floor %.0f after %d attempts — skipping slot (no junk)",
                            _best_score, _floor, max_attempts)
                return _finish(None)
            if progress_cb:
                progress_cb(f":warning: 기리 미통과 {max_attempts}회 — 최고({'자기소개' if best_key[0] else '일반'} {best_key[1]}/10, ≥{_floor:.0f} floor) 결과 사용")
            log.warning("real_footage failed Giri after %d attempts — shipping best %s (>= floor)",
                        max_attempts, best_key)
            _arc(best_card_id)
            return _finish(best_out)
        # Re-propose with feedback and retry.
        feedback = _giri_feedback_to_text(report)
        if intro_day and not intro_ok:
            feedback = ("[자기소개 회차 강제] 이번 회차는 반드시 캐릭터 '자기소개'다. "
                        "산책/먹방/일상 관찰 스토리로 빠지지 마라. 캡션은 1인칭 자기소개"
                        "('안녕! 나는 레오예요, 사춘기 고양이예요' / '나는 랴니, 11살 누나')로 써라. "
                        "실제 클립이 산책이어도 자기소개 톤으로 프레이밍하라.\n") + feedback
        if progress_cb:
            progress_cb(f":arrows_counterclockwise: 기리 미통과({verdict}) — 피드백 반영 재생성")
        try:
            # PD 2026-06-13: the Giri retry must ALSO satisfy the MACRO Reviewer — else a
            # Giri-"safe" re-proposal drifts back to a recently-shipped theme (the nap
            # montage Giri loves). Inject macro context so the writer avoids repetition,
            # then Reviewer-gate the re-proposal (bounded, so freshness ⊻ quality can't
            # loop forever).
            from agents import reviewer_macro as _rv
            _macro = _rv.fetch_macro_context(con)
            context["macro_context"] = _rv.macro_context_text(_macro)
            new_concepts = _propose_realfootage_singlepass(
                target, context, progress_cb, prior_feedback=feedback)
            for _r in range(int(os.getenv("REVIEWER_RETRY_REWRITES", "2"))):
                if not new_concepts:
                    break
                _v = _rv.run_reviewer(new_concepts, _macro, "real_footage", progress_cb)
                if _v.get("pass"):
                    break
                new_concepts = _propose_realfootage_singlepass(
                    target, context, progress_cb,
                    prior_feedback=feedback + "\n[Reviewer 거시 — 최근 업로드와 차별화] "
                    + (_v.get("rewrite_directive") or ""))
            if new_concepts:
                cur_concept = new_concepts[0]
        except Exception as e:
            log.warning("re-propose failed (%s) — keeping prior concept", e)
    return _finish(last_out)


def _giri_review_realfootage(video: Path, concept: dict, target: dt.date,
                             progress_cb: ProgressCb = None) -> dict | None:
    """Run the Giri review agent on a rendered real_footage episode and save
    the report as an artifact. Non-fatal: logs + returns None on any failure."""
    try:
        from agents.reviewer import review as giri_review

        def _capstr(cut):
            caps = cut.get("captions") or []
            ko = " / ".join(c.get("ko", "") for c in caps if c.get("ko"))
            return ko or cut.get("action", "")

        storyboard = [
            {"beat": c.get("beat", f"cut{i+1}"),
             "description": f"{c.get('action','')} | 캡션: {_capstr(c)}"}
            for i, c in enumerate(concept.get("cuts") or [])
        ]
        if progress_cb:
            progress_cb(":mag: 기리 검수 중 (real_footage)...")
        report = giri_review(video, storyboard=storyboard, concept=concept)
        # PD 2026-06-08 HARD RULE: no human face may ship. The review VLM under-
        # reports faces (called a bench man "lower body"), so run a dedicated
        # dense face scan — but ONLY when some cut's clip has a human (else skip
        # the ~30s cost). A detected face forces 수정 필요 + _face_violation, and
        # the retry loop will NOT publish a face-violating episode.
        try:
            con_fc = _db()
            has_human_cut = False
            for c in concept.get("cuts") or []:
                aid = c.get("asset_id")
                if not aid:
                    continue
                r = con_fc.execute("SELECT has_human FROM assets WHERE asset_id=?", (aid,)).fetchone()
                if r and r[0]:
                    has_human_cut = True
                    break
            if has_human_cut:
                from agents.facecheck import video_has_face
                if progress_cb:
                    progress_cb(":detective: 얼굴 노출 검사 중 (has_human 컷 있음)...")
                face, _n = video_has_face(video)
                # PD 2026-06-12: the dense scan short-circuits on ONE frame and has
                # false-positived (called legs/lower-body a face) — that forced a
                # clean 업로드 episode (164341, Giri 9/10, "최소수정안 없음") into a worse
                # re-render. When the Giri LLM ITSELF concluded upload-clean (no
                # human-face problem), require a STRICTER confirmation (≥2 frames)
                # before invoking the HARD face rule.
                if face:
                    _giri_clean = (str(report.get("최종_결정", "")).strip() == "업로드"
                                   and "얼굴" not in str(report.get("가장_큰_문제", "")))
                    if _giri_clean:
                        face, _n = video_has_face(video, min_hits=2)
                        if not face and progress_cb:
                            progress_cb(":mag: 얼굴 1프레임 의심됐으나 정밀확인(≥2프레임) 미검출 "
                                        "+ Giri 업로드판정 — 오탐 처리(업로드 유지)")
                if face:
                    report["판정"] = "수정 필요"
                    report["_face_violation"] = True
                    report["가장_큰_문제"] = "인간 얼굴 노출 — crop 실패 (HARD RULE)"
                    report.setdefault("개선점", [])
                    if isinstance(report.get("개선점"), list):
                        report["개선점"].insert(0, "인간 얼굴 노출 — crop_out 강화 또는 해당 클립 교체")
                    if progress_cb:
                        progress_cb(":no_entry: 얼굴 노출 감지 — 발행 차단")
        except Exception as e:
            log.warning("face check failed (non-fatal): %s", e)
        score = report.get("점수", "?")
        verdict = report.get("판정", "?")
        mismatches = report.get("caption_vs_clip_mismatches") or []
        # PD 2026-06-06: post the SAME formatted Giri report ai_vtuber posts, so
        # real_footage leaves the same rich Slack log (was just a one-liner).
        if progress_cb:
            try:
                from agents.reviewer import format_slack_report
                progress_cb(format_slack_report(report))
            except Exception:
                progress_cb(f":clipboard: 기리 판정: {verdict} ({score}/10)"
                            + (f" — 캡션-클립 불일치 {len(mismatches)}건" if mismatches else ""))
        log.info("Giri real_footage: %s (%s/10), %d caption mismatches",
                 verdict, score, len(mismatches))
        # Persist as artifact (PD: 단계별 산출물 추적).
        try:
            art_dir = ROOT / "data" / "output" / "artifacts"
            art_dir.mkdir(parents=True, exist_ok=True)
            ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
            art = art_dir / f"giri_realfootage_{target.isoformat()}_{ts}.json"
            # default=str: the reviewer mixes numpy scalars (image-similarity
            # metrics) into the report, which plain json.dumps rejects.
            art.write_text(json.dumps({
                "stage": "giri_review_realfootage",
                "video": str(video),
                "score": score,
                "verdict": verdict,
                "report": report,
            }, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
            log.info("artifact saved: %s", art.name)
        except Exception as e:
            log.warning("giri artifact save failed: %s", e)
        return report
    except Exception as e:
        log.warning("Giri review (real_footage) failed: %s", e)
        if progress_cb:
            progress_cb(f":warning: 기리 검수 실패(무시하고 진행): {str(e)[:100]}")
        return None


def produce_and_render(concepts: list[dict], target: dt.date,
                       progress_cb: ProgressCb = None,
                       dry_run: bool = False) -> list[Path]:
    """Generate cards via Writer and render via Cameraman for each concept."""
    from agents.writer import call_llm, validate_card, persist_card
    from agents.cameraman import render_card

    con = _db()
    outputs = []

    for i, concept in enumerate(concepts, 1):
        gen_mode = concept.get("generation_mode", "")

        # Cameraman Validator gate (PD 2026-06-02): if verdict='blocked',
        # skip this concept before spending Seedance $$$. revise = log + go.
        validation = concept.get("cameraman_validation") or {}
        verdict = validation.get("verdict", "")
        if verdict == "blocked":
            issues = validation.get("issues") or []
            tier1 = [iss for iss in issues if iss.get("tier") == 1]
            log.warning(
                "Cameraman Validator BLOCKED concept '%s' — %d Tier-1 issues: %s",
                concept.get("title", "?")[:60], len(tier1),
                [(iss.get("cut_tag"), iss.get("type"), iss.get("description")[:80])
                 for iss in tier1[:3]],
            )
            if progress_cb:
                progress_cb(
                    f":no_entry: [{i}/{len(concepts)}] Validator blocked: "
                    f"{validation.get('summary','')[:80]} — concept 건너뜀"
                )
            continue
        elif verdict == "revise":
            log.info("Cameraman Validator REVISE: proceeding but logging "
                     "%d issues for next iteration",
                     len(validation.get("issues") or []))
            if progress_cb:
                progress_cb(
                    f":warning: [{i}/{len(concepts)}] Validator revise "
                    f"({validation.get('score_1_10','?')}/10) — 진행은 함"
                )

        # ── Photo Selection: ALWAYS run, even for t2v (as background reference) ──
        if progress_cb:
            progress_cb(f":camera: [{i}/{len(concepts)}] 배경 참조용 사진 선정 중: {concept.get('title', '?')}")
        try:
            from agents.photo_selector import select_photos
            selected = select_photos(concept, n_select=10)
            if selected:
                if gen_mode == "text_to_video":
                    # t2v: photos are BACKGROUND REFERENCE only — inject scene_description
                    # into veo_prompt so it describes REAL backgrounds, not imagined ones
                    bg_descriptions = []
                    for sel in selected[:5]:
                        desc = sel.get("scene_description", sel.get("caption_ko", ""))
                        bg = sel.get("background", "")
                        if desc or bg:
                            bg_descriptions.append(f"{desc} (배경: {bg})" if bg else desc)
                    if bg_descriptions:
                        concept["_background_references"] = bg_descriptions
                        if progress_cb:
                            progress_cb(f":house: 실제 배경 참조 {len(bg_descriptions)}개 수집")
                else:
                    # i2v / ref / interp: photos are pose/background reference.
                    # Map photos onto Director-authored cuts ONLY — do NOT
                    # silently append spurious cuts that lack Director metadata
                    # (seedance_mode, motion_prompt, regen_prompt). Extra photos
                    # beyond the cut count are discarded; the cuts the Director
                    # designed are the source of truth.
                    #
                    # PD 2026-06-02 CRITICAL FIX: previously this loop wrote
                    # `concept["cuts"][j]["asset_id"] = sel.get("asset_id")`
                    # UNCONDITIONALLY, silently replacing Writer's clip pick
                    # with whatever photo_selector chose. Validator had already
                    # approved based on Writer's asset_id (which matched the
                    # Writer's action), then photo_selector swapped in a
                    # different clip — captions described X, video showed Y.
                    # Root cause of every "왜 캡션이랑 영상이 안 맞아?" complaint
                    # in this debugging session. Now: only set asset_id if
                    # Writer left it blank.
                    cut_count = len(concept.get("cuts", []))
                    for j, sel in enumerate(selected[:cut_count]):
                        cut = concept["cuts"][j]
                        if not cut.get("asset_id"):
                            cut["asset_id"] = sel.get("asset_id")
                        # PD 2026-06-02: stamp asset's location_type onto the
                        # cut so Caption Agent + Validator can detect space
                        # transitions and demand narrator bridges. Only when
                        # we're using photo_selector's pick (Writer's pick
                        # already has its own location_type stamped earlier).
                        if not cut.get("location_type"):
                            loc = sel.get("location_type") or ""
                            if loc:
                                cut["location_type"] = loc
                                cur_space = (cut.get("space") or "").lower()
                                if not cur_space or cur_space not in loc.lower() and loc.lower() not in cur_space:
                                    cut["space"] = loc
                        if not cut.get("description") and sel.get("caption_ko"):
                            cut["description"] = sel["caption_ko"]
                    extras = max(0, len(selected) - cut_count)
                    if progress_cb:
                        msg = f":white_check_mark: {min(len(selected), cut_count)}장 선정 완료"
                        if extras:
                            msg += f" ({extras}장은 컷 수 초과로 제외)"
                        progress_cb(msg)
        except Exception as e:
            log.warning("Photo selection failed: %s", e)
            if progress_cb:
                progress_cb(f":warning: 사진 선정 실패: {str(e)[:100]}")

        # Branch D (PD 2026-06-04): real_footage bypasses the card-writer LLM
        # entirely. The single-pass storyteller already produced grounded
        # flowing captions + cuts. Re-writing through writer_system.md was
        # re-dramatizing them ("식탁 위의 범인 (대반전)"). Build the card
        # directly from the concept, preserving title/captions/cuts verbatim.
        if (concept.get("render_style") or "").lower() == "real_footage":
            if progress_cb:
                progress_cb(f":zap: [{i}/{len(concepts)}] real_footage 직접 카드화 (card-writer 우회) + 기리 retry")
            try:
                # PD 2026-06-06: render with the Giri-driven retry loop. context
                # is rebuilt so a retry can re-run the single-pass writer with
                # the failed attempt's Giri feedback injected.
                rf_context = _gather_context(con, target)
                # PD 2026-06-11: carry the batch exclusions (stamped by launch onto
                # the concept) into the retry context, so a Giri-retry re-propose
                # keeps avoiding the other slot's clips (else 시도2 re-picked them).
                _bx = concept.get("_batch_exclude_asset_ids")
                if _bx:
                    rf_context["exclude_asset_ids"] = sorted(
                        set(rf_context.get("exclude_asset_ids") or []) | set(_bx))
                out = _render_realfootage_with_retry(
                    concept, target, con, rf_context, progress_cb)
                if out:
                    outputs.append(out)
            except Exception as e:
                log.exception("real_footage direct render failed: %s", e)
                if progress_cb:
                    progress_cb(f":x: real_footage 렌더 실패: {str(e)[:150]}")
            continue

        if progress_cb:
            progress_cb(f":pencil: [{i}/{len(concepts)}] Writer 카드 생성: {concept.get('title', '?')}")

        # Build a hint-enriched user prompt for the Writer
        hint = {
            "instructions": (
                "Produce one Concept Card v2 JSON for the given concept. "
                "Keep ALL string fields SHORT — maxLength limits are hard caps. "
                "rationale/notes max 80 chars. No optional fields unless essential. "
                "Omit sticker_additions and hero_motion unless explicitly needed."
            ),
            "target_date": target.isoformat(),
            "concept_hint": concept,
        }

        try:
            system = (ROOT / "prompts" / "writer_system.md").read_text(encoding="utf-8")
            from agents.writer import strip_fences
            card = None
            for attempt in range(3):
                os.environ["WRITER_MAX_TOKENS"] = "16384"
                card_text = call_llm(system, json.dumps(hint, ensure_ascii=False))
                try:
                    card = json.loads(strip_fences(card_text))
                    break
                except json.JSONDecodeError:
                    log.warning("JSON parse failed (attempt %d), retrying...", attempt + 1)
            if card is None:
                # PD 2026-06-08: the card-writer LLM returning bad JSON (esp. when
                # network degradation forces the Anthropic fallback) used to KILL
                # the whole av slot. The Writer/Director concept already has the
                # cuts/title/etc., so build the card straight from it (like rf's
                # Branch D bypass) — the setdefault + concept-propagation below
                # fill the rest. av no longer dies on a flaky card-writer response.
                log.warning("card-writer JSON failed — building card from concept directly")
                if progress_cb:
                    progress_cb(":wrench: card-writer JSON 실패 — 컨셉으로 직접 카드화(폴백)")
                card = {}

            # Fill in defaults that the LLM may omit
            import uuid
            card.setdefault("card_id", str(uuid.uuid4()))
            card.setdefault("created_at", dt.datetime.now(dt.timezone.utc).isoformat())
            card.setdefault("author", "writer_agent")
            card.setdefault("date", target.isoformat())
            card.setdefault("theme", concept.get("title", "untitled"))
            card.setdefault("card_type", "daily")
            # Force valid card_type
            if card.get("card_type") not in ("daily", "memory_lane"):
                card["card_type"] = "daily"
            card.setdefault("narrative_oneliner", concept.get("title", ""))
            card.setdefault("duration_target_sec", 20)
            card.setdefault("writer_confidence", 0.8)
            card.setdefault("ask_pd", False)
            card.setdefault("fallback_plan", "이전 에셋으로 대체")
            card.setdefault("ai_augmentation", {"needed": False, "type": "none"})

            # tone: Director v2 sometimes emits a bare string ('warm' / 'fun');
            # downstream persist_card calls tone.get(), so coerce to dict shape.
            tone_val = card.get("tone")
            if isinstance(tone_val, str):
                card["tone"] = {"primary": tone_val, "intensity": 0.7}
            elif not isinstance(tone_val, dict):
                card["tone"] = {"primary": "warm", "intensity": 0.7}
            else:
                card["tone"].setdefault("primary", "warm")
                card["tone"].setdefault("intensity", 0.7)

            # background_plan: setdefault won't merge required sub-keys into
            # a partial dict from the Director. Merge each required field.
            bg_defaults = {
                "target_background_id": "auto",
                "perceptual_hash": "0000000000000000",
                "differs_from_previous": True,
                "week_distribution_check": "pass",
            }
            bg = card.get("background_plan")
            if not isinstance(bg, dict):
                card["background_plan"] = dict(bg_defaults)
            else:
                for k, v in bg_defaults.items():
                    bg.setdefault(k, v)

            # recommended_assets: Writer v2 often writes role as free text
            # ('intro hero — Leo on sofa stretching'). Schema enum requires
            # one of: primary / supporting / transition / fallback. Coerce.
            assets = card.get("recommended_assets")
            if not isinstance(assets, list):
                card["recommended_assets"] = []
            else:
                for idx, a in enumerate(assets):
                    if not isinstance(a, dict):
                        continue
                    r = a.get("role")
                    if r not in ("primary", "supporting", "transition", "fallback"):
                        a["role"] = "primary" if idx == 0 else "supporting"
            # draft: same partial-dict merge problem as background_plan —
            # Director may write only some fields, setdefault doesn't fill the
            # rest. Merge required sub-fields in.
            draft_defaults = {
                "title": concept.get("title", "Ryani & Leo"),
                "description": concept.get("title", ""),
                "hashtags": ["#랴니", "#레오", "#펫"],
                "caption_burnin": concept.get("title", ""),
            }
            d = card.get("draft")
            if not isinstance(d, dict):
                card["draft"] = dict(draft_defaults)
            else:
                for k, v in draft_defaults.items():
                    d.setdefault(k, v)

            # Override render_style from concept
            card["render_style"] = concept.get("render_style")
            card["date"] = target.isoformat()
            # Producer cards skip PD review — go straight to approved
            card["ask_pd"] = False

            # Propagate episode_format + one-take consolidated cuts from the
            # Writer/Director concept. The card-writer LLM stage tends to
            # re-expand cuts back to "shorts = 4 cuts", which defeats the
            # one-take pivot. Source-of-truth = the concept that came out of
            # _consolidate_short_to_one_take.
            if concept.get("episode_format"):
                card["episode_format"] = concept["episode_format"]
            # Propagate scene/time context from concept — the LLM card stage
            # tends to drop these fields. Cameraman + writer_director need
            # them for scene_setter caption, set_library lookup, etc.
            for field in ("episode_time", "episode_date", "set_anchor",
                          "set_description", "chain_mode", "wink_subject"):
                if concept.get(field):
                    card[field] = concept[field]
            concept_cuts = concept.get("cuts") or []
            if concept_cuts:
                card["cuts"] = concept_cuts
                if concept.get("episode_format") == "short":
                    card["duration_target_sec"] = (
                        sum(int(c.get("target_duration_seconds")
                                or c.get("duration_seconds") or 5)
                            for c in concept_cuts) + 6  # ~6s bumpers
                    )

            errors = validate_card(card)
            if errors:
                log.warning("Card validation errors: %s", errors[:3])

            if not dry_run:
                run_cur = con.execute(
                    "INSERT INTO runs (agent, status) VALUES ('writer', 'running')"
                )
                con.commit()
                persist_card(con, card, run_cur.lastrowid)
                con.execute(
                    "UPDATE cards SET state='approved', updated_at=datetime('now') WHERE card_id=?",
                    (card["card_id"],),
                )
                con.commit()
                log.info("Card %s state=approved", card["card_id"][:16])

                # Render with auto-retry loop
                if progress_cb:
                    progress_cb(f":movie_camera: [{i}/{len(concepts)}] 렌더 + 검수 루프: {concept.get('title', '?')}")
                try:
                    from agents.retry_loop import render_with_retry
                    # PD 2026-06-08/10 COST CONTROL: each av retry re-renders ALL
                    # Seedance i2v cuts (real $) — and that COMPOUNDS with the per-cut
                    # gate retries and the self-heal rounds (the 6/10 test hit ~246
                    # Seedance cuts = ~$100 when this was 3). Back to 1: a Giri-failed
                    # AV is saved for PD review (not re-rendered ×N). Cheap recovery
                    # (Validator-block re-propose, no Seedance) lives in launch's slot
                    # loop; the hard SEEDANCE_MAX_CALLS ceiling backstops everything.
                    out, review_report = render_with_retry(
                        card["card_id"], concept,
                        # PD 2026-06-10: 0 = render ONCE, no whole-episode re-render
                        # (that redid all 6 cuts incl. their per-cut heals — the cost
                        # multiplier). A Giri-fail is SAVED for PD review (save-AV),
                        # not re-rendered. Per-cut quality = _gate_and_heal (1 try).
                        max_retries=int(os.getenv("AV_MAX_RETRIES", "0")),
                        progress_cb=progress_cb,
                    )
                    # PD 2026-06-10: an AV render that PASSED Giri publishes; one that
                    # rendered but FAILED Giri must NOT auto-publish (junk) — but the
                    # mp4 must be SAVED, not discarded, so PD can review/salvage it.
                    # render_with_retry leaves the file on disk; we surface its path and
                    # keep it out of `outputs` (publish list) when the verdict failed.
                    _verdict = (review_report or {}).get("판정", "")
                    _passed = _verdict in GIRI_PASS_VERDICTS if review_report else bool(out)
                    if out and _passed:
                        outputs.append(out)
                        try:
                            con.execute("UPDATE episode_stories SET use_count = use_count + 1")
                            con.commit()
                        except Exception:
                            pass
                    elif out:
                        # PD 2026-06-11 캡션-salvage: before saving an AV render as
                        # "failed", check if Giri failed only on CAPTIONS — if so,
                        # rewrite the captions on this render (no Seedance) and re-review.
                        # A pass → publish; else fall through to save-for-PD.
                        salvaged = False
                        try:
                            from agents import caption_salvage as _csv
                            if _csv.is_caption_fixable(review_report):
                                salv = _csv.salvage(card["card_id"], review_report,
                                                    progress_cb=progress_cb)
                                if salv and Path(salv).exists():
                                    from agents.reviewer import review as _giri_av
                                    srep = _giri_av(salv,
                                                    storyboard=concept.get("cuts", []),
                                                    concept=concept)
                                    if (srep or {}).get("판정") in GIRI_PASS_VERDICTS:
                                        outputs.append(salv)
                                        salvaged = True
                                        if progress_cb:
                                            progress_cb(f":white_check_mark: AV 캡션-salvage "
                                                        f"후 기리 통과 → 게시: {salv}")
                        except Exception as e:
                            log.warning("AV caption salvage failed: %s", e)
                        # rendered but not publishable — saved for PD review
                        if not salvaged:
                            try:
                                from pathlib import Path as _P
                                if _P(out).exists() and progress_cb:
                                    progress_cb(f":floppy_disk: AV 영상 저장됨(미게시, 검수 "
                                                f"'{_verdict or '미통과'}'): {out}")
                            except Exception:
                                pass
                except ImportError:
                    # Fallback if retry_loop not available
                    out = render_card(card["card_id"], progress_cb=progress_cb, use_brain=True, concept=concept)
                    outputs.append(out)
            else:
                log.info("[dry-run] Would produce card: %s", card.get("theme"))

        except Exception as e:
            log.exception("Failed to produce concept %d: %s", i, concept.get("title"))
            if progress_cb:
                progress_cb(f":x: {i}편 실패: {str(e)[:200]}")

    return outputs


# ──────────────────────────────────────────────────────────────────────
# Photo reminder
# ──────────────────────────────────────────────────────────────────────
def send_photo_reminder() -> None:
    """Post a photo upload reminder to the workroom."""
    from slack_sdk import WebClient
    client = WebClient(token=os.environ["SLACK_BOT_TOKEN"])
    channel = os.environ.get("SLACK_WORKROOM_CHANNEL")
    if not channel:
        return
    hour = dt.datetime.now(KST).hour
    if hour < 10:
        greeting = "좋은 아침이에요!"
    elif hour < 15:
        greeting = "점심 잘 드셨나요?"
    else:
        greeting = "오늘도 수고하셨어요!"

    client.chat_postMessage(
        channel=channel,
        text=(
            f":camera_with_flash: {greeting}\n"
            f"랴니&레오 사진/영상 올려주세요! "
            f"올리면 자동으로 에셋 DB에 등록됩니다."
        ),
    )


# ──────────────────────────────────────────────────────────────────────
# Main: daily_pipeline
# ──────────────────────────────────────────────────────────────────────
# YouTube auto-upload (PD 2026-06-07: 승인 후 자동 + 예약 공개 publishAt).
YOUTUBE_PUBLISH_HOUR = int(os.getenv("YOUTUBE_PUBLISH_HOUR", "18"))  # KST


def _ensure_upload_columns(con: sqlite3.Connection) -> None:
    try:
        cols = [r[1] for r in con.execute("PRAGMA table_info(cards)")]
        if "uploaded" not in cols:
            con.execute("ALTER TABLE cards ADD COLUMN uploaded INTEGER DEFAULT 0")
        if "youtube_video_id" not in cols:
            con.execute("ALTER TABLE cards ADD COLUMN youtube_video_id TEXT")
        if "youtube_publish_at" not in cols:
            con.execute("ALTER TABLE cards ADD COLUMN youtube_publish_at TEXT")
        # PD 2026-11-26: durable clip-usage ledger keyed by VIDEO_ID, written at upload. The
        # clip-cooldown used to seed only from CARDS (asset_id per cut) — so a card-less ORPHAN
        # (an upload whose card link was later overwritten by a re-render) became invisible and
        # its clips got re-used by a sibling episode (11/26 two videos shared a source). A ledger
        # row survives the card link being lost, so cooldown can still see an orphan's clips.
        con.execute(
            "CREATE TABLE IF NOT EXISTS video_clip_usage ("
            "video_id TEXT, asset_id TEXT, publish_at TEXT, created_at TEXT, "
            "PRIMARY KEY (video_id, asset_id))")
        con.commit()
    except Exception as e:
        log.warning("ensure upload columns failed: %s", e)


def _record_clip_usage(con: sqlite3.Connection, video_id: str, cuts: list,
                       publish_at: str | None) -> None:
    """Persist (video_id → each clip) at upload so the clip-cooldown survives a lost card link.
    Records BOTH halves of a split cut (asset_id + secondary_asset_id). Best-effort."""
    try:
        now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for _c in (cuts or []):
            if not isinstance(_c, dict):
                continue
            for _k in ("asset_id", "secondary_asset_id"):
                aid = _c.get(_k)
                if aid:
                    con.execute(
                        "INSERT OR REPLACE INTO video_clip_usage "
                        "(video_id, asset_id, publish_at, created_at) VALUES (?,?,?,?)",
                        (video_id, aid, publish_at, now))
        con.commit()
    except Exception as e:
        log.warning("record clip usage failed (non-fatal): %s", e)


def _compute_publish_at(target: dt.date) -> str:
    """Scheduled-public time as ISO-UTC. target date at YOUTUBE_PUBLISH_HOUR KST,
    but always at least 1h in the future (YouTube requires publishAt > now)."""
    from zoneinfo import ZoneInfo
    kst = ZoneInfo("Asia/Seoul")
    when = dt.datetime.combine(target, dt.time(YOUTUBE_PUBLISH_HOUR, 0), tzinfo=kst)
    now = dt.datetime.now(kst)
    if when <= now + dt.timedelta(hours=1):
        when = now + dt.timedelta(hours=1)
    return when.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _content_era_note(con: sqlite3.Connection, cuts: list) -> str:
    """Season + pet-age era of the footage, from the clips' capture dates — so title/desc reflect
    WHEN it was shot (PD 2026-07-16: a winter clip of 3-month baby Leo was titled '여름 오후').
    Uses the EARLIEST clip as the era being shown. Empty when no dated clips."""
    from collections import Counter
    aids = [c.get("asset_id") for c in cuts if isinstance(c, dict) and c.get("asset_id")]
    caps = []
    for aid in aids:
        try:
            r = con.execute("SELECT captured_iso FROM assets WHERE asset_id=?", (aid,)).fetchone()
            if r and r[0]:
                caps.append(str(r[0]))
        except Exception:
            pass
    if not caps:
        return ""
    _SEASON = {12: "겨울", 1: "겨울", 2: "겨울", 3: "봄", 4: "봄", 5: "봄",
               6: "여름", 7: "여름", 8: "여름", 9: "가을", 10: "가을", 11: "가을"}
    months = [int(c[5:7]) for c in caps if len(c) >= 7]
    season = Counter(_SEASON.get(m, "") for m in months).most_common(1)[0][0] if months else ""
    shoot = min(caps)                    # earliest clip = the era on screen
    parts = []
    if season:
        parts.append(f"계절={season} (촬영 {shoot[:7]})")
    try:
        from agents import canon as _canon
        for pet, ko in (("leo", "레오"), ("ryani", "랴니")):
            era = _canon.age_era_at(pet, shoot)
            if era:
                parts.append(f"{ko}={era}")
    except Exception:
        pass
    return " · ".join(parts)


def _auto_upload_episode(con: sqlite3.Connection, out_path: Path, target: dt.date,
                         progress_cb: ProgressCb = None,
                         publish_at_iso: str | None = None) -> str | None:
    """Upload a rendered episode to YouTube as SCHEDULED-PUBLIC (private +
    publishAt). Sets cards.uploaded=1 + youtube_video_id (activates arc/cooldown).
    OAuth not bootstrapped → warn + skip (non-fatal).

    publish_at_iso: explicit scheduled-public time (ISO-UTC). Launch mode passes
    a per-slot timeslot time; daily mode leaves it None → YOUTUBE_PUBLISH_HOUR."""
    _ensure_upload_columns(con)
    row = con.execute(
        "SELECT card_id, payload_json, theme, youtube_video_id FROM cards "
        "WHERE output_video_path=? ORDER BY updated_at DESC LIMIT 1", (str(out_path),),
    ).fetchone()
    if not row:
        log.warning("auto-upload: no card for %s", out_path)
        log.error("[ORPHAN-SKIP] out=%s reason=no-card-for-output "
                  "(rendered mp4 whose path matches no card row → cannot schedule)", out_path)
        return None
    card_id = row["card_id"]
    # This card's PREVIOUS scheduled video, if any. A re-render / salvage / re-upload
    # overwrites youtube_video_id below — without un-scheduling the old one it lingers as
    # an ORPHAN (private+publishAt but no card), silently double-booking its slot on the
    # public schedule (root of the 2026-07-23 duplicate slots). Captured now, vetoed after
    # the NEW upload succeeds (so a failed replacement never takes down the live one).
    prev_vid = (row["youtube_video_id"] or "").strip() if "youtube_video_id" in row.keys() else ""
    try:
        payload = json.loads(row["payload_json"] or "{}")
    except Exception:
        payload = {}
    draft = payload.get("draft", {})
    # Channel Manager packaging (Phase 1): generate a hook title + SEO description +
    # concept-specific hashtags, rotating 3 tone arms as an experiment. This runs ONLY
    # here — at upload time — so a Giri-failed render never spends an LLM call on it.
    # Falls back to the static draft if the LLM is down so an upload never blocks.
    title = desc = None
    tags = []
    try:
        from agents.channel_manager import (make_packaging, actual_captions_for_video,
                                             actual_captions_for_card)
        # payload top-level carries the concept (title/oneliner/cuts) for normal cards;
        # pinned cards have only draft.title — make_packaging degrades gracefully.
        concept = dict(payload)
        concept.setdefault("title", draft.get("title") or row["theme"])
        # PD 2026-07-16: title/desc must match the ACTUAL video, not the concept (a '주방 대작전'
        # concept rendered a nap → wrong title). Feed the final burned captions (VLM-grounded) so
        # packaging titles from what's really on screen. PD 2026-08-17: a re-caption output has no
        # render-stamp in its filename → actual_captions_for_video()==[] → packaging fell back to the
        # stale concept theme (cafe outing titled '집 아지트/굿나잇'). Fall back to a card-located read.
        concept["actual_captions"] = (actual_captions_for_video(out_path)
                                      or actual_captions_for_card(card_id))
        # PD 2026-07-16 ("내용 작성할 때 자꾸 시점 안볼래?"): the footage's ERA must anchor the copy —
        # a winter clip of 3-month-old baby Leo was titled "여름 오후". Derive season + each pet's
        # age from the clips' capture dates so packaging says '겨울 / 아기 레오', not the wrong season.
        concept["content_era"] = _content_era_note(con, concept.get("cuts") or [])
        pkg = make_packaging(concept, card_id=card_id)
        title, desc = pkg["title"], pkg["description"]
        # PD 2026-08-01: deterministic backstop at the title/desc chokepoint — a clip that
        # predates a pet must not name it (a pre-Leo café cat is 원두, not 레오). Use the
        # earliest cut's capture date; mirrors the burn-time _rf_existence_caption_gate so the
        # title can't say '레오' over 2024 footage even if packaging re-introduced it.
        try:
            from agents import canon as _canon_pre
            _cut_dates = []
            for _c in (concept.get("cuts") or []):
                _m = re.search(r"med_(\d{4})_(\d{2})_(\d{2})", str(_c.get("asset_id") or ""))
                if _m:
                    _cut_dates.append(f"{_m.group(1)}-{_m.group(2)}-{_m.group(3)}")
            if _cut_dates:
                _earliest = min(_cut_dates)
                title = _canon_pre.correct_preleo_pet_names_text(title, _earliest)
                desc = _canon_pre.correct_preleo_pet_names_text(desc, _earliest)
        except Exception:
            pass
        # PD 2026-08-02: deterministic title↔caption backstop. make_packaging IS fed the
        # grounded captions (actual_captions), but the LLM can still drift to a concept-
        # imagined title the video doesn't show (a '밭집 참외 냄새 대소동' title over a cozy-rest
        # clip). If the final title shares ZERO distinctive content nouns with the burned
        # captions, it's ungrounded → fall back to a caption-derived title. Conservative
        # (fires ONLY on zero overlap) so it never fights a legit abstraction that shares a
        # noun. TITLE_CAPTION_GUARD=0 reverts.
        try:
            if title and os.getenv("TITLE_CAPTION_GUARD", "1") == "1":
                _caps = concept.get("actual_captions") or []
                _captxt = " ".join(_caps) if isinstance(_caps, list) else str(_caps)
                if _captxt.strip():
                    from agents.concept_brainstorm import _dedup_tokens
                    _tt = _dedup_tokens(str(title), "")
                    _ct = _dedup_tokens(_captxt, "")
                    if _tt and _ct and not (_tt & _ct):
                        _alt = (_caps[0] if isinstance(_caps, list) and _caps else "").strip()
                        log.warning("title-caption guard: '%s' shares no content noun with "
                                    "the burned captions — ungrounded title", title)
                        if progress_cb:
                            progress_cb(":warning: 제목이 캡션(=실제 화면)과 안 맞음 — 캡션 기반으로 교정")
                        if _alt:
                            title = _alt.split("\n")[0][:100]
        except Exception as e:
            log.warning("title-caption guard failed: %s", e)
        # PD 2026-10-29: title↔CAST subject gate. The guard above compares title vs CAPTIONS,
        # but when the concept imagines the wrong pet (박쥐 '레오' over Ryani-only costume clips)
        # the captions inherit the same wrong name, so it passes. Ground on the clips ACTUALLY
        # cast: if the title names a pet the footage never shows, correct it. TITLE_CAST_GUARD=0 reverts.
        try:
            if title and os.getenv("TITLE_CAST_GUARD", "1") == "1":
                _cast = _cast_pets_for_cuts(con, concept.get("cuts") or [])
                _nt, _nd, _act = _title_cast_subject_gate(title, desc, _cast)
                if _act and ("→" in _act):
                    log.warning("title-cast guard: title named a pet NOT in the cast (%s) — "
                                "corrected '%s' → '%s'", _act, title, _nt)
                    if progress_cb:
                        progress_cb(f":label: 제목이 실제 등장 펫과 다름({_act}) — 교정: {_nt}")
                    title, desc = _nt, _nd
                elif _act and _act.startswith("flag:"):
                    log.warning("title-cast guard: ambiguous name↔cast mismatch (%s) in '%s' "
                                "— left as-is", _act, title)
        except Exception as e:
            log.warning("title-cast guard failed: %s", e)
        tags = [str(t).lstrip("#") for t in pkg["hashtags"]]
        draft["packaging_arm"] = pkg["arm"]          # record arm for perf attribution
        try:                                          # PD 2026-10-12: intro-bumper A/B arm (same
            from agents.cameraman import _bumper_arm   # deterministic card_id hash the render used)
            draft["bumper_arm"] = _bumper_arm(card_id)
        except Exception as _e:  # noqa: BLE001
            log.warning("bumper_arm record failed: %s", _e)
        payload["draft"] = draft
        # PD 2026-08-17: persist the grounded title back to cards.theme so the card follows the
        # ACTUALLY-uploaded video. A re-caption changes the burned captions but used to leave
        # cards.theme = the old concept theme; the next packaging then re-echoed that stale theme
        # as the title hint (a cafe outing re-titled '집 아지트/굿나잇'). theme now tracks content.
        con.execute("UPDATE cards SET payload_json=?, theme=? WHERE card_id=?",
                    (json.dumps(payload, ensure_ascii=False), (title or row["theme"]), card_id))
    except Exception as e:
        log.warning("packaging failed for %s, using static draft: %s", card_id[:8], e)
    if not title:                                     # fallback: legacy static draft
        title = draft.get("title") or row["theme"] or "Ryani & Leo"
        if isinstance(title, dict):
            title = title.get("ko") or "Ryani & Leo"
        desc = draft.get("description", "") or ""
        tags = [str(t).lstrip("#") for t in (draft.get("hashtags") or [])]
    # PD 2026-08-03: deterministic pre-upload floor for real_footage. An RF episode under
    # RF_MIN_SECONDS is a gutted stub — most cuts dropped or the sole clip was seconds long
    # (8/5 18:00: a 6.3s '랴니가 카메라에서 멀어지는 뒷모습' clip → 10.3s salvaged stub → shipped
    # LIVE; PD "이게 통과된게 맞아?"). run_realfootage_pipeline HAS a 14s floor, but caption-
    # salvage RE-ASSEMBLES without it and manual builds skip it — so guard at the UPLOAD choke
    # point instead, where render + salvage + manual all funnel. Refuse to SCHEDULE (leave the
    # slot empty > publish a stub); self-heal/PD then rebuild from the bigger pool. Only RF
    # (AV length is fixed by its own render). RF_UPLOAD_MIN_GUARD=0 reverts.
    if (payload.get("render_style") == "real_footage"
            and os.getenv("RF_UPLOAD_MIN_GUARD", "1") == "1"):
        try:
            import subprocess as _sp_dur
            _rfdur = float(_sp_dur.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=nw=1:nk=1", str(out_path)],
                capture_output=True, text=True, timeout=15).stdout.strip() or 0)
        except Exception:
            _rfdur = 0.0
        _rfmin = float(os.getenv("RF_MIN_SECONDS", "16"))
        # edit_grammar episodes (velocity/meme/story) are a DIFFERENT format: velocity is an
        # intentionally short, fast-cut edit (~15s), so the 16s "gutted stub" floor false-positives
        # on it. Use a lower floor for grammar (still catches a truly broken 2-3s render).
        if payload.get("edit_grammar"):
            _rfmin = float(os.getenv("RF_GRAMMAR_MIN_SECONDS", "12"))
        if 0 < _rfdur < _rfmin:
            log.warning("RF upload guard: card %s is %.1fs < %.0fs — gutted stub, refusing to schedule",
                        card_id[:8], _rfdur, _rfmin)
            log.error("[ORPHAN-SKIP] card=%s out=%s reason=rf-too-short(%.1fs<%.0fs, gutted-stub)",
                      card_id[:8], out_path, _rfdur, _rfmin)
            if progress_cb:
                progress_cb(f":x: RF 에피소드 너무 짧음 ({_rfdur:.1f}s < {_rfmin:.0f}s) — gutted "
                            f"stub 예약 거부(슬롯 비움 > stub 공개). 재료 부족 의심 — 재빌드 필요.")
            return None
    publish_at = publish_at_iso or _compute_publish_at(target)
    # PD 2026-08-31: SLOT-COLLISION guard. A slot (publish_at) holds exactly ONE public video.
    # This card's OWN previous video is handled by the replace-not-add veto below — but a DIFFERENT
    # card scheduling onto an already-filled slot silently double-books it (9/2 18:00 RF ended up with
    # TWO: an off-cycle production over-scheduled onto an already-filled slot ~28min after the first).
    # The launch batch's SKIP_FILLED front-runs this at production time, yet off-cycle runs (self-heal /
    # board / manual) can still collide because they don't re-read the live slot at the moment of upload.
    # Enforce it HERE, where all scheduling funnels: if another uploaded card already owns this
    # publish_at, keep the incumbent and SKIP this upload (loud log, never silent) rather than clobber a
    # live slot. A genuine replacement goes through the SAME card (prev_vid veto below) or vetoes the
    # incumbent first. SLOT_COLLISION_GUARD=0 reverts.
    if os.getenv("SLOT_COLLISION_GUARD", "1") == "1":
        # YouTube is the source of truth for whether this slot is really taken. The card DB's
        # youtube_publish_at desyncs (9/4: a card stamped a video at 18:00 that had actually
        # published at 08:00 → this guard falsely blocked 18:00 for hours). Ask YouTube whether
        # a DIFFERENT video actually occupies this slot; only that is a real collision. Fall
        # back to the card-DB check ONLY if YouTube is unreachable (preserve double-book guard).
        occ = None
        try:
            from agents.slot_topup import slot_occupancy, _nearest_slot
            from agents.launch import TIMESLOTS, KST
            _pt = dt.datetime.fromisoformat(publish_at.replace("Z", "+00:00")).astimezone(KST)
            _d = _pt.strftime("%Y-%m-%d")
            # Snap to the grid IN FORCE FOR THIS PUBLISH DATE (v2 6-slot only when v2 governs that
            # date), so this key matches slot_occupancy's — else a 09:00/13:00/20:00 video snaps to
            # a 4-slot key (or a pre-flip 4-slot date snaps to 6) and the collision lookup misses.
            _slots = [s.strip() for s in TIMESLOTS if s.strip()]
            try:
                from agents import launch_v2
                if launch_v2.active_for(_pt.date()):
                    _slots = [s.strip() for s in launch_v2.SLOTS_V2 if s.strip()]
            except Exception:
                pass
            _slot = _nearest_slot(_pt.hour * 60 + _pt.minute, _slots)
            _hit = slot_occupancy({_d}, slots=_slots).get((_d, _slot))
            _row = con.execute("SELECT youtube_video_id FROM cards WHERE card_id=?",
                               (card_id,)).fetchone()
            _my_vid = _row[0] if _row else None
            if _hit and _hit.get("video_id") and _hit["video_id"] != _my_vid:
                occ = {"card_id": "(youtube)", "youtube_video_id": _hit["video_id"]}
        except Exception as _e:
            log.warning("[SLOT-COLLISION] YouTube occupancy unavailable (%s) — card-DB fallback",
                        str(_e)[:90])
            try:
                occ = con.execute(
                    "SELECT card_id, youtube_video_id FROM cards WHERE youtube_publish_at=? "
                    "AND uploaded=1 AND card_id<>? AND youtube_video_id IS NOT NULL "
                    "ORDER BY updated_at DESC LIMIT 1", (publish_at, card_id)).fetchone()
            except Exception:
                occ = None
        if occ:
            log.error("[SLOT-COLLISION] publish_at=%s already filled by card=%s vid=%s — SKIP "
                      "scheduling card=%s (out=%s) to avoid double-book", publish_at,
                      occ["card_id"][:8], occ["youtube_video_id"], card_id[:8], out_path)
            if progress_cb:
                progress_cb(f":no_entry: 슬롯 충돌 — {publish_at}는 이미 `{occ['youtube_video_id']}`"
                            f"(card {occ['card_id'][:8]})가 차지 중. 이 업로드 건너뜀(이중예약 방지). "
                            f"교체하려면 기존 예약본을 먼저 veto하라.")
            return None
    try:
        from youtube.upload import upload_short
        if progress_cb:
            progress_cb(f":arrow_up: YouTube 예약 업로드 중: {Path(out_path).name} "
                        f"(공개 예정 {publish_at})")
        res = upload_short(out_path, title, desc, tags=tags,
                           publish_at_iso=publish_at)
        vid = res.get("id")
        # PD 2026-06-24: auto-pick the best frame and set it as the channel thumbnail.
        # Best-effort — a thumbnail failure must never fail the upload.
        try:
            import scripts.pick_thumbnail as _pt
            from youtube.upload import set_thumbnail
            _thumb = Path(out_path).with_suffix(".thumb.jpg")
            _pk = _pt.make_thumbnail(out_path, _thumb, concept={"theme": title})
            set_thumbnail(vid, _thumb)
            if progress_cb:
                progress_cb(f":frame_with_picture: 썸네일 자동 설정 — {_pk.get('reason','')[:60]}")
        except Exception as _te:
            log.warning("thumbnail set failed for %s (non-fatal): %s", vid, _te)
        # PD 2026-06-27: durably snapshot this video's main BGM while the
        # cameraman scratch dir (render_meta) is still warm, so a later
        # Content-ID claim-sync can always resolve the track. Best-effort.
        try:
            from scripts.sync_bgm_claims import record_bgm_for_video
            record_bgm_for_video(vid, card_id)
        except Exception as _be:
            log.warning("bgm snapshot failed for %s (non-fatal): %s", vid, _be)
    except Exception as e:
        log.warning("auto-upload failed for %s: %s", card_id[:8], e)
        log.error("[ORPHAN-SKIP] card=%s out=%s reason=upload-exception: %s",
                  card_id[:8], out_path, str(e)[:200])
        if progress_cb:
            progress_cb(f":warning: YouTube 업로드 실패 (OAuth 미설정일 수 있음): "
                        f"{str(e)[:120]} — `python -m youtube.oauth` 부트스트랩 필요")
        return None
    # Replace-not-add: the NEW scheduled video is up, so un-schedule the card's PREVIOUS
    # one (reversible → private + publishAt cleared). Best-effort: a veto hiccup must never
    # fail the fresh, good upload. Skips when unchanged or first-time upload.
    if prev_vid and prev_vid != vid:
        try:
            from youtube.upload import veto_video
            veto_video(prev_vid, delete=False)
            log.info("auto-upload: vetoed superseded video %s (replaced by %s) for card %s",
                     prev_vid, vid, card_id[:8])
            if progress_cb:
                progress_cb(f":wastebasket: 이전 예약본 정리 — {prev_vid} 비공개 처리(교체됨)")
        except Exception as _ve:
            log.warning("auto-upload: failed to veto superseded %s (non-fatal): %s",
                        prev_vid, _ve)
    con.execute(
        "UPDATE cards SET state='published', uploaded=1, youtube_video_id=?, "
        "youtube_publish_at=?, updated_at=datetime('now') WHERE card_id=?",
        (vid, publish_at, card_id),
    )
    con.commit()
    # PD 2026-11-26: write the durable clip-usage ledger so the cooldown sees these clips even if
    # this card's video_id is later overwritten by a re-render (the orphan path).
    _record_clip_usage(con, vid, payload.get("cuts") or [], publish_at)
    if progress_cb:
        progress_cb(f":white_check_mark: 예약 업로드 완료 → https://youtube.com/shorts/{vid} "
                    f"(공개 {publish_at})")
    return vid


def resolve_knowledge_questions(concepts: list[dict], target: dt.date, *,
                                ask_cb: Callable[[list[dict]], dict] | None = None,
                                progress_cb: ProgressCb = None) -> list[dict]:
    """Layer ③ (PD 2026-06-07): if the concept stage emitted knowledge_questions
    it couldn't ground, surface them to PD instead of letting inventions through.

    - dedup vs already-known (character_facts), record new ones as pending.
    - WEEK 1 (is_launch_week) + ask_cb available → BLOCKING: ask PD, store answers,
      re-propose so the answer lands in THIS batch.
    - otherwise → NON-BLOCKING: post the questions, proceed (writer already avoided
      the uncertain element); answers seed future episodes via /answer.
    Returns concepts (possibly re-proposed)."""
    try:
        from agents import knowledge as kn
    except Exception:
        return concepts
    con = _db()
    qs = kn.collect_questions(concepts)
    new_qs = [q for q in qs if not kn.has_question(con, q["question"])]
    if not new_qs:
        return concepts
    for q in new_qs:
        kn.add_pending(con, q.get("subject", ""), q["question"])
    blocking = kn.is_launch_week(target.isoformat()) and ask_cb is not None
    qlines = "\n".join(f"  {i+1}. {q['question']}" for i, q in enumerate(new_qs))
    if progress_cb:
        progress_cb(f":grey_question: 컨셉이 확신 못 한 캐릭터/세계 사실 {len(new_qs)}건 — "
                    + ("PD 답 대기(블로킹)" if blocking else "스레드 질문(논블로킹, /answer로 답)")
                    + f"\n{qlines}")
    if not blocking:
        return concepts  # non-blocking: pending saved, proceed as-is
    # blocking: ask PD, store answers, re-propose
    try:
        answers = ask_cb(new_qs) or {}
    except Exception as e:
        log.warning("ask_cb failed: %s", e)
        answers = {}
    stored = 0
    for q in new_qs:
        a = answers.get(q["question"]) or answers.get(str(new_qs.index(q) + 1))
        if a:
            kn.add_answer(con, q["question"], a, subject=q.get("subject", ""))
            stored += 1
    if stored and progress_cb:
        progress_cb(f":white_check_mark: PD 답 {stored}건 지식 저장 — 컨셉 재생성")
    if stored:
        # re-propose with the new facts now injected (one fresh draw per lane)
        try:
            style = (concepts[0].get("render_style") if concepts else None)
            ctx = _gather_context(con, target)
            return propose_concepts(target, ctx, style_filter=style,
                                    progress_cb=progress_cb) or concepts
        except Exception as e:
            log.warning("re-propose after answers failed: %s", e)
    return concepts


def daily_pipeline(target: dt.date, *,
                   timeout_sec: int = 7200,
                   progress_cb: ProgressCb = None,
                   on_thread_created: Callable[[str], None] | None = None,
                   video_cb: Callable[[Path], None] | None = None,
                   style_filter: str | None = None,
                   dry_run: bool = False) -> None:
    con = _db()

    # 1. Gather context
    if progress_cb:
        progress_cb(f":calendar: 일일 파이프라인 시작 — {target.isoformat()}")
    context = _gather_context(con, target)

    # 2. Propose concepts
    if progress_cb:
        progress_cb(":bulb: 2편 컨셉 제안 생성 중...")
    proposals = propose_concepts(target, context, style_filter=style_filter,
                                 progress_cb=progress_cb)
    log.info("Proposed %d concepts", len(proposals))

    if dry_run:
        print(format_proposal_message(proposals, target))
        print("\n[dry-run] Would wait for PD, then produce + render.")
        # Save to DB anyway for tracking
        con.execute(
            "INSERT INTO daily_proposals (target_date, proposal_json, status) VALUES (?, ?, 'proposed')",
            (target.isoformat(), json.dumps(proposals, ensure_ascii=False)),
        )
        con.commit()
        return

    # 3. Post to Slack
    if timeout_sec == 0 and progress_cb:
        # Test mode — post proposal inside existing thread via progress_cb
        progress_cb(format_proposal_message(proposals, target))
        thread_ts = None
    else:
        # Normal mode — post proposal as new thread
        thread_ts = post_proposal(proposals, target)
        if on_thread_created and thread_ts:
            on_thread_created(thread_ts)

    con.execute(
        "INSERT INTO daily_proposals (target_date, proposal_json, thread_ts, status) VALUES (?, ?, ?, 'proposed')",
        (target.isoformat(), json.dumps(proposals, ensure_ascii=False), thread_ts),
    )
    con.commit()
    proposal_id = con.execute("SELECT last_insert_rowid()").fetchone()[0]

    # 4-5. PD feedback → REVISION LOOP (PD 2026-06-07): a confirm-only flow is
    # not enough — if PD replies a different direction in the thread, revise the
    # concept, RE-POST the updated version, and wait again. Loop until PD
    # approves (or stops replying / max rounds / timeout).
    final = proposals
    all_feedback: list[str] = []
    if timeout_sec > 0 and thread_ts:
        seen: set = {thread_ts}
        max_rounds = int(os.getenv("PD_REVISION_ROUNDS", "5"))
        for rnd in range(max_rounds):
            if progress_cb:
                progress_cb(":hourglass: PD 피드백 대기 (확정 또는 다른 방향 제안)...")
            fb = wait_for_pd(thread_ts, timeout_sec=timeout_sec,
                             progress_cb=progress_cb, seen_ts=seen)
            real = [f for f in fb if f.lower() not in APPROVE_SIGNALS]
            all_feedback += fb
            if not real:
                # approval / reaction / timeout → settle on current `final`
                break
            if progress_cb:
                progress_cb(":memo: 다른 방향 반영해 컨셉 업데이트 중...")
            final = finalize_concepts(final, fb)
            post_revised_proposal(thread_ts, final, target, rnd)
    elif progress_cb:
        progress_cb(":fast_forward: 테스트 모드 — PD 컨펌 스킵")

    con.execute(
        "UPDATE daily_proposals SET pd_feedback=?, finalized_json=?, status='confirmed' WHERE id=?",
        (json.dumps(all_feedback, ensure_ascii=False),
         json.dumps(final, ensure_ascii=False),
         proposal_id),
    )
    con.commit()

    # 6. Produce + render
    if progress_cb:
        progress_cb(":factory: 2편 생산 시작!")
    outputs = produce_and_render(final, target, progress_cb=progress_cb)

    # 7. Update status
    con.execute(
        "UPDATE daily_proposals SET status='produced' WHERE id=?",
        (proposal_id,),
    )
    con.commit()

    # 8. Notify + POST THE ACTUAL VIDEOS (PD 2026-06-07: 결과 동영상은 꼭
    # 올라와야 한다 — used to upload, regressed to filenames-only).
    if progress_cb:
        progress_cb(
            f":white_check_mark: {len(outputs)}편 렌더 완료!\n"
            + "\n".join(f"  • `{o.name}`" for o in outputs)
        )
    if video_cb:
        for o in outputs:
            try:
                video_cb(o)
            except Exception as e:
                log.warning("video_cb failed for %s: %s", o, e)

    # 9. AUTO-UPLOAD (PD 2026-06-07: 승인 후 자동 + 예약 공개). Only in the
    # PD-approval flow (timeout_sec>0) — NOT /test (timeout=0). Schedules each
    # episode public via publishAt. OAuth missing → warns + skips. Gate with
    # YOUTUBE_AUTO_UPLOAD=0 to disable.
    if (timeout_sec > 0 and not dry_run
            and os.getenv("YOUTUBE_AUTO_UPLOAD", "1") == "1"):
        if progress_cb:
            progress_cb(":satellite: 승인 완료 — YouTube 예약 업로드 시작")
        for o in outputs:
            try:
                _auto_upload_episode(con, o, target, progress_cb)
            except Exception as e:
                log.warning("auto-upload failed for %s: %s", o, e)
    elif progress_cb:
        progress_cb("`/upload <card_id>`로 수동 업로드할 수 있어요.")


# ──────────────────────────────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────────────────────────────
def main() -> int:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                        format="%(name)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(description="Producer — daily 3-video pipeline")
    p.add_argument("--date", default=None,
                   help="target date YYYY-MM-DD (default: tomorrow KST)")
    p.add_argument("--dry-run", action="store_true",
                   help="propose only, no Slack/render")
    p.add_argument("--timeout", type=int, default=7200,
                   help="PD wait timeout in seconds (default: 7200 = 2h)")
    p.add_argument("--no-slack", action="store_true",
                   help="skip Slack proposal thread + PD wait (iteration mode). "
                        "Renders straight-through using auto-approved concept. "
                        "Internally sets timeout=0.")
    p.add_argument("--style", choices=["ai_vtuber", "real_footage"], default=None,
                   help="produce only this style (default: both ai_vtuber + real_footage)")
    p.add_argument("--remind", action="store_true",
                   help="send photo reminder and exit")
    args = p.parse_args()

    if args.no_slack:
        args.timeout = 0

    if args.remind:
        send_photo_reminder()
        return 0

    if args.date:
        target = dt.date.fromisoformat(args.date)
    else:
        target = (dt.datetime.now(KST) + dt.timedelta(days=1)).date()

    def _print(msg: str) -> None:
        print(msg)

    try:
        daily_pipeline(target, timeout_sec=args.timeout,
                       progress_cb=_print, style_filter=args.style,
                       dry_run=args.dry_run)
        return 0
    except Exception as e:
        log.exception("Producer failed")
        print(f"\nERROR: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
