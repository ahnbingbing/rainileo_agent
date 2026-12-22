#!/usr/bin/env python3
"""Generate the 4 winter songs via Suno (PD 2026-12-21 approved): 2 concepts ×
2 style variants = A1/A2/B1/B2. Reused: scripts.gen_song.generate_song.
Runs the 4 in parallel threads (each submits + polls). all_clips=True so PD can
pick the better Suno take of each style.
"""
import sys, json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.gen_song import generate_song

MV = ROOT / "data/tmp/mv"
SONGS = MV / "songs"
SONGS.mkdir(parents=True, exist_ok=True)

JOBS = []  # (variant, concept_key, style_idx)
for key in ("A", "B"):
    lyrics_data = json.loads((MV / f"winter_lyrics_{key}.json").read_text())
    lyrics = lyrics_data.get("lyrics", "")
    title = lyrics_data.get("title", f"winter_{key}")
    styles = lyrics_data.get("suno_styles", [])
    for idx, s in enumerate(styles[:2], start=1):
        JOBS.append({
            "variant": f"{key}{idx}",
            "title": f"{title} ({key}{idx})",
            "lyrics": lyrics,
            "style": s.get("style", ""),
            "label": s.get("label", ""),
            "out": SONGS / f"winter_{key}{idx}.mp3",
        })


def _run(job):
    try:
        paths = generate_song(out_mp3=job["out"], lyrics=job["lyrics"],
                              style=job["style"], title=job["title"], all_clips=True)
        return (job["variant"], "OK", [str(p) for p in paths], job["label"])
    except Exception as e:  # noqa: BLE001
        return (job["variant"], f"FAIL: {e}", [], job["label"])


print(f"Generating {len(JOBS)} songs in parallel: {[j['variant'] for j in JOBS]}", flush=True)
results = []
with ThreadPoolExecutor(max_workers=4) as ex:
    futs = {ex.submit(_run, j): j["variant"] for j in JOBS}
    for f in as_completed(futs):
        r = f.result()
        results.append(r)
        print(f"  [{r[0]}] {r[1]}  {r[2]}  ({r[3]})", flush=True)

print("\n=== SUMMARY ===", flush=True)
for variant, status, paths, label in sorted(results):
    print(f"  {variant}: {status}  — {label}", flush=True)
    for p in paths:
        print(f"       {p}", flush=True)
(MV / "winter_songs_result.json").write_text(
    json.dumps([{"variant": v, "status": s, "paths": p, "label": l} for v, s, p, l in results],
               ensure_ascii=False, indent=2), encoding="utf-8")
