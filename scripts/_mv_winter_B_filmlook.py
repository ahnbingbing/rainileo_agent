#!/usr/bin/env python3
"""B board film-look pass (PD 2026-12-22): the stills had NO cinematic film feel (too sharp/AI).
YDKMN reference = the MOOD + a soft, slightly HAZY/MILKY '뽀얀' look + real movie-still aesthetic.
Apply a soft cinematic 35mm FILM photo_style to every cut, on top of the saved WARDROBE LOCK
(Leo navy coveralls+hi-vis+tool-belt / Ryani forest-green coat+cream dress+rose scarf, identical
every cut) + anthro(jobs-only) + solo-Leo intro. Reuses mv_still.gen_still photo_style param.
"""
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_producer import load_manifest, save_manifest, mv_dir, file_hash
from scripts.mv_still import gen_still, build_contact_sheet

SLUG = "winter_b_lastxmas"
m = load_manifest(SLUG)
art_full = m["art_direction"]  # already carries CROWD/ACTING/SING/WARDROBE-LOCK/MARK
scene0 = art_full.split("\n")[0]
# leo-only variant for solo cuts (reuse the lock lines, swap identity)
lock_lines = [ln for ln in art_full.split("\n") if not ln.startswith("★IDENTITY") and not ln.startswith("★On performance")]
art_leo = "\n".join(lock_lines + [
    "★IDENTITY: ONLY Leo (orange tabby, white chin, in his navy coveralls+hi-vis+tool-belt) in the foreground, "
    "with a few stray CATS far in the background. ★ABSOLUTELY NO DOG anywhere in the frame — no French bulldog, "
    "no puppy, no dog in the crowd. Cats and people only."])

FILM = ("The exact cinematography of the LAST CHRISTMAS (2019) FILM — a soft, NATURALISTIC, gently MUTED "
        "cinematic colour grade: COOL blue-teal night shadows lit by WARM GOLDEN light ACCENTS (amber street "
        "lamps, twinkling christmas lights, warm glowing shop windows). Tasteful modern romantic-comedy warmth, "
        "RESTRAINED and soft (a slightly soft-glow '뽀얀' quality), real London festive streets. Gentle soft "
        "focus, natural filmic light, fine film grain, shallow depth of field — like an actual frame from the "
        "film. NOT over-saturated, NOT punchy, NOT a harsh crisp digital render, NOT cartoon/CGI. Real "
        "photographic animals. 9:16 vertical.")

SOLO = {"c01_leo_snow_intro", "c02_leo_postbox_ws", "c03_leo_snowfall_cu"}
out_dir = mv_dir(SLUG) / "stills"
sb_id = {s.get("scene_id"): s.get("setting") for s in (m.get("scenes") or []) if s.get("scene_id")}
PAIR = str(ROOT / m["canonical_ref"])

def run(c):
    c.setdefault("roster", m.get("roster")); solo = c["tag"] in SOLO
    try:
        p = gen_still(c, out_dir, style=(art_leo if solo else art_full),
                      canonical_ref=(None if solo else PAIR),
                      scene_setting=sb_id.get(c.get("scene_id")), photo_style=FILM)
        return (c["tag"], "OK")
    except Exception as e:
        return (c["tag"], f"FAIL {str(e)[:90]}")

print("regenerating B board (soft FILM look + wardrobe lock)...", flush=True)
with ThreadPoolExecutor(max_workers=5) as ex:
    for f in as_completed({ex.submit(run, c): c["tag"] for c in m["cuts"]}):
        t, s = f.result(); print("  ", t, s, flush=True)
tiles = []
for c in m["cuts"]:
    vs = sorted(out_dir.glob(f"{c['tag']}_v*.png"))
    if vs:
        tiles.append(vs[-1]); c["still"]["path"] = str(vs[-1].relative_to(ROOT)); c["still"]["hash"] = file_hash(vs[-1])
save_manifest(m)
print(">>>", build_contact_sheet(tiles, mv_dir(SLUG) / "storyboard_board_B.png"), f"({len(tiles)})", flush=True)
