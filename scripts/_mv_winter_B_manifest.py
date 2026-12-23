#!/usr/bin/env python3
"""Build Concept B 「작년 이맘때」 (Last Christmas, Leo rescue anniversary) manifest +
generate 3 sample stills of its distinctive look for PD review. rf_heavy: present cuts =
real cuddle footage (RF, need VM matching), past cuts = AV stylized memory (teal, dreamy).
Reuses the corrected pair ref + anatomy guard (shipped 28aa5e1). Mirrors _mv_winter_A_manifest.
"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_producer import new_manifest, _new_cut, save_manifest
from agents.mv_ref_director import build_homage_doc, build_edit_template
from agents.mv_entities import roster_from_subjects
from scripts.mv_still import gen_still
from agents.mv_producer import mv_dir, file_hash

MV = ROOT / "data/tmp/mv"
SLUG = "winter_b_lastxmas"
concept = json.loads((MV / "winter_concept_B.json").read_text())
lyrics = json.loads((MV / "winter_lyrics_B.json").read_text())
sb = json.loads((MV / "winter_storyboard_B.json").read_text())

def _anal(slug): return json.loads((MV / slug / "ref" / "shots.json").read_text())
homage = "\n\n".join([
    build_homage_doc(_anal("lastxmas_film"), ref_label="Last Christmas (2019) film",
                     palette_override="London winter: cool teal streets (past) + warm fairy-light gold (present)")["doc"],
    build_homage_doc(_anal("lastxmas_wham"), ref_label="Wham! Last Christmas (chalet, cross-fades)",
                     palette_override="snow chalet + cozy warm interior; outdoor(past)→indoor(present) dissolves")["doc"],
])
edit_tpl = build_edit_template(_anal("lastxmas_film"), main_ref="Last Christmas (2019) film",
                               supplementary=[{"main_ref": "Wham! Last Christmas"}])

m = new_manifest(SLUG, theme=concept.get("theme"), genre_lane=concept.get("genre_lane", "ballad_rf"))
m["concept"] = concept
m["rf_weight"] = concept.get("rf_weight", "rf_heavy")
m["music_genre"] = "ballad"
m["song"] = {"lyrics_data": lyrics, "chosen": "B2_2", "mp3": "data/tmp/mv/songs/winter_B2_2.mp3"}
m["lyric_lines"] = lyrics.get("lyric_lines", [])
m["homage"] = {"doc": homage}
m["edit_template"] = edit_tpl
m["scenes"] = sb.get("scenes", [])
m["art_direction"] = sb.get("art_direction")
m["canonical_ref"] = "assets/character_ref/official_ryani_leo.png"  # corrected neutral pair (present both-pet)
m["cuts"] = [_new_cut(
    c.get("tag", f"c{i+1:02d}"), subject=c.get("subject"), shot_size=c.get("shot_size"),
    camera_move=c.get("camera_move"), motion_prompt=c.get("motion_prompt"),
    still_strategy=("real_footage" if c.get("cut_type") == "rf" else "av_ref_lock"),
    cut_type=c.get("cut_type", "av"), clip_query=c.get("clip_query"),
    is_killpoint=bool(c.get("is_killpoint")), scene_id=c.get("scene_id"),
    lyric=c.get("lyric"), action=c.get("action"), still_prompt=c.get("still_prompt"),
    still={"version": 0, "path": None, "hash": None, "locked": None},
) for i, c in enumerate(sb.get("cuts", []))]
m["roster"] = list(roster_from_subjects(c.get("subject") for c in m["cuts"]))
m["stage"] = "director"
save_manifest(m)

rf = [c["tag"] for c in m["cuts"] if c["cut_type"] == "rf"]
print(f"B manifest saved: {len(m['cuts'])} cuts (RF present {len(rf)} / AV past+xmas {len(m['cuts'])-len(rf)})")
print(f"RF present cuts (need VM footage match): {rf}")

# sample stills: distinctive AV cuts — past-memory Leo-alone, killpoint, christmas morning
SAMPLES = [c["tag"] for c in m["cuts"] if c["cut_type"] != "rf"][:1] + \
          [c["tag"] for c in m["cuts"] if c.get("is_killpoint")] + \
          [c["tag"] for c in m["cuts"] if "christmas" in c["tag"] or "xmas" in c["tag"] or "c21" in c["tag"]]
SAMPLES = list(dict.fromkeys(SAMPLES))[:3]
out_dir = mv_dir(SLUG) / "stills"
scene_by_id = {s.get("scene_id"): s.get("setting") for s in (m.get("scenes") or []) if s.get("scene_id")}
cref = str(ROOT / m["canonical_ref"])
by = {c["tag"]: c for c in m["cuts"]}
print(f"\ngenerating {len(SAMPLES)} sample stills: {SAMPLES}", flush=True)
for tag in SAMPLES:
    c = by[tag]; c.setdefault("roster", m.get("roster"))
    try:
        p = gen_still(c, out_dir, style=m.get("art_direction"), canonical_ref=cref,
                      scene_setting=scene_by_id.get(c.get("scene_id")))
        print("  OK", tag, "->", p.name, flush=True)
    except Exception as e:
        print("  FAIL", tag, str(e)[:120], flush=True)
