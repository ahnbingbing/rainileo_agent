#!/usr/bin/env python3
"""Concept B new storyboard (PD 2026-12-22): a fun street-cat romance-musical.
Leo = a working-class STREET CAT (plumber-ish) living with his stray-cat crew → bumps into
RYANI on the street, falls in love → loiters at the FLOWER SHOP where she works → he & the
street cats stage a CHARITY CONCERT for the homeless → on stage he CONFESSES to Ryani ("네가
날 구했어") → she joins him on stage, they sing (gospel choir) → FLOWER-PETAL/confetti finale.
Song = Bhook_2 (Hail Holy Queen gospel, soaring intro + killer hook + climactic high note).
Reuses mv_director + the corrected pair/anatomy pipeline. av_heavy (staged/imagined).
"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_producer import load_manifest, save_manifest, mv_dir
from agents.mv_ref_director import build_homage_doc, build_edit_template
from agents.mv_director import direct_cuts

MV = ROOT / "data/tmp/mv"
B = json.loads((MV / "winter_concept_B.json").read_text())
B["title"] = "네가 날 구했어"
B["theme"] = "길 위의 고양이 레오가 꽃가게 랴니를 만나 사랑에 빠지고, 길냥이들과 자선 공연 무대에서 고백하는 겨울"
B["logline"] = ("작년 크리스마스, 길 위의 working-class 고양이 레오는 길냥이 친구들과 살다 꽃가게에서 일하는 "
    "랴니와 길에서 부딪혀 사랑에 빠진다. 레오와 길냥이들이 homeless를 위한 자선 공연을 열고, 무대에서 레오가 "
    "랴니를 불러 '네가 날 구했어' 고백하자 랴니가 무대로 올라와 함께 노래한다 — 꽃가루 날리는 가스펠 피날레.")
B["genre_lane"] = "ballad_rf"; B["rf_weight"] = "av_heavy"; B["vocal_mood"] = "cute_male"
B["music_genre"] = ("GOSPEL, Sister Act 'Hail Holy Queen' — soaring high solo intro → up-tempo joyful gospel "
    "(organ, backbeat drums, hand-claps, choir call-and-response '구했어!'), killer hook '네가 날 구했어', "
    "climactic high note. Lead = young male (초기 이찬혁 결), full stray-cat choir on the chorus.")
B["story_beats"] = [
    "길 위의 고양이 레오 — 멜빵·공구벨트 찬 배관공처럼 런던 뒷골목에서 일하며 사는 working-class 삶, 길냥이 친구들과 북적북적",
    "어느 눈 오는 날 레오가 모퉁이에서 랴니와 쿵 부딪힌다 — 꽃다발이 흩날리고, 눈이 딱 마주쳐 첫눈에 반함(meet-cute)",
    "랴니는 festive 꽃가게에서 일한다 — 레오가 꽃가게 유리창 앞을 수줍게 서성이며 훔쳐본다(쑥스러운 짝사랑)",
    "레오와 길냥이 친구들이 거리에 작은 무대를 세운다 — homeless·노숙자들을 위한 자선 공연 준비, 포스터·전구·온기",
    "공연 시작 — 레오가 솔로로 고음을 소아링하며 등장, 길냥이들이 가스펠 합창으로 받는다(좌우 스웨이)",
    "[킬포] 레오가 무대에서 랴니를 부른다 → 꽃 한 송이 내밀며 고백 '네가 날 구했어' — 관객 길냥이·노숙자들 환호",
    "랴니가 무대로 올라가 레오와 손 맞잡고 함께 노래 — 길냥이 합창단과 다 같이, 핸드클랩",
    "피날레 — 클라이맥스 고음, 무대 위로 꽃가루·꽃잎이 흩날리고 모두 환호하는 공연 피날레",
]
B["onomatopoeia_hooks"] = ["쿵", "딸랑", "짝짝", "팔랑팔랑"]
B["killpoint"] = "레오가 무대에서 랴니에게 꽃 내밀며 '네가 날 구했어' 고백 → 랴니가 무대로 올라오는 순간"
B["referenced_material"] = "레오=구조된 길냥이(2025-11-15) · Sister Act 'Hail Holy Queen' 가스펠 · Last Christmas 런던 festive 룩 · 길냥이 공동체·자선·고백 공연"
B["why_mv"] = "길냥이 공동체·자선·사랑·무대 고백의 따뜻한 가스펠 뮤지컬 — A(눈마을 Puss 모험)와 완전히 다른 결, 환희의 피날레로 끝까지"
(MV / "winter_concept_B.json").write_text(json.dumps(B, ensure_ascii=False, indent=2), encoding="utf-8")

# lyric_lines (Bhook lyrics, subject-tagged) for cut↔beat mapping
LINES = [
    ("오———— 작년 그 겨울밤에", "leo"), ("길 잃은 작은 고양이, 붉은 우체통 아래 홀로", "leo"),
    ("차가운 눈 속에 떨고 있었죠", "leo"), ("딸랑— 네 종소리가 다가와", "ryani"),
    ("네가 날 구했어! (구했어!)", "both"), ("작년 크리스마스, 네가 날 구했어! (구했어!)", "both"),
    ("얼어붙은 내 겨울을 네가 다 녹였어", "leo"), ("랄라라— 다 함께 노래해!", "both"),
    ("이젠 혼자가 아냐, 길 위의 우리 모두", "both"), ("한 목소리로 외쳐", "both"),
    ("네가 날 구했어! (구했어!)", "both"), ("작년 크리스마스, 네가 날 구했어! (구했어!)", "both"),
    ("오———— 네가 날 구했어————!", "leo"),
]
lyrics_data = {"title": B["title"], "lyric_lines": [{"text": t, "subject": s, "onomatopoeia": ""} for t, s in LINES],
               "lyrics": json.loads((MV / "winter_lyrics_B.json").read_text()).get("lyrics", "")}

def _anal(slug): return json.loads((MV / slug / "ref" / "shots.json").read_text())
homage = "\n\n".join([
    build_homage_doc(_anal("lastxmas_film"), ref_label="Last Christmas (2019) film",
                     palette_override="warm festive LONDON christmas market — red/gold/green decorations, warm street lamps (NOT teal)")["doc"],
])
edit_tpl = build_edit_template(_anal("lastxmas_film"), main_ref="Last Christmas (2019) film")

cuts, art, scenes = direct_cuts(B, lyrics_data, rf_weight="av_heavy", music_genre="pop",
                                n_cuts=22, homage=homage, edit_template=edit_tpl)
out = {"concept_key": "B2", "title": B["title"], "art_direction": art, "scenes": scenes, "cuts": cuts}
(MV / "winter_storyboard_B.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"B storyboard regenerated: {len(cuts)} cuts, {len(scenes)} scenes")
print("ART:", (art or "")[:200])
for s in scenes: print("  [scene]", s.get("setting", "")[:70])
for c in cuts:
    kp = " ★KP" if c.get("is_killpoint") else ""
    print(f"  [{c.get('tag')}] {c.get('cut_type','av').upper()}/{c.get('shot_size')}{kp}: {(c.get('action') or '')[:52]}")
