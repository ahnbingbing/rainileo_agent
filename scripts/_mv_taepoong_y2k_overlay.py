#!/usr/bin/env python3
"""Roll the Y2K / 「990 사주아이」 pixel-sticker overlay across ALL 17 cuts of the 태풍이 MV, then assemble.

PD 2026-12-12 approved the look: per cut a speech BUBBLE anchored over the speaking pet (tail points at it)
+ a sparse set of UNIQUE cute Y2K pixel deco (no repeats) drawn from scripts/y2k_overlay.py's library
(objects: cassette/floppy/ghost/snowman/tree/bell/shades/dog… · kaomoji faces · colour symbols · text
labels). Density is low and tasteful (PD: over-dense/repetitive read worse); no saju/divination icons.

Pipeline: for each cut, composite its overlay onto the base i2v clip → i2v_y2k/<tag>.mp4, then make_mv
(song + pixel title + karaoke) → data/output/mv/taepoong_fence_y2k.mp4 (base taepoong_fence.mp4 untouched —
it's still PD-unconfirmed). All $0 (PIL + ffmpeg).

Usage:  python3 scripts/_mv_taepoong_y2k_overlay.py [--overlay] [--assemble] [--only c04,c12]
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import _mv_taepoong_rebuild as R   # PLAN, CUTS_DIR, SONG, SONG_TASK, TITLE, KICKER, CREDIT
from scripts import y2k_overlay as Y

CUTS_DIR = R.CUTS_DIR                       # base i2v clips
Y2K_DIR = R.WORK / "i2v_y2k"               # overlaid clips
OUT = ROOT / "data/output/mv/taepoong_fence_y2k.mp4"

# c15 reuses the clean c01 clip (driver REUSE), but gets its OWN overlay recipe → overlay the c01 base.
REUSE = {"c15_taepoong_stay": "c01_taepoong_wait"}

# Per-cut recipe. head = (fx,fy) the bubble tail points at (the speaking pet's head); None = no bubble
# (inserts / the c06 portal bloom). deco = UNIQUE sticker tokens for that beat's emotion.
# Geography: reality → Taepoong RIGHT, Ryani LEFT; imagination → together, centre.
# head coords read off the per-cut frames (scripts/_mv_taepoong_y2k_overlay grid QC), not guessed.
REC = {
    "c01_taepoong_wait":  ("왔나.. ㅠㅠ",   (0.76, 0.40), ["drop", "(T_T)", "bell", "star", "spark", "♡", "moon"]),
    "c02_ryani_strut":    ("(-_-) 흥",       (0.45, 0.24), ["shades", "★", "♪", "(^_^)v", "spark", "ribbon", "pill:DIVA"]),
    "c03_taepoong_spin":  ("(^o^) 랴니!",    (0.42, 0.28), ["(^o^)", "heart", "spark", "★", "bolt", "♪", "plus"]),
    "c04_nose_touch":     ("(♥ω♥) 왔다!",   (0.72, 0.30), ["heart", "★", "lips", "ribbon", "spark", "pill:♥YOU", "dog"]),
    "c05_ryani_leave":    ("가지마 ㅠㅠ",     (0.74, 0.30), ["(T_T)", "drop", "♡", "moon", "star", "bell"]),
    "c06_portal":         (None,              None,         ["spark", "★", "☆", "heart", "♥", "plus", "※", "♡"]),
    "c07_taepoong_badboy":("(^_^)v 짠",      (0.22, 0.28), ["shades", "★", "bolt", "♪", "smiley", "spark", "heart"]),
    "c08_play_chase":     ("같이 놀자!",      (0.30, 0.35), ["heart", "★", "play", "note", "spark", "(^o^)", "♡"]),
    "c09_flirt":          ("(^o^)v",          (0.32, 0.30), ["lips", "heart", "♡", "note", "★", "ribbon", "spark"]),
    "c10_walk_sync":      ("나란히 ♥",        (0.45, 0.42), ["heart", "♡", "snowman", "tree", "star", "♪", "spark"]),
    "c11_pawprints":      (None,              None,         ["heart", "♡", "star", "spark", "note", "plus", "snowman"]),
    "c12_ryani_flutter":  ("두근두근..♥",     (0.50, 0.20), ["(♥_♥)", "♥", "snowman", "tree", "bell", "star", "shades"]),
    "c13_run_together":   ("\\(^o^)/ 신난다!", (0.58, 0.50), ["★", "♬", "rocket", "bolt", "play", "smiley", "eye"]),
    "c14_look_back":      ("또 봐 ♥",         (0.48, 0.38), ["♡", "heart", "spark", "star", "moon", "(^_^)"]),
    "c15_taepoong_stay":  ("내일 또 ㅠㅠ",     (0.76, 0.40), ["(T_T)", "drop", "bell", "star", "♡", "heart"]),
    "c16_pawprints_fence":(None,              None,         ["heart", "♡", "snowman", "star", "spark", "plus"]),
    "c17_ryani_exit":     ("내일 봐 ♥",       (0.48, 0.30), ["heart", "♥", "lips", "★", "spark", "pill:♥YOU"]),
}


def _probe_dur(mp4: Path) -> float:
    import json
    import subprocess
    j = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(mp4)],
                       capture_output=True, text=True).stdout
    return float(json.loads(j)["format"]["duration"])


def _compressed_ats(dur: float, n: int):
    """Pop all stickers in within ~60% of the (possibly short) slot so none get trimmed off."""
    end = max(0.5, min(1.4, dur * 0.6))
    return [round(0.12 + (end - 0.12) * i / max(1, n - 1), 2) for i in range(n)]


def do_overlay(only=None):
    Y2K_DIR.mkdir(parents=True, exist_ok=True)
    tags = set(only.split(",")) if only else None
    for tag, (bubble, head, deco) in REC.items():
        if tags and tag not in tags:
            continue
        base = CUTS_DIR / f"{REUSE.get(tag, tag)}.mp4"
        if not base.exists():
            print(f"  {tag}: SKIP (no base {base.name})")
            continue
        dur = _probe_dur(base)
        ats = _compressed_ats(dur, len(deco))
        bub_layer, avoid = None, None
        if bubble and head:
            from PIL import Image
            bpng = Y.build_kaomoji(bubble, 38)
            bxy = Y.anchor_bubble(bpng, head)
            bw, bh = Image.open(bpng).size
            hw, hh = (bw / 720) / 2, (bh / 1280) / 2
            avoid = (bxy[0] - hw - 0.03, bxy[1] - hh - 0.03, bxy[0] + hw + 0.03, bxy[1] + hh + 0.03)
            # pop=False for the (wide) bubble — the scale-pop is unreliable for wide sprites; a gentle bob
            # is enough. Bubble is composited LAST (on top) so no deco can ever cover it (PD 39s note).
            bub_layer = {"png": bpng, "xy": bxy, "at": 0.12, "bob": 3, "pop": False}
        layers = Y.scatter_ring(deco, base_size=84, bob=10, ats=ats, avoid=avoid)
        if bub_layer:
            layers.append(bub_layer)        # bubble drawn on top
        Y.composite_many(base, layers, Y2K_DIR / f"{tag}.mp4")
        print(f"overlay {tag}: {len(layers)} layers (dur {dur:.1f}s)")


def do_assemble():
    from scripts.make_mv import karaoke_lines, make_mv
    from scripts.mv_title_card import make_pixel_card
    lines = []
    for ln in karaoke_lines(R.SONG_TASK, 0):
        t = re.sub(r"\[[^\]]*\]", "", ln["text"]).replace("[", "").replace("]", "").strip()
        if t:
            lines.append({"text": t, "start": ln["start"], "end": ln["end"]})
    clips = [{"src": str(Y2K_DIR / f"{t}.mp4"), "dur": d, "fill": True} for t, d in R.PLAN]
    missing = [c["src"] for c in clips if not Path(c["src"]).exists()]
    if missing:
        print(f"MISSING {len(missing)} overlaid clips — run --overlay first: {[Path(m).stem for m in missing]}")
        return
    title_png = R.WORK / "title_pixel.png"
    make_pixel_card(R.TITLE, str(title_png), kicker=R.KICKER, credit=R.CREDIT)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    bumper = ROOT / "assets/branding/outro_bumper.mp4"
    make_mv(song=str(R.SONG), clips=clips, lines=lines, out=str(OUT),
            bumper=str(bumper) if bumper.exists() else None, title_image=str(title_png),
            credit=R.CREDIT, fontsize=60, reuse_body=False)
    print(f"ASSEMBLED Y2K → {OUT}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--overlay", action="store_true")
    ap.add_argument("--assemble", action="store_true")
    ap.add_argument("--only")
    a = ap.parse_args()
    if a.overlay:
        do_overlay(a.only)
    if a.assemble:
        do_assemble()
    if not (a.overlay or a.assemble):
        print(f"{len(REC)} cuts. Use --overlay [--only tags] then --assemble")


if __name__ == "__main__":
    main()
