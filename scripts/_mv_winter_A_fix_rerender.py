#!/usr/bin/env python3
"""Re-render the 6 Act2 cuts where Seedance made Ryani bipedal (looked male) with the
corrected quadruped-female motion, then re-assemble the MV. (PD 2026-12-22: 랴니가
Act2 일어섰을 때 남자처럼.) Reused: mv_render.render_manifest, mv_producer.stage_assemble.
"""
import sys, shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_producer import load_manifest, save_manifest, stage_assemble, mv_dir
from agents.mv_rf_matcher import set_cut_durations
from scripts.mv_render import render_manifest

FIX = {"c11_ryani_call2", "c12_ryani_askagain", "c13_leo_hesitate",
       "c17_final_steps", "c18_replay_hop", "c21_groove_split"}
m = load_manifest("winter_a_snowwalk")
print(f"re-rendering {len(FIX)} cuts (quadruped female Ryani)...", flush=True)
m = render_manifest(m, only=FIX, fast=True)
save_manifest(m)
done = [t for t in FIX if (next(c for c in m["cuts"] if c["tag"] == t).get("render") or {}).get("mp4")]
print(f"re-rendered: {sorted(done)}  missing: {sorted(FIX - set(done)) or 'none'}", flush=True)

# re-assemble clean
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
