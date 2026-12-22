#!/usr/bin/env python3
"""Paid Seedance i2v render of the 22 winter cuts (PD 'ㅇㅋ' 2026-12-22). Sets each
cut's still path from the latest on-disk version, verifies all stills exist (abort
before spending if any missing), then runs mv_render.render_manifest (per-cut retry,
skips up-to-date). Reused: mv_render.render_manifest, mv_producer.
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_producer import load_manifest, save_manifest, mv_dir, file_hash
from scripts.mv_render import render_manifest

m = load_manifest("winter_a_snowwalk")
out_dir = mv_dir("winter_a_snowwalk") / "stills"
missing = []
for c in m["cuts"]:
    vs = sorted(out_dir.glob(f"{c['tag']}_v*.png"))
    if not vs:
        missing.append(c["tag"]); continue
    c.setdefault("still", {})["path"] = str(vs[-1].relative_to(ROOT))
    c["still"]["hash"] = file_hash(vs[-1])
    c.setdefault("render", {})["mp4"] = None  # force render
    c.setdefault("change_flags", {})["render_dirty"] = True
if missing:
    print("ABORT — stills missing (no spend):", missing); sys.exit(1)
save_manifest(m)
print(f"all {len(m['cuts'])} stills present. starting Seedance i2v render (fast)...", flush=True)
res = render_manifest(m, fast=True)
save_manifest(res)
done = [c["tag"] for c in res["cuts"] if (c.get("render") or {}).get("mp4")]
fail = [c["tag"] for c in res["cuts"] if not (c.get("render") or {}).get("mp4")]
print(f"\n>>> rendered {len(done)}/{len(res['cuts'])}. missing: {fail or 'none'}", flush=True)
