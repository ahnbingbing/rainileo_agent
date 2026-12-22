#!/usr/bin/env python3
"""Concept B fix (PD 2026-12-21 approved): the '작년/과거' half has NO real footage
(Leo was a stray before 2025-11-15 rescue) → flip those past cuts RF→AV as a
STYLIZED MEMORY (desaturated cool-teal, dreamy soft grain — Last Christmas look).
Present/cuddle cuts stay RF (real footage). Also fix the art_direction self-
contradiction (it banned 'gold Christmas lights' while cuts use fairy lights —
the Last Christmas homage WANTS warm gold fairy light indoors).
"""
import sys, json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MV = ROOT / "data/tmp/mv"
sb = json.loads((MV / "winter_storyboard_B.json").read_text())

MEM = ("Stylized winter MEMORY look (desaturated cool-teal grade, soft dreamy film grain, "
       "gentle vignette, Last-Christmas melancholy): ")
# past/solo-Leo cuts with no real footage → AV memory stills. Keep Leo fidelity:
# small orange tabby, white chin, male. NO Ryani in the past. No fabricated specifics.
PAST_AV = {
    "c01_window_night": (
        MEM + "a small orange tabby cat (white chin) alone, hunched against a cold city wall "
        "at winter night under distant glowing window lights, snow falling, visible breath.",
        "Snow drifts slowly; the cat's shoulders rise with a cold breath; faint dreamy flicker."),
    "c02_lone_cold_night": (
        MEM + "a small orange tabby cat curled up alone on an icy pavement at night, teal "
        "streetlight, snow settling on fur.",
        "The cat shivers slightly, ears low; snow falls; slow dreamlike drift."),
    "c03_last_year_winter": (
        MEM + "a small orange tabby cat standing alone in the middle of a snowy city street, "
        "visible breath in the cold air, empty teal-blue night.",
        "Breath mists and disperses; snow falls softly around the lone cat."),
    "c04_tail_shiver": (
        MEM + "extreme close-up of an orange tabby cat's tail tip twitching against frosty icy "
        "ground.",
        "The tail tip quivers with cold; frost crystals glint; subtle grain shimmer."),
    "c06_waiting_someone": (
        MEM + "close-up of an orange tabby cat's eyes (chartreuse) looking up longingly from "
        "OUTSIDE through a frost-glazed window, warm gold light within just out of reach.",
        "The cat's gaze holds; a slow blink of longing; snow blurs the glass."),
    "c07_paw_on_snow": (
        MEM + "insert: an orange tabby cat's paw pressing quietly into fresh snow.",
        "The paw sinks slowly into powder; a small puff of snow lifts."),
    "c09_lastyear_alone": (
        MEM + "a small orange tabby cat alone on a snowy sidewalk at night, tiny against the "
        "empty street, faint breath.",
        "The cat looks around the empty street; breath mists; snow keeps falling."),
    "c15_repeat_lastyear_alone": (
        MEM + "a small orange tabby cat shivering alone on a winter street, subtle wind lifting "
        "snow, deep teal-blue night.",
        "Wind stirs loose snow; the cat hunches; a lonely dreamlike sway."),
}

flipped = []
for c in sb["cuts"]:
    tag = c.get("tag")
    if tag in PAST_AV:
        still, motion = PAST_AV[tag]
        c["cut_type"] = "av"
        c["still_prompt"] = still
        c["motion_prompt"] = motion
        c.pop("clip_query", None)
        c["_flip_note"] = "RF→AV stylized memory (no real pre-rescue footage of Leo)"
        flipped.append(tag)

# art_direction: resolve the lights contradiction + state the past=AV-memory / present=RF split.
sb["art_direction"] = (
    "TWO visual registers in the SAME family home + its snowy-city window view. "
    "PRESENT (real footage, warm): cozy living room, wooden floors, low sofa, big window with "
    "snow outside; lit by warm golden lamps AND warm gold Christmas/fairy lights (the Last "
    "Christmas look — warm gold is CORRECT indoors). Ryani (black French bulldog, no tail, white "
    "chin/chest/paws) and Leo (orange tabby, white chin) cuddling; Ryani left/center on the rug, "
    "Leo on the RIGHT when together. "
    "PAST (AV stylized MEMORY, cold): Leo ALONE as a stray on cold teal city streets before "
    "rescue — desaturated cool-teal grade, soft dreamy grain, melancholy; NEVER any warm gold "
    "here, NEVER Ryani here. "
    "Cut teal(past)↔gold(present) is the whole story (작년 추위→올해 온기). Always winter "
    "evening/night — never daytime sun or sunset.")
sb["_avflip_note"] = f"PD 2026-12-21: flipped past-half {flipped} RF→AV stylized memory; art_direction lights fixed."

(MV / "winter_storyboard_B.json").write_text(json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8")

rf = sum(1 for c in sb["cuts"] if c.get("cut_type") == "rf")
av = sum(1 for c in sb["cuts"] if c.get("cut_type") == "av")
print(f"flipped {len(flipped)} cuts RF→AV: {flipped}")
print(f"Concept B now: {rf} RF (present/real cuddle) + {av} AV (past memory + christmas morning)")
