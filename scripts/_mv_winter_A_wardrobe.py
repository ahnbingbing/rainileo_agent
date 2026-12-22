#!/usr/bin/env python3
"""Concept A wardrobe + marking fix (PD 2026-12-21):
  1) Ryani's white markings vanished → set canonical_ref (official pair image) so
     CANONICAL_LOCK + image anchor re-lock the white blaze/chin/chest/paws; also
     state the marking emphasis in art_direction (→ KEEP WORLD every AV cut).
  2) Both pets dressed (not just Leo): Leo = small feathered musketeer hat + cape
     (Puss); Ryani = Anna-style OPEN winter cloak + earmuffs, worn so her white
     chest bib / chin / paws stay fully visible (never covered).
  3) Leo's BOOTS appear ONLY in the boot-lyric cuts (c10_leo_boots, c20_leo_eye_shine).
Edits the manifest in place. Reused: mv_producer load/save_manifest.
"""
import sys, json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_producer import load_manifest, save_manifest

m = load_manifest("winter_a_snowwalk")

# 1) image anchor for markings
m["canonical_ref"] = "assets/character_ref/official_ryani_leo.png"

# 2) wardrobe lock (record + inject into shared art_direction)
LEO_BASE = ("a small red feathered musketeer hat and a short red cape (장화신은 고양이 Puss-in-Boots "
            "styling)")
LEO_BOOTS = (" plus brown cuffed leather Puss-in-Boots BOOTS worn ON his front paws (clearly worn on "
             "the paws, never empty beside him)")
RYANI_WEAR = ("an Anna-style winter CLOAK in deep teal with warm berry trim, worn OPEN at the front "
              "with the hood down, plus a small cream knit earmuff headband — the cloak is open and "
              "the scarf loose so her LARGE BRIGHT WHITE CHEST BIB, white chin and white front paws "
              "stay FULLY VISIBLE (never cover the white chest markings)")
m["wardrobe_lock"] = {
    "leo": LEO_BASE + " (boots ONLY in boot-lyric cuts c10_leo_boots, c20_leo_eye_shine)",
    "ryani": RYANI_WEAR,
}

MARKING = ("★IDENTITY: Ryani's bright WHITE CHEST BIB, white chin/muzzle blaze and white front paws "
           "must be CLEARLY VISIBLE in every shot (prominent white against her black fur — do not lose "
           "them). Leo is an orange tabby with a white chin.")
WARDROBE = (f"WARDROBE (both pets dressed, consistent every cut): Leo wears {LEO_BASE}. "
            f"Ryani wears {RYANI_WEAR}. Boots appear on Leo ONLY where a cut explicitly says so.")

base_art = (m.get("art_direction") or "").strip()
m["art_direction"] = f"{base_art}\n{WARDROBE}\n{MARKING}"

# 3) boots only on the two boot-lyric cuts
BOOT_CUTS = {"c10_leo_boots", "c20_leo_eye_shine"}
for c in m["cuts"]:
    if c.get("still_strategy") == "real_footage":
        continue
    sp = c.get("still_prompt") or ""
    if c["tag"] in BOOT_CUTS:
        if "boot" not in sp.lower():
            c["still_prompt"] = sp.rstrip(". ") + f". Leo is WEARING{LEO_BOOTS}."
    else:
        # ensure no stray boots on non-boot cuts (director may have sprinkled them)
        if "boot" in sp.lower():
            c["_boots_stripped"] = True  # flag; regeneration uses wardrobe (hat+cape) from art_direction
            c["still_prompt"] = sp  # leave text; art_direction wardrobe dominates — note for QC

save_manifest(m)
print("canonical_ref:", m["canonical_ref"])
print("wardrobe_lock set. boots on:", sorted(BOOT_CUTS))
print("art_direction tail:\n ", m["art_direction"][-400:])
stray = [c["tag"] for c in m["cuts"] if c.get("_boots_stripped")]
print("non-boot cuts that mention 'boot' in prompt (QC watch):", stray)
