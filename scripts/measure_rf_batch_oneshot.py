#!/usr/bin/env python3
"""One-shot measurement of the RF launch-batch grind BEFORE/AFTER commit d26df6a.

Context (PD 2026-12-05): d26df6a cut the RF reuse-exclusion to "3일·그 동영상 내 쓴 트림만"
(21일 whole-clip + 나들이 확장 폐기), fixed the theme-cooldown tokenizer, and let date-grounded
"N년 전" through the grounding gate — all to stop the nightly re-propose grind that was the entire
Anthropic cost. This reads ONLY the lines appended to the VM's cron.launch.log by tonight's 03:00
batch (everything past BASELINE, since that file is written solely by the launch job) and compares
the grind metrics to last night. Posts the diff to the ops Slack channel and writes a local file.

FREE: read-only log grep over SSH + a Slack post. No paid render/propose.
Launched once by launchd (com.rianileo.measure-rf-20261206); self-unloads at the end.
"""
from __future__ import annotations
import base64
import datetime as dt
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# Baseline = cron.launch.log line count captured 2026-12-05 ~23:40 KST, BEFORE tonight's 03:00 run.
BASELINE = 409874
LAST_NIGHT = {"anthropic_propose": 202, "relaxing": 118, "empty_slots": 4}  # 2026-12-04 run
OUT = Path("/tmp/rf_batch_measure_20261206.txt")
PLIST = Path.home() / "Library/LaunchAgents/com.rianileo.measure-rf-20261206.plist"
LOG = "/home/rianileo/rianileo-agent/data/logs/cron.launch.log"

# VM-side: count the grind markers in the segment appended past BASELINE (= tonight's run only).
VM_SNIPPET = f"""
L={LOG}
tot=$(wc -l < "$L")
seg=$(sed -n '{BASELINE + 1},$p' "$L")
echo "TOT=$tot"
echo "ADDED=$((tot-{BASELINE}))"
echo "ANTHRO=$(printf '%s' "$seg" | grep -c api.anthropic.com)"
echo "RELAX=$(printf '%s' "$seg" | grep -c 'batch-dedup left only')"
echo "OUTING=$(printf '%s' "$seg" | grep -c '같은 나들이')"
echo "THEMECD=$(printf '%s' "$seg" | grep -c '구별-테마 쿨다운')"
echo "ERAOVER=$(printf '%s' "$seg" | grep -c '과잉특정')"
echo "GIRIFAIL=$(printf '%s' "$seg" | grep -c giri_fail)"
echo "SUMMARIES_START"
printf '%s' "$seg" | grep -E '배치 써머리|빈 슬롯 .*손수정' || true
echo "SUMMARIES_END"
"""


def _ssh_counts() -> dict | None:
    b64 = base64.b64encode(VM_SNIPPET.encode()).decode()
    cmd = [
        "gcloud", "compute", "ssh", "rianileo-brain",
        "--zone=asia-northeast3-a", "--project=rianileo-veo", "--tunnel-through-iap",
        "--ssh-flag=-o ControlMaster=auto",
        f"--ssh-flag=-o ControlPath={Path.home()}/.ssh/sockets/cm-%r@%h:%p",
        "--ssh-flag=-o ControlPersist=120",
        f"--command=echo {b64} | base64 -d | bash",
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    except Exception as e:  # noqa: BLE001
        print(f"ssh failed: {e}", file=sys.stderr)
        return None
    out = r.stdout
    d: dict = {"summaries": []}
    in_sum = False
    for line in out.splitlines():
        line = line.strip()
        if line == "SUMMARIES_START":
            in_sum = True
            continue
        if line == "SUMMARIES_END":
            in_sum = False
            continue
        if in_sum:
            if line:
                d["summaries"].append(line)
            continue
        if "=" in line and line.split("=", 1)[0] in (
                "TOT", "ADDED", "ANTHRO", "RELAX", "OUTING", "THEMECD", "ERAOVER", "GIRIFAIL"):
            k, v = line.split("=", 1)
            try:
                d[k] = int(v)
            except ValueError:
                pass
    return d if "ANTHRO" in d else None


def _arrow(before: int, after: int) -> str:
    if after < before:
        return f"{before}→{after} ✅ ↓{before - after}"
    if after > before:
        return f"{before}→{after} ⚠️ ↑{after - before}"
    return f"{before}→{after} (동일)"


def main() -> None:
    d = _ssh_counts()
    if not d:
        msg = (":warning: *RF 배치 측정 실패* (2026-12-06 07:30) — VM SSH/로그 읽기 실패. "
               "수동 확인: `cron.launch.log` 라인 >409874 구간.")
        _finish(msg)
        return
    if d.get("ADDED", 0) <= 0:
        msg = (":warning: *RF 배치 측정* (2026-12-06) — cron.launch.log가 baseline(409874)에서 "
               "안 늘었다. 오늘밤 03:00 배치가 안 돌았거나 로그 경로 변경. 수동 확인 필요.")
        _finish(msg)
        return
    lines = [
        ":bar_chart: *RF 재제안 grind — commit d26df6a BEFORE/AFTER* (2026-12-06 03:00 배치)",
        "_3일 segment-only 재사용제외 + 테마쿨다운 토크나이저 + era 날짜그라운딩 효과_",
        "",
        f"• anthropic propose 콜:  {_arrow(LAST_NIGHT['anthropic_propose'], d['ANTHRO'])}",
        f"• `<6 relaxing` 횟수:     {_arrow(LAST_NIGHT['relaxing'], d['RELAX'])}",
        f"• `(+같은 나들이)` 하드제외: {d['OUTING']}건 "
        + ("✅ (0=outing dedup OFF 적용)" if d["OUTING"] == 0 else "⚠️ (아직 발동 — RF_OUTING_DEDUP 확인)"),
        f"• 빈 슬롯(손수정 필요):    {_arrow(LAST_NIGHT['empty_slots'], len([s for s in d['summaries'] if '빈 슬롯' in s]))}",
        f"• 구별-테마 쿨다운 반려:   {d['THEMECD']}건 (어젯밤 271)",
        f"• era 과잉특정 반려:       {d['ERAOVER']}건",
        f"• 실제 giri_fail:          {d['GIRIFAIL']}건",
        "",
        "*배치 써머리:*",
    ] + [f"  {s}" for s in d["summaries"][:12]]
    report = "\n".join(lines)
    _finish(report)


def _finish(report: str) -> None:
    try:
        OUT.write_text(report + "\n", encoding="utf-8")
    except Exception:
        pass
    print(report)
    try:
        from agents.notify import post
        post(report)
    except Exception as e:  # noqa: BLE001
        print(f"slack post failed: {e}", file=sys.stderr)
    # also drop a progress-log line so board↔CLI stay in sync
    try:
        from agents.progress_log import log_progress
        log_progress("CLI", "RF grind BEFORE/AFTER 측정(d26df6a) — " + report.split("\n")[3].strip())
    except Exception:
        pass
    # self-unload the one-shot launchd job
    try:
        if PLIST.exists():
            subprocess.run(["launchctl", "unload", str(PLIST)], capture_output=True)
            PLIST.unlink()
    except Exception:
        pass


if __name__ == "__main__":
    main()
