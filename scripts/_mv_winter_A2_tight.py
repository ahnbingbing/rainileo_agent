#!/usr/bin/env python3
"""Regenerate a TIGHT ~55s A2 (PD 2026-12-22 '곡을 바꾸자'): the 93s take had 3× chorus
repeats → Gemini karaoke align broke every run (the '곡 분석 이상'). Same A2 동화풍 캐롤팝
style, trimmed lyrics (one chorus repeat removed, short outro), style forced concise so it
aligns cleanly single-shot and the MV is punchier. Reused: scripts.gen_song.generate_song.
"""
import sys, json, subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.gen_song import generate_song

MV = ROOT / "data/tmp/mv"; SONGS = MV / "songs"
d = json.loads((MV / "winter_lyrics_A.json").read_text())
style = d["suno_styles"][1]["style"]  # A2 동화풍 말랑 캐롤팝
TIGHT = (style + " ★CONCISE ~55 seconds total, vocals continuous throughout, NO long intro/outro, NO "
         "instrumental break, do NOT extend past ~60s; one verse + chorus + short verse2 + chorus + brief outro.")
LYR = """[Intro]
창문 너머 반짝이는 하얀 겨울밤
[Verse]
(랴니) 콩콩 뛰며 말해 나가자 바깥으로
(레오) 담요 속에 쏙, 난 됐어, 춥잖아
(랴니) 눈 위의 발자국, 폴짝 뽀드득 소리
(레오) 살짝 창가에서 너를 몰래 또 봐
[Chorus]
(랴니) 추워도 따뜻해, 같이 눈 위를 걸을래? (레오) 쭈뼛거리다 네 손 잡으니
(둘이) 추워도 따뜻해, 사르르 녹는 밤
같이 눈 위를, 반짝 콩콩, 폴짝 걸을래~
[Verse2]
(레오) 두꺼운 장화 신고 세상 도도하게
(랴니) 불러줄게, 너여야 해, 나랑
[Chorus]
(둘이) 추워도 따뜻해, 같이 눈 위를 걸을래?
같이 눈 위를, 반짝 콩콩, 폴짝 걸을래~
[Outro]
추워도~ 따뜻해, 오늘 밤, 우리 둘"""

def run(i):
    try:
        p = generate_song(out_mp3=SONGS / f"winter_A2tight_{i}.mp3", lyrics=LYR, style=TIGHT,
                          title="추워도 따뜻해 (tight)", all_clips=True)
        return (i, "OK", [str(x) for x in p])
    except Exception as e:  # noqa: BLE001
        return (i, f"FAIL {e}", [])

print("generating 2 tight A2 takes (all_clips)...", flush=True)
res = []
with ThreadPoolExecutor(max_workers=2) as ex:
    for f in as_completed({ex.submit(run, i): i for i in (1, 2)}):
        res.append(f.result()); print(" ", f.result()[:2], flush=True)
print("=== tight A2 takes (durations) ===", flush=True)
for i, s, ps in sorted(res):
    for p in ps:
        dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                              "-of", "csv=p=0", p], capture_output=True, text=True).stdout.strip()
        print(f"  {Path(p).name}: {dur}s", flush=True)
