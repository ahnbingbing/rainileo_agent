#!/usr/bin/env python3
"""Ground the VOCAL_BUCKETS casting rubric in REAL artist vocals (PD 2026-12-22, recurring):
  cute_female = 이수현(AKMU) / sultry_female = 화사 / cute_male = 초기 이찬혁(다이노소스/AKMU) /
  mature_male = 요즘 이찬혁.
Analyze actual vocals (yt-dlp -x → librosa register/brightness/energy) instead of guessing from
reputation ([[reference_analysis_must_be_actual_media]]). Prints a feature table to synthesize the
Suno-safe timbre descriptors (artist NAMES never go to Suno — only the derived descriptor).
"""
import sys, subprocess, ssl
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import librosa

WORK = ROOT / "data/tmp/voc_cast"; WORK.mkdir(parents=True, exist_ok=True)
# bucket, query (solo/lead vocal track)
TARGETS = [
    ("cute_female (이수현)", "악동뮤지션 이수현 낙하 live"),
    ("sultry_female (화사)", "화사 마리아 Hwasa Maria"),
    ("cute_male (초기 이찬혁)", "악동뮤지션 다이노소어 AKMU"),
    ("mature_male (요즘 이찬혁)", "이찬혁 집에 Chanhyuk home"),
]

def dl(q, out):
    if out.exists():
        return out
    try:
        subprocess.run(["yt-dlp", "-x", "--audio-format", "mp3", "--audio-quality", "5",
                        "--no-playlist", "-o", str(out.with_suffix(".%(ext)s")),
                        f"ytsearch1:{q}"], check=True, capture_output=True, timeout=180)
        return out if out.exists() else None
    except Exception as e:
        print("   dl fail", str(e)[:80]); return None

def analyze(mp3):
    y, sr = librosa.load(str(mp3), sr=22050, offset=20, duration=40)  # mid section = vocal-heavy
    f0 = librosa.yin(y, fmin=80, fmax=1000, sr=sr)
    f0 = f0[np.isfinite(f0)]
    med_f0 = float(np.median(f0)) if len(f0) else 0.0
    cent = float(np.mean(librosa.feature.spectral_centroid(y=y, sr=sr)))
    rms = float(np.mean(librosa.feature.rms(y=y)))
    rolloff = float(np.mean(librosa.feature.spectral_rolloff(y=y, sr=sr)))
    return med_f0, cent, rms, rolloff

print("bucket                         | median_f0(Hz) | brightness(Hz) | energy | rolloff(Hz)", flush=True)
for bucket, q in TARGETS:
    mp3 = WORK / (bucket.split()[0] + ".mp3")
    p = dl(q, mp3)
    if not p:
        print(f"{bucket:30s} | (download failed)", flush=True); continue
    try:
        f0, cent, rms, roll = analyze(p)
        note = ""
        if f0: note = f"~{librosa.hz_to_note(f0)}" if f0 > 0 else ""
        print(f"{bucket:30s} | {f0:7.0f} {note:>5s} | {cent:10.0f} | {rms:.3f} | {roll:7.0f}", flush=True)
    except Exception as e:
        print(f"{bucket:30s} | analyze fail {str(e)[:60]}", flush=True)
print("\n(higher f0 = higher/younger register; higher brightness/rolloff = brighter/airier timbre)", flush=True)
