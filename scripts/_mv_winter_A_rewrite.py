#!/usr/bin/env python3
"""Concept A lyric REWRITE (PD 2026-12-21): '눈사람 만들래 / build a snowman' is too
directly copied from Frozen — drop it. New hook in the vein of '같이 눈 위를 걸을래?' /
'추워도 즐겁고 따뜻해' (this also captures the thaw more elegantly: cold outside, warm
with you). And make it HOOK-FORWARD like 'Last Christmas' — one strong, repeated,
singable chorus hook with a melodic lift. Reused: mv_songwriter.write_lyrics.
"""
import sys, json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_songwriter import write_lyrics

MV = ROOT / "data/tmp/mv"
A = json.loads((MV / "winter_concept_A.json").read_text())

A["title"] = "눈 위를 걸을래?"
A["logline"] = (
    "도도한 장화신은 고양이 레오(엘사·frozen heart)는 '난 안 나가' 쿨한 척하지만, "
    "'추워도 너랑이면 따뜻해, 같이 눈 위를 걸을래?' 하며 포기 않는 랴니(안나)의 온기에 "
    "결국 눈밭으로 발을 내딛는다 — 추워도 함께라 따뜻한, 마음이 녹는 겨울.")
# Hook direction injected where the songwriter reads most strongly (music_genre is
# echoed verbatim into both style prompts AND it honors theme/logline for the lyric).
A["music_genre"] = (
    "밝고 통통한 겨울 캐롤팝 — 종소리/글로켄슈필·반짝 벨, 미드업템포, 남녀 듀엣. "
    "여성(랴니/안나)=청아·발랄 cute, 남성(레오/엘사)=따뜻하고 살짝 도도한 테너, 콜앤리스폰스. "
    "★후렴 훅을 'Last Christmas'처럼 **강하고 단순하게** — 한 번 들으면 바로 따라지는 짧은 반복 "
    "훅 + 벌스→후렴 멜로디 리프트. 후렴 핵심 문구는 **'추워도 따뜻해'**(메인 반복 훅)와 "
    "**'같이 눈 위를 걸을래?'**(초대 리프트)를 축으로. 과한 쎈 일렉 금지(채널 톤=밝고 따뜻).")
A["story_beats"] = [
    "함박눈 내리는 창밖, 랴니(안나)가 콩콩 뛰며 '같이 나가자!' — 담요 속 레오는 '난 됐어' 도도하게(추위 싫음, 쿨한 척)",
    "랴니 혼자 눈밭에서 폴짝폴짝·뽀드득 눈을 밟으며 신남(진짜 눈 좋아함), 창가의 레오가 몰래 지켜봄",
    "레오의 꽁꽁 언 마음 — 부츠·망토 두르고 왕처럼 도도(얼음 반짝 AV 스펙터클, 장화고양이 히어로샷)",
    "랴니가 '추워도 너랑이면 따뜻해, 같이 눈 위를 걸을래?' 하며 포기 않고 손 내밂(초대, 눈사람 만들자 아님)",
    "[킬포] 레오가 결국 부츠 신고 눈밭에 발 내딛음 — 추위에 발 쭈뼛 들다 랴니 보고 사르르 마음 녹아 폴짝",
    "둘이 나란히 뽀득뽀득 눈 위를 걷고 뒹굴, 따뜻한 집 불빛·오로라 배경 — 추워도 함께라 따뜻",
]
A["onomatopoeia_hooks"] = ["콩콩", "폴짝", "뽀드득", "쭈뼛", "사르르", "반짝"]
A["killpoint"] = "레오가 눈밭에 첫발을 내딛고 꽁꽁 언 마음이 사르르 녹는 순간(장화고양이 큰 눈)"
A["why_mv"] = ("도도 고양이 vs 끈질긴 강아지 + '추워도 함께라 따뜻하다'는 thaw를 겨울왕국을 "
               "직접 베끼지 않고 우리식 훅으로 — 강한 반복 후렴으로 끝까지 따라 부르게")

(MV / "winter_concept_A.json").write_text(json.dumps(A, ensure_ascii=False, indent=2), encoding="utf-8")

print(f"{'='*70}\nCONCEPT A rewrite: {A['title']}\n{'='*70}", flush=True)
data = write_lyrics(A)
(MV / "winter_lyrics_A.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\n[title] {data.get('title')}\n[structure] {data.get('structure_notes')}", flush=True)
print(f"\n--- LYRICS ---\n{data.get('lyrics')}", flush=True)
print("\n--- SUNO STYLES (2안) ---", flush=True)
for s in data.get("suno_styles", []):
    print(f"  [{s.get('label')}] {s.get('style')}\n     intro: {s.get('intro_desc')}", flush=True)
