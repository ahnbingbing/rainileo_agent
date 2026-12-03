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
    checklist = "\n".join(f"  - {c}" for c in lines)

    prompt = (
        "You are a strict inspector of an AI-generated film still. The intended subjects are exactly TWO "
        "real pets: one small BLACK TAILLESS French bulldog (female, slender fine-boned face, a THIN white "
        "blaze + small chin/chest/paw white) and one ORANGE TABBY cat (slightly smaller than the dog).\n\n"
        f"INTENDED scene for this shot (CONTEXT so you don't mistake deliberate creative choices for "
        f"errors — this is NOT a spec to match; do NOT flag any scene/background/style/composition "
        f"mismatch between the image and this text):\n{intended or '(none given)'}\n\n"
        "Flag ONLY clear, UNINTENDED defects drawn from the list below — report NOTHING that is not "
        "one of these (no scene/style/framing commentary):\n" + checklist + "\n")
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
        verdict = inspect_still(str(vs[-1]), intended=intended, canonical_path=canon, model=model)
        attempts = 0
        while not verdict["ok"] and attempts < max_regen:
            attempts += 1
            if progress:
                issues = "; ".join(a.get("issue", "") for a in verdict["anomalies"])
                progress(f":wrench: [vlm-inspect] {c['tag']} re-anchor {attempts} — {issues}")
            try:
                p = gen_still(c, out_dir, style=style, canonical_ref=canonical_ref,
                              scene_setting=scene_by_id.get(c.get("scene_id")))
                verdict = inspect_still(str(p), intended=intended, canonical_path=canon, model=model)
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
    ap = argparse.ArgumentParser(description="VLM still inspector (physics/fidelity/canonical) over MV stills")
    ap.add_argument("--slug", required=True)
    ap.add_argument("--only", help="comma tags")
    ap.add_argument("--max-regen", type=int, default=2)
    ap.add_argument("--model", default=None)
    a = ap.parse_args()
    only = set(a.only.split(",")) if a.only else None
    rep = gate_stills(a.slug, only=only, max_regen=a.max_regen, model=a.model,
                      progress=lambda s: print(s, flush=True))
    bad = [t for t, r in rep.items() if not r.get("ok")]
    print(f"\n[vlm-inspect] {len(rep)} checked, {len(bad)} still failing: {bad}")
    for t, r in rep.items():
        if r.get("anomalies"):
            print(f"  {t}: re-anchors={r['regens']} ok={r['ok']} — {r['summary']}")
