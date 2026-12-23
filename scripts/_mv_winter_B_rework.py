#!/usr/bin/env python3
"""Concept B rework (PD 2026-12-22): Last Christmas structure — Leo = the lost protagonist
(baby kitten, Kate role), RYANI appears and SAVES his life (Tom role). They walk together +
sing at the elf shop. Song must evoke the actual 'Last Christmas' (Wham): librosa analysis =
~108 BPM mid-tempo, warm 80s synthpop, sleigh bells/glockenspiel, bittersweet major-key hook.
Rewrite concept+lyrics, regenerate the song in that DNA. Reused: mv_songwriter, gen_song.
"""
import sys, json, subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.mv_songwriter import write_lyrics
from scripts.gen_song import generate_song

MV = ROOT / "data/tmp/mv"
B = json.loads((MV / "winter_concept_B.json").read_text())
B["title"] = "작년 크리스마스"
B["theme"] = "Last Christmas — 길 잃은 아기 고양이 레오를 랴니가 구원한 겨울"
B["logline"] = ("작년 크리스마스, 런던 같은 festive 거리에서 길 잃고 떨던 아기 고양이 레오. 그때 랴니가 "
    "나타나 함께 걷고 엘프 숍에서 노래하며 레오의 삶을 구원했다. '작년 크리스마스, 네가 내 마음을 구했어.'")
B["genre_lane"] = "ballad_rf"
B["vocal_mood"] = "cute_male"
B["music_genre"] = ("warm nostalgic 1980s SYNTHPOP CHRISTMAS ballad in the spirit of Wham! 'Last Christmas' "
    "— MID-TEMPO ~108 BPM steady 4/4 groove, lush warm analog synth pads, a bright sleigh-bell and "
    "glockenspiel motif, gentle gated-reverb drums, a wistful BITTERSWEET major-key melody with a "
    "memorable DESCENDING vocal hook, cozy and nostalgic. Young-adult male lead vocal (Leo, warm, earnest, "
    "a little wistful), soft female harmony (Ryani) in the chorus. Catchy singalong refrain.")
B["story_beats"] = [
    "작년 크리스마스, festive 런던 거리(빨간 우체통·오너먼트 숍·가로등)에서 길 잃고 떠는 아기 고양이 레오 — 혼자, 추위, 그리움",
    "그때 랴니가 나타난다 — 레오에게 다가와 곁을 내준다(구원의 등장, Tom)",
    "둘이 크리스마스 마켓을 함께 걷는다 — 레오가 조금씩 웃고 살아난다",
    "엘프 숍 앞/안에서 둘이 함께 노래한다 — 반짝이는 오너먼트, 따뜻한 빛",
    "[킬포] '작년 크리스마스, 네가 내 마음을 구했어' — 레오가 랴니를 올려다보며, 구원받은 눈빛",
    "올해, 자란 레오와 랴니가 가족으로 — 작년의 그 거리를 함께 다시 걸으며 따뜻하게",
]
B["onomatopoeia_hooks"] = ["또각또각", "딸랑딸랑", "사부작", "반짝"]
B["killpoint"] = "'작년 크리스마스, 네가 내 마음을 구했어' — 길 잃은 아기 레오를 랴니가 구원한 순간"
B["referenced_material"] = "레오 구조 2025-11-15(작년 이맘때=아기) · Wham 'Last Christmas' 곡 DNA(108BPM 80s 신스팝) · 영화 Last Christmas 런던 festive 룩 · Tom이 Kate를 구원하는 구조"
B["why_mv"] = "Last Christmas의 '구원' 구조를 레오 구조 서사에 포갬 — 랴니가 레오를 살린 그 겨울, 비언어 연기로 울림"
(MV / "winter_concept_B.json").write_text(json.dumps(B, ensure_ascii=False, indent=2), encoding="utf-8")

print("=== B rework: write_lyrics (Last Christmas DNA) ===", flush=True)
data = write_lyrics(B)
(MV / "winter_lyrics_B.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"[title] {data.get('title')}\n[structure] {data.get('structure_notes')}", flush=True)
print(f"\n--- LYRICS ---\n{data.get('lyrics')}", flush=True)
for s in data.get("suno_styles", []):
    print(f"\n[{s.get('label')}] {s.get('style')[:140]}", flush=True)

# regenerate the song in Last-Christmas DNA (both styles, 2 takes each)
print("\n=== generating new B songs (Last Christmas DNA) ===", flush=True)
SONGS = MV / "songs"
def run(i, style, label):
    try:
        p = generate_song(out_mp3=SONGS / f"winter_Bnew_{i}.mp3", lyrics=data["lyrics"],
                          style=style, title="작년 크리스마스", all_clips=True)
        return (i, label, [str(x) for x in p])
    except Exception as e:
        return (i, f"FAIL {e}", [])
res = []
with ThreadPoolExecutor(max_workers=2) as ex:
    for f in as_completed({ex.submit(run, i+1, s["style"], s["label"]): i for i, s in enumerate(data["suno_styles"][:2])}):
        res.append(f.result())
for i, label, ps in sorted(res):
    for p in ps:
        dur = subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",p],capture_output=True,text=True).stdout.strip()
        print(f"  winter_Bnew_{i}: {Path(p).name} {dur}s  ({label})", flush=True)
