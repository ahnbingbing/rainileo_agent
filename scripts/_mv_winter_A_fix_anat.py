#!/usr/bin/env python3
"""Fix Ryani male-genitalia in Act1 undressed cuts (PD 2026-12-22 'seg01 랴니한테 남자 성기').
Root: the i2v LOCK had no anatomy guard (only the still did). LOCK_RYANI/LOCK_BOTH now carry
'FEMALE, smooth featureless underbelly, NO genitalia, stays on all fours' (durable, all MVs).
Re-render the belly/rear/bipedal-risk undressed Ryani cuts, re-assemble.
"""
import sys, shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_producer import load_manifest, save_manifest, stage_assemble, mv_dir
from agents.mv_rf_matcher import set_cut_durations
from scripts.mv_render import render_manifest

m = load_manifest("winter_a_snowwalk")
by = {c["tag"]: c for c in m["cuts"]}
# c09 action said '두발로 콩콩' → force quadruped female
by["c09_groove_dance"]["motion_prompt"] = (
    "both pets bounce and hop playfully to the beat in the snow; the small black FEMALE French bulldog "
    "stays low on all four paws, dainty and feminine, she does not stand up on two legs; the orange tabby "
    "cat bounces beside her, snow glittering. Both sing, mouths opening to the melody.")
FIX = ["c02_ryani_invite", "c06_ryani_call", "c08_pair_melt_night", "c09_groove_dance"]
for t in FIX:
    by[t].setdefault("render", {})["mp4"] = None
    by[t].setdefault("change_flags", {})["render_dirty"] = True
save_manifest(m)
print(f"re-rendering {FIX} with anatomy-guarded lock...", flush=True)
m = render_manifest(m, only=set(FIX), fast=True)
save_manifest(m)
done = [t for t in FIX if (by_new := {c["tag"]: c for c in m["cuts"]})[t].get("render", {}).get("mp4")]
print(f"re-rendered: {done}  missing: {[t for t in FIX if t not in done] or 'none'}", flush=True)

wd = mv_dir("winter_a_snowwalk") / "_mvwork_winter_a_snowwalk"
if wd.exists():
    shutil.rmtree(wd, ignore_errors=True)
if not all(c.get("duration") for c in m["cuts"]):
    set_cut_durations(m); save_manifest(m)
def cb(msg): print("[cb]", msg, flush=True)
m = stage_assemble(m, cb, False)
save_manifest(m)
out = ROOT / m.get("output", "")
print(f">>> OUTPUT: {m.get('output')} exists={out.exists()} size={out.stat().st_size if out.exists() else 0}", flush=True)
