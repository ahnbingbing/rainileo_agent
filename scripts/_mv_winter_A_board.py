#!/usr/bin/env python3
"""Generate stills for ALL Concept-A cuts (wardrobe + canonical + markings locked in
the manifest) and assemble the full storyboard contact sheet PD asked to see.
- AV cuts → real ref-lock gpt-image-2 stills (these ARE the render frames).
- RF cuts → a representative still for the storyboard board only (final will swap in
  real Ryani-snow footage; labeled in the summary).
Keeps the already-good c07/c10 v02 (skips re-billing them). Threaded. Reused:
mv_still.gen_still / build_contact_sheet, mv_producer load/save_manifest.
"""
import sys, json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_producer import load_manifest, save_manifest, mv_dir, file_hash
from scripts.mv_still import gen_still, build_contact_sheet

SLUG = "winter_a_snowwalk"
m = load_manifest(SLUG)
out_dir = mv_dir(SLUG) / "stills"
style = m.get("art_direction")
scene_by_id = {s.get("scene_id"): s.get("setting") for s in (m.get("scenes") or []) if s.get("scene_id")}
canonical_ref = m.get("canonical_ref")
if canonical_ref and not Path(canonical_ref).is_absolute():
    canonical_ref = str(ROOT / canonical_ref)

KEEP = {"c07_leo_paw_reach", "c10_leo_boots"}  # already-good v02


def _latest(tag):
    vs = sorted(out_dir.glob(f"{tag}_v*.png"))
    return vs[-1] if vs else None


def run(c):
    tag = c["tag"]
    if tag in KEEP and _latest(tag):
        return (tag, "KEPT", str(_latest(tag)))
    try:
        c.setdefault("roster", m.get("roster"))
        p = gen_still(c, out_dir, style=style, canonical_ref=canonical_ref,
                      scene_setting=scene_by_id.get(c.get("scene_id")))
        return (tag, "OK", str(p))
    except Exception as e:  # noqa: BLE001
        return (tag, f"FAIL {str(e)[:120]}", None)


cuts = m["cuts"]
todo = [c for c in cuts if not (c["tag"] in KEEP and _latest(c["tag"]))]
print(f"generating {len(todo)} stills (keep {len(cuts)-len(todo)}): threaded", flush=True)
res = {}
with ThreadPoolExecutor(max_workers=4) as ex:
    for f in as_completed({ex.submit(run, c): c["tag"] for c in todo}):
        tag, status, p = f.result()
        res[tag] = status
        print(f"  [{tag}] {status}", flush=True)

# record still paths onto AV cuts (so later render stages find them)
for c in cuts:
    if c.get("still_strategy") == "real_footage":
        continue
    lp = _latest(c["tag"])
    if lp:
        c["still"]["path"] = str(lp.relative_to(ROOT))
        c["still"]["hash"] = file_hash(lp)
save_manifest(m)

# full board in cut order (include RF representatives)
tiles, summary = [], []
for c in cuts:
    lp = _latest(c["tag"])
    if lp:
        tiles.append(lp)
    summary.append({"tag": c["tag"], "type": ("RF" if c.get("still_strategy") == "real_footage" else "AV"),
                    "kp": c.get("is_killpoint"), "lyric": c.get("lyric")})
sheet = build_contact_sheet(tiles, mv_dir(SLUG) / "storyboard_board.png")
print(f"\n>>> storyboard board: {sheet}  ({len(tiles)}/{len(cuts)} cuts)", flush=True)
(mv_dir(SLUG) / "board_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
fails = [t for t, s in res.items() if s.startswith("FAIL")]
print("FAILS:", fails if fails else "none", flush=True)
