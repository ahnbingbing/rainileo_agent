#!/usr/bin/env python3
"""B board wardrobe/anthro fix (PD 2026-12-22): (1) MODERN British winter clothing like the actual
Last Christmas (2019) film — wool coats / puffers / scarves / beanies, Ryani the florist in a bright
GREEN elf-style coat (Kate's look); NOT old-fashioned / Victorian / period (A's santa-village look).
(2) ANTHRO only on the JOB/street cuts (plumber, florist, meet, walk) — the SINGING/performance cuts
are NATURAL pets (no costume, no bipedal). (3) Solo-Leo intro cuts: Leo-only (no Ryani, leo-only style).
Regenerates the board. Reuses build_prompt allow_crowd/anthro flags.
"""
import sys, json, re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_producer import load_manifest, save_manifest, mv_dir, file_hash
from scripts.mv_still import gen_still, build_contact_sheet

SLUG = "winter_b_lastxmas"
m = load_manifest(SLUG)

MODERN = ("★WARDROBE: contemporary PRESENT-DAY British winter clothing like the Last Christmas (2019) film — "
          "modern wool peacoats, puffer jackets, knit scarves and beanies in festive colours (mustard, green, "
          "camel, navy, red). Ryani the florist wears a bright GREEN elf-style coat with gold buttons (Kate's "
          "look) or a modern florist apron; Leo the plumber wears a modern hi-vis / workman's jacket + tool "
          "belt. ★NOT old-fashioned, NOT Victorian, NOT period/vintage costume — modern London.")
# rebuild art_direction: keep crowd/acting/markings, swap in MODERN wardrobe
base = m.get("art_direction") or ""
MARK_LINE = ("★IDENTITY: Leo = orange tabby (white chin); Ryani = older black French bulldog, grey-grizzled "
             "muzzle, white chin, generous white chest bib, mostly-black paws, female. Keep consistent.")
# strip any old wardrobe/marking tails we appended before, keep the scene + crowd + acting + singing
CROWD = ("★CROWD: the London christmas-market streets are genuinely BUSTLING — many bundled-up pedestrians "
         "and stray cats, busy festive foot traffic (never empty); the concert cuts have a real AUDIENCE.")
ACTING = ("★★EMOTIONAL ACTING (most important): convey each beat through DELICATE non-verbal acting — ears "
          "(perk/tilt/flatten), eyes (wide/longing/glistening/slow-blink), mouth, and especially LEO's orange "
          "TAIL (swish/droop/curl) plus a visible SIGH or hopeful lean. Never a blank static face.")
SING = "★On performance/chorus cuts the pets SING — mouths open mid-song, expressive singing faces."
scene0 = base.split("\n")[0]
art_full = "\n".join([scene0, CROWD, ACTING, SING, MODERN, MARK_LINE])
art_leo_only = "\n".join([scene0, CROWD, ACTING, MODERN,
                          "★IDENTITY: Leo = orange tabby (white chin). ONLY Leo and stray CATS are in frame — "
                          "NO French bulldog, NO dog of any kind here."])
m["art_direction"] = art_full
save_manifest(m)

ANTHRO = {"c01_leo_snow_intro","c02_leo_postbox_ws","c04_ryani_bell_arrival","c05_both_meet_street","c06_both_hand-in-hand_ws"}
SOLO_LEO = {"c01_leo_snow_intro","c02_leo_postbox_ws","c03_leo_snowfall_cu"}
for c in m["cuts"]:
    c["anthro"] = c["tag"] in ANTHRO           # jobs/street only; performance = natural pets
    if c["tag"] in SOLO_LEO:
        c["subject"] = "leo"
save_manifest(m)

out_dir = mv_dir(SLUG) / "stills"
scene_by_id = {s.get("scene_id"): s.get("setting") for s in (m.get("scenes") or []) if s.get("scene_id")}
PAIR = str(ROOT / m["canonical_ref"])
def run(c):
    c.setdefault("roster", m.get("roster"))
    solo = c["tag"] in SOLO_LEO
    try:
        p = gen_still(c, out_dir, style=(art_leo_only if solo else art_full),
                      canonical_ref=(None if solo else PAIR),
                      scene_setting=scene_by_id.get(c.get("scene_id")))
        return (c["tag"], "OK")
    except Exception as e:
        return (c["tag"], f"FAIL {str(e)[:100]}")
print(f"regenerating {len(m['cuts'])} B stills (modern wardrobe · anthro=jobs-only · solo-Leo)...", flush=True)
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
