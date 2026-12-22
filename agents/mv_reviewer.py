"""agents/mv_reviewer.py — the MV lane's Giri: a skeptical gate that catches the recurring
defect classes BEFORE PD does.

Born 2026-11-24: the MV pipeline shipped every defect straight to PD because nothing reviewed it
(mv_producer._auto_judge was a stub returning True). PD was the only gate, so the same mistakes —
repeated clip, indoor-footage-as-snow, caption desync, a foreign pet in a solo cut, a stale concept
— recurred every MV. This mirrors agents/reviewer.py (the daily Giri): DETERMINISTIC checks that
score-cap defect classes, applied critically. The rules live in agents/mv_principles.py so the
GENERATORS that follow them and the GATE that enforces them read ONE source.

review(m) returns a report dict {점수, 판정, issues[], 최종_결정} (same vocab as the daily reviewer).
Wire it into mv_producer so still_qc (pre-paid-render, manifest-level) and final_qc enforce it — or,
in PD-gate mode, so the reviewer's issues are surfaced to PD instead of PD having to find them.

Every check has a kill-switch (MV_REVIEW_<NAME>=0) and traces to a real repeated PD correction.
Prefer adding a deterministic check here over re-teaching an LLM — that is how PD stops being the gate.
"""
from __future__ import annotations

import logging
import os

from agents import mv_principles as P

log = logging.getLogger("agents.mv_reviewer")

_PASS = ("업로드", "즉시 업로드", "소폭 수정 후 업로드")


def _on(name: str) -> bool:
    return os.getenv(f"MV_REVIEW_{name}", "1") != "0"


def _fam_on(name: str) -> bool:
    return os.getenv(f"MV_REVIEW_FAMILY_{name}", "1") != "0"


def review(m: dict, *, past_themes: list[str] | None = None) -> dict:
    """Run the deterministic MV defect gates over a manifest. Returns a Giri-shaped report.

    `past_themes` = themes of prior MVs (for the freshness check); the producer supplies them.
    Verdict is '업로드' only if no gate fired; any fired gate caps the score and flips to '수정 필요'
    (or worse), with a human-readable reason in report['issues']."""
    report: dict = {"점수": 10, "판정": "업로드", "issues": []}

    # family_memory is a non-pet lane (real human photos). The pet gates INVERT here (we must NOT hold
    # the subjects to a pet canon, and 'foreign pet' / 'smile' / RF-setting / clip-diversity are all
    # about the pet lane's material), so they are skipped and the human-memory gates run instead. The
    # generic timing gates (caption sync, pacing) apply to any MV and stay. Kill-switch MV_REVIEW_FAMILY_*.
    if P.is_family_memory(m):
        if _fam_on("FACEANCHOR"):
            P.check_face_anchor_lock(m, report)
        if _fam_on("COMPLETENESS"):
            P.check_memory_lane_completeness(m, report)
        if _on("SYNC"):
            P.check_caption_sync(m, report)
        if _on("PACING"):
            P.check_pacing(m, report)
    else:
        if _on("DIVERSITY"):
            P.check_rf_clip_diversity(m, report)
        if _on("SETTING"):
            P.check_rf_setting_grounding(m, report)
        if _on("SYNC"):
            P.check_caption_sync(m, report)
        if _on("SOLOPET"):
            P.check_solo_cut_foreign_pet(m, report)
        if _on("SMILE"):
            P.check_anthropomorphic_smile(m, report)
        if _on("PACING"):
            P.check_pacing(m, report)
        if _on("VARIETY"):
            P.check_scene_variety(m, report)
        if _on("FRESHNESS"):
            P.check_concept_freshness(m, past_themes, report)

    # The deterministic checks above read PROMPT TEXT — they catch a prompt that NAMES a defect but are
    # blind to what the model actually DREW. Two VLM layers SEE the pixels, split by cost/philosophy
    # (PD 2026-12-15: "평소엔 i2v 모션 레이어만, 심한 컷만 무겁게"):
    #
    # (a) i2v motion-drift layer — DEFAULT ON. Samples the RENDERED clip for the worst motion-drift class
    #     (a conjured animal, a torn fence — the 2026-12-05 session), which the still layer (approved first
    #     frame only) cannot see. This is the auto-catch for drift=#1 so PD is not the only eye. Review-level
    #     kill MV_REVIEW_I2V=0; the deeper MV_PHYSICS_GATE_I2V=0 (inside gate_i2v) also disables it. Cost is
    #     a few frames × a cheap vision call per rendered cut (MV_I2V_QC_FRAMES, default 4).
    # The pet VLM layers hard-code the pet cast (pet fidelity / foreign-animal) and gate_i2v's cast
    # dispatch, so they are WRONG for a human-photo MV. The family lane gets its own face-identity layer
    # instead (below); the pet layers run only for the pet lanes.
    if not P.is_family_memory(m):
        if _on("I2V"):
            try:
                _vlm_i2v_checks(m, report)
            except Exception as e:  # noqa: BLE001
                log.warning("mv_reviewer i2v VLM layer failed (non-fatal): %s", e)
        # (b) per-still pixel layer — OPT-IN (MV_REVIEW_VLM=1). Reads EVERY still (grown tail, too-thick
        #     blaze, CGI look, foreign animal, canonical prop/set drift — the arXiv star-shaped verify step).
        #     Heavier (one call per still), so reserved for when the still-level pixel check is wanted.
        if _on("VLM") and os.getenv("MV_REVIEW_VLM", "0") == "1":
            try:
                _vlm_still_checks(m, report)
            except Exception as e:  # noqa: BLE001
                log.warning("mv_reviewer VLM still layer failed (non-fatal): %s", e)
    # Family face-identity layer — OPT-IN (MV_REVIEW_FAMILY_VLM=1). The pixel mirror of the deterministic
    # face-anchor lock: samples each RENDERED family clip and asks whether the real person survived (vs a
    # drifted/redrawn/warped face — HUMAN_FACE_CHECKS). The deterministic gate guarantees the SETUP (ref +
    # identity_refs); this verifies the RESULT. Heavier (a vision call per cut) so off by default.
    elif _fam_on("VLM") and os.getenv("MV_REVIEW_FAMILY_VLM", "0") == "1":
        try:
            _vlm_family_face_checks(m, report)
        except Exception as e:  # noqa: BLE001
            log.warning("mv_reviewer family face VLM layer failed (non-fatal): %s", e)

    report["최종_결정"] = report["판정"]
    n = len(report["issues"])
    log.info("mv_reviewer: %s (%d/10, %d issue%s)", report["판정"], report["점수"], n, "" if n == 1 else "s")
    return report


def passed(report: dict) -> bool:
    """True iff the MV cleared the gate (no defect fired)."""
    return report.get("판정") in _PASS and int(report.get("점수", 0)) >= 7


def summary(report: dict) -> str:
    """One-line human/Slack summary of a review."""
    head = f"[MV리뷰] {report.get('판정')} ({report.get('점수')}/10)"
    if report.get("issues"):
        return head + " — " + " · ".join(report["issues"])
    return head + " — 결함 없음"


# ── optional VLM still checks (off by default; see note above) ────────────────────────
def _vlm_still_checks(m: dict, report: dict) -> None:
    """Read-only visual inspection of each AV still (physics / fidelity / canonical-drift), the
    pixel-level mirror of principles 3/4/8. Runs agents.mv_physics_gate.inspect_still per still and
    score-caps on what PD catches by hand: HIGH anomaly (grown tail, foreign animal, duplicated
    parts, CGI look) → cap 5; MEDIUM (blaze/build drift, canonical drift) → cap 6. Kept separate so
    the deterministic core never depends on a paid call. Canonical comparison is skipped for cuts
    that intentionally drop the anchor (rear/tight-face — §4.15)."""
    from pathlib import Path

    from agents import mv_physics_gate as G
    from agents.mv_producer import ROOT, mv_dir

    slug = m.get("slug")
    if not slug:
        return
    out_dir = mv_dir(slug) / "stills"
    if not out_dir.exists():
        return
    canonical_ref = m.get("canonical_ref")
    if canonical_ref and not os.path.isabs(canonical_ref):
        canonical_ref = str(ROOT / canonical_ref)

    highs: list[str] = []
    meds: list[str] = []
    for c in m.get("cuts", []):
        if c.get("still_strategy") == "real_footage" or c.get("cut_type") == "rf":
            continue
        vs = sorted(out_dir.glob(f"{c['tag']}_v*.png"))
        if not vs:
            continue
        intended = (c.get("still_prompt") or c.get("action") or "").strip()
        canon = canonical_ref if G._canonical_applies(c) else None
        c.setdefault("roster", m.get("roster"))   # B①: manifest roster → cut (None = channel default)
        cast, extra = G.cast_and_checks_for(c)
        verdict = G.inspect_still(str(vs[-1]), intended=intended, canonical_path=canon,
                                  cast=cast, extra_checks=extra)
        for a in verdict.get("anomalies", []):
            sev = (a.get("severity") or "").lower()
            issue = f"{c['tag']}: {a.get('issue', '')}"
            if sev == "high":
                highs.append(issue)
            elif sev == "medium":
                meds.append(issue)

    if highs:
        P._cap(report, 5, "VLM 결함(심각) — " + " · ".join(highs[:6]))
    elif meds:
        P._cap(report, 6, "VLM 결함(마킹/드리프트) — " + " · ".join(meds[:6]))


def _vlm_i2v_checks(m: dict, report: dict) -> None:
    """Read-only visual inspection of each RENDERED i2v clip for MOTION drift — the eyes the still
    layer lacks. Seedance drifts in motion (a conjured stray cat, a torn fence, a thickened blaze that
    the clean still never had, PD 2026-12-05); the still gate only sees the first frame. Runs
    agents.mv_physics_gate.gate_i2v (which samples frames and inspects each) and score-caps on the
    same scale as the still layer: any HIGH motion-drift anomaly → cap 5; MEDIUM → cap 6. Its own
    kill-switch is MV_PHYSICS_GATE_I2V (checked inside gate_i2v)."""
    from agents import mv_physics_gate as G

    slug = m.get("slug")
    if not slug:
        return
    rep = G.gate_i2v(slug)
    if not rep or rep.get("skipped") or rep.get("error"):
        return
    highs: list[str] = []
    meds: list[str] = []
    for tag, r in rep.items():
        for a in r.get("anomalies", []):
            sev = (a.get("severity") or "").lower()
            issue = f"{tag}: {a.get('issue', '')}"
            if sev == "high":
                highs.append(issue)
            elif sev == "medium":
                meds.append(issue)
    if highs:
        P._cap(report, 5, "i2v 모션 드리프트(심각) — " + " · ".join(highs[:6]))
    elif meds:
        P._cap(report, 6, "i2v 모션 드리프트 — " + " · ".join(meds[:6]))


# ── family_memory face-identity VLM layer (opt-in; the pixel mirror of check_face_anchor_lock) ─────
_FAMILY_CAST = ("the real human person/people shown in the SOURCE PHOTO this clip animates — real "
                "photographic humans, NOT redrawn, NOT cartoon, NOT CGI")


def _vlm_family_face_checks(m: dict, report: dict) -> None:
    """Read-only inspection of each RENDERED family clip for HUMAN-face drift — did the real person
    survive the motion, or did Seedance redraw / warp them, add a stranger, or turn the photo into a
    painting? Runs agents.mv_physics_gate.inspect_i2v with classes=() (NO pet checks) + HUMAN_FACE_CHECKS,
    the human analogue of _vlm_i2v_checks. The deterministic check_face_anchor_lock guarantees the SETUP
    (real_photo still + ref/interp + identity_refs); this verifies the RESULT in the pixels. HIGH (a face
    became a different person, a melted/doubled face, a cartoon redraw, an added/removed person) → cap 5;
    MEDIUM → cap 6. Opt-in because it is a vision call per cut."""
    from agents import mv_physics_gate as G
    from agents.mv_producer import ROOT

    highs: list[str] = []
    meds: list[str] = []
    for c in m.get("cuts", []):
        if c.get("cut_type") == "rf" or c.get("still_strategy") == "real_footage":
            continue   # real video of the real people — nothing regenerated to drift
        rel = (c.get("render") or {}).get("mp4")
        if not rel:
            continue
        mp4 = rel if os.path.isabs(rel) else str(ROOT / rel)
        if not os.path.exists(mp4):
            continue
        intended = (c.get("action") or c.get("caption", {}).get("ko") or "").strip()
        verdict = G.inspect_i2v(mp4, intended=intended, classes=(), cast=_FAMILY_CAST,
                                extra_checks=P.HUMAN_FACE_CHECKS)
        for a in verdict.get("anomalies", []):
            sev = (a.get("severity") or "").lower()
            issue = f"{c['tag']}: {a.get('issue', '')}"
            if sev == "high":
                highs.append(issue)
            elif sev == "medium":
                meds.append(issue)
    if highs:
        P._cap(report, 5, "얼굴 정체성 드리프트(심각) — " + " · ".join(highs[:6]))
    elif meds:
        P._cap(report, 6, "얼굴 정체성 드리프트 — " + " · ".join(meds[:6]))
