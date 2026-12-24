#!/usr/bin/env python3
"""Stage 5 — MV still board (gpt-image-2, ref-lock) + contact sheet.

Reuses the PROVEN gpt-image-2 image-edit path (scripts/mv_brillion_gpt.py): character
identity rides on editing from the REAL character photos (leo_real / ryani_real), the
scene is described in text. Per PD 2026-11-18, gpt-image-2 is far more photoreal than
nano-banana and runs locally. Character/anatomy/no-tail/no-human guards are injected so
the documented drift classes (Ryani tail/neck-white/male-anatomy, human intrusion) can't
ship (§8.1, §8.14, §6).

Version-managed: never overwrites (§7) — writes {tag}_v{NN}.png, monotonic.
"""
from __future__ import annotations

import argparse
import base64
import logging
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "assets" / "character_ref"
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except Exception:
    pass

log = logging.getLogger("scripts.mv_still")

# Identity blocks. The ref-lock (editing from leo_real/ryani_real) carries the fine detail, so this
# text only names the LOAD-BEARING markings and the documented drift classes the image alone fails to
# prevent (§8.1, §8.14). Per the official gpt-image guide the per-pass preservation reminder is kept
# SHORT and specific — a long identity paragraph drowns the cut's own action (the c10 lesson). Keep
# every real guard; just say it tight.
LEO = ("a photorealistic orange tabby cat — dark M-stripe forehead, cream cheeks/chest, large pale "
       "chartreuse yellow-green eyes, pink nose, one orange cat tail")
RYA = ("a photorealistic small black FEMALE French bulldog, NO TAIL — compact healthy build (not "
       "whippet-thin, not stocky-broad), flat brachycephalic face, smooth upright bat ears with no fur "
       "tufts. She is an OLDER dog; her markings match the real reference photo: her muzzle and lower "
       "face carry a SUBTLE scattered grey-and-white AGE GRIZZLE (fine salt-and-pepper flecking around "
       "the muzzle and between the eyes — NOT a bold solid white blaze, NOT a clean white stripe; "
       "understated and consistent shot to shot), a white chin, and a CLEAR GENEROUS white chest bib (a "
       "real, prominent chest marking — do NOT shrink it to a thin sliver); her legs and paws are "
       "essentially BLACK with only a FAINT touch of age-white at the very toe-tips (barely there — NOT "
       "white socks, NOT white feet, NOT bright white paws); the white/grizzle stays on muzzle-chin-chest "
       "and does not spread onto the nape, shoulders, back, or legs, which are solid black")
# Ryani anatomy guard (§6): she is spayed female — gpt-image must not add male anatomy on splay/belly poses.
RYA_ANAT = "Ryani's underbelly is smooth featureless black fur, no genitalia."
# Cat-tail continuity guard: gpt-image renders Leo's tail as a SEPARATE floating object or drapes it on
# the car. His tail is ONE continuous part of his body.
LEO_TAIL = ("Leo is one whole cat: his orange tail grows from his own rump and stays attached — no "
            "separate, floating, or detached orange tail anywhere, never draped on props or scenery.")
# Taepoong (PD 2026-12-04) — Ryani's friend, a GUEST character (a yellow Jindo). He is NOT Leo, NOT a cat.
# A butcher-shop dog: agile and firm-muscular (다부진), not fat, not a lean show-Jindo. ★His nose is BLACK;
# only the COAT is yellow (identity TEXT backs up the taepoong_canonical image anchor).
TAE = ("a photorealistic athletic, agile, firm-muscular (다부진 / solid well-built) YELLOW/TAN Korean "
       "Jindo-type dog — longer athletic legs, a deep chest, sturdy but NOT fat and NOT skinny (a real "
       "working Jindo, NOT a round puffy Shiba Inu, NOT a chubby lap dog). A clearly BLACK nose and black "
       "lips (NEVER a yellow or pink nose), erect PRICKED triangular ears that stay UP (never floppy), and "
       "a thick tail CURLED over his back. ONLY his coat is yellow/tan — his nose, lips and eyes are dark")
# Taepoong anatomy/framing guard (§6, same as Ryani/Leo): keep genitalia out of frame on standing poses.
TAE_ANAT = ("Taepoong's lower belly, if it is in frame, is smooth fur with no visible genitalia; frame "
            "standing/running poses from roughly the chest up or in profile so the groin is not exposed.")
NO_HUMANS = "No humans anywhere in the frame — no hands, no arms, no people; only the pet(s)."
# Physical-plausibility prior (VLIPP-style), SCENE-AGNOSTIC. T2I models violate physical commonsense
# (PhyBench/OmniPhys) — warped scale, ghosted/doubled limbs, floating bodies. MUST stay car-free: this
# is injected into EVERY MV, so any car-specific wording ("steering wheel", "inside the cabin") would
# hallucinate a car into a car-less set (the mv_ryamor dance-floor cuts grew a Mini). The recurring
# vehicle/set of a given MV belongs to that MV's art_direction + CANONICAL_LOCK, never here.
PHYSICS = ("Physically correct: correct relative scale between the animals ACTUALLY described above — "
           "neither shrunken, ballooned, nor warped. Exactly one clean body per animal — a single set of "
           "limbs, head, and tail each, with no duplicated, doubled, or ghosted parts. The frame contains "
           "only the animals named above. Both pets rest naturally on solid ground; obey gravity, nothing "
           "floats or merges into the background or props.")
PHOTO = ("Photorealistic cinematic DSLR photograph, real fur and real materials, natural photographic "
         "lighting, NOT cartoon, NOT CGI, NOT illustration. 9:16 vertical.")

LEOP = str(REF / "leo_real.png")
# PD's confirmed real Ryani (2026-11-25): thinner, neater markings than the old ryani_real.png (which
# has a WIDE white chest bib). The identity TEXT was tuned to real2 ("SMALL chest patch, THIN blaze")
# but the edit-ref IMAGE stayed the old big-bib photo — and the image anchor beats the text (§4.15 ②),
# so every Ryani still inherited the big bib the VLM gate now flags. Point the image at real2 too.
RYAP = str(REF / "ryani_real2.png")
TAEP = str(REF / "taepoong_canonical.png")   # Taepoong guest-character canonical (PD-approved v03)


def _refs_and_identity(subject: str, roster=None) -> tuple[list[str], str]:
    """Reference images + identity text per subject. The RYAP/LEOP/TAEP + identity constants live here;
    the roster-aware dispatch (so 'both' on a Leo-less MV refs the roster pair, not Leo) lives in
    agents.mv_entities.refs_and_identity (Phase B①). Byte-identical for the default roster."""
    from agents import mv_entities as E
    return E.refs_and_identity(subject, roster)


# Canonical role-label (official gpt-image multi-ref guide: give each input ref a ROLE, don't re-describe
# in text what the image already shows). The LAST ref image is the per-MV canonical; text can't lock
# geometry (the cross-shot drift root), so the image carries it and this only names the role. MUST stay
# SCENE-AGNOSTIC: it is added to any MV that sets a canonical, so any car-specific wording ("steering
# wheel", "windshield") would hallucinate a car into a car-less set. A car MV's car-specifics live in
# that MV's art_direction + its canonical IMAGE, not here.
CANONICAL_LOCK = (
    "CANONICAL REF (final image): match it exactly for the two pets' appearance — identical markings "
    "(the TAILLESS dog's fine white blaze/chin/chest/paws, the cat's tabby markings) and identical "
    "relative size (the dog is slightly bigger than the cat) — and for any recurring vehicle, prop, or "
    "set it shows. Keep all of these consistent across every shot; do not redesign, recolour, or drift "
    "them between cuts.")


# Shot-size must be REALIZED in the still, not just labeled — else every cut comes out a medium
# two-shot (the canonical ref biases medium) and the i2v push-in makes them all feel the same (the
# zoom sawtooth / "same composition" PD flagged). Reference grammar (Blinding Lights, real 151-shot
# analysis) is WS/MS-dominant with CU/ECU inserts — so FORCE the framing. This leads the prompt so it
# overrides the medium bias. Kill-switch MV_SHOTSIZE=0.
# Framing describes the FRAMING ONLY — never names example objects (that was the c10 bug: the insert
# template listed "dashboard gauge" and the model drew it, overriding the actual DETAIL). The cut's
# own DETAIL/ACTION line names the subject; framing just sets how tight and from where.
_FRAMING = {
    "ECU":    "Extreme close-up: fill the frame with the single detail named below; everything else out of frame.",
    "CU":     "Close-up: the named subject fills most of the frame, tight and intimate, shallow depth of field.",
    "MS":     "Medium shot: the two pets from the chest up, balanced, some surroundings visible.",
    "WS":     "Wide shot: the pets are SMALL in a big environment with lots of surroundings — read as "
              "silhouette and base colour (dark dog, orange cat), markings not enlarged.",
    "insert": "Tight insert / detail shot: fill the frame with ONLY the object or detail named below — "
              "the pets are NOT the subject of this shot.",
    "aerial": "Aerial / high crane: looking down from high above, the scene spread below.",
}


def is_rear_view(cut: dict) -> bool:
    """A cut whose composition looks at the car FROM BEHIND. The canonical reference image is a
    front/side view, so as an IMAGE anchor it beats the text 'from behind' (image anchor > text — the
    c22 front-view defect). For these cuts gen_still drops the canonical image so the text viewpoint
    wins, and build_prompt adds a terse rear-camera directive."""
    d = (cut.get("still_prompt") or cut.get("action") or "").lower()
    return ("from behind" in d or "rear view" in d or "behind the" in d
            or ("taillight" in d and "rear" in d))


_REAR_CAMERA = ("CAMERA IS BEHIND THE SUBJECTS looking forward from the rear: we see the pets from "
                "behind, turning their heads back over their shoulders toward this rear camera. Clear "
                "depth: something in the near foreground, the pets mid-ground, distant background beyond.")


def build_prompt(cut: dict, style: str | None = None, canonical: bool = False,
                 scene_setting: str | None = None, rear: bool = False,
                 motion_anchor: bool = False, photo_style: str | None = None) -> str:
    """Assemble the gpt-image EDIT prompt following the OFFICIAL guide (notes/model_prompting_guides.md
    §gpt-image): edit-framing + hierarchical labeled order SCENE → SHOT → DETAIL/ACTION → KEEP →
    EXCLUDE → medium, short segments, and NO self-contradiction.

    ★Context-sensitive (the fix for the c10 'dashboard on a blanket insert' disaster): an INSERT /
    detail shot has the pets as NOT the subject, so it drops the pet-identity, canonical and physics
    walls that otherwise drown the actual detail and force 'pets in the car'. It gets only the detail +
    world palette. Pet-subject cuts keep a KEEP-list (identity/world/physics) AFTER the action, so the
    creative content leads and the constraints follow (guide order), not the other way round."""
    shot = (cut.get("shot_size") or "").strip()
    is_insert = shot == "insert"
    detail = (cut.get("still_prompt") or cut.get("action") or "").strip()
    framing = _FRAMING.get(shot, "") if os.getenv("MV_SHOTSIZE", "1") != "0" else ""
    scene = ""
    if scene_setting and os.getenv("MV_SCENE_SETTING", "1") != "0":
        scene = f"SCENE: {scene_setting.strip()}."
    world = (style or "").strip()
    head = "Edit the reference photos into one new cinematic still."
    # ★Street-musical lane (opt-in per cut): allow a bustling human/cat CROWD and light ANTHROPOMORPHISM
    # (pets standing / working / performing on two legs, clothed, using props/tools) — the pet-MV default
    # forbids humans and enforces four-legged animals-only, which is wrong for a working-street / stage
    # story. Kill-switch MV_ALLOW_CROWD / MV_ANTHRO. Identity / markings / anatomy guards still hold.
    crowd = bool(cut.get("allow_crowd")) and os.getenv("MV_ALLOW_CROWD", "1") != "0"
    anthro = bool(cut.get("anthro")) and os.getenv("MV_ANTHRO", "1") != "0"
    exclude = ("EXCLUDE: no text, no watermark." if crowd
               else "EXCLUDE: no humans, no hands, no people, no text, no watermark.")
    physics = PHYSICS
    if crowd:
        physics = physics.replace("The frame contains only the animals named above. ", "")
    if anthro:
        # §8.12 lockstep: if the cut carries a wardrobe (stamped from the concept wardrobe_lock, or set
        # explicitly), name the EXACT outfit here so the still renders the SAME clothes the i2v locks —
        # else it falls back to generic "clothes" and the outfit drifts cut-to-cut.
        wear = cut.get("wardrobe")
        wear_clause = (f"wearing {wear}" if wear else "wearing clothes") + " and holding props / tools / instruments"
        physics = physics.replace(
            "Both pets rest naturally on solid ground; obey gravity, nothing floats or merges into the background or props.",
            "The named pet(s) may STAND, WALK, GESTURE and WORK UPRIGHT on two legs like a charming "
            f"anthropomorphic storybook character — {wear_clause} — "
            "while keeping their REAL photographic face, fur, exact markings, proportions and identity (a real "
            "animal, never a cartoon); exactly one clean body each, obeying gravity.")
    crowd_clause = ("BACKGROUND: a genuinely BUSTLING festive crowd fills the street / market — many "
                    "bundled-up pedestrians and stray cats, busy foot traffic (the named pet(s) stay the clear "
                    "foreground subjects)." if crowd else "")

    if is_insert:
        parts = [head, scene, (f"SHOT — {framing}" if framing else ""),
                 (f"DETAIL: {detail}." if detail else ""),
                 (f"STYLE: {world}" if world else ""), exclude, (photo_style or PHOTO)]
        return " ".join(p for p in parts if p)

    _, identity = _refs_and_identity(cut.get("subject", "both"), cut.get("roster"))
    # P2 boundary continuity: the LAST reference is the previous shot's ending frame. Separate the two
    # anchor roles (Disen/Relax-Forcing) — POSITION/POSE flows from it, IDENTITY stays locked to the
    # character photos (star-shaped, never a chain that accumulates drift). Positive-phrased.
    cont = ("CONTINUITY: the LAST reference image is the previous shot's ending moment — begin this shot "
            "as the very next instant, letting the animals' positions, posture and gaze flow smoothly from "
            "it, while each animal's identity and markings stay locked to the character reference photos.") \
        if motion_anchor else ""
    parts = [head, scene, (f"SHOT — {framing}" if framing else ""),
             (_REAR_CAMERA if rear else ""),
             (f"ACTION: {detail}." if detail else ""), cont,
             f"KEEP SUBJECTS (preserve from the reference photos): {identity}",
             (f"KEEP WORLD: {world}" if world else ""), crowd_clause,
             (CANONICAL_LOCK if canonical else ""), physics, exclude, (photo_style or PHOTO)]
    return " ".join(p for p in parts if p)


def _next_version(out_dir: Path, tag: str) -> int:
    existing = sorted(out_dir.glob(f"{tag}_v*.png"))
    if not existing:
        return 1
    nums = [int(p.stem.rsplit("_v", 1)[1]) for p in existing if p.stem.rsplit("_v", 1)[-1].isdigit()]
    return (max(nums) + 1) if nums else 1


def extract_end_frame(mp4_path: str, out_path: Path, *, frac: float = 0.97) -> Path | None:
    """Grab a near-final clean frame of an i2v clip = the pose/position the NEXT cut's still should
    continue FROM (P2 boundary overlap). frac<1 skips the very last frame (often a fade/compression
    tail). Returns the written path or None. Free (ffmpeg)."""
    import subprocess
    mp4 = Path(mp4_path)
    if not mp4.exists():
        return None
    try:
        dur = float(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)],
            capture_output=True, text=True, timeout=20).stdout.strip() or 0)
    except Exception:  # noqa: BLE001
        dur = 0.0
    t = round(max(0.0, dur * frac), 2)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(["ffmpeg", "-y", "-ss", str(t), "-i", str(mp4), "-frames:v", "1", str(out_path)],
                       capture_output=True, timeout=30)
    except Exception:  # noqa: BLE001
        return None
    return out_path if out_path.exists() and out_path.stat().st_size > 0 else None


def gen_still(cut: dict, out_dir: Path, *, size: str = "1024x1536", style: str | None = None,
              canonical_ref: str | None = None, scene_setting: str | None = None,
              motion_anchor: str | None = None, extra_refs: "list[str] | None" = None,
              photo_style: str | None = None, quality: str | None = None) -> Path:
    """Generate one still for a cut via gpt-image-2 ref-lock. Version-managed (no overwrite).
    `quality` = gpt-image-2 render quality ('low'|'medium'|'high'|'auto'); None → API default. Used for
    the ROUGH-STILL cost lever (#2): a cut that will be i2v-rendered in REF mode only needs a cheap
    composition hint (identity rides the canonical reference photos), so a 'low'-quality still skips the
    still-perfection token/grind cost. Full-quality stays the default for i2v cuts (the still IS the frame).
    `canonical_ref` = a per-MV canonical asset reference image (the recurring car + pets at correct
    relative size). Added to the ref-lock so the CAR/wheel/pet-size are anchored by IMAGE, not just
    text — the fix for cross-shot drift (research: canonical reference per recurring entity).
    `scene_setting` = this cut's scene location/time-of-day (kept coherent across the scene).
    `motion_anchor` = the PREVIOUS cut's ending frame (P2): added as the LAST ref so pose/position flow
    across the boundary while identity stays on the character refs. Opt-in (MV_BOUNDARY_ANCHOR=1)."""
    # family_memory: still_strategy='real_photo' means the still IS the real source photograph — there is
    # NOTHING to generate (regenerating would REDRAW the real parents, the one thing this lane forbids;
    # agents.mv_principles family brief §1). The driver has already set cut['still']['path'] to the real
    # (preprocessed) photo, so just return it; i2v ref mode animates it with the face-crop identity anchor.
    if (cut.get("still_strategy") or "") == "real_photo":
        existing = (cut.get("still") or {}).get("path")
        if existing:
            p = Path(existing if Path(existing).is_absolute() else str(ROOT / existing))
            if p.exists():
                return p
        raise SystemExit(f"cut {cut.get('tag')} is real_photo but has no still.path set (driver must "
                         f"preprocess the source photo and set cut['still']['path'])")
    from openai import OpenAI
    client = OpenAI()
    refs, _ = _refs_and_identity(cut.get("subject", "both"), cut.get("roster"))
    # Extra reference images (e.g. a real garment/prop the cut must match — a scarf, a collar). Appended
    # after the character refs so identity leads; the prompt names what to take from them.
    if extra_refs:
        refs = list(refs) + [r for r in extra_refs if r and Path(r).exists()]
    rear = is_rear_view(cut)
    # Drop the canonical IMAGE when it would fight the intended framing. The canonical is a MEDIUM
    # two-shot, so as an image anchor it (a) overrides a rear viewpoint with its front/side pose and
    # (b) pulls an intimate face CU back to a medium two-shot (the c16 hook defect). In both cases the
    # car is barely in frame, so losing its image-anchor costs little while the framing finally lands.
    # `drop_canonical` is the explicit per-cut opt-out for tight-intimacy shots the Director marks.
    drop_canon = rear or bool(cut.get("drop_canonical"))
    use_canon = bool(canonical_ref) and Path(canonical_ref).exists() and not drop_canon
    if use_canon:
        refs = list(refs) + [canonical_ref]
    # P2 boundary motion anchor — MUST be appended LAST (build_prompt's continuity clause references the
    # LAST reference). Pose/position continuity only; identity stays star-shaped on the character refs.
    use_anchor = (bool(motion_anchor) and Path(motion_anchor).exists()
                  and os.getenv("MV_BOUNDARY_ANCHOR", "0") == "1")
    if use_anchor:
        refs = list(refs) + [motion_anchor]
    prompt = build_prompt(cut, style=style, canonical=use_canon, scene_setting=scene_setting,
                          rear=rear, motion_anchor=use_anchor, photo_style=photo_style)
    out_dir.mkdir(parents=True, exist_ok=True)
    tag = cut["tag"]
    ver = _next_version(out_dir, tag)
    out = out_dir / f"{tag}_v{ver:02d}.png"
    fhs = [open(p, "rb") for p in refs]
    try:
        kw = {"quality": quality} if quality else {}
        r = client.images.edit(model="gpt-image-2", image=fhs, prompt=prompt, size=size, **kw)
        out.write_bytes(base64.b64decode(r.data[0].b64_json))
        log.info("still OK %s (v%02d%s)", tag, ver, f" q={quality}" if quality else "")
    finally:
        for f in fhs:
            f.close()
    return out


def build_end_prompt(cut: dict, *, photo_style: str | None = None) -> str:
    """Prompt for the A2 interp END frame — an EDIT of the APPROVED first still into its arrival pose.

    Seedance `interp` pins both the first and last frame and fills the motion between (the structural
    drift lever: ref loses the first_frame hard-pin → composition collapses; interp keeps it AND pins
    the end state, so a fence/structural cut can't drift mid-clip). The 2026-07-01 first+last interp
    rejection (notes/av_firstlast_frame_architecture_design.md) was rooted in FLAT COMPOSITE stills
    (scene_ref + char-ref paste → 2D/no-depth); that root does NOT transfer here because we EDIT the
    already-photoreal approved still, inheriting its real background + depth + markings and only moving
    the pose (the doc's own line 90–92 working fix: derive last FROM the first still, not independently).
    So the prompt (a) carries nothing but the arrival pose, (b) explicitly forbids re-flattening."""
    end = (cut.get("end_still_prompt") or cut.get("last_still_prompt") or "").strip()
    parts = [
        "Edit this photograph into the SAME scene a moment later: identical background, identical camera "
        "framing and distance, the SAME animal(s) with the exact same markings, colours and body size as "
        "in this photo — only their pose/position changes.",
        (f"NOW (the arrival moment): {end}." if end else ""),
        "Keep it fully photorealistic with the same lighting and colour grade — do NOT flatten, do NOT "
        "cartoonify, do NOT re-render as an illustration or a 2D paste; preserve real depth and ground contact.",
        "EXCLUDE: no humans, no hands, no people, no text, no watermark.",
        (photo_style or PHOTO),
    ]
    return " ".join(p for p in parts if p)


def gen_end_frame(cut: dict, out_dir: Path, first_still: str, *, size: str = "1024x1536",
                  quality: str | None = None, photo_style: str | None = None) -> Path:
    """Generate the A2 interp END frame by EDITING the approved first still into its arrival pose.

    Sole input image = the approved first still (NOT the character refs) — identity + background + depth
    ride the photoreal still, so the end frame stays photoreal and continuous (edit-derive, not a fresh
    composite; see build_end_prompt for why this escapes the 2026-07-01 flatness rejection). Writes
    `<tag>_end_v##.png` (version-managed), returns the path. Requires cut['end_still_prompt'] for a
    meaningful arrival pose; without it the edit is a near-identity (the caller should skip interp)."""
    import base64

    from openai import OpenAI
    fp = first_still if Path(first_still).is_absolute() else str(ROOT / first_still)
    if not Path(fp).exists():
        raise FileNotFoundError(f"gen_end_frame: first still missing: {fp}")
    client = OpenAI()
    prompt = build_end_prompt(cut, photo_style=photo_style)
    out_dir.mkdir(parents=True, exist_ok=True)
    tag = f"{cut['tag']}_end"
    ver = _next_version(out_dir, tag)
    out = out_dir / f"{tag}_v{ver:02d}.png"
    with open(fp, "rb") as fh:
        kw = {"quality": quality} if quality else {}
        r = client.images.edit(model="gpt-image-2", image=[fh], prompt=prompt, size=size, **kw)
    out.write_bytes(base64.b64decode(r.data[0].b64_json))
    log.info("end-frame OK %s (v%02d%s)", tag, ver, f" q={quality}" if quality else "")
    return out


def build_contact_sheet(pngs: list[Path], out: Path, *, cols: int = 3, cell: int = 420) -> Path:
    """Full-res-derived montage for PD QC (§6: identity/markings judged on full-res, tiles for layout)."""
    from PIL import Image, ImageDraw
    pngs = [p for p in pngs if Path(p).exists()]
    if not pngs:
        raise ValueError("no stills to montage")
    rows = (len(pngs) + cols - 1) // cols
    cw, ch = cell, int(cell * 16 / 9)
    sheet = Image.new("RGB", (cols * cw, rows * ch), (24, 24, 28))
    d = ImageDraw.Draw(sheet)
    for i, p in enumerate(pngs):
        im = Image.open(p).convert("RGB")
        im.thumbnail((cw, ch))
        x, y = (i % cols) * cw, (i // cols) * ch
        sheet.paste(im, (x + (cw - im.width) // 2, y + (ch - im.height) // 2))
        d.text((x + 6, y + 6), Path(p).stem, fill=(255, 235, 120))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out


def rf_thumb(cut: dict, out_dir: Path) -> Path | None:
    """Extract a representative frame from an RF cut's matched clip (at the trim window's
    midpoint) so the PD contact sheet shows the REAL footage backbone next to the AV stills."""
    import subprocess
    clip = cut.get("rf_clip")
    if not clip:
        return None
    src = Path(clip)
    if not src.is_absolute():
        src = ROOT / clip
    if not src.exists():
        return None
    ss = float(cut.get("ss") or 0.0) + float(cut.get("duration") or 2.0) / 2.0
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{cut['tag']}_rf.png"
    r = subprocess.run(
        ["ffmpeg", "-y", "-ss", f"{ss:.2f}", "-i", str(src), "-frames:v", "1",
         "-vf", "scale=1024:-2", str(out)],
        capture_output=True, text=True)
    return out if (r.returncode == 0 and out.exists()) else None


def build_board_sheet(m: dict, out_dir: Path, sheet_out: Path) -> tuple[Path, list[dict]]:
    """Hybrid board for the still_qc gate: RF cuts → a frame from the real clip, AV cuts →
    the latest gpt-image-2 still. One montage in cut order + a per-cut summary for PD."""
    tiles: list[Path] = []
    summary: list[dict] = []
    for c in m.get("cuts", []):
        if c.get("still_strategy") == "real_footage":
            t = rf_thumb(c, out_dir)
            summary.append({"tag": c["tag"], "type": "RF", "subject": c.get("subject"),
                            "clip": c.get("rf_asset_id"), "ss": c.get("ss"),
                            "dur": c.get("duration"), "score": c.get("rf_score"),
                            "lyric": c.get("lyric")})
        else:
            vs = sorted(out_dir.glob(f"{c['tag']}_v*.png"))
            t = vs[-1] if vs else None
            summary.append({"tag": c["tag"], "type": "AV", "subject": c.get("subject"),
                            "still": t.name if t else None, "dur": c.get("duration"),
                            "lyric": c.get("lyric")})
        if t:
            tiles.append(t)
    sheet = build_contact_sheet(tiles, sheet_out) if tiles else None
    return sheet, summary


def main() -> int:
    from agents.mv_producer import load_manifest, mv_dir
    ap = argparse.ArgumentParser(description="MV still board — gpt-image-2 ref-lock")
    ap.add_argument("--slug", required=True)
    ap.add_argument("--only", help="comma tags to render (e.g. c02_ryani_stretch,c12_killpoint_dualfreeze)")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--contact", action="store_true", help="just (re)build the contact sheet from latest versions")
    a = ap.parse_args()
    m = load_manifest(a.slug)
    cuts = m.get("cuts", [])
    out_dir = mv_dir(a.slug) / "stills"

    if a.contact:
        latest = []
        for c in cuts:
            vs = sorted(out_dir.glob(f"{c['tag']}_v*.png"))
            if vs:
                latest.append(vs[-1])
        sheet = build_contact_sheet(latest, mv_dir(a.slug) / "contact_sheet.png")
        print("contact sheet →", sheet)
        return 0

    style = m.get("art_direction")  # shared look (mid-century checkerboard carpet etc.)
    # Scene settings (location/time per scene) — each cut's scene_id resolves to its setting so a
    # scene stays coherent across varied angles (handoff #3 scene coherence). Kill-switch MV_SCENE_SETTING=0.
    scene_by_id = {s.get("scene_id"): s.get("setting") for s in (m.get("scenes") or []) if s.get("scene_id")}
    # per-MV canonical asset reference (recurring car + pets at correct size) — image anchor against
    # cross-shot drift. Kill-switch MV_CANONICAL_REF=0. Resolve relative to repo root.
    canonical_ref = m.get("canonical_ref")
    if canonical_ref and not os.path.isabs(canonical_ref):
        canonical_ref = str(ROOT / canonical_ref)
    if os.getenv("MV_CANONICAL_REF", "1") == "0":
        canonical_ref = None
    want = set((a.only or "").split(",")) if a.only else None
    # never generate stills for RF cuts — those ride real footage, not gpt-image
    todo = [c for c in cuts if (a.all or (want and c["tag"] in want))
            and c.get("still_strategy") != "real_footage"]
    if not todo:
        ap.error("--only <tags> or --all or --contact (no AV cuts matched)")
    from agents.mv_producer import save_manifest, file_hash, stamp_wardrobe
    stamp_wardrobe(m)  # §8.12 lockstep: concept wardrobe_lock → cut['wardrobe'] so clothed stills name the exact outfit
    done = []
    for c in todo:
        try:
            c.setdefault("roster", m.get("roster"))   # B①: manifest roster → cut (refs roster-aware)
            p = gen_still(c, out_dir, style=style, canonical_ref=canonical_ref,
                          scene_setting=scene_by_id.get(c.get("scene_id")))
            print("OK", p.name)
            done.append(p)
            # Record the new still onto the cut so the render stage finds it. Without this the manifest's
            # still.path stays stale/None and stage_render fails "no still to animate" (the footgun that
            # bit c05/c01b/mv04v2 — regenerating a still but the manifest still pointing elsewhere).
            c.setdefault("still", {})["path"] = str(p.relative_to(ROOT))
            c["still"]["hash"] = file_hash(p)
            c["still"]["version"] = int(p.stem.rsplit("_v", 1)[1]) if "_v" in p.stem else c["still"].get("version", 0)
            c.setdefault("change_flags", {})["render_dirty"] = True  # still changed → re-render this cut
        except Exception as e:  # noqa: BLE001
            print("FAIL", c["tag"], str(e)[:200])
    if done:
        save_manifest(m)
        build_contact_sheet(done, mv_dir(a.slug) / "contact_sheet.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
