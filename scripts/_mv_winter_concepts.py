#!/usr/bin/env python3
"""Author the TWO winter MV concepts (PD 2026-12-21) and run the existing
songwriter (agents.mv_songwriter.write_lyrics) on each. Each concept yields
lyrics + 2 Suno style variants = 2 concepts × 2 = 4 songs (PD's ask).

Concept A — 겨울왕국 × 장화신은 고양이 (레오=엘사/frozen-heart, 랴니=안나/thaw)
Concept B — Last Christmas (레오 구조 1주년 '작년 이맘때', 2019 영화 오마쥬)

Grounded in character facts (레오 구조 2025-11-15 / 랴니 눈 좋아함·무꼬리 /
레오 추위 기피 / 종 혼동 금지). Reused, not reinvented.
"""
import sys, json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agents.mv_songwriter import write_lyrics

CONCEPT_A = {
    "title": "같이 눈사람 만들래?",
    "theme": "겨울왕국×장화신은 고양이 — 꽁꽁 언 마음이 녹는 첫눈 놀이",
    "logline": ("도도한 장화신은 고양이 레오(엘사·frozen heart)는 '난 안 나가' 쿨한 척하지만, "
                "포기 안 하고 '같이 눈사람 만들자!' 조르는 랴니(안나)의 온기에 결국 눈밭으로 "
                "발을 내딛는다 — 사랑이 언 마음을 녹인다."),
    "origin": "concept_shot",          # Leo의 부츠·망토·얼음 스펙터클 = AV / 랴니 눈놀이 = RF
    "rf_weight": "balanced",
    "genre_lane": "dance_av",          # 밝고 통통 업템포
    "music_genre": ("밝고 통통한 겨울 캐롤팝 — 종소리/글로켄슈필·반짝이는 벨, 미드업템포, "
                    "따라부르기 쉬운 남녀 듀엣 훅. 여성 보컬(랴니/안나)=청아·발랄 cute, "
                    "남성 보컬(레오/엘사)=따뜻하고 살짝 도도한 테너. 두 보컬 주고받기(콜앤리스폰스). "
                    "과한 쎈 일렉 금지(채널 톤=밝고 따뜻)."),
    "vocal_mood": "cute_female",       # 듀엣이지만 랴니/안나 리드 — 남성 버킷은 music_genre로 합성
    "story_beats": [
        "함박눈 내리는 창밖, 랴니(안나)가 콩콩 뛰며 '같이 나가자!' — 담요 속 레오는 '난 됐어' 도도하게(추위 싫음, 쿨한 척)",
        "랴니 혼자 눈밭에서 폴짝폴짝·눈 파고 뒹굴(진짜 눈 좋아함), 창가의 레오가 몰래 지켜봄",
        "레오의 꽁꽁 언 마음 — 부츠·망토 두르고 왕처럼 도도(얼음 반짝 AV 스펙터클, 장화고양이 히어로샷)",
        "랴니가 자꾸 문 두드리며 '나와서 같이 눈사람!' 포기 안 함",
        "[킬포] 레오가 결국 부츠 신고 눈밭에 발 내딛음 — 추위에 발 쭈뼛 들다 랴니 보고 사르르 마음 녹아 폴짝",
        "둘이 눈밭에서 나란히 뒹굴고 눈사람 완성, 따뜻한 집 불빛 배경",
    ],
    "onomatopoeia_hooks": ["콩콩", "폴짝", "쭈뼛", "사르르", "뽀드득", "반짝"],
    "killpoint": "레오가 눈밭에 발을 내딛고 꽁꽁 언 마음이 사르르 녹는 순간(장화고양이 큰 눈)",
    "referenced_material": "랴니=눈/얼음 좋아하는 물·눈 매니아(캐릭터 팩트) · 레오(고양이)=추위 기피 · 겨울왕국 'Do you want to build a snowman'/thaw + 장화신은 고양이 스웨거",
    "why_mv": "도도 고양이 vs 끈질긴 강아지의 진짜 성격 대비 + '사랑이 언 마음을 녹인다'는 겨울왕국 핵심 메시지를 날조 없이 — 피날레 한 방(발 내딛는 thaw)으로 끝까지 보게 함",
}

CONCEPT_B = {
    "title": "작년 이맘때",
    "theme": "Last Christmas(2019 영화) — 레오 구조 1주년, 작년 혼자였던 겨울에서 올해 가족의 겨울로",
    "logline": ("작년 이맘때(2025-11-15 구조 전) 쓸쓸한 도시 겨울에 혼자 추위에 떨던 길고양이 레오가, "
                "올해는 랴니와 가족의 따뜻한 집에서 첫 크리스마스를 맞는다 — '작년 난 혼자였는데, "
                "올핸 네 곁에.' 사랑이 준 집, 레오가 준 마음."),
    "origin": "real_story",            # 실제 구조 서사 = RF 중심
    "rf_weight": "rf_heavy",
    "genre_lane": "ballad_rf",         # 비터스위트→따뜻, 정서적
    "music_genre": ("비터스위트 겨울 신스팝(왬 'Last Christmas' 결) — 미드템포, 종소리·따뜻한 신스 패드·"
                    "부드러운 드럼, 후반부에 밝게 리프트(비터스위트→따뜻 반전). 가볍게 흥얼거려지는 "
                    "겨울 훅. 남성 리드(레오 1인칭, 어리고 따뜻한 톤) + 여성(랴니/누나) 하모니. "
                    "과한 시네마틱 스트링보다 담백·따뜻."),
    "vocal_mood": "cute_male",         # 레오 1인칭(어린 수컷) 리드
    "story_beats": [
        "[작년/과거] 쓸쓸한 도시 겨울, 구조 전 레오 혼자 추위에 — 차가운 거리, 창밖 크리스마스 조명만 바라봄(런던 겨울 룩)",
        "구조의 순간 — 따뜻한 손과 담요, 집으로(영화의 구원 비트)",
        "[올해/현재] 페어리라이트 아래 랴니와 꼭 붙어 골골골, 가족과 따뜻한 집",
        "'작년 난 혼자였는데 / 올핸 네 곁에' — 과거(차가운 틸) vs 현재(따뜻한 골드) 교차편집",
        "[킬포] '내 마음을 줄게' — 레오가 랴니/가족에게 기대어 눈 감는, 사랑이 준 집(영화 'I gave you my heart'를 입양=마음을 줌으로 각색)",
        "창밖엔 눈, 안엔 따뜻한 조명 — 올 크리스마스는 혼자가 아니야",
    ],
    "onomatopoeia_hooks": ["사부작", "골골골", "토닥토닥", "포근", "반짝"],
    "killpoint": "'내 마음을 줄게' — 레오가 랴니/가족 품에 기대 눈 감는 순간(작년 혼자였던 겨울과 교차)",
    "referenced_material": "레오 실제 구조일 2025-11-15('작년 이맘때') · Last Christmas(2019) 영화 런던 겨울 룩+ 'I gave you my heart' 반전 · 랴니=의젓한 누나",
    "why_mv": "'작년 이맘때'라는 진짜 1주년 + Last Christmas의 보편적 울림(작년의 외로움→올해의 온기)이 실제 구조 서사와 글자 그대로 포개짐 — 비터스위트 반전으로 끝까지 봄",
}

OUT = ROOT / "data/tmp/mv"
OUT.mkdir(parents=True, exist_ok=True)

for key, concept in (("A", CONCEPT_A), ("B", CONCEPT_B)):
    print(f"\n{'='*70}\nCONCEPT {key}: {concept['title']} — {concept['theme']}\n{'='*70}", flush=True)
    data = write_lyrics(concept)
    (OUT / f"winter_concept_{key}.json").write_text(
        json.dumps(concept, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / f"winter_lyrics_{key}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[title] {data.get('title')}", flush=True)
    print(f"[structure] {data.get('structure_notes')}", flush=True)
    print(f"\n--- LYRICS ---\n{data.get('lyrics')}", flush=True)
    print("\n--- SUNO STYLES (2안) ---", flush=True)
    for s in data.get("suno_styles", []):
        print(f"  [{s.get('label')}] {s.get('style')}\n     intro: {s.get('intro_desc')}", flush=True)

print(f"\n\n>>> saved concept/lyrics JSON to {OUT}/winter_*", flush=True)
