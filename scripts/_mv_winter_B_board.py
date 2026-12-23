#!/usr/bin/env python3
"""Build Concept B manifest from the street-cat romance storyboard + generate the stills board.
PD 2026-12-22 emphases baked in: (1) genuinely BUSTLING crowded London christmas-market streets,
(2) open-mouth SINGING on performance cuts, (3) ★DELICATE emotional ACTING via ears/eyes/mouth/
Leo's TAIL/a visible sigh ([[mv_micro_acting_required]] — B's core). Also strengthens the plumber/
street-crew intro and moves the killpoint to the stage confession. Song = Bhook_2. Reuses the
corrected pair ref + anatomy guard (shipped 28aa5e1). Mirrors _mv_winter_A_board.
"""
import sys, json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_producer import new_manifest, _new_cut, save_manifest, mv_dir, file_hash
from agents.mv_ref_director import build_homage_doc, build_edit_template
from agents.mv_entities import roster_from_subjects
from scripts.mv_still import gen_still, build_contact_sheet

MV = ROOT / "data/tmp/mv"; SLUG = "winter_b_lastxmas"
concept = json.loads((MV / "winter_concept_B.json").read_text())
sb = json.loads((MV / "winter_storyboard_B.json").read_text())

def _anal(slug): return json.loads((MV / slug / "ref" / "shots.json").read_text())
homage = build_homage_doc(_anal("lastxmas_film"), ref_label="Last Christmas (2019) film",
    palette_override="warm festive LONDON christmas market — red/gold/green, warm street lamps (NOT teal)")["doc"]
edit_tpl = build_edit_template(_anal("lastxmas_film"), main_ref="Last Christmas (2019) film")

CROWD = ("★CROWD: the London christmas-market streets are genuinely BUSTLING — many bundled-up pedestrians, "
         "shoppers and passersby, busy festive foot traffic, market stalls and crowds (NEVER an empty street); "
         "the charity-concert cuts have a real AUDIENCE (stray cats + warmly-dressed people) watching.")
ACTING = ("★★EMOTIONAL ACTING (most important): convey each beat's feeling through DELICATE non-verbal acting — "
          "expressive EARS (perk/tilt/flatten), EYES (wide, longing, glistening, a slow blink), MOUTH, and "
          "especially LEO's orange TAIL (swishing when excited, drooping low when sad/lonely, curling shyly), "
          "plus body language like a visible SIGH or a hopeful lean. Never a blank static face.")
SINGING = ("★On performance/chorus cuts the pets are SINGING — mouths open mid-song, a clear expressive "
           "singing face, heads lifted.")
MARK = ("★IDENTITY: Leo = orange tabby (white chin); Ryani = older black French bulldog, grey-grizzled muzzle, "
        "white chin, generous white chest bib, mostly-black paws, female. Keep consistent.")
m_art = (sb.get("art_direction") or "") + "\n" + CROWD + "\n" + ACTING + "\n" + SINGING + "\n" + MARK

m = new_manifest(SLUG, theme=concept.get("theme"), genre_lane="ballad_rf")
m.update({"concept": concept, "rf_weight": "av_heavy", "music_genre": "pop",
          "song": {"chosen": "Bhook_2", "mp3": "data/tmp/mv/songs/winter_Bhook_2.mp3"},
          "homage": {"doc": homage}, "edit_template": edit_tpl, "scenes": sb.get("scenes", []),
          "art_direction": m_art, "canonical_ref": "assets/character_ref/official_ryani_leo.png"})
SING_CUTS = {"c08_both_concert_open_ws","c09_both_cat_choir_ms","c10_both_unison_cu","c14_both_duet_cu",
             "c15_both_crowd_cheers_ws","c16_both_cat_sidekicks_ms","c19_leo_crying_out_ms","c20_both_flowerhug_final_ws"}
cuts = []
for i, c in enumerate(sb["cuts"]):
    sp = c.get("still_prompt") or c.get("action") or ""
    tag = c.get("tag")
    if tag == "c01_leo_snow_intro":  # strengthen working-class plumber + street crew life
        sp = ("A working-class STREET CAT: an orange tabby (white chin) wearing little suspenders and a tiny "
              "tool-belt like a plumber, in a BUSTLING festive London back-alley at night with his gang of "
              "scrappy stray-cat friends around him, warm market lights and crowds behind. " + sp)
    if tag in SING_CUTS and "sing" not in sp.lower():
        sp = sp.rstrip(". ") + ". The pets are SINGING, mouths open mid-song."
    cut = _new_cut(tag, subject=c.get("subject"), shot_size=c.get("shot_size"),
                   camera_move=c.get("camera_move"), motion_prompt=c.get("motion_prompt"),
                   still_strategy="av_ref_lock", cut_type="av",
                   is_killpoint=(tag == "c12_leo_present_flower_cu"),  # killpoint = stage confession
                   scene_id=c.get("scene_id"), lyric=c.get("lyric"), action=c.get("action"),
                   still_prompt=sp, still={"version": 0, "path": None, "hash": None, "locked": None})
    cuts.append(cut)
m["cuts"] = cuts
m["roster"] = list(roster_from_subjects(c.get("subject") for c in cuts))
m["stage"] = "director"
save_manifest(m)
print(f"B manifest: {len(cuts)} cuts, killpoint=c12_leo_present_flower_cu", flush=True)

out_dir = mv_dir(SLUG) / "stills"
scene_by_id = {s.get("scene_id"): s.get("setting") for s in (m.get("scenes") or []) if s.get("scene_id")}
cref = str(ROOT / m["canonical_ref"])
def run(c):
    c.setdefault("roster", m.get("roster"))
    try:
        p = gen_still(c, out_dir, style=m["art_direction"], canonical_ref=cref,
                      scene_setting=scene_by_id.get(c.get("scene_id")))
        return (c["tag"], "OK")
    except Exception as e:
        return (c["tag"], f"FAIL {str(e)[:100]}")
print(f"generating {len(cuts)} B stills (threaded)...", flush=True)
with ThreadPoolExecutor(max_workers=5) as ex:
    for f in as_completed({ex.submit(run, c): c["tag"] for c in cuts}):
        t, s = f.result(); print("  ", t, s, flush=True)
tiles = []
for c in cuts:
    vs = sorted(out_dir.glob(f"{c['tag']}_v*.png"))
    if vs:
        tiles.append(vs[-1]); c["still"]["path"] = str(vs[-1].relative_to(ROOT)); c["still"]["hash"] = file_hash(vs[-1])
save_manifest(m)
sheet = build_contact_sheet(tiles, mv_dir(SLUG) / "storyboard_board_B.png")
print(f">>> B board: {sheet} ({len(tiles)}/{len(cuts)} cuts)", flush=True)
