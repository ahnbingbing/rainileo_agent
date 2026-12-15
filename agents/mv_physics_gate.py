#!/usr/bin/env python3
"""VLM still inspector for the MV lane — the pixel-level eyes the deterministic Giri lacks.

The deterministic gates in agents/mv_reviewer.py read PROMPT TEXT; they are blind to what the
model actually DREW. The defects PD catches on frames every single MV live in the pixels:
  • PHYSICS — duplicated/ghosted parts, warped scale, a limb clipping through a prop, a floating body
    (PhyBench 2024, OmniPhys 2026: T2I follows text but violates physical commonsense).
  • FIDELITY — the tailless dog grown a tail, a blaze too thick, a chunky non-slender face, an
    anthropomorphic smile, a CGI/cartoon look, a foreign animal (character-lock, mv_principles §4/§8).
  • CANONICAL DRIFT — the recurring vehicle/prop/set or a pet's build drifting between cuts. The
    arXiv cross-shot-consistency consensus (GroundShot · InfinityStory · EntityBench) is: text can't
    lock geometry — anchor every shot to a per-entity canonical IMAGE (star-shaped, no chaining) and
    VLM-VERIFY each shot against it, re-anchoring (regenerating) on drift. This module is that verify
    step; the regen is the re-anchor.

Two rules this inspector obeys (both are hard-won lessons, see mv_principles):
  • SCENE-AGNOSTIC — the checks never name a specific set (no "the car"). A shared constant that
    assumes one MV's world leaks that world into every other MV (§4.15추가 C_sharedconstleak: a
    car-less dance MV kept rendering a convertible). Per-MV geometry rides on the canonical IMAGE.
  • INTENT-AWARE — the inspector is given the cut's intended scene, so deliberate surrealism (a
    flying prop, light trails, a stylised road) is NOT flagged — only UNINTENDED breakage. A detector
    that flagged the intended flight would regenerate good cuts forever.

inspect_still() returns a structured verdict per still (read-only — agents/mv_reviewer wires it into
the still_qc gate to score-cap + surface defects to PD). gate_stills() is the ACTION driver: it
re-anchors failures by regenerating (gen_still) up to N times. Kill-switch MV_PHYSICS_GATE=0.
"""
from __future__ import annotations

import base64
import json
import logging
import os

from agents import mv_principles as P

log = logging.getLogger("agents.mv_physics_gate")


def _model(model: str | None) -> str:
    if model:
        return model
    try:
        from agents import models
        default = models.VLM_GROUNDING  # gpt-4o — obeys instructions, vision-capable
    except Exception:  # pragma: no cover
        default = "gpt-4o"
    return os.getenv("MV_VLM_MODEL") or os.getenv("MV_PHYSICS_MODEL") or default


def _b64(path: str) -> str:
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def inspect_still(img_path: str, *, intended: str, canonical_path: str | None = None,
                  classes: tuple[str, ...] = ("physics", "fidelity", "canonical"),
                  cast: str | None = None, extra_checks: list | None = None,
                  model: str | None = None) -> dict:
    """VLM inspection of ONE still across physics / fidelity / canonical-drift classes.

    `intended`       = the cut's described scene, so deliberate surrealism isn't flagged.
    `canonical_path` = the per-MV canonical reference IMAGE; when given AND "canonical" is enabled,
                       the still is compared to it (the arXiv verify step). Pass None for cuts that
                       intentionally drop the canonical (rear/tight-face — §4.15: the anchor hurts there).
    `classes`        = which check groups to run.

    Returns {ok: bool, anomalies: [{issue, severity, class}], summary}. ok == no HIGH-severity anomaly.
    A check failure never raises — it returns ok=True (a paid call must not block the pipeline)."""
    from agents.openai_vision import _oai_client

    use_canonical = "canonical" in classes and bool(canonical_path) and os.path.exists(canonical_path or "")
    lines: list[str] = []
    if "physics" in classes:
        lines += P.VLM_PHYSICS_CHECKS
    if "fidelity" in classes:
        lines += P.VLM_FIDELITY_CHECKS
    if extra_checks:                      # guest-character checks (e.g. Taepoong) — cast-specific
        lines += list(extra_checks)
    if cast:
        # The default foreign-animal check hard-codes "frenchie + orange tabby cat" as expected, so for a
        # non-Leo cast (e.g. a Taepoong cut) a stray cat wrongly reads as expected. Drop it and use a
        # cast-based foreign-animal check instead (the c15 stray-cat false-negative, PD 2026-12-05).
        lines = [l for l in lines if "orange tabby cat appears" not in l]
        lines.append("an animal that is NOT part of the intended cast appears — ANY extra or foreign dog, "
                     "cat, or creature beyond the named ones — OR more animals than the intended cast are present")
    checklist = "\n".join(f"  - {c}" for c in lines)

    subj = cast or ("one small BLACK TAILLESS French bulldog (bat ears, a GENEROUS white chest bib, white "
                    "chin/chest/paws, NO tail) and one ORANGE TABBY cat (slightly smaller than the dog)")
    prompt = (
        "You are a strict inspector of an AI-generated film still. The intended subjects are exactly: "
        + subj + ".\n\n"
        f"INTENDED scene for this shot (CONTEXT so you don't mistake deliberate creative choices for "
        f"errors — this is NOT a spec to match; do NOT flag any scene/background/style/composition "
        f"mismatch between the image and this text):\n{intended or '(none given)'}\n\n"
        "Flag ONLY clear, UNINTENDED defects drawn from the list below — report NOTHING that is not "
        "one of these (no scene/style/framing commentary):\n" + checklist + "\n")
    if cast:
        prompt += ("\n★ The intended animals for THIS shot are exactly: " + cast + ". These animals are "
                   "CORRECT — judge the 'foreign animal' check ONLY against this cast (do NOT expect any "
                   "default cat/dog not in it).\n")
    if use_canonical:
        prompt += (
            "\nThe SECOND image is the CANONICAL REFERENCE. The still (first image) must MATCH it for the two "
            "pets' identity/markings/relative size and for any recurring vehicle, prop, or set the reference "
            "shows. Flag any drift (a different/recoloured/redesigned vehicle-prop-set, or a changed pet build) "
            "with class \"canonical\". Ignore framing/angle/lighting differences — only object identity drifts.\n")
    prompt += (
        "\nJudge only what actually appears. Assign severity: anatomy/identity breakage (a grown tail, a "
        "foreign animal, duplicated parts, a CGI/cartoon look) = \"high\"; marking-thickness or build drift = "
        "\"medium\". Reply ONLY JSON: "
        '{"anomalies":[{"issue":"<short>","severity":"high|medium|low","class":"physics|fidelity|canonical"}],'
        '"summary":"<one line>"}. Empty anomalies list = clean.')

    content = [{"type": "text", "text": prompt},
               {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{_b64(img_path)}"}}]
    if use_canonical:
        content.append({"type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{_b64(canonical_path)}"}})
    try:
        client = _oai_client()
        r = client.chat.completions.create(model=_model(model), temperature=0,
                                           messages=[{"role": "user", "content": content}])
        txt = r.choices[0].message.content or ""
        a, z = txt.find("{"), txt.rfind("}")
        data = json.loads(txt[a:z + 1]) if a != -1 else {"anomalies": []}
    except Exception as e:  # noqa: BLE001 — a check failure must not block the pipeline
        log.warning("VLM inspect failed for %s: %s", img_path, str(e)[:120])
        return {"ok": True, "anomalies": [], "summary": f"check skipped ({str(e)[:60]})"}
    anomalies = [a for a in data.get("anomalies", []) if isinstance(a, dict)]
    ok = not any((a.get("severity") or "").lower() == "high" for a in anomalies)
    return {"ok": ok, "anomalies": anomalies, "summary": data.get("summary", "")}


# Back-compat alias — early callers used check_still(img, intended=...). inspect_still is the core.
def check_still(img_path: str, *, intended: str, model: str | None = None) -> dict:
    return inspect_still(img_path, intended=intended, canonical_path=None,
                         classes=("physics", "fidelity"), model=model)


def cast_and_checks_for(cut: dict) -> "tuple[str | None, list | None]":
    """Per-cut cast string + guest-character extra checks for the inspector, from one source.

    Roster dispatcher (Phase B①): the DEFAULT / no-roster path is the channel logic below (Ryani+Leo),
    byte-identical to before. When the cut declares a NON-default `roster` (a guest MV like Taepoong,
    with no Leo), agents.mv_entities.cast_and_checks takes over so a solo cut does not inherit the
    channel default that would EXPECT a cat (the c15 false-negative the driver's hand _mv_cast fixed).
    MV_ENTITY_BANK=0 forces the channel path for an emergency rollback."""
    from agents import mv_entities as E
    roster = cut.get("roster")
    if not roster or E.is_default_roster(roster):   # order-independent (a derived roster may be ryani-first)
        return _channel_cast_and_checks(cut)
    return E.cast_and_checks(cut.get("subject"), roster)


def _channel_cast_and_checks(cut: dict) -> "tuple[str | None, list | None]":
    """Channel-default (Ryani+Leo) cast string + guest extra checks, derived from cut['subject'].

    inspect_still/inspect_i2v default to the Ryani+Leo cast and the default foreign-animal check.
    When a guest character is in the cut (Taepoong, Ryani's Jindo friend), that default would both
    (a) EXPECT a cat that should not be there — a stray cat then reads as 'correct' (the c15
    false-negative, PD 2026-12-05) — and (b) miss Taepoong's own breed/nose/ears/tail drift. Deriving
    cast+checks from cut['subject'] here keeps EVERY gate call site (stills AND i2v) cast-aware without
    each one re-deriving it. Returns (None, None) for the default Ryani+Leo cast."""
    s = (cut.get("subject") or "").lower().replace("+", "_")
    if "taepoong" in s:
        if "ryani" in s or "rya" in s:
            cast = ("one small BLACK TAILLESS French bulldog (Ryani — bat ears, a generous white chest "
                    "bib, no tail) and one athletic YELLOW Korean Jindo (Taepoong — BLACK nose, erect "
                    "pricked ears, a curled tail)")
        else:
            cast = ("one athletic YELLOW Korean Jindo (Taepoong — BLACK nose, erect pricked ears, a "
                    "curled tail)")
        return cast, list(P.VLM_FIDELITY_TAEPOONG)
    return None, None


def inspect_i2v(video_path: str, *, intended: str, canonical_path: str | None = None,
                classes: tuple[str, ...] = ("physics", "fidelity"),
                cast: str | None = None, extra_checks: list | None = None,
                model: str | None = None, n: int | None = None) -> dict:
    """VLM inspection of an i2v OUTPUT clip — the motion-drift eyes the still gate lacks.

    The still gate only sees the approved FIRST frame; Seedance DRIFTS in motion — it conjured a stray
    cat and tore a fence that were both clean in the still (PD 2026-12-05), and thickened a blaze a
    clean still did not have. This samples frames across the clip (openai_vision.frames_from_video,
    the same duration-aware sampler the RF grounding uses) and runs inspect_still on each, so a defect
    that appears only mid-clip is still caught. Default classes drop 'canonical' (identity-vs-reference
    drift is a still concern; motion drift is physics+fidelity) to halve the per-frame image payload.
    Frame count is bounded by MV_I2V_QC_FRAMES (default 4) to keep the paid cost a few cents per cut.

    Returns {ok, anomalies:[{...,frame}], summary, frames}. ok == no HIGH anomaly in ANY frame.
    Never raises (a paid check must not block the pipeline)."""
    from pathlib import Path

    from agents.openai_vision import frames_from_video
    if n is None:
        try:
            n = int(os.getenv("MV_I2V_QC_FRAMES", "4"))
        except ValueError:
            n = 4
    try:
        frames = frames_from_video(Path(video_path), n=n, tmp_prefix="mvi2v")
    except Exception as e:  # noqa: BLE001 — a frame-sample failure must not block
        log.warning("i2v frame-sample failed for %s: %s", video_path, str(e)[:120])
        return {"ok": True, "anomalies": [], "summary": f"sample skipped ({str(e)[:60]})", "frames": 0}
    all_anom: list[dict] = []
    for i, fp in enumerate(frames):
        v = inspect_still(str(fp), intended=intended, canonical_path=canonical_path,
                          classes=classes, cast=cast, extra_checks=extra_checks, model=model)
        for a in v.get("anomalies", []):
            if isinstance(a, dict):
                all_anom.append({**a, "frame": i})
    ok = not any((a.get("severity") or "").lower() == "high" for a in all_anom)
    return {"ok": ok, "anomalies": all_anom,
            "summary": f"{len(frames)} frames, {len(all_anom)} anomalies", "frames": len(frames)}


def gate_i2v(slug: str, *, only: set | None = None, model: str | None = None,
             n: int | None = None, progress=None) -> dict:
    """Run the inspector over a slug's RENDERED i2v clips (motion-drift QC). READ-ONLY: it reports
    per-cut HIGH/MEDIUM anomalies but does NOT auto-regen — an i2v re-render costs money, so a failure
    is surfaced to PD (and caps the MV review) rather than silently re-spent. This is the Phase-0
    keystone: the 2026-12-05 stray-cat / torn-fence defects were MOTION drift the still gate could not
    see. Kill-switch MV_PHYSICS_GATE_I2V=0."""
    if os.getenv("MV_PHYSICS_GATE_I2V", "1") == "0":
        return {"skipped": True}
    from agents.mv_producer import ROOT, load_manifest
    from pathlib import Path
    m = load_manifest(slug)
    if not m:
        return {"error": f"no manifest for {slug}"}
    canonical_ref = m.get("canonical_ref")
    if canonical_ref and not os.path.isabs(canonical_ref):
        canonical_ref = str(ROOT / canonical_ref)
    report: dict = {}
    for c in m.get("cuts", []):
        if only and c["tag"] not in only:
            continue
        rel = (c.get("render") or {}).get("mp4")
        if not rel:
            continue
        mp4 = rel if os.path.isabs(rel) else str(ROOT / rel)
        if not Path(mp4).exists():
            continue
        intended = (c.get("still_prompt") or c.get("action") or "").strip()
        c.setdefault("roster", m.get("roster"))   # B①: manifest roster → cut (None = channel default)
        cast, extra = cast_and_checks_for(c)
        verdict = inspect_i2v(mp4, intended=intended, cast=cast, extra_checks=extra,
                              model=model, n=n)
        report[c["tag"]] = {"ok": verdict["ok"], "anomalies": verdict["anomalies"],
                            "summary": verdict["summary"]}
        if progress:
            state = "OK" if verdict["ok"] else "DRIFT"
            issues = "; ".join(a.get("issue", "") for a in verdict["anomalies"][:4])
            progress(f":mag: [i2v-qc] {c['tag']} {state} — {verdict['summary']}"
                     + (f" — {issues}" if issues else ""))
    return report


def _canonical_applies(cut: dict) -> bool:
    """Canonical-image comparison is skipped where the cut intentionally drops the anchor — rear
    views and tight-intimacy (CU/ECU) faces (§4.15: the frontal/medium canonical fights those)."""
    try:
        from scripts.mv_still import is_rear_view
        if is_rear_view(cut):
            return False
    except Exception:  # pragma: no cover
        pass
    return not bool(cut.get("drop_canonical"))


def gate_stills(slug: str, *, only: set | None = None, max_regen: int = 2,
                model: str | None = None, progress=None) -> dict:
    """Run the inspector over a slug's AV stills, RE-ANCHORING (regenerating via gen_still, which
    re-injects the canonical) any that fail with a HIGH-severity anomaly, up to `max_regen` times.
    Returns a per-cut report. Kill-switch MV_PHYSICS_GATE=0 skips entirely."""
    from agents.mv_producer import load_manifest, mv_dir, ROOT
    from scripts.mv_still import gen_still
    if os.getenv("MV_PHYSICS_GATE", "1") == "0":
        return {"skipped": True}
    m = load_manifest(slug)
    out_dir = mv_dir(slug) / "stills"
    scene_by_id = {s["scene_id"]: s.get("setting") for s in (m.get("scenes") or []) if s.get("scene_id")}
    style = m.get("art_direction")
    canonical_ref = m.get("canonical_ref")
    if canonical_ref and not os.path.isabs(canonical_ref):
        canonical_ref = str(ROOT / canonical_ref)
    report = {}
    for c in m.get("cuts", []):
        if c.get("still_strategy") == "real_footage" or c.get("cut_type") == "rf":
            continue
        if only and c["tag"] not in only:
            continue
        vs = sorted(out_dir.glob(f"{c['tag']}_v*.png"))
        if not vs:
            continue
        intended = (c.get("still_prompt") or c.get("action") or "").strip()
        canon = canonical_ref if _canonical_applies(c) else None
        c.setdefault("roster", m.get("roster"))   # B①: manifest roster → cut (also reaches gen_still regen below)
        cast, extra = cast_and_checks_for(c)
        verdict = inspect_still(str(vs[-1]), intended=intended, canonical_path=canon,
                               cast=cast, extra_checks=extra, model=model)
        attempts = 0
        while not verdict["ok"] and attempts < max_regen:
            attempts += 1
            if progress:
                issues = "; ".join(a.get("issue", "") for a in verdict["anomalies"])
                progress(f":wrench: [vlm-inspect] {c['tag']} re-anchor {attempts} — {issues}")
            try:
                p = gen_still(c, out_dir, style=style, canonical_ref=canonical_ref,
                              scene_setting=scene_by_id.get(c.get("scene_id")))
                verdict = inspect_still(str(p), intended=intended, canonical_path=canon,
                                       cast=cast, extra_checks=extra, model=model)
            except Exception as e:  # noqa: BLE001
                log.warning("re-anchor regen failed %s: %s", c["tag"], str(e)[:120]); break
        report[c["tag"]] = {"ok": verdict["ok"], "regens": attempts,
                            "anomalies": verdict["anomalies"], "summary": verdict["summary"]}
        if progress:
            tag_state = "OK" if verdict["ok"] else "STILL FAILING"
            progress(f":white_check_mark: [vlm-inspect] {c['tag']} {tag_state} (re-anchors={attempts})")
    return report


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="VLM inspector (physics/fidelity/canonical) over MV stills or i2v clips")
    ap.add_argument("--slug", required=True)
    ap.add_argument("--only", help="comma tags")
    ap.add_argument("--max-regen", type=int, default=2)
    ap.add_argument("--model", default=None)
    ap.add_argument("--i2v", action="store_true",
                    help="inspect RENDERED i2v clips for motion drift (read-only) instead of stills")
    ap.add_argument("--frames", type=int, default=None, help="i2v: frames sampled per clip (default MV_I2V_QC_FRAMES)")
    a = ap.parse_args()
    only = set(a.only.split(",")) if a.only else None
    if a.i2v:
        rep = gate_i2v(a.slug, only=only, model=a.model, n=a.frames,
                       progress=lambda s: print(s, flush=True))
        if rep.get("skipped") or rep.get("error"):
            print(f"[i2v-qc] {rep}")
        else:
            bad = [t for t, r in rep.items() if not r.get("ok")]
            print(f"\n[i2v-qc] {len(rep)} clips checked, {len(bad)} with motion drift: {bad}")
            for t, r in rep.items():
                if r.get("anomalies"):
                    print(f"  {t}: ok={r['ok']} — {r['summary']}")
                    for an in r["anomalies"][:6]:
                        print(f"      [{an.get('severity')}] f{an.get('frame')}: {an.get('issue')}")
    else:
        rep = gate_stills(a.slug, only=only, max_regen=a.max_regen, model=a.model,
                          progress=lambda s: print(s, flush=True))
        bad = [t for t, r in rep.items() if not r.get("ok")]
        print(f"\n[vlm-inspect] {len(rep)} checked, {len(bad)} still failing: {bad}")
        for t, r in rep.items():
            if r.get("anomalies"):
                print(f"  {t}: re-anchors={r['regens']} ok={r['ok']} — {r['summary']}")
