#!/usr/bin/env python3
"""Stage: Director storyboards for the two winter concepts, via the existing
agents.mv_director.direct_cuts — inject homage (taste floor: palette/signature
shots) + edit_template (cut cadence) from the already-analyzed references.

Reused, not reinvented: mv_ref_director.build_homage_doc / build_edit_template,
mv_director.direct_cuts.
"""
import sys, json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agents.mv_ref_director import build_homage_doc, build_edit_template
from agents.mv_director import direct_cuts

MV = ROOT / "data/tmp/mv"


def _analysis(slug: str) -> dict:
    return json.loads((MV / slug / "ref" / "shots.json").read_text())


def _homage(slug: str, label: str, palette: str) -> dict:
    return build_homage_doc(_analysis(slug), ref_label=label, palette_override=palette)


# concept_key -> (primary_slug/label/palette, supplementary..., rf_weight, music_genre, n_cuts)
PLAN = {
    "A": {
        "primary": ("winterqueen_puss2", "Puss in Boots: Last Wish",
                    "warm amber hero light + bold shadows (레오 장화고양이 스웨거)"),
        "supp": [("winterqueen_icy", "aespa Winter Falls (icy sparkle)",
                  "icy blue/white crystalline + sparkle (겨울왕국 차가운 눈·얼음)")],
        "rf_weight": "balanced", "music_genre": "pop", "n_cuts": 22,
    },
    "B": {
        "primary": ("lastxmas_film", "Last Christmas (2019) film",
                    "London winter: cool teal streets + warm fairy-light gold (비터스위→따뜻 반전)"),
        "supp": [("lastxmas_wham", "Wham! Last Christmas (chalet, cross-fades)",
                  "snow chalet daylight + cozy warm interior; outdoor→indoor dissolves")],
        "rf_weight": "rf_heavy", "music_genre": "ballad", "n_cuts": 20,
    },
}

for key, p in PLAN.items():
    concept = json.loads((MV / f"winter_concept_{key}.json").read_text())
    lyrics = json.loads((MV / f"winter_lyrics_{key}.json").read_text())

    pslug, plabel, ppal = p["primary"]
    homages = [_homage(pslug, plabel, ppal)["doc"]]
    for sslug, slabel, spal in p["supp"]:
        homages.append(_homage(sslug, slabel, spal)["doc"])
    homage = "\n\n".join(homages)

    edit_tpl = build_edit_template(_analysis(pslug), main_ref=plabel,
                                   supplementary=[{"main_ref": s[1]} for s in p["supp"]])

    print(f"\n{'='*72}\nCONCEPT {key}: {concept['title']} — rf_weight={p['rf_weight']} genre={p['music_genre']}\n{'='*72}", flush=True)
    cuts, art, scenes = direct_cuts(concept, lyrics, rf_weight=p["rf_weight"],
                                    music_genre=p["music_genre"], n_cuts=p["n_cuts"],
                                    homage=homage, edit_template=edit_tpl)

    out = {"concept_key": key, "title": concept["title"], "art_direction": art,
           "scenes": scenes, "cuts": cuts,
           "refs": {"primary": plabel, "supplementary": [s[1] for s in p["supp"]]}}
    (MV / f"winter_storyboard_{key}.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n[ART DIRECTION]\n{json.dumps(art, ensure_ascii=False, indent=2)}", flush=True)
    print(f"\n[SCENES] {len(scenes)}", flush=True)
    for s in scenes:
        print(f"  [scene {s.get('scene_id')}] {s.get('setting')}", flush=True)
    print(f"\n[CUTS] {len(cuts)}", flush=True)
    for c in cuts:
        kp = " ★KILLPOINT" if c.get("is_killpoint") else ""
        print(f"\n[{c.get('tag')}] {c.get('cut_type','av').upper()} / {c.get('shot_size')} / "
              f"{c.get('camera_move')} / subj={c.get('subject')}{kp}", flush=True)
        print(f"    lyric : {c.get('lyric')}", flush=True)
        print(f"    action: {c.get('action')}", flush=True)
        if c.get("cut_type") == "rf":
            print(f"    clip? : {c.get('clip_query')}", flush=True)
        else:
            print(f"    still : {c.get('still_prompt')}", flush=True)
            print(f"    motion: {c.get('motion_prompt')}", flush=True)

print(f"\n\n>>> saved storyboards to {MV}/winter_storyboard_[AB].json", flush=True)
