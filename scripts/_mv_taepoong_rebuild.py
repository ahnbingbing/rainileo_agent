#!/usr/bin/env python3
"""Clean rebuild of the 태풍이 MV 「철조망 사이, 코끝으로 인사해」 from the PD-approved storyboard
(notes/mv_e2e_cat_storyboard.md) — the prior build was scratch + its manifest went stale.

Grounding (char_taepung_fence, PD "이런 상황이 나와야만해"):
  • REALITY (c01-05, c14-17): the green chain-link fence is ALWAYS between them — Taepoong inside (right,
    his meat-shop yard), Ryani outside (left). They never physically meet; only nose-tips through the mesh.
  • IMAGINATION (c06-13): no fence, they walk/play together (the walk they can't really take).
All cuts are AV (stills→i2v): Taepoong is a guest character with no reliable real footage, so per the
storyboard's "footage 없으면 AV 플립" this is the full-AV flip. Phase 0 is applied automatically (the
negation-free PHYSICS/preserve, cast-aware Q1 gate, positivized locks all live in mv_still/mv_render).

Reuses gen_still (stills) · render_cut (Seedance FAST i2v) · make_mv (assemble). Song = song/style1.mp3
(PD pick, 경쾌 락 셔플). Title = make_pixel_card (dot chain-link emblem) over c01-03.

Usage:
  python3 scripts/_mv_taepoong_rebuild.py --stills [--only c04,c07]
  python3 scripts/_mv_taepoong_rebuild.py --qc-stills         # Q1 still gate (cast-aware) + contact sheet
  python3 scripts/_mv_taepoong_rebuild.py --i2v [--only ...]  # PAID — after still approval
  python3 scripts/_mv_taepoong_rebuild.py --qc-i2v            # Q1 i2v motion-drift gate
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

WORK = ROOT / "data/tmp/mv/mv_e2e_cat/rebuild"
STILLS = WORK / "stills"
CUTS_DIR = WORK / "i2v"

# ★MV ROSTER (Phase B①) — this MV's cast is Ryani + the guest Jindo Taepoong, NEVER Leo. Declaring it
# once here makes the entity bank (agents.mv_entities) gate EVERY derivation — the lock phrasing
# (mv_render._lock), the still refs/identity (mv_still._refs_and_identity) AND the VLM gate cast
# (mv_physics_gate.cast_and_checks_for) — so an ambiguous/solo cut can never summon Leo. This replaces
# the old hand _mv_cast, which patched only the gate and left lock/refs reading the channel default.
ROSTER = ("ryani", "taepoong")
SONG = ROOT / "data/tmp/mv/mv_e2e_cat/song/style1.mp3"

# Scene settings (coherent within a scene).
S_REAL = ("a Chungju riverside walking path beside a tall green chain-link fence (Taepoong's meat-shop "
          "yard fence), winter, snow on the ground, bright cold clear morning, a quiet city across the water")
S_IMAG = ("a snowy Chungju riverside path with NO fence, winter, brighter and richer light, bright cold "
          "clear day, a quiet city across the water")

# Fence-grounding clause (positive). ★Fixed sides: Taepoong on the RIGHT (dry inland yard), Ryani on the
# LEFT (riverside) — never the reverse, never Taepoong by the river.
FENCE_BETWEEN = ("The tall green chain-link fence runs down the frame as the seam between them: the yellow "
                 "Jindo is on the RIGHT, on his DRY INLAND yard side (bare winter ground and a low building "
                 "behind him, no water); the black French bulldog is on the LEFT, on the riverside path (the "
                 "river behind her). They stay on their own sides, meeting only where their nose-tips reach the mesh.")

# 17 cuts, verbatim-grounded in the storyboard. still = gpt-image scene; motion = Seedance i2v seed.
CUTS = [
    # ── SCENE 1 · 현실 (c01-05) — fence between, taepoong inside-right / ryani outside-left ──
    dict(tag="c01_taepoong_wait", subject="taepoong", shot_size="WS", camera_move="static hold", scene=S_REAL,
         still=("The yellow Jindo stands alone on the RIGHT, on all FOUR paws on the ground, a little back "
                "from the tall green chain-link fence inside his DRY INLAND yard (bare winter ground and a low "
                "building behind him, no water on his side), standing alert with ears up, watching down the "
                "snowy riverside path on the LEFT from behind the fence. His whole head and body stay on his "
                "own side, behind the mesh. The river and city are on the LEFT."),
         motion=("The Jindo paces eagerly back and forth along his own side of the fence on all four paws, "
                 "wagging his curled tail hard and turning his head to look up and down the path, restless and "
                 "excited, his breath faintly visible. He stays on his own side behind the mesh the whole time "
                 "(his head and body never go through the fence), and the fence stays whole.")),
    dict(tag="c02_ryani_strut", subject="ryani", shot_size="MS", camera_move="lateral tracking", scene=S_REAL,
         still=("The small black tailless French bulldog walks elegantly up the snowy path in the distance, "
                "chin high and proud, hips swaying with a confident diva strut, approaching the fence line."),
         motion=("The little French bulldog struts forward along the path with a proud, swaying diva walk, "
                 "chin high, approaching at an even pace.")),
    dict(tag="c03_taepoong_spin", subject="taepoong", shot_size="MS", camera_move="static hold", scene=S_REAL,
         still=("The yellow Jindo is the ONLY animal in the frame, alone on the RIGHT inside his dry inland "
                "yard behind the green chain-link fence (bare winter ground and a low building behind him, no "
                "water on his side). He is bursting with excitement — spinning and bouncing in place, his "
                "curled tail wagging furiously, ears perked toward the snowy riverside path on the LEFT."),
         motion=("The Jindo spins and bounces in place behind the fence, wagging his curled tail hard, "
                 "unable to contain his excitement.")),
    dict(tag="c04_nose_touch", subject="ryani_taepoong", shot_size="CU", camera_move="static hold", scene=S_REAL,
         still=("Tight two-shot at the green chain-link fence. The yellow Jindo presses his BLACK nose-tip "
                "eagerly through one diamond of the mesh toward the small black French bulldog, who gives a "
                "cool, aloof single sniff back. One diamond of the fence where their noses meet glows faintly. "
                + FENCE_BETWEEN),
         motion=("The Jindo pushes his black nose-tip to the mesh; the French bulldog leans in for one cool "
                 "sniff then eases back; the touched fence diamond glows a little brighter. The fence stays "
                 "whole and still between them.")),
    # NOTE: c04 was the A2 interp paid test cut (2026-12-15). Verdict: interp renders fine (photoreal, fence
    # held, not stiff) BUT i2v is also fine here — PD "둘 다 괜찮은데, 기존것도 태풍이 귀가 움직여서". So c04
    # stays i2v; interp (i2v_mode="interp" + end_still_prompt) is reserved for cuts where i2v genuinely breaks
    # structurally, not a default. The lever stays opt-in/off (MV_I2V_INTERP). See retro §4.23 추가.
    dict(tag="c05_ryani_leave", subject="ryani_taepoong", shot_size="MS", camera_move="static hold", scene=S_REAL,
         still=("The small black French bulldog has turned away and begins to walk off, cool and unbothered, "
                "while the yellow Jindo stands on all four paws on his own side and presses his nose to the "
                "green fence, longing after her. " + FENCE_BETWEEN),
         motion=("The French bulldog turns and walks away coolly; the Jindo presses his face to the fence "
                 "and shifts his paws, watching her go. The fence stays whole between them.")),
    # ── c06 hinge — portal through the glowing fence diamond → imagination ──
    dict(tag="c06_portal", subject="taepoong", shot_size="MS", camera_move="push-in", scene=S_REAL,
         still=("The yellow Jindo is the ONLY animal in the frame, alone on the RIGHT inside his dry inland "
                "yard (bare ground and a low building behind him, no water on his side). He pushes his black "
                "nose into a single brightly GLOWING diamond of the green chain-link fence; through that "
                "glowing opening the snowy world beyond blooms bright and rich, as if the fence hole were a "
                "doorway. The snowy riverside path and river are on the LEFT."),
         motion=("The camera pushes slowly in toward the single glowing fence diamond at the Jindo's nose; "
                 "the glow flares brighter and brighter until warm white light blooms out of that diamond and "
                 "gently fills the whole frame with soft white at the very end (a dreamy transition bloom).")),
    # ── SCENE 2 · 상상 (c07-13) — no fence, together, playful ──
    dict(tag="c07_taepoong_badboy", subject="ryani_taepoong", shot_size="MS", camera_move="orbit", scene=S_IMAG,
         still=("No fence anywhere. The yellow Jindo saunters in cool and confident with a relaxed swagger, a "
                "sly playful look; beside him the small black French bulldog gives a slightly startled double-take."),
         motion=("The Jindo saunters in with a cool, easy swagger; the French bulldog does a small startled "
                 "double-take beside him. The camera slowly orbits around the two.")),
    dict(tag="c08_play_chase", subject="ryani_taepoong", shot_size="WS", camera_move="lateral tracking", scene=S_IMAG,
         still=("No fence. The yellow Jindo and the small black French bulldog romp and chase in a wide snowy "
                "clearing, circling each other in play, then falling into step side by side, both delighted."),
         motion=("The two chase and circle each other playfully across the snow, then settle into walking "
                 "side by side; the camera tracks laterally alongside their motion.")),
    dict(tag="c09_flirt", subject="ryani_taepoong", shot_size="MS", camera_move="tracking", scene=S_IMAG,
         still=("No fence. The yellow Jindo leads with a cool, teasing air while the small black French "
                "bulldog pokes her nose at him playfully, the two bantering as they walk together."),
         motion=("The Jindo leads with a teasing swagger; the French bulldog gives a playful nose-poke; "
                 "the camera tracks alongside their walk.")),
    dict(tag="c10_walk_sync", subject="ryani_taepoong", shot_size="WS", camera_move="lateral tracking", scene=S_IMAG,
         still=("No fence. The sturdy yellow Jindo and the small black French bulldog walk side by side in "
                "perfect stride, matched step for step across the bright snow, content together."),
         motion=("The two walk side by side in matched stride across the snow with a light rhythmic bounce "
                 "to their step; the camera tracks laterally with them.")),
    dict(tag="c11_pawprints", subject="both", shot_size="insert", camera_move="tilt-up", scene=S_IMAG,
         still=("Tight insert of the snow: two sets of fresh pawprints side by side — one large, one small — "
                "pressed into the bright snow, trailing away together down the path."),
         motion=("The camera tilts slowly up from the two side-by-side paw-print trails along the snow toward "
                 "the path ahead.")),
    dict(tag="c12_ryani_flutter", subject="ryani", shot_size="CU", camera_move="static hold", scene=S_IMAG,
         still=("Close-up of the small black French bulldog's face, her cool diva mask slipping into a soft, "
                "fluttery, smitten look — bright shining eyes, no smile, pure eye-acting."),
         motion=("The French bulldog's eyes soften and flutter, her gaze warming — eye-acting only, no smile.")),
    dict(tag="c13_run_together", subject="ryani_taepoong", shot_size="WS", camera_move="lateral tracking", scene=S_IMAG,
         still=("No fence. The yellow Jindo and the small black French bulldog dash joyfully together across "
                "the open snow at full tilt, snow kicking up around them, the brightest richest moment."),
         motion=("The two sprint joyfully together across the snow, snow spraying up around their paws; the "
                 "camera tracks fast and laterally with their run.")),
    # ── SCENE 3 · 귀환 (c14-17) — fence again, bright wistful ──
    dict(tag="c14_look_back", subject="ryani", shot_size="MS", camera_move="lateral tracking", scene=S_REAL,
         still=("Back in reality by the green chain-link fence, the small black French bulldog walks away "
                "coolly along the snowy path, then glances back over her shoulder for a brief soft moment — "
                "real feeling under the diva mask."),
         motion=("The French bulldog walks away coolly, then turns her head back over her shoulder for a "
                 "brief soft glance; the camera tracks laterally with her.")),
    dict(tag="c15_taepoong_stay", subject="taepoong", shot_size="MS", camera_move="static hold", scene=S_REAL,
         still=("The yellow Jindo is the only animal, alone on the RIGHT inside his dry inland yard behind the "
                "green chain-link fence, standing on the bare winter DIRT ground of his yard (a low building "
                "behind him), close to the fence from his own side. He is clearly on the yard side of the "
                "fence, wagging his curled tail, longing after his friend. The snowy path and river are on the "
                "far LEFT, on the other side of the fence."),
         motion=("The Jindo stays in one spot on the dirt ground of his yard behind the fence, wagging his "
                 "curled tail hard and shifting restlessly as if calling after a friend. He stays on his own "
                 "yard side the whole time — he does not step onto the snowy path or move around the fence.")),
    dict(tag="c16_pawprints_fence", subject="both", shot_size="insert", camera_move="static hold", scene=S_REAL,
         still=("Tight insert at the base of the green chain-link fence: two neat rows of pawprints in the "
                "snow, one large set on the inside and one small set on the outside, running parallel along "
                "the two sides of the fence."),
         motion=("A gentle slow drift along the two parallel paw-print rows on either side of the fence base "
                 "in the snow.")),
    dict(tag="c17_ryani_exit", subject="ryani", shot_size="CU", camera_move="push-in", scene=S_REAL,
         still=("Close-up of the small black French bulldog by the green fence, the corner of her mouth "
                "lifting the tiniest bit, giving one last soft sniff toward the mesh before turning to leave, "
                "cool and warm at once."),
         motion=("The French bulldog gives one last soft sniff toward the fence, the corner of her mouth "
                 "lifting slightly, then turns to leave; the camera pushes in gently.")),
]

TITLE = "철조망 사이, 코끝으로 인사해"
KICKER = "태풍이와 랴니"
CREDIT = "작곡 라레수 · 작사 함미하비"

# Locked geography (PD: the fence/Taepoong kept drifting to the river side). This MV has no canonical_ref
# image anchor, so the spatial layout must be pinned in text and applied to every wide/medium cut that
# SHOWS the layout (tight CU / insert cuts omit it — it isn't visible and would fight FENCE_BETWEEN).
GEO_REAL = ("LOCKED LAYOUT (same every cut): the river and distant city are always on the LEFT; the snowy "
            "path runs beside them; the tall green chain-link fence and Taepoong's DRY INLAND yard are always "
            "on the RIGHT (his side is bare winter ground with a low shop building and bare trees, no water). "
            "Taepoong is ALWAYS on the RIGHT, on his dry inland yard side; the river is ONLY ever on the LEFT.")
GEO_IMAG = ("LOCKED LAYOUT (every cut): the river and distant city are on the LEFT; the open snowy path runs "
            "along the right, away from the water.")

# Photoreal override (PD: "왜 이리 애니메이션 같아?"). The default PHOTO reads "cinematic DSLR" → polished/
# render-like; this MV must look like real phone footage of real dogs. Replace with a candid-snapshot look.
PHOTO_REAL = ("This is a CANDID real photograph taken on a phone — a natural, true-to-life snapshot of real "
              "dogs in real winter daylight: authentic real fur with real texture, soft natural available "
              "light, a shallow realistic depth of field, slightly imperfect everyday framing. It looks "
              "EXACTLY like a real photo of real animals — fully photographic and lifelike, never a glossy "
              "render, 3D, CGI, cartoon, or illustration. 9:16 vertical.")

# Ryani's winter outfit (PD: a Frenchie feels the cold — she wears a scarf; matched to her real photo
# assets/character_ref/ryani_scarf_snow.png = white fluffy fur-trim collar + yellow padded vest).
SCARF_REF = ROOT / "assets/character_ref/ryani_scarf_snow.png"
SCARF = ("The small black French bulldog wears her cozy winter outfit, matched to her own reference photo: "
         "a soft WHITE fluffy fur-trim collar/snood snug around her neck over a bright YELLOW padded vest. "
         "Her face, bat ears and white markings stay exactly the same; just add the scarf and vest.")


def _has_ryani(subject: str) -> bool:
    s = (subject or "").lower()
    return "ryani" in s or s == "both"


# ★Taepoong must NEVER climb/pass through the fence (concept: they can't actually meet — char_taepung_fence).
# Positive-phrased so Seedance keeps him on his side: four paws down, only his nose-tip at the mesh, fence
# whole. Applied to every reality taepoong-at-fence cut (still + i2v motion), not the c06 portal moment.
FENCE_STAY = ("Taepoong keeps all four paws on the ground and his WHOLE body, HEAD and NECK on his own inland "
              "yard side of the fence, behind the green mesh. He never climbs or jumps on the fence, and his "
              "head, neck, snout and body never poke, push, or pass THROUGH or OVER the mesh — he only gazes "
              "through it (at most the very tip of his nose may lightly touch the mesh from his own side). The "
              "green chain-link fence stays whole, closed and upright the whole time.")

# ★In REALITY cuts Ryani is being walked by her owner, so she wears a harness and leash (the free runs are
# the imagination). The owner stays off-frame (NO_HUMANS) — the leash line simply runs up out of the frame.
LEASH = ("The French bulldog wears a walking harness with a leash clipped to it; the leash line runs up and "
         "out of the top of the frame toward her owner, who stays completely out of the frame (no person, "
         "hand, or arm is visible — only the leash line leaving the frame).")


# Nose-at-fence cuts: Taepoong turns his face TO the fence and presses his nose-TIP into a diamond hole
# (the "코끝으로 인사" greeting) — the watch-cut FENCE_STAY would wrongly make him turn his face away.
NOSE_PRESS = ("Taepoong keeps all four paws and his whole body on his own side of the fence, but he turns his "
              "face toward the green mesh and presses the very TIP of his nose INTO one diamond opening of the "
              "chain-link — his nose-tip is caught in the fence hole, reaching toward the path side, his face "
              "to the fence (never turned away into his yard). Only his nose-tip enters the mesh; his body and "
              "paws stay on his own side and the fence stays whole and upright.")
NOSE_PRESS_TAGS = {"c04_nose_touch", "c05_ryani_leave"}
FENCE_WATCH_TAGS = {"c01_taepoong_wait", "c03_taepoong_spin", "c15_taepoong_stay"}

# gpt-image often renders the chain-link SPARSE (gaps / missing wire) → i2v then flickers the mesh in and
# out (PD: "철망이 사라졌다 점점 생기네"). Force a complete, dense, intact mesh so both the still and the i2v
# have a solid fence to hold. Applied to every cut that shows the fence.
FENCE_MESH = ("The green chain-link fence has a COMPLETE, dense, fully intact diamond mesh — every diamond is "
              "filled with wire edge to edge, one solid continuous chain-link fence with no gaps, holes, or "
              "missing sections anywhere.")
FENCE_TAGS = NOSE_PRESS_TAGS | FENCE_WATCH_TAGS | {"c06_portal"}

# A Jindo's ears are rigidly ERECT (PD): i2v sometimes folds/droops them. Keep them pricked straight up.
EARS_JINDO = ("The Jindo's triangular ears stay firmly ERECT and pricked straight up the whole time — his "
              "ears never fold, flop, bend, or droop down (they may only swivel while staying upright).")


def _fence_cut(c: dict) -> bool:
    return c["tag"] in FENCE_WATCH_TAGS


def _leash_cut(c: dict) -> bool:
    return c["scene"] == S_REAL and _has_ryani(c["subject"]) and c["shot_size"] != "insert"


# Solo-cut guard: the generic MS/WS framing ("the two pets", "the pets") summons a SECOND animal on a
# one-animal cut (the recurring stray-cat / extra-dog on solo cuts). Positively pin the count to one.
SOLO_GUARD = {
    "ryani": "Only ONE single animal is in the frame: the one small black French bulldog, entirely alone.",
    "taepoong": "Only ONE single animal is in the frame: the one yellow Jindo, entirely alone.",
}


# Micro-acting layer (PD): every cut must carry the non-verbal charm that reads without captions — Ryani
# cocking her ears, a little eye-squint/wink, a head-turn; Taepoong acting similarly. Woven into the i2v
# MOTION (the approved stills stay as-is) as the expressive secondary beat, positive-phrased. Inserts
# (c11/c16, no pets) get none.
ACTING = {
    "c01_taepoong_wait": "Now and then he cocks his head and swivels his pricked ears, listening down the path. He is the only animal in the whole frame; his fenced yard stays empty behind him.",
    "c02_ryani_strut": "She flicks one ear and gives a cool little head-tilt as she struts.",
    "c03_taepoong_spin": "His ears perk and swivel and he tilts his head eagerly toward the path.",
    "c04_nose_touch": "She flicks an ear and gives a cool, aloof head-tilt as she sniffs; his ears perk toward her.",
    "c05_ryani_leave": "She turns her head for one brief cool glance; he tilts his head, ears softening, watching her.",
    "c06_portal": "His ears perk forward toward the glowing opening.",
    "c07_taepoong_badboy": "He narrows his eyes in a cool sly wink; she does a startled double-take, ears cocking. Both keep calm natural dog faces with relaxed closed mouths.",
    "c08_play_chase": "She flaps her ears mid-romp and he turns his head toward her, natural dog faces with relaxed mouths.",
    "c09_flirt": "He tilts his head; she scrunches her eyes in a little wink as she nose-pokes. Both keep natural dog faces with relaxed closed mouths.",
    "c10_walk_sync": "She tilts her head up at him and he glances down at her, ears turning.",
    "c12_ryani_flutter": "Her ears tilt softly as her eyes flutter.",
    "c13_run_together": "Mid-run they each turn their heads to glance at one another, faces calm and natural with relaxed mouths.",
    "c14_look_back": "As she looks back she cocks one ear and her eyes soften.",
    "c15_taepoong_stay": "He tilts his head, his erect pricked ears swiveling toward the path, longing, pawing restlessly.",
    "c17_ryani_exit": "She scrunches her eyes in a tiny wink and the corner of her mouth lifts before she turns.",
}


def _cut_for_render(c: dict) -> dict:
    """Shape a storyboard cut into the dict gen_still / render_cut consume. The micro-acting beat is
    appended to the MOTION prompt only (stills are already approved)."""
    motion = c["motion"]
    act = ACTING.get(c["tag"])
    if act:
        motion = f"{motion} {act}"
    still = c["still"]
    # Locked geography on wide/medium cuts that actually show the layout.
    if c["shot_size"] in ("WS", "MS", "aerial"):
        still = f"{still} {GEO_REAL if c['scene'] == S_REAL else GEO_IMAG}"
    # Ryani's scarf on any cut where she is present as a body (not inserts).
    if _has_ryani(c["subject"]) and c["shot_size"] != "insert":
        still = f"{still} {SCARF}"
    # Reality Ryani is leashed (owner off-frame); fence cuts keep Taepoong on his side (still + motion).
    if _leash_cut(c):
        still = f"{still} {LEASH}"
    if c["tag"] in NOSE_PRESS_TAGS:
        still = f"{still} {NOSE_PRESS}"
        motion = f"{motion} {NOSE_PRESS}"
    elif _fence_cut(c):
        still = f"{still} {FENCE_STAY}"
        motion = f"{motion} {FENCE_STAY}"
    if c["tag"] in FENCE_TAGS:   # force a complete dense mesh (still) + keep it intact (i2v)
        still = f"{still} {FENCE_MESH}"
        motion = f"{motion} The chain-link mesh stays complete, dense and intact the whole time."
    if "taepoong" in (c["subject"] or "").lower():   # Jindo ears stay erect (PD)
        still = f"{still} {EARS_JINDO}"
        motion = f"{motion} {EARS_JINDO}"
    # Pin the animal count to one on solo cuts (kills the 'two pets' framing summoning a second animal).
    guard = SOLO_GUARD.get((c["subject"] or "").lower())
    if guard:
        still = f"{still} {guard}"
    # Taepoong is the GUEST character (no reliable real footage, unlike core Ryani/Leo) → drift-prone,
    # so MV_I2V_REF_AUTO routes his cuts to ref mode (identity from taepoong_canonical). Multi-pet cuts
    # are flagged by _is_drift_prone's subject check already.
    drift_prone = "taepoong" in (c.get("subject") or "").lower()
    cut = {"tag": c["tag"], "subject": c["subject"], "shot_size": c["shot_size"],
           "camera_move": c["camera_move"], "still_prompt": still, "motion_prompt": motion,
           "drift_prone": drift_prone, "roster": ROSTER,
           "still": {"path": _latest_still(c["tag"])}}
    # A2 interp opt-in: a cut declares i2v_mode="interp" + end_still_prompt (the arrival pose). The end
    # frame (edit-derived from the first still by gen_end_frame → do_stills) is pinned as last_frame_path
    # so render_cut's interp path animates first→last. For the structural/fence cuts where ref loses
    # composition; i2v stays default elsewhere.
    if c.get("i2v_mode"):
        cut["i2v_mode"] = c["i2v_mode"]
    if c.get("end_still_prompt"):
        cut["end_still_prompt"] = c["end_still_prompt"]
        lf = _latest_end_still(c["tag"])
        if lf:
            cut["last_frame_path"] = lf
    return cut


def _sel(only: str | None):
    tags = set(only.split(",")) if only else None
    return [c for c in CUTS if not tags or c["tag"] in tags]


def _latest_still(tag: str) -> str:
    """The LATEST version of a cut's still — gen_still writes _v01, _v02, … and the approved still is the
    newest, NOT _v01. i2v must animate the latest (else it renders the first, possibly-defective still)."""
    vs = sorted(STILLS.glob(f"{tag}_v*.png"))
    return str(vs[-1]) if vs else str(STILLS / f"{tag}_v01.png")


def _latest_end_still(tag: str) -> "str | None":
    """Latest A2 interp END frame (`<tag>_end_v##.png`, written by gen_end_frame), or None if not yet
    generated. interp cuts animate between the first still and THIS end frame."""
    vs = sorted(STILLS.glob(f"{tag}_end_v*.png"))
    return str(vs[-1]) if vs else None


def _mv_cast(subject: str):
    """Q1-gate cast SCOPED TO THIS MV's roster = Ryani + Taepoong, NEVER Leo — now just the entity-bank
    roster path (Phase B① replaced the hand roster). Kept as a thin shim so the two QC call sites read
    cleanly; the channel default (Ryani+Leo) would wrongly expect a cat on a solo-Ryani cut here."""
    from agents import mv_physics_gate as G
    return G.cast_and_checks_for({"subject": subject, "roster": ROSTER})


def do_stills(only=None):
    import os

    from scripts.mv_render import _i2v_mode
    from scripts.mv_still import gen_end_frame, gen_still
    STILLS.mkdir(parents=True, exist_ok=True)
    for c in _sel(only):
        cut = _cut_for_render(c)
        mode = _i2v_mode(cut)
        # #2 ROUGH-STILL cost lever: a cut that will be i2v-rendered in REF mode only needs a cheap
        # composition hint (identity rides taepoong_canonical/ryani_real2), so render its still at low
        # quality — skips the still-perfection token/grind cost. i2v cuts keep full quality (still = frame).
        quality = os.getenv("MV_REF_STILL_QUALITY", "low") if mode == "ref" else None
        # Scarf is TEXT-ONLY: handing gen_still the full-dog scarf PHOTO as a ref duplicated Ryani, and the
        # text ("white fluffy fur-trim collar + yellow padded vest") already renders the real scarf faithfully.
        # photo_style=PHOTO_REAL swaps the default "cinematic DSLR" for a candid real-phone-photo look.
        p = gen_still(cut, STILLS, scene_setting=c["scene"], photo_style=PHOTO_REAL, quality=quality)
        print(f"still {c['tag']}: {p}" + (f"  [rough q={quality}]" if quality else ""))
        # A2: an interp cut also needs an END frame — edit-derived from THIS first still (identity +
        # background + depth inherited), pinned as the interp last frame.
        if mode == "interp" and cut.get("end_still_prompt"):
            e = gen_end_frame(cut, STILLS, p, photo_style=PHOTO_REAL)
            print(f"  end-frame {c['tag']}: {e}")


def do_qc_stills(only=None):
    from agents import mv_physics_gate as G
    from scripts.mv_still import build_contact_sheet
    rows = []
    pngs = []
    for c in _sel(only):
        vs = sorted(STILLS.glob(f"{c['tag']}_v*.png"))
        if not vs:
            print(f"  {c['tag']}: (no still)")
            continue
        pngs.append(vs[-1])
        cast, extra = _mv_cast(c["subject"])
        v = G.inspect_still(str(vs[-1]), intended=c["still"], cast=cast, extra_checks=extra)
        state = "OK" if v["ok"] else "DEFECT"
        issues = "; ".join(f"[{a.get('severity')}]{a.get('issue')}" for a in v["anomalies"])
        print(f"  {c['tag']:22} {state:7} {issues}")
        rows.append((c["tag"], v["ok"]))
    if pngs:
        sheet = build_contact_sheet(pngs, WORK / "contact_stills.png")
        print(f"contact sheet: {sheet}")
    bad = [t for t, ok in rows if not ok]
    print(f"\n[qc-stills] {len(rows)} checked, {len(bad)} defect: {bad}")


def do_i2v(only=None):
    from scripts.mv_render import render_cut
    CUTS_DIR.mkdir(parents=True, exist_ok=True)
    for c in _sel(only):
        cut = _cut_for_render(c)
        if not Path(cut["still"]["path"]).exists():
            print(f"  {c['tag']}: SKIP (no still)")
            continue
        out = render_cut(cut, CUTS_DIR, fast=True)
        print(f"i2v {c['tag']}: {out}")


def do_qc_i2v(only=None):
    from agents import mv_physics_gate as G
    for c in _sel(only):
        mp4 = CUTS_DIR / f"{c['tag']}.mp4"
        if not mp4.exists():
            continue
        cast, extra = _mv_cast(c["subject"])
        v = G.inspect_i2v(str(mp4), intended=c["still"], cast=cast, extra_checks=extra)
        state = "OK" if v["ok"] else "DRIFT"
        issues = "; ".join(f"f{a.get('frame')}[{a.get('severity')}]{a.get('issue')}" for a in v["anomalies"][:4])
        print(f"  {c['tag']:22} {state:6} {v['summary']} {issues}")


# Assembly — song style1.mp3 (62.4s), Suno task for word-aligned karaoke. (tag, slot_seconds) in song
# order, cuts mapped to the lyric beats: reality 0-19.5s · hinge c06 · imagination 19.5-42.6s · return
# 42.6-57.4s, ~5s outro/bumper. Durations are a first pass — refine against the render + PD sync note.
SONG_TASK = "41c5130382614fb8964769eae379e9b4"
OUT = ROOT / "data/output/mv/taepoong_fence.mp4"
# Durations aligned to the Suno lyric timestamps so each line lands on the RIGHT cut (Ryani lyric → Ryani
# cut, Taepoong lyric → Taepoong cut). Reality 0-19.5s · hinge c06 · imagination 19.5-42.8s · return to 57.4s.
PLAN = [
    ("c01_taepoong_wait", 7.0),    # 0.0-7.0   intro 아침 겨울빛
    ("c02_ryani_strut", 7.6),      # 7.0-14.6  랴니 엉덩이 실룩이며 산책길
    ("c03_taepoong_spin", 2.4),    # 14.6-17.0 멀리서 노란빛 태풍이네
    ("c04_nose_touch", 1.4),       # 17.0-18.4 깡총깡총
    ("c05_ryani_leave", 1.1),      # 18.4-19.5
    ("c06_portal", 3.0),           # 19.5-22.5 나란히 흰 눈길 (hinge, longer for the bloom transition)
    ("c07_taepoong_badboy", 2.3),  # 21.5-23.8 서로 따라 걷고
    ("c08_play_chase", 2.4),       # 23.8-26.2 간간이 멈춰 코 콕
    ("c09_flirt", 2.5),            # 26.2-28.7 브이 척
    ("c10_walk_sync", 4.8),        # 28.7-33.5 겨울엔 태풍이랑 나란히 걷는 길
    ("c11_pawprints", 3.0),        # 33.5-36.5 발자국 바삭바삭
    ("c12_ryani_flutter", 2.1),    # 36.5-38.6 우정 속삭여
    ("c13_run_together", 4.2),     # 38.6-42.8 깡총깡총 뛰어가는 마음
    ("c14_look_back", 5.2),        # 42.8-48.0 두근두근 웃지 / 아쉬운
    ("c15_taepoong_stay", 3.9),    # 48.0-51.9 걸음 뒤돌아보면
    ("c16_pawprints_fence", 3.0),  # 51.9-54.9 눈 위에 나란히
    ("c17_ryani_exit", 4.0),       # 우리의 겨울 + outro (shortened 1s to fund c06's longer bloom transition)
]


def do_assemble(fast=False):
    import re

    from scripts.make_mv import karaoke_lines, make_mv
    from scripts.mv_title_card import make_pixel_card
    lines = []
    for ln in karaoke_lines(SONG_TASK, 0):
        t = re.sub(r"\[[^\]]*\]", "", ln["text"]).replace("[", "").replace("]", "").strip()
        if t:
            lines.append({"text": t, "start": ln["start"], "end": ln["end"]})
    # Clip REUSE (PD): c15 kept collapsing the fence on re-render, so reuse the clean c01 clip in its slot
    # (both are "Taepoong at his fence" — bookends the film). make_mv retimes it to c15's shorter slot.
    REUSE = {"c15_taepoong_stay": "c01_taepoong_wait"}
    clips = [{"src": str(CUTS_DIR / f"{REUSE.get(t, t)}.mp4"), "dur": d, "fill": True} for t, d in PLAN]
    missing = [c["src"] for c in clips if not Path(c["src"]).exists()]
    if missing:
        print(f"MISSING {len(missing)} i2v clips — render them first: {[Path(m).stem for m in missing]}")
        return
    title_png = WORK / "title_pixel.png"
    make_pixel_card(TITLE, str(title_png), kicker=KICKER, credit=CREDIT)   # dot chain-link emblem
    OUT.parent.mkdir(parents=True, exist_ok=True)
    bumper = ROOT / "assets/branding/outro_bumper.mp4"
    make_mv(song=str(SONG), clips=clips, lines=lines, out=str(OUT),
            bumper=str(bumper) if bumper.exists() else None, title_image=str(title_png),
            credit=CREDIT, fontsize=60, reuse_body=fast)
    print(f"ASSEMBLED → {OUT}  (slots sum {sum(d for _t, d in PLAN):.1f}s, song 62.4s)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stills", action="store_true")
    ap.add_argument("--qc-stills", action="store_true")
    ap.add_argument("--i2v", action="store_true")
    ap.add_argument("--qc-i2v", action="store_true")
    ap.add_argument("--assemble", action="store_true")
    ap.add_argument("--fast", action="store_true", help="assemble: reuse cached concat body (caption/title-only)")
    ap.add_argument("--only")
    a = ap.parse_args()
    if a.stills:
        do_stills(a.only)
    if a.qc_stills:
        do_qc_stills(a.only)
    if a.i2v:
        do_i2v(a.only)
    if a.qc_i2v:
        do_qc_i2v(a.only)
    if a.assemble:
        do_assemble(a.fast)
    if not any([a.stills, a.qc_stills, a.i2v, a.qc_i2v, a.assemble]):
        print(f"{len(CUTS)} cuts. Use --stills / --qc-stills / --i2v / --qc-i2v / --assemble [--only tags]")


if __name__ == "__main__":
    main()
