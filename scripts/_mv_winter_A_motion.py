#!/usr/bin/env python3
"""Set i2v motion prompts to match the final arc before the paid Seedance render
(PD 2026-12-22 'ㅇㅋ'): Act1 gentle+expressive, c10 TA-DA transform strut, Act2 BIG
dynamic village movement (PD: 'movement 너무 작음'), hook cuts (걸을래) = singing.
Also flip the 3 RF cuts → AV (self-contained render, their representative stills exist).
Seedance-safe phrasing: breed/colour descriptors, positive, no negation, no proper names.
"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_producer import load_manifest, save_manifest

m = load_manifest("winter_a_snowwalk")
tags = [c["tag"] for c in m["cuts"]]
reveal_idx = tags.index("c10_leo_boots")
CAT = "the orange tabby cat"; DOG = "the small black French bulldog"

# per-tag overrides for specific beats (flipped RF + key moments)
OVERRIDE = {
    "c02_ryani_invite": f"{DOG} wiggles her rear excitedly and bounces at the door, ears perked, eager to go out, tail-less hips shaking",
    "c03_leo_curl": f"{CAT} burrows deeper into a thick blanket, then peeks out with a reluctant glance, ears flicking",
    "c05_leo_peek": f"{CAT} peeks from behind the curtain, eyes following the snow outside, ears turning, a slow curious blink",
    "c07_leo_paw_reach": f"{CAT} slowly stretches a front paw toward {DOG}'s paw in the snow; they touch; both soften, breath misting",
    "c10_leo_boots": f"a burst of sparkling winter magic swirls around them; {CAT} rises onto his hind legs and strikes a confident Puss-in-Boots strut with one paw on his hip and cape flaring, while {DOG} hops proudly beside him",
    "c19_ryani_headtilt": f"{DOG} tilts her head curiously, ears perked, then gives an excited little bounce",
    "c16_cuddle": f"{CAT} nestles his head against {DOG}'s side; both slow-blink warmly as their sides touch",
    "c22_ending_pulse": f"{CAT} and {DOG} lean together contentedly, a final warm slow-blink as snow drifts around them",
}

GESTURE = f"{DOG} and {CAT} move with lively expressive body language, ears and heads tilting to the emotion, gentle bounce to the beat"
TRANSFORM_DONE_BIG = (f"{CAT} in full Puss-in-Boots struts and leaps energetically through the snowy village, cape "
                      f"flaring, while {DOG} bounds and spins playfully beside him, both big and dynamic to the beat")
SING = " Both pets sing, mouths opening and closing to the melody, heads bobbing happily."

for i, c in enumerate(m["cuts"]):
    tag = c["tag"]
    hook = "걸을래" in (c.get("lyric") or "")
    if tag in OVERRIDE:
        mp = OVERRIDE[tag]
    elif i < reveal_idx:
        mp = GESTURE
    else:  # Act2 (post-reveal) default = big dynamic village movement
        mp = TRANSFORM_DONE_BIG
    if hook and "sing" not in mp.lower():
        mp = mp.rstrip(". ") + "." + SING
    c["motion_prompt"] = mp
    # flip the 3 RF cuts → AV so Seedance renders them (representative stills already exist)
    if c.get("still_strategy") == "real_footage":
        c["still_strategy"] = "av_ref_lock"
        c["cut_type"] = "av"
        c["_rf_to_av"] = "self-contained render (PD ok 2026-12-22)"

save_manifest(m)
rf = sum(1 for c in m["cuts"] if c.get("still_strategy") == "real_footage")
av = sum(1 for c in m["cuts"] if c.get("still_strategy") != "real_footage")
print(f"motion set. cuts now: AV={av} RF={rf}")
for c in m["cuts"]:
    a = "A1" if tags.index(c["tag"]) < reveal_idx else ("REVEAL" if c["tag"] == "c10_leo_boots" else "A2")
    sing = " +SING" if "sing" in (c["motion_prompt"] or "").lower() else ""
    print(f"  [{a}{sing}] {c['tag']}: {(c['motion_prompt'] or '')[:70]}")
