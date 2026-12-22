#!/usr/bin/env python3
"""Fix choppy tail (PD 2026-12-22: 1분 이후 막 짧게 1.2s 컷). 22 cuts over a 74.8s / 14-line
song piled redundant hook-repeat cuts into the tail → 1.2s each. Drop 4 redundant/repeat
cuts → 18 cuts, re-tile (tail becomes ~2.1s, none <2s), re-assemble. Renders stay on disk.
Reused: mv_rf_matcher.set_cut_durations, mv_producer.stage_assemble.
"""
import sys, shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_producer import load_manifest, save_manifest, stage_assemble, mv_dir
from agents.mv_rf_matcher import set_cut_durations

DROP = {"c14_melt_night2", "c15_bounce_duo", "c18_replay_hop", "c19_ryani_headtilt"}
m = load_manifest("winter_a_snowwalk")
m["_dropped_cuts"] = sorted(DROP)  # record (renders remain on disk, re-addable)
m["cuts"] = [c for c in m["cuts"] if c["tag"] not in DROP]
for c in m["cuts"]:
    c["duration"] = None  # force re-tile
set_cut_durations(m)
save_manifest(m)
print(f"dropped {len(DROP)} → {len(m['cuts'])} cuts. tail durations:", flush=True)
t = 0.0
for c in m["cuts"][-6:]:
    d = float(c.get("duration", 5.0)); print(f"  {c['tag']}: {d:.1f}s")

wd = mv_dir("winter_a_snowwalk") / "_mvwork_winter_a_snowwalk"
if wd.exists(): shutil.rmtree(wd, ignore_errors=True)
def cb(msg): print("[cb]", msg, flush=True)
m = stage_assemble(m, cb, False)
save_manifest(m)
out = ROOT / m.get("output", "")
print(f">>> OUTPUT {m.get('output')} exists={out.exists()} size={out.stat().st_size if out.exists() else 0}", flush=True)
