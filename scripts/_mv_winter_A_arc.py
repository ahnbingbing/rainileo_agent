#!/usr/bin/env python3
"""Concept A wardrobe-ARC + micro-acting + hook-singing (PD 2026-12-22):
  • Not dressed every cut — a mid-point '짜잔' REVEAL where both don costumes.
    Act1 (before c10) = undressed natural pets; c10 = ta-da reveal; Act2 = dressed.
  • Act1 cuts show MORE emotion via body language (micro-acting, SEA audience).
  • HOOK cuts (lyric has '걸을래') = pets SINGING (mouth open).
  • Two-act anchors: Act1 → the (now-corrected) neutral pair ref; Act2/reveal →
    canon_hero_2 (costumed). Wardrobe moved OUT of art_direction into per-cut clauses.
Recomposes each cut's still_prompt from the pristine director base (winter_storyboard_A.json),
regenerates all cuts with per-cut anchor, rebuilds the board. Reused: mv_still.gen_still /
build_contact_sheet, mv_producer load/save_manifest.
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

REVEAL_TAG = "c10_leo_boots"
tags = [c["tag"] for c in m["cuts"]]
reveal_idx = tags.index(REVEAL_TAG)

UNDRESSED = (" ★WARDROBE: both pets are NATURAL and completely UNDRESSED in this shot — NO hat, NO cape, "
             "NO cloak, NO earmuffs, NO boots, just the real pets.")
REVEAL = (" ★TA-DA TRANSFORMATION BEAT: in a burst of sparkly winter magic the two pets have JUST donned "
          "their costumes — Leo now in FULL Puss-in-Boots (brown cuffed boots on his front paws + small "
          "red feathered musketeer hat + short red cape), Ryani now in an Anna-style OPEN teal cloak + "
          "cream earmuffs (white chest/chin visible) — both striking a proud, playful 'ta-da' reveal pose, "
          "Leo strutting confidently, sparkle shimmer around them.")
DRESSED = (" ★WARDROBE: Leo wears a small red feathered musketeer hat + short red cape (Puss-in-Boots); "
           "Ryani wears an Anna-style OPEN teal cloak + cream earmuffs, her white chest bib/chin kept visible.")
DRESSED_BOOTS = DRESSED + " Leo is ALSO wearing the brown cuffed Puss boots on his front paws (clearly worn, not empty)."
SINGING = " ★The pet(s) are SINGING this hook line — mouth open mid-song, a joyful expressive singing face."
GESTURE = (" ★ACTING: rich non-verbal body language — expressive ears, eyes, head-tilt and posture that "
           "clearly convey this beat's emotion (never static or stiff).")

# art_direction: drop the WARDROBE block (now per-cut); keep winter look + MARKING line.
ad = m.get("art_direction") or ""
ad = re.split(r"\nWARDROBE \(both pets dressed", ad)[0].rstrip()
# keep the ★IDENTITY marking line if it was after WARDROBE
if "★IDENTITY" not in ad:
    ad += ("\n★IDENTITY: Ryani is an older dog — grey-grizzled muzzle (NOT a bold blaze), white chin, "
           "GENEROUS white chest bib, mostly-black legs/paws with only faint white toe-tips. Leo = orange "
           "tabby, white chin. Keep consistent every shot.")
m["art_direction"] = ad

NEUTRAL_ANCHOR = str(ROOT / "assets/character_ref/official_ryani_leo.png")   # corrected neutral pair
COSTUME_ANCHOR = str(ROOT / "data/tmp/mv/winter_a_snowwalk/canon/canonical_locked.png")  # canon_hero_2

plan = {}
for i, c in enumerate(m["cuts"]):
    tag = c["tag"]
    base = base_prompt.get(tag, c.get("still_prompt") or c.get("action") or "")
    lyric = c.get("lyric") or ""
    hook = "걸을래" in lyric
    if i < reveal_idx:
        act, cos, anchor = "A1", UNDRESSED + GESTURE, NEUTRAL_ANCHOR
    elif i == reveal_idx:
        act, cos, anchor = "REVEAL", REVEAL, COSTUME_ANCHOR
    else:
        act, cos, anchor = "A2", (DRESSED_BOOTS if tag == "c20_leo_eye_shine" else DRESSED), COSTUME_ANCHOR
    prompt = base.rstrip(". ") + "." + cos + (SINGING if hook else "")
    c["still_prompt"] = prompt
    plan[tag] = (act, anchor, hook)
save_manifest(m)

out_dir = mv_dir(SLUG) / "stills"
scene_by_id = {s.get("scene_id"): s.get("setting") for s in (m.get("scenes") or []) if s.get("scene_id")}
by = {c["tag"]: c for c in m["cuts"]}

def run(tag):
    c = by[tag]; c.setdefault("roster", m.get("roster"))
    anchor = plan[tag][1]
    try:
        p = gen_still(c, out_dir, style=m.get("art_direction"), canonical_ref=anchor,
                      scene_setting=scene_by_id.get(c.get("scene_id")))
        return (tag, "OK", str(p))
    except Exception as e:  # noqa: BLE001
        return (tag, f"FAIL {str(e)[:120]}", None)

print(f"reveal at {REVEAL_TAG} (idx {reveal_idx}). regenerating all {len(tags)} cuts...", flush=True)
for t in tags:
    a, _, h = plan[t]
    print(f"  {t}: {a}{' +SING' if h else ''}", flush=True)
res = {}
with ThreadPoolExecutor(max_workers=5) as ex:
    for f in as_completed({ex.submit(run, t): t for t in tags}):
        tag, s, p = f.result(); res[tag] = s; print("   ->", tag, s, flush=True)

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
