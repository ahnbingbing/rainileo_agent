#!/usr/bin/env python3
"""Free wiring smoke for A2 interp (edit-derived end frame). NO API, NO paid render — pure dry-run.

Verifies the interp lever is wired end to end:
  1. _i2v_mode routes an explicit interp cut to 'interp', and MV_I2V_INTERP=0 kills it back to 'i2v';
  2. build_end_prompt carries the arrival pose + the anti-flatten clause (the 2026-07-01 rejection guard);
  3. render_cut(dry_run) emits `--mode interp --image <first> --last-frame <end>` when a last frame exists;
  4. render_cut falls back to i2v when the interp last frame is missing (no crash).

The paid question A2 cannot answer for free — "is interp motion stiffer than i2v?" — is left to a single
PD-approved 1-cut render (notes/av_firstlast_frame_architecture_design.md risk A).

    python3 scripts/_mv_interp_smoke.py
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.mv_render import _i2v_mode, render_cut
from scripts.mv_still import build_end_prompt

# Two real PNGs standing in for first/last frames (dry-run only checks existence, never reads pixels).
REF = ROOT / "assets/character_ref"
FIRST = str(REF / "taepoong_canonical.png")
LAST = str(REF / "ryani_real2.png")
TMP = ROOT / "data/tmp/mv/_interp_smoke"

fails: list[str] = []


def ck(name, cond, detail=""):
    if not cond:
        fails.append(f"{name}" + (f" — {detail}" if detail else ""))


def _dryrun_cmd(cut) -> str:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        render_cut(cut, TMP, fast=True, dry_run=True)
    return buf.getvalue()


interp_cut = {
    "tag": "smoke_interp", "subject": "ryani_taepoong", "roster": ("ryani", "taepoong"),
    "shot_size": "CU", "camera_move": "static hold", "i2v_mode": "interp",
    "motion_prompt": "The two press noses at the fence.",
    "end_still_prompt": "the Jindo's nose touches the mesh and the fence diamond glows brighter",
    "still": {"path": FIRST}, "last_frame_path": LAST,
}

# 1. mode routing + kill-switch
os.environ.pop("MV_I2V_INTERP", None)
ck("interp routes to interp", _i2v_mode(interp_cut) == "interp", _i2v_mode(interp_cut))
os.environ["MV_I2V_INTERP"] = "0"
ck("MV_I2V_INTERP=0 kills to i2v", _i2v_mode(interp_cut) == "i2v", _i2v_mode(interp_cut))
os.environ.pop("MV_I2V_INTERP", None)

# 2. end prompt: arrival pose + anti-flatten guard, no identity re-compositing
ep = build_end_prompt(interp_cut)
ck("end prompt has arrival pose", "glows brighter" in ep, ep[:80])
ck("end prompt forbids flatten/2D", ("do not flatten" in ep.lower() and "2d paste" in ep.lower()), ep[-120:])
ck("end prompt edits the photo (not fresh compose)", ep.lower().startswith("edit this photograph"), ep[:40])

# 3. interp dry-run command shape
cmd = _dryrun_cmd(interp_cut)
ck("dry-run uses --mode interp", "--mode interp" in cmd, cmd)
ck("dry-run pins first via --image", f"--image {FIRST}" in cmd, cmd)
ck("dry-run pins last via --last-frame", f"--last-frame {LAST}" in cmd, cmd)

# 4. missing last frame → i2v fallback (resilience)
nolast = dict(interp_cut); nolast.pop("last_frame_path")
cmd2 = _dryrun_cmd(nolast)
ck("missing last frame → falls back to i2v", "--mode i2v" in cmd2 and "--mode interp" not in cmd2, cmd2)

if fails:
    print(f"\n❌ {len(fails)} FAIL:")
    for f in fails:
        print("   " + f)
    sys.exit(1)
print("✅ A2 interp wiring smoke PASS — mode routing + kill-switch + edit-derive end prompt "
      "(anti-flatten) + interp dry-run command + i2v fallback. (Paid motion-stiffness test → PD.)")
