#!/usr/bin/env python3
"""Assemble the winter MV via stage_assemble/make_mv (title overlay + karaoke captions
+ song + channel bumper). Durations already set on the manifest. Reused: mv_producer.
"""
import sys, shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_producer import load_manifest, save_manifest, stage_assemble, mv_dir
from agents.mv_rf_matcher import set_cut_durations

# clear stale/partial work dir from the earlier orphaned run (corrupt segs broke concat)
wd = mv_dir("winter_a_snowwalk") / "_mvwork_winter_a_snowwalk"
if wd.exists():
    shutil.rmtree(wd, ignore_errors=True)
    print(f"cleared stale work dir {wd}", flush=True)

m = load_manifest("winter_a_snowwalk")
if not all(c.get("duration") for c in m["cuts"]):
    set_cut_durations(m); save_manifest(m)
tot = sum(float(c.get("duration", 5.0)) for c in m["cuts"])
print(f"assembling: 22 cuts, total {tot:.1f}s, {len(m['karaoke_lines'])} caption lines", flush=True)

def cb(msg): print("[cb]", msg, flush=True)

m = stage_assemble(m, cb, False)
save_manifest(m)
out = ROOT / m.get("output", "")
print(f">>> OUTPUT: {m.get('output')}  exists={out.exists()}  size={out.stat().st_size if out.exists() else 0}", flush=True)
