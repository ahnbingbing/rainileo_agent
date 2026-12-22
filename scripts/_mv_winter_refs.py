#!/usr/bin/env python3
"""One-off: fetch + frame-level analyze the winter MV references for the two
겨울왕국/Last Christmas concepts, via the existing mv_ref_director pipeline
(yt-dlp ≤480p → Gemini shot-by-shot → homage doc). Cache-aware. Writes a
combined report to data/tmp/mv/winter_refs_report.md for CLI synthesis.

Reused (not reinvented): agents.mv_ref_director.fetch_and_analyze.
"""
import sys, traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agents.mv_ref_director import fetch_and_analyze

# slug, human label, ytsearch query, palette intent for OUR concept
REFS = [
    ("winterqueen_frozen", "Frozen — Let It Go (Disney)",
     "Disney Frozen Let It Go official sequence",
     "icy blue/white + warm candle accents (우리 컨셉: 눈·얼음 + 따뜻한 집 대비)"),
    ("winterqueen_puss", "Puss in Boots: The Last Wish (hero/swagger)",
     "Puss in Boots The Last Wish official trailer",
     "warm amber hero light + bold shadows (레오 장화신은고양이 스웨거)"),
    ("lastxmas_film", "Last Christmas (2019) film trailer",
     "Last Christmas 2019 movie official trailer",
     "London winter: cool teal streets + warm fairy-light gold (비터스위→따뜻 반전)"),
    ("lastxmas_wham", "Wham! — Last Christmas (original MV)",
     "Wham Last Christmas official video remastered",
     "snow chalet daylight + cozy warm interior (원곡 비터스위트)"),
]

report = ["# Winter MV reference analysis — frame-level (mv_ref_director)\n"]
for slug, label, query, palette in REFS:
    print(f"\n==== {label} ({slug}) ====", flush=True)
    try:
        doc = fetch_and_analyze(slug=slug, concept={"title": label, "theme": label},
                                query=query, palette_override=palette)
        block = doc.get("doc", "")
        print(block, flush=True)
        report.append(f"## {label}\n- slug: `{slug}` · query: `{query}`\n- shots_n: "
                      f"{doc.get('shots_n')} · median_shot_s: {doc.get('median_shot_s')}\n\n"
                      f"```\n{block}\n```\n")
    except Exception as e:
        print(f"!! FAILED {slug}: {e}", flush=True)
        traceback.print_exc()
        report.append(f"## {label}\n- slug: `{slug}` — FAILED: {e}\n")

out = ROOT / "data/tmp/mv/winter_refs_report.md"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text("\n".join(report), encoding="utf-8")
print(f"\n\n>>> report written: {out}", flush=True)
