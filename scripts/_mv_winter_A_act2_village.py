#!/usr/bin/env python3
"""Concept A Act2 revision (PD 2026-12-22):
  • Once transformed, Leo keeps the BOOTS on through all of Act2 (he's now 장화신은 고양이) —
    not just hat+cape. c10 reveal: boots on ALL paws (fix missing left-front boot).
  • Act2 MOVEMENT too small → big dynamic action (strut/jump/dance), never static.
  • Setting leaves the home and moves to a storybook SANTA VILLAGE / Christmas market
    (where a booted-cat adventurer belongs). Act1 (home, undressed) stays as-is.
Regenerates c10 + Act2 (c11..c22) only, anchored to canon_village_1 (village+costume+identity).
Reused: mv_still.gen_still / build_contact_sheet, mv_producer load/save_manifest.
"""
import sys, json, re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_producer import load_manifest, save_manifest, mv_dir, file_hash
from scripts.mv_still import gen_still, build_contact_sheet

SLUG = "winter_a_snowwalk"
MV = ROOT / "data/tmp/mv"
m = load_manifest(SLUG)
base_sb = json.loads((MV / "winter_storyboard_A.json").read_text())
base_prompt = {c["tag"]: (c.get("still_prompt") or c.get("action") or "") for c in base_sb["cuts"]}

tags = [c["tag"] for c in m["cuts"]]
reveal_idx = tags.index("c10_leo_boots")

VILLAGE = ("A charming storybook SANTA VILLAGE / Christmas market at winter night — snow-dusted "
           "gingerbread wooden stalls and little cottages, warm glowing lanterns and fairy lights strung "
           "overhead, a cobbled snowy lane, small decorated Christmas trees and wreaths, cozy and magical.")
VILLAGE_ENTRANCE = ("At the doorway edge of the cozy home, the glowing SANTA VILLAGE / Christmas market "
                    "just ahead down the snowy lane (lanterns and fairy lights beckoning).")

DRESSED_FULL = (" ★WARDROBE: Leo wears the FULL Puss-in-Boots outfit — brown cuffed boots ON his paws "
                "(boots stay ON for the whole adventure now) + red feathered musketeer hat + red cape. "
                "Ryani wears an Anna-style OPEN teal cloak + cream earmuffs, white chest bib/chin visible.")
REVEAL = (" ★TA-DA TRANSFORMATION facing the santa village: in a burst of sparkly magic the two pets have "
          "JUST donned their costumes — Leo in FULL Puss-in-Boots with brown boots on ALL FOUR paws (every "
          "paw clearly booted) + red feathered hat + red cape, a proud bipedal 'ta-da' strut with one paw "
          "on his hip; Ryani in an Anna-style open teal cloak + earmuffs beside him. Sparkle shimmer around "
          "them, the santa village glowing ahead.")
DYNAMIC = (" ★MOVEMENT: BIG dynamic action — mid-strut / mid-leap / dancing / striding with energy, a "
           "lively dramatic adventurous pose; NOT static or sitting still.")
SINGING = " ★The pet(s) are SINGING this hook line — mouth open mid-song, a joyful expressive singing face."

# art_direction → location-neutral (location now lives per-cut in scene_setting); keep winter + markings.
m["art_direction"] = (
    "Deep winter night; cool blue/violet snow + warm amber/golden lantern light, icy sparkle, falling "
    "snow, visible breath. Cinematic storybook look. "
    "★IDENTITY: Ryani is an older dog — grey-grizzled muzzle (NOT a bold blaze), white chin, GENEROUS "
    "white chest bib, mostly-black legs/paws with only faint white toe-tips. Leo = orange tabby, white "
    "chin. Keep markings consistent every shot. Location is set per cut.")

# add village scenes; reassign c10 + Act2 scene_ids
scenes = {s.get("scene_id"): s for s in (m.get("scenes") or [])}
scenes["s_village"] = {"scene_id": "s_village", "setting": VILLAGE}
scenes["s_village_entrance"] = {"scene_id": "s_village_entrance", "setting": VILLAGE_ENTRANCE}
m["scenes"] = list(scenes.values())

ANCHOR = str(ROOT / "data/tmp/mv/winter_a_snowwalk/canon/canon_village_1_v01.png")
by = {c["tag"]: c for c in m["cuts"]}
todo = []
for i, c in enumerate(m["cuts"]):
    if i < reveal_idx:
        continue  # Act1 untouched
    tag = c["tag"]
    base = base_prompt.get(tag, c.get("still_prompt") or c.get("action") or "")
    hook = "걸을래" in (c.get("lyric") or "")
    if i == reveal_idx:
        c["scene_id"] = "s_village_entrance"
        c["still_prompt"] = base.rstrip(". ") + "." + REVEAL
    else:
        c["scene_id"] = "s_village"
        c["still_prompt"] = base.rstrip(". ") + "." + DRESSED_FULL + DYNAMIC + (SINGING if hook else "")
    todo.append(tag)
save_manifest(m)

out_dir = mv_dir(SLUG) / "stills"
scene_by_id = {s["scene_id"]: s["setting"] for s in m["scenes"]}

def run(tag):
    c = by[tag]; c.setdefault("roster", m.get("roster"))
    try:
        p = gen_still(c, out_dir, style=m["art_direction"], canonical_ref=ANCHOR,
                      scene_setting=scene_by_id.get(c.get("scene_id")))
        return (tag, "OK", str(p))
    except Exception as e:  # noqa: BLE001
        return (tag, f"FAIL {str(e)[:120]}", None)

print(f"regenerating c10 + Act2 ({len(todo)} cuts) → santa village, full boots, dynamic. anchor=canon_village_1", flush=True)
res = {}
with ThreadPoolExecutor(max_workers=5) as ex:
    for f in as_completed({ex.submit(run, t): t for t in todo}):
        tag, s, p = f.result(); res[tag] = s; print("  ", tag, s, flush=True)

tiles = []
for c in m["cuts"]:
    vs = sorted(out_dir.glob(f"{c['tag']}_v*.png"))
    if vs:
        tiles.append(vs[-1])
        if c.get("still_strategy") != "real_footage":
            c["still"]["path"] = str(vs[-1].relative_to(ROOT)); c["still"]["hash"] = file_hash(vs[-1])
save_manifest(m)
sheet = build_contact_sheet(tiles, mv_dir(SLUG) / "storyboard_board.png")
fails = [t for t, s in res.items() if s.startswith("FAIL")]
print(f"\n>>> board rebuilt: {sheet} ({len(tiles)} cuts). FAILS: {fails or 'none'}", flush=True)
