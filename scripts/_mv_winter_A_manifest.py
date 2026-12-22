#!/usr/bin/env python3
"""Convert the Concept A (song A2) storyboard into a PROPER mv_producer manifest so
we ride the real stills/board/render pipeline (NO parallel path — the #1 documented
failure). Seeds concept + lyrics + cuts + homage + edit_template + art_direction +
scenes + roster, sets stage='director' so `python -m scripts.mv_still --slug … --all`
and build_board_sheet work unchanged.
Reused: mv_producer.new_manifest/_new_cut/save_manifest, mv_ref_director homage/edit_template.
"""
import sys, json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agents.mv_producer import new_manifest, _new_cut, save_manifest, manifest_path
from agents.mv_ref_director import build_homage_doc, build_edit_template

MV = ROOT / "data/tmp/mv"
SLUG = "winter_a_snowwalk"

concept = json.loads((MV / "winter_concept_A.json").read_text())
lyrics = json.loads((MV / "winter_lyrics_A.json").read_text())
sb = json.loads((MV / "winter_storyboard_A.json").read_text())


def _anal(slug):
    return json.loads((MV / slug / "ref" / "shots.json").read_text())


homage_doc = "\n\n".join([
    build_homage_doc(_anal("winterqueen_puss2"), ref_label="Puss in Boots: Last Wish",
                     palette_override="warm amber hero light + bold shadows (레오 장화고양이 스웨거)")["doc"],
    build_homage_doc(_anal("winterqueen_icy"), ref_label="aespa Winter Falls (icy sparkle)",
                     palette_override="icy blue/white crystalline + sparkle (겨울왕국 차가운 눈·얼음)")["doc"],
])
edit_tpl = build_edit_template(_anal("winterqueen_puss2"), main_ref="Puss in Boots: Last Wish",
                               supplementary=[{"main_ref": "aespa Winter Falls"}])

m = new_manifest(SLUG, theme=concept.get("theme"), genre_lane=concept.get("genre_lane", "dance_av"))
m["concept"] = concept
m["rf_weight"] = concept.get("rf_weight", "balanced")
m["music_genre"] = "pop"
m["song"] = {"lyrics_data": lyrics, "chosen": "A2",
             "mp3": "data/tmp/mv/songs/winter_A2.mp3"}
m["lyric_lines"] = lyrics.get("lyric_lines", [])
m["homage"] = {"doc": homage_doc}
m["edit_template"] = edit_tpl
m["scenes"] = sb.get("scenes", [])
m["art_direction"] = sb.get("art_direction")
m["cuts"] = [_new_cut(
    c.get("tag", f"c{i+1:02d}"),
    subject=c.get("subject"), shot_size=c.get("shot_size"),
    camera_move=c.get("camera_move"), motion_prompt=c.get("motion_prompt"),
    still_strategy=("real_footage" if c.get("cut_type") == "rf" else "av_ref_lock"),
    cut_type=c.get("cut_type", "av"), clip_query=c.get("clip_query"),
    is_killpoint=bool(c.get("is_killpoint")), scene_id=c.get("scene_id"),
    lyric=c.get("lyric"), action=c.get("action"), setting=c.get("setting"),
    still_prompt=c.get("still_prompt"),
    still={"version": 0, "path": None, "hash": None, "locked": None},
) for i, c in enumerate(sb.get("cuts", []))]

from agents.mv_entities import roster_from_subjects
m["roster"] = list(roster_from_subjects(c.get("subject") for c in m["cuts"]))
m["stage"] = "director"

p = save_manifest(m)
rf = [c["tag"] for c in m["cuts"] if c["cut_type"] == "rf"]
av = [c["tag"] for c in m["cuts"] if c["cut_type"] != "rf"]
print(f"manifest saved → {p}")
print(f"slug={SLUG}  cuts={len(m['cuts'])}  AV={len(av)}  RF={len(rf)}")
print(f"roster={m['roster']}")
print(f"RF cuts (ride real footage, no still): {rf}")
print(f"killpoint: {[c['tag'] for c in m['cuts'] if c['is_killpoint']]}")
# print the Puss-swagger + killpoint cut tags so we can sample them first
for c in m["cuts"]:
    sp = (c.get("still_prompt") or "")
    if "boot" in sp.lower() or c["is_killpoint"]:
        print(f"  SAMPLE-CANDIDATE {c['tag']} ({'KP' if c['is_killpoint'] else 'boots'}): {sp[:90]}")
