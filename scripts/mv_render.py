"""Stage 6 — AV Seedance FAST i2v render (manifest-driven, generic).

Reuses the PROVEN brillion render path (scripts/mv_brillion_seedance.py): each AV cut's
approved gpt-image-2 still → Seedance FAST i2v (5s, 9:16) with a MOTION-ONLY prompt.
Unlike the brillion hardcoded dict this reads the manifest, so it works for any MV.

Motion-prompt contract (Seedance best-practices, notes/model_prompting_guides.md §Seedance +
memory mv_generator_prompt_footguns):
  • ONE primary + ONE secondary motion, "slow/gently"; the director's motion_prompt is the seed.
  • ONE camera move stated in pacing words (from the cut's camera_move).
  • Character LOCK appended, POSITIVE-phrased (Seedance is negation-averse → "tailless, short
    smooth rear" beats "no tail"; cat tail sways). This fights the Ryani-tail / Leo-drift classes.
  • Footgun sanitizer: anthropomorphic "arms/legs" → "front/back legs"; strip cheap
    "confetti/sparkles rain down" clauses (PD 2026-11-19 killed the cheap-glitter look).

RF cuts are skipped (they ride real footage — make_mv trims them at assemble).
"""
from __future__ import annotations

import argparse
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEEDANCE = ROOT / "scripts" / "animate_seedance_i2v.py"
log = logging.getLogger("scripts.mv_render")

# Positive-phrased character locks (Seedance negation-averse). The i2v INPUT is the approved still,
# which already has the correct fine markings — so the lock must say "keep them AS SHOWN, unchanged",
# NOT re-list "white blaze and chest". Naming the markings invites Seedance to ENLARGE/thicken them
# (PD frame-QC: Ryani's markings thickened in the i2v even though the still was clean). Mirror the
# still-prompt lesson: don't re-describe what the image shows; lock it to preserve.
LOCK_RYANI = ("Keep the small black French bulldog exactly as she already appears in the image — flat "
              "bat-eared face, tailless with a short smooth rounded rear; she is a FEMALE dog whose "
              "underbelly stays smooth featureless black fur with NO visible genitalia of any kind; her "
              "white markings stay exactly as fine and small as they are in the image. She stays on all "
              "four paws (she does not stand up on two legs).")
# Cat-tail continuity (i2v): Seedance can detach Leo's orange tail into a separate floating shape as it
# animates. Positive-phrase the fix (Seedance negation-averse): his tail stays attached as ONE connected
# part of his body.
_LEO_TAIL_I2V = ("his long orange tail stays attached to his own body as one connected part of it and "
                 "sways gently")
LOCK_LEO = ("Keep the orange tabby cat exactly as he already appears in the image — dark M-forehead, "
            f"chartreuse eyes; {_LEO_TAIL_I2V}.")
LOCK_BOTH = ("Keep both animals exactly as they already appear in the image. The orange tabby cat: "
             + _LEO_TAIL_I2V + ". The small black French bulldog: bat ears, tailless with a short smooth "
             "rounded rear, a FEMALE dog whose underbelly stays smooth featureless black fur with NO "
             "visible genitalia of any kind, her white markings staying exactly as fine and small as in "
             "the image. Both animals stay comparable in size.")
# Distance-aware lock for WS/aerial: at that scale the detailed marking lock backfires — Seedance
# ENLARGES the named white blaze/chest and splits the "swaying tail" into a separate floating/under-car
# shape (PD frame-QC: thick WS markings + detached tail at 47-49s). So mirror the still's WS _FRAMING
# ("silhouette, markings small") instead of naming markings: positively keep them small and whole.
LOCK_WS = ("Keep the pets tiny and whole — a small mostly-black tailless French bulldog with a smooth "
           "rounded rear and a small orange cat, read as little silhouettes. The dog's white markings "
           "stay small and faint, and each animal stays one clean connected body.")
# Taepoong (guest character) i2v locks — Seedance drifts his nose yellow / ears floppy / tail uncurled /
# build chubby in motion unless locked. Positive-phrased, "as shown" (don't re-list = don't inflate).
LOCK_TAEPOONG = ("Keep the yellow Jindo dog exactly as he already appears in the image — his BLACK nose, "
                 "erect pricked ears, curled tail and firm muscular build all staying exactly as shown: "
                 "his nose stays black, his ears stay up, his tail stays curled, his build stays lean and "
                 "firmly muscular.")
LOCK_RYA_TAE = ("Keep both dogs exactly as they already appear in the image. The small black French bulldog: "
                "bat ears, tailless with a short smooth rounded rear, white markings staying exactly as fine "
                "and small as in the image. The yellow Jindo: BLACK nose, erect pricked ears, curled tail, "
                "lean firmly-muscular build — all staying exactly as shown (nose stays black, ears up, tail "
                "curled, build lean). Ryani stays a bit smaller than the Jindo.")
LOCK_WS_RT = ("Keep the dogs tiny and whole — a small mostly-black tailless French bulldog with a smooth "
              "rounded rear and a yellow Jindo (black nose, pricked ears, curled tail), read as little "
              "silhouettes. The frenchie's white markings stay small and faint; each dog stays one clean "
              "connected body; the Jindo keeps his curled tail.")
# SOLO WS locks — a WS cut with ONE named subject must NOT name the other animal (the pair/default WS lock
# names the frenchie or the cat, summoning a second animal into a solo frame — the c01 taepoong-solo bug).
LOCK_WS_TAE = ("Keep the Jindo tiny and whole — a single small yellow Jindo (black nose, pricked ears, "
               "curled tail), the ONLY animal, read as a little silhouette, one clean connected body.")
LOCK_WS_RYA = ("Keep the dog tiny and whole — a single small mostly-black tailless French bulldog with a "
               "smooth rounded rear, the ONLY animal, read as a little silhouette, one clean connected body; "
               "her white markings stay small and faint.")

# Camera-move → Seedance phrasing. The conti-Director emits an OPEN vocabulary (lateral tracking,
# static hold, crane-down orbit, low side tracking, whip pan …), so resolve by KEYWORD rather than
# exact match — else a new move silently falls back to generic "gently" and the drive's lateral
# tracking (the move that carries the cruise continuity) never reaches i2v. Order = most motion-rich
# first so a compound like "crane-down orbit" keeps its motion and "static"/"hold" only win when
# nothing else matches.
_CAM_RULES = [
    (("lateral track", "side track", "tracking"), "Camera tracks smoothly alongside them, moving laterally with the motion."),
    (("orbit",), "Camera slowly orbits around them."),
    (("push-in", "push in", "zoom-in", "zoom in"), "Camera slowly pushes in."),
    (("zoom-out", "zoom out", "pull back", "pullback"), "Camera slowly pulls back."),
    (("crane up", "crane-up"), "Camera slowly cranes up."),
    (("crane down", "crane-down"), "Camera slowly cranes down."),
    (("crane", "aerial"), "Camera slowly cranes over them."),
    (("tilt-up", "tilt up"), "Camera slowly tilts up."),
    (("tilt-down", "tilt down", "tilt"), "Camera slowly tilts down."),
    (("whip", "pan"), "Camera whips quickly across to them."),
    (("static", "hold", "lock"), "Camera holds still."),
]


def _cam_phrase(cam: str | None) -> str:
    c = (cam or "").lower().strip()
    for keys, phrase in _CAM_RULES:
        if any(k in c for k in keys):
            return phrase
    return "Camera moves slowly and gently."


def _camera_fixed(cut: dict, fast: bool = False) -> bool:
    """True iff this cut can use Seedance's native `camera_fixed` param — pinning the CAMERA (spatial
    anchor) while subjects still move (the Disen-Forcing split, by a structured param not a prompt
    negation). Applies ONLY to genuinely static cuts; moving cuts (lateral/tilt/pan/zoom) are excluded
    (they get a positive focal-length hold in the prompt instead).

    ★The Seedance FAST model REJECTS camera_fixed in i2v (HTTP 400 "not supported for
    dreamina-seedance-2-0-fast"), so it is available on the STANDARD model only — on fast, static cuts
    fall back to the prompt focal-length hold. Kill-switch MV_CAMERA_FIXED=0."""
    if fast or os.getenv("MV_CAMERA_FIXED", "1") == "0":
        return False
    return _cam_phrase(cut.get("camera_move")) == "Camera holds still."


def _lock(subject: str, shot: str = "", roster=None) -> str:
    """Shot-aware character lock — MUST mirror the still's build_prompt shot handling, or i2v
    re-introduces what the still correctly dropped:
      • insert / detail cut → NO lock at all. The still has no full pet (just an object/paw/blanket);
        ordering Seedance to "keep the cat and dog" makes it HALLUCINATE pets into a pet-less frame
        (PD: equalizer inserts grew pets; Ryani peeked out from under the blanket).
      • WS / aerial → distance lock (silhouette, markings not emphasized) — naming markings here
        inflates them and splits the tail at small scale.
      • CU / MS / ECU → full per-subject marking lock (detail is wanted and holds).

    The LOCK_* constants live here; the roster-aware dispatch (so 'both' on a Leo-less MV can't lock
    Leo) lives in agents.mv_entities.locks (Phase B①). Byte-identical for the default roster."""
    from agents import mv_entities as E
    return E.locks(subject, shot, roster)


def _sanitize(motion: str) -> str:
    """Strip the known Seedance footguns from the director's motion seed."""
    m = motion or ""
    # anthropomorphic limb words → four-legged animal anatomy
    m = re.sub(r"\barms and legs\b", "front and back legs", m, flags=re.I)
    m = re.sub(r"\barms\b", "front paws", m, flags=re.I)
    # cheap glitter/confetti (PD 2026-11-19): remove any "...sparkles/confetti ... rain/fall down" clause
    m = re.sub(r"[,;]?\s*(digital\s+)?(sparkles?|confetti|glitter)[^.;,]*\b(rain|fall|shower|pour)[^.;,]*",
               "", m, flags=re.I)
    m = re.sub(r"\s{2,}", " ", m).strip(" ,;")
    return m


def motion_prompt(cut: dict, fast: bool = True) -> str:
    """Compose the Seedance motion prompt: sanitized motion + camera pacing + positive char lock.
    `fast` tells whether camera_fixed will be applied (standard model only) so static cuts on the fast
    model still get the positive focal-length hold in the prompt."""
    motion = _sanitize(cut.get("motion_prompt") or cut.get("action") or "gentle idle motion")
    cam = _cam_phrase(cut.get("camera_move"))
    # Anti zoom-sawtooth (PD: "또 만들면 줌인 줌아웃 또 생길 것 같은데"). Seedance's default drift is to
    # push in on EVERY cut; independently generated, those internal zooms concatenate into the zoom
    # sawtooth at every cut boundary — the root PD flags, independent of still shot-size variety.
    #   • STATIC cuts pin the camera with the native `camera_fixed` API param (render_cut) — structural,
    #     no prompt text needed, so skip the focal-length line here (and drop its negation).
    #   • MOVING-but-not-zoom cuts (lateral/tilt/pan) can't use camera_fixed (it would kill the move),
    #     so they keep a POSITIVE focal-length hold (Seedance is negation-averse → not "do not zoom").
    if not _camera_fixed(cut, fast) and "pushes in" not in cam and "pulls back" not in cam:
        cam += " Keep a constant focal length so only the stated camera move happens."
    if not motion.endswith((".", "!")):
        motion += "."
    # family_memory: the subjects are REAL PEOPLE from the source photograph, not pets. The pet lock and the
    # "set of animals" preserve clause are WRONG (they name animals/fences into a human photo) — swap in a
    # human identity-preservation clause so Seedance holds each real face for the whole clip (the lane's
    # whole point; agents.mv_principles family brief §1). Positive-phrased (negation-averse model).
    if cut.get("identity_refs"):
        preserve = ("The photograph already shows the real people exactly as they are. Animate only gentle "
                    "natural life — soft breathing, hair and clothing stirring in the breeze, a faint warm "
                    "shift of expression — while EVERY person's face stays EXACTLY the same real individual, "
                    "unchanged in identity, age, and features. The number of people stays the same and the "
                    "background stays stable; it remains a real photograph, never redrawn or cartoonised.")
        return f"{motion} {cam} {preserve}".strip().replace("  ", " ")
    # Inserts are detail shots of an object only — say so positively (Seedance is negation-averse) so
    # it animates the object, not a conjured subject.
    insert_framing = "This is a detail shot of the object only. " if (cut.get("shot_size") or "").strip().lower() == "insert" else ""
    lock = _lock(cut.get("subject"), cut.get("shot_size"), cut.get("roster"))
    # Preserve the approved still (Seedance drifts in motion: it conjured a stray cat and tore the fence,
    # PD 2026-12-05). FULLY positive — naming the thing to forbid ("no cat") summons it in a negation-averse
    # model (T2I-NSI arXiv:2611.09304). Assert the wanted end-state instead: the set is already complete.
    preserve = ("The image already shows the complete, correct set of animals; animate only their movement "
                "while the count and the identities stay exactly the same. Every fence, wall and object "
                "stays whole and solid throughout.")
    # Clothed/anthropomorphic MV cuts (B lane «네가 날 구했어»): Seedance STRIPS the pets' outfits in motion
    # unless the wardrobe is positively locked — the still shows the dress/coat but i2v renders bare fur (and
    # on an upright belly-exposed pose, spurious anatomy + a size shrink). The char LOCK has no wardrobe
    # clause, so a cut that dressed the pets must assert it. Opt-in via cut["wardrobe"] (a short outfit
    # phrase); zero effect on the undressed daily RF/AV pipeline. Kill-switch MV_WARDROBE_LOCK=0.
    wardrobe = cut.get("wardrobe")
    wear = ""
    if wardrobe and os.getenv("MV_WARDROBE_LOCK", "1") != "0":
        wear = (f" Both animals stay FULLY CLOTHED the entire time in {wardrobe}; their clothes stay on and "
                f"cover their bodies, never slipping off or revealing bare fur or belly.")
    return f"{motion} {insert_framing}{cam} {lock} {preserve}{wear}".strip().replace("  ", " ")


def _i2v_ref_images(cut: dict, still_p: str) -> list[str]:
    """Reference-image set for Seedance `--mode ref` (Omni Reference) — the A1 cross-shot drift lever.

    BytePlus forbids mixing first_frame with reference_* (CLAUDE.md Seedance modes), so ref mode drops
    the approved still as the hard first frame. We recover its COMPOSITION by passing the still itself as
    the FIRST reference image (a soft scene/pose anchor), then the per-entity CANONICAL character photos
    (leo_real/ryani_real2/taepoong_canonical, resolved from the cut's subject) as IDENTITY anchors — so
    the model holds each character for the WHOLE clip, not just frame 1 (fixes mid-clip drift / the wrong
    animal getting summoned). Star-shaped (every cut → the same canonical photos, never a chain).

    family_memory lane: a cut carries its OWN identity_refs (face crop(s) from the SAME source photo it
    animates — the real parents, per-era, never a global canon). Those REPLACE the pet canonical refs so
    the human face is held to the real photo, not a pet library (agents.mv_principles family brief §1-2)."""
    refs = [still_p]
    own = cut.get("identity_refs") or []
    if own:
        for r in own:
            rp = r if Path(r).is_absolute() else str(ROOT / r)
            if rp not in refs and Path(rp).exists():
                refs.append(rp)
        return refs[:9]
    try:
        from scripts.mv_still import _refs_and_identity
        char_refs, _ = _refs_and_identity(cut.get("subject", "both"), cut.get("roster"))
        for r in char_refs:
            rp = r if Path(r).is_absolute() else str(ROOT / r)
            if rp not in refs and Path(rp).exists():
                refs.append(rp)
    except Exception as e:  # noqa: BLE001
        log.warning("ref-image resolve failed for %s: %s", cut.get("tag"), str(e)[:100])
    return refs[:9]   # BytePlus cap


def _is_drift_prone(cut: dict) -> bool:
    """A cut where identity drift is the real risk → worth ref mode's identity-conditioning (even at the
    cost of composition crispness). Deterministic: MULTI-SUBJECT (2+ pets in one frame = hardest identity,
    the solo-WS-lock / wrong-animal class) OR a per-MV-declared GUEST character (driver sets drift_prone —
    e.g. Taepoong, who has no reliable real footage, unlike the core Ryani/Leo). Easy solo core cuts → i2v.

    family_memory: a real human face is ALWAYS drift-prone — a face that shifts mid-clip reads as a
    different person — so any cut carrying identity_refs (face crops) is drift-prone regardless of subject."""
    if cut.get("identity_refs"):
        return True
    if cut.get("drift_prone"):
        return True
    s = (cut.get("subject") or "").lower()
    return "both" in s or "_" in s or "+" in s


def _i2v_mode(cut: dict) -> str:
    """Resolve the Seedance mode. Precedence: explicit cut['i2v_mode'] > MV_I2V_REF_AUTO drift-prone policy
    > 'i2v' default. PD 2026-12-13 cost call: ref is acceptable and cheaper-to-author on hard cuts (identity
    from canonical refs → skip the still-perfection grind), so drift-prone cuts auto-ref when MV_I2V_REF_AUTO=1.
    i2v stays sharper in motion, so EASY cuts keep i2v. MV_I2V_REF_MODE=0 force-disables ALL ref (kill)."""
    ref_off = os.getenv("MV_I2V_REF_MODE", "1") == "0"
    explicit = (cut.get("i2v_mode") or "").lower()
    if explicit in ("ref", "interp", "i2v"):
        if explicit == "ref" and ref_off:
            return "i2v"                                     # ref kill → i2v
        if explicit == "interp" and os.getenv("MV_I2V_INTERP", "1") == "0":
            return "i2v"                                     # interp kill (A2) → i2v
        return explicit
    # Pet lane: ref only when MV_I2V_REF_AUTO=1 (opt-in cost policy). family_memory: a cut carrying its own
    # identity_refs (face crops of the real parents) ALWAYS auto-refs — the human-face lock is not optional
    # (agents.mv_principles.check_face_anchor_lock enforces it). MV_I2V_REF_MODE=0 still force-kills all ref.
    if not ref_off and _is_drift_prone(cut) and (
            cut.get("identity_refs") or os.getenv("MV_I2V_REF_AUTO", "0") == "1"):
        return "ref"
    return "i2v"


def render_cut(cut: dict, out_dir: Path, *, seconds: int = 5, fast: bool = True,
               mode: str | None = None, dry_run: bool = False) -> Path | None:
    still = cut.get("still", {}).get("path")
    if not still:
        raise SystemExit(f"cut {cut['tag']} has no still to animate")
    still_p = still if Path(still).is_absolute() else str(ROOT / still)
    if not Path(still_p).exists():
        raise SystemExit(f"still missing on disk for {cut['tag']}: {still_p}")
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{cut['tag']}.mp4"
    prompt = motion_prompt(cut, fast=fast)
    md = (mode or _i2v_mode(cut))
    cmd = [sys.executable, str(SEEDANCE), "--prompt", prompt,
           "--seconds", str(seconds), "--ratio", "9:16", "--output", str(out)]
    if md == "ref":
        # A1 — Omni Reference: still (soft composition anchor) + canonical character photos (identity).
        refs = _i2v_ref_images(cut, still_p)
        cmd += ["--mode", "ref"]
        for r in refs:
            cmd += ["--ref-image", r]
        anchor = f"ref×{len(refs)} ({', '.join(Path(r).name for r in refs)})"
    elif md == "interp":
        # A2 — first+last pin. last-frame must be prepared by the caller (cut['last_frame_path']).
        lf = cut.get("last_frame_path")
        lf_p = (lf if (lf and Path(lf).is_absolute()) else str(ROOT / lf)) if lf else None
        if not lf_p or not Path(lf_p).exists():
            log.warning("%s: interp requested but no last_frame_path — falling back to i2v", cut["tag"])
            md = "i2v"
        else:
            cmd += ["--mode", "interp", "--image", still_p, "--last-frame", lf_p]
            anchor = f"interp ({Path(still_p).name}→{Path(lf_p).name})"
    if md == "i2v":
        cmd += ["--mode", "i2v", "--image", still_p]
        anchor = Path(still_p).name
    if fast:
        cmd.append("--fast")
    if md in ("i2v", "interp") and _camera_fixed(cut, fast):
        cmd.append("--camera-fixed")   # native camera anchor-lock, STANDARD only (fast rejects); N/A to ref
    print(f"==> {cut['tag']} [{md}]: {anchor} -> {out.name}")
    print(f"    {prompt[:120]}")
    if dry_run:
        print("    DRY-RUN cmd:", " ".join(cmd))
        return None
    r = subprocess.run(cmd, cwd=str(ROOT))
    if r.returncode != 0 or not out.exists():
        print(f"    FAILED {cut['tag']}")
        return None
    return out


def render_manifest(m: dict, *, only: set | None = None, progress_cb=None, fast: bool = True) -> dict:
    from agents.mv_producer import ROOT as PROOT, mv_dir, cut_needs_render, save_manifest, stamp_wardrobe
    out_dir = mv_dir(m["slug"]) / "cuts"
    stamp_wardrobe(m)  # §8.12 lockstep: concept wardrobe_lock → cut['wardrobe'] on clothed cuts → i2v lock
    for c in m["cuts"]:
        if c.get("still_strategy") == "real_footage":
            continue  # RF cut — trimmed from real footage at assemble, no Seedance
        if only and c["tag"] not in only:
            continue
        if not only and not cut_needs_render(c):
            continue  # up-to-date render exists
        c.setdefault("roster", m.get("roster"))   # B①: manifest roster → cut (lock/refs roster-aware)
        if progress_cb:
            progress_cb(f":clapper: [render] Seedance i2v {c['tag']} ({c.get('subject')})")
        # Resilient per-cut: Seedance FAST fails transiently (API/network). Retry a few times and,
        # on persistent failure, SKIP this cut rather than crash the whole batch — a 23-cut MV render
        # must not die on one bad call. stage_render's post-check reports any cut left unrendered.
        out = None
        for attempt in range(3):
            try:
                out = render_cut(c, out_dir, fast=fast)
                if out and Path(out).exists():
                    break
                out = None
            except Exception as e:  # noqa: BLE001
                log.warning("render_cut %s attempt %d failed: %s", c["tag"], attempt + 1, str(e)[:120])
                out = None
                time.sleep(8)
        if out:
            try:
                rel = str(out.relative_to(PROOT))
            except ValueError:
                rel = str(out)
            c["render"]["mp4"] = rel
            c["render"]["still_hash_at_render"] = c["still"].get("hash")
            c["change_flags"]["render_dirty"] = False
            # Persist progress after EACH cut: a long i2v batch can die mid-way (network blip), and
            # without an incremental save the done cuts' render paths are lost → the resume re-renders
            # everything. Saving here makes cut_needs_render skip the finished cuts on re-run.
            try:
                save_manifest(m)
            except Exception:  # noqa: BLE001 — never let a save hiccup abort the render
                pass
        elif progress_cb:
            progress_cb(f":warning: [render] {c['tag']} failed after retries — skipped (re-run to fill)")
    return m


def main() -> int:
    from agents.mv_producer import load_manifest, save_manifest
    ap = argparse.ArgumentParser(description="MV AV Seedance render (manifest-driven)")
    ap.add_argument("--slug", required=True)
    ap.add_argument("--only", help="comma cut tags")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--list", action="store_true", help="print composed motion prompts, render nothing")
    ap.add_argument("--standard", action="store_true", help="use standard (slower) model instead of FAST")
    a = ap.parse_args()
    m = load_manifest(a.slug)
    if a.list:
        for c in m["cuts"]:
            if c.get("still_strategy") == "real_footage":
                print(f"[{c['tag']}] RF — real footage, no Seedance")
                continue
            print(f"[{c['tag']}] {c.get('subject')}\n   {motion_prompt(c)}")
        return 0
    only = set(a.only.split(",")) if a.only else None
    if not (only or a.all):
        ap.error("--only <tags> / --all / --list")
    render_manifest(m, only=only, progress_cb=print, fast=not a.standard)
    save_manifest(m)
    print("saved", a.slug)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
