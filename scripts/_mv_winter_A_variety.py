#!/usr/bin/env python3
"""Fix Act2 monotony (PD 2026-12-22: 52~66s 전부 앞으로 걸어나오는 컷만). I had set every Act2
dynamic cut to the same 'dash forward toward camera' motion → repetitive. Give the forward-walking
cuts DISTINCT compositions + actions (side-tracking / look-up / cheek-to-cheek / walk-away WS /
overhead spin / lamppost jump). Regenerate their stills (varied), set matching motion, re-render,
re-assemble. Anatomy guard lives in the i2v LOCK now. Reused: mv_still.gen_still, mv_render, mv_producer.
"""
import sys, shutil
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_producer import load_manifest, save_manifest, mv_dir, file_hash
from agents.mv_rf_matcher import set_cut_durations
from scripts.mv_still import gen_still, build_contact_sheet
from scripts.mv_render import render_manifest

CAT = "the orange tabby cat (red Puss-in-Boots hat, cape and brown boots)"
DOG = "the black French bulldog (Anna-style teal cloak and cream earmuffs, grey-grizzled muzzle, white chin and chest bib, black paws)"
VSET = "in a storybook Santa village at winter night — glowing lanterns, gingerbread market stalls, fairy lights, snowy cobbled lane"

VARIETY = {
    # tag: (shot_size, still_prompt, motion_prompt)
    "c11_ryani_call2": ("CU",
        f"Close-up {VSET}: {DOG} looks UP adoringly toward {CAT} beside her, head tilted, warm fairy-light bokeh behind; both on all fours.",
        f"{DOG} looks up at the cat and wiggles happily, head tilting, tail-less rear shaking, staying on all fours"),
    "c12_ryani_askagain": ("MS",
        f"Side-profile medium tracking shot {VSET}: {CAT} and {DOG} walk SIDE BY SIDE in PROFILE past the glowing market stalls, both singing with mouths open, lanterns overhead.",
        f"seen from the side in profile, {CAT} and {DOG} walk side by side past the stalls, both singing with mouths opening, heads bobbing, on all fours"),
    "c13_leo_hesitate": ("CU",
        f"Intimate close-up {VSET}: {CAT} leans his head gently toward {DOG} cheek to cheek, both softening, warm bokeh behind.",
        f"{CAT} leans his head to {DOG}, both slow-blink warmly cheek to cheek, barely moving"),
    "c17_final_steps": ("WS",
        f"Wide establishing shot {VSET}: the two tiny pets — {CAT} and {DOG} — walk together down the snowy lane AWAY from camera (seen from BEHIND) toward a big glowing Christmas tree and cottages.",
        f"the two walk away down the lane toward the tree, small and cozy, seen from behind, snow drifting"),
    "c18_replay_hop": ("WS",
        f"HIGH-ANGLE wide shot looking DOWN {VSET}: {CAT} and {DOG} hop and spin playfully together in the village square, fairy lights strung overhead, both singing.",
        f"from a high angle looking down, the two hop and spin playfully in place, both singing, on all fours"),
    "c21_groove_split": ("WS",
        f"Wide shot {VSET}: {CAT} and {DOG} do a playful JUMP beside a glowing lamppost, mid-leap, snow kicking up, both singing, lively.",
        f"the two leap playfully beside the lamppost, snow kicking up, both singing, on all fours"),
}

m = load_manifest("winter_a_snowwalk")
by = {c["tag"]: c for c in m["cuts"]}
out_dir = mv_dir("winter_a_snowwalk") / "stills"
scene_by_id = {s["scene_id"]: s["setting"] for s in m.get("scenes", [])}
ANCHOR = str(ROOT / "data/tmp/mv/winter_a_snowwalk/canon/canon_village_1_v01.png")
for tag, (ss, sp, mp) in VARIETY.items():
    c = by[tag]; c["shot_size"] = ss; c["still_prompt"] = sp; c["motion_prompt"] = mp
save_manifest(m)

def regen_still(tag):
    c = by[tag]; c.setdefault("roster", m.get("roster"))
    try:
        p = gen_still(c, out_dir, style=m.get("art_direction"), canonical_ref=ANCHOR,
                      scene_setting=scene_by_id.get(c.get("scene_id")))
        return (tag, str(p))
    except Exception as e:
        return (tag, f"FAIL {str(e)[:100]}")

print("regenerating varied stills...", flush=True)
with ThreadPoolExecutor(max_workers=6) as ex:
    for f in as_completed({ex.submit(regen_still, t): t for t in VARIETY}):
        tag, r = f.result(); print("  ", tag, Path(r).name if "FAIL" not in r else r, flush=True)
        vs = sorted(out_dir.glob(f"{tag}_v*.png"))
        if vs:
            by[tag]["still"]["path"] = str(vs[-1].relative_to(ROOT)); by[tag]["still"]["hash"] = file_hash(vs[-1])
        by[tag].setdefault("render", {})["mp4"] = None; by[tag].setdefault("change_flags", {})["render_dirty"] = True
save_manifest(m)
# quick still contact sheet for QC
tiles = [sorted(out_dir.glob(f"{t}_v*.png"))[-1] for t in VARIETY if sorted(out_dir.glob(f"{t}_v*.png"))]
build_contact_sheet(tiles, mv_dir("winter_a_snowwalk") / "qc_variety_stills.png", cols=3)

print("re-rendering varied cuts...", flush=True)
m = render_manifest(m, only=set(VARIETY), fast=True)
save_manifest(m)
wd = mv_dir("winter_a_snowwalk") / "_mvwork_winter_a_snowwalk"
if wd.exists(): shutil.rmtree(wd, ignore_errors=True)
if not all(c.get("duration") for c in m["cuts"]):
    set_cut_durations(m); save_manifest(m)
def cb(msg): print("[cb]", msg, flush=True)
from agents.mv_producer import stage_assemble
m = stage_assemble(m, cb, False)
save_manifest(m)
out = ROOT / m.get("output", "")
print(f">>> OUTPUT {m.get('output')} exists={out.exists()} size={out.stat().st_size if out.exists() else 0}", flush=True)
