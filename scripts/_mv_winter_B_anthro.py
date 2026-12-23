#!/usr/bin/env python3
"""B board fix (PD 2026-12-22): (1) streets must be BUSTLING w/ crowds — the pet-MV default EXCLUDE
'no humans' was stripping them (my fault, not the model); (2) ANTHROPOMORPHIZE — plumber Leo, flower-
shop Ryani, stage performers need to stand/work/perform on two legs, clothed, with props; (3) solo-Leo
intro cuts had Ryani forced in by the pair canonical → use Leo-only (no pair canonical) + plumber/crew.
Uses the new build_prompt allow_crowd/anthro flags. Regenerates the board.
"""
import sys, json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_producer import load_manifest, save_manifest, mv_dir, file_hash
from scripts.mv_still import gen_still, build_contact_sheet

SLUG = "winter_b_lastxmas"
m = load_manifest(SLUG)
SOLO_LEO = {"c01_leo_snow_intro", "c02_leo_postbox_ws", "c03_leo_snowfall_cu"}
# strengthen anthro/role cues on key cuts
ROLE = {
    "c01_leo_snow_intro": ("An ANTHROPOMORPHIC working-class STREET CAT: an orange tabby (white chin) standing "
        "UPRIGHT on two legs in little blue overalls and a tool-belt like a PLUMBER, carrying a wrench, in a "
        "BUSTLING festive London street at night crowded with bundled-up pedestrians and his gang of scrappy "
        "stray-cat friends, warm market lights."),
    "c02_leo_postbox_ws": ("The anthropomorphic orange tabby plumber cat stands by a red post-box in the busy "
        "snowy London market street, pedestrians passing, pausing with a tired lonely sigh, tail drooping low."),
    "c03_leo_snowfall_cu": ("Close-up of the orange tabby cat's face, a longing wistful look, ears slightly back, "
        "eyes glistening, a soft visible sigh, snow on his nose."),
    "c04_ryani_bell_arrival": ("Ryani, an anthropomorphic black French bulldog (grey-grizzled muzzle, white chin "
        "and chest bib, female) standing UPRIGHT in a floral apron, WORKING at a festive FLOWER SHOP — arranging "
        "a bouquet behind the counter — as the door-bell rings; warm golden shop light, roses everywhere."),
}
pub = ("ws", "ms", "aerial")
for c in m["cuts"]:
    c["anthro"] = True
    if (c.get("shot_size") or "").lower() in pub or "concert" in c["tag"] or "crowd" in c["tag"] or "street" in c["tag"]:
        c["allow_crowd"] = True
    if c["tag"] in ROLE:
        c["still_prompt"] = ROLE[c["tag"]]
    if c["tag"] in SOLO_LEO:
        c["subject"] = "leo"
        c["allow_crowd"] = True
save_manifest(m)

out_dir = mv_dir(SLUG) / "stills"
scene_by_id = {s.get("scene_id"): s.get("setting") for s in (m.get("scenes") or []) if s.get("scene_id")}
PAIR = str(ROOT / m["canonical_ref"])
def run(c):
    c.setdefault("roster", m.get("roster"))
    cref = None if c["tag"] in SOLO_LEO else PAIR   # solo-Leo cuts: no pair canonical (don't summon Ryani)
    try:
        p = gen_still(c, out_dir, style=m["art_direction"], canonical_ref=cref,
                      scene_setting=scene_by_id.get(c.get("scene_id")))
        return (c["tag"], "OK")
    except Exception as e:
        return (c["tag"], f"FAIL {str(e)[:100]}")
print(f"regenerating {len(m['cuts'])} B stills (anthro + crowd + solo-Leo fix)...", flush=True)
with ThreadPoolExecutor(max_workers=5) as ex:
    for f in as_completed({ex.submit(run, c): c["tag"] for c in m["cuts"]}):
        t, s = f.result(); print("  ", t, s, flush=True)
tiles = []
for c in m["cuts"]:
    vs = sorted(out_dir.glob(f"{c['tag']}_v*.png"))
    if vs:
        tiles.append(vs[-1]); c["still"]["path"] = str(vs[-1].relative_to(ROOT)); c["still"]["hash"] = file_hash(vs[-1])
save_manifest(m)
sheet = build_contact_sheet(tiles, mv_dir(SLUG) / "storyboard_board_B.png")
print(f">>> B board rebuilt: {sheet} ({len(tiles)} cuts)", flush=True)
