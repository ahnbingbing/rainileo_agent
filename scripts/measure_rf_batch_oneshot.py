#!/usr/bin/env python3
"""One-shot measurement of the 12-07 RF batch — first live run of the determinism refactor
(S1 segment-reuse verify-only, S2 valid_pets, S3a theme pool-cap + geo_water de-noise).

PD 2026-12-06: "테마 쿨다운 일단 냅두고 풀 부족 나오는지를 보자." So this watches the POOL-SHORTAGE
signal the theme pool-cap can produce, plus the refactor's cost/quality effects. Reads ONLY the lines
the 12-07 03:00 batch appended to the VM's cron.launch.log (past BASELINE, which that file alone
writes), posts a diff to the ops Slack channel, writes a local file, self-unloads.

FREE: read-only log grep over SSH + a Slack post. No paid render/propose.
"""
from __future__ import annotations
import base64
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# cron.launch.log line count captured 2026-12-06 21:00 KST, BEFORE the 12-07 03:00 batch.
BASELINE = 412319
PRIOR = {"anthropic_propose": 21, "relaxing": 0, "empty_slots": 0}  # 12-06 batch (d26df6a, pre-S1/2/3a)
OUT = Path("/tmp/rf_batch_measure_20261207.txt")
PLIST = Path.home() / "Library/LaunchAgents/com.rianileo.measure-rf-20261207.plist"
LOG = "/home/rianileo/rianileo-agent/data/logs/cron.launch.log"

VM_SNIPPET = f"""
L={LOG}
tot=$(wc -l < "$L")
seg=$(sed -n '{BASELINE + 1},$p' "$L")
echo "TOT=$tot"
echo "ADDED=$((tot-{BASELINE}))"
echo "ANTHRO=$(printf '%s' "$seg" | grep -c api.anthropic.com)"
echo "RELAX=$(printf '%s' "$seg" | grep -c 'batch-dedup left only')"
echo "SEG_DELEGATE=$(printf '%s' "$seg" | grep -c '구간중복 잔여')"
echo "SEG_REWRITE=$(printf '%s' "$seg" | grep -c '구간중복 .* 재작성')"
echo "THEMECAP=$(printf '%s' "$seg" | grep -c '테마쿨다운 풀캡')"
echo "THEMECAP_WAIVE=$(printf '%s' "$seg" | grep -c 'theme pool-cap waived')"
echo "THEMECD_REWRITE=$(printf '%s' "$seg" | grep -c '구별-테마 쿨다운\\|테마쿨다운 .* 재작성')"
echo "CATCAT=$(printf '%s' "$seg" | grep -c '고양이 고양이')"
echo "SUMMARIES_START"
printf '%s' "$seg" | grep -E '배치 써머리|빈 슬롯 .*손수정' || true
echo "SUMMARIES_END"
"""


def _ssh_counts() -> dict | None:
    # ControlMaster silently falls back to a FRESH IAP tunnel per call (→ rate-limit → the
    # recurring "측정 실패/SSH 실패" false alarm) when the ControlPath socket dir doesn't exist.
    # Ensure it before the gcloud ssh so the multiplexed tunnel is actually reused. (vm_ssh_controlmaster)
    (Path.home() / ".ssh" / "sockets").mkdir(parents=True, exist_ok=True)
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
    d: dict = {"summaries": []}
    in_sum = False
    _ints = ("TOT", "ADDED", "ANTHRO", "RELAX", "SEG_DELEGATE", "SEG_REWRITE",
             "THEMECAP", "THEMECAP_WAIVE", "THEMECD_REWRITE", "CATCAT")
    for line in r.stdout.splitlines():
        line = line.strip()
        if line == "SUMMARIES_START":
            in_sum = True; continue
        if line == "SUMMARIES_END":
            in_sum = False; continue
        if in_sum:
            if line:
                d["summaries"].append(line)
            continue
        if "=" in line and line.split("=", 1)[0] in _ints:
            k, v = line.split("=", 1)
            try:
                d[k] = int(v)
            except ValueError:
                pass
    return d if "ANTHRO" in d else None


def _arrow(before: int, after: int) -> str:
    if after < before:
        return f"{before}→{after} ✅↓{before - after}"
    if after > before:
        return f"{before}→{after} ⚠️↑{after - before}"
    return f"{before}→{after} (=)"


def main() -> None:
    d = _ssh_counts()
    if not d or d.get("ADDED", 0) <= 0:
        _finish(":warning: *RF 12-07 측정 실패/미실행* — cron.launch.log가 baseline(412319)에서 "
                "안 늘었거나 SSH 실패. 12-07 03:00 배치 확인 필요.")
        return
    empties = len([s for s in d["summaries"] if "빈 슬롯" in s])
    waive = d.get("THEMECAP_WAIVE", 0)
    pool_short = "✅ 풀 넉넉" if waive == 0 and empties == 0 else (
        f"⚠️ 풀 부족 신호 — cap-waive {waive}·빈슬롯 {empties}")
    lines = [
        ":bar_chart: *RF 결정론 리팩터 첫 라이브 (2026-12-07 배치) — S1·S2·S3a*",
        "",
        "*▸ 풀 부족 관찰 (PD: 테마 냅두고 풀 부족 보자):*",
        f"   {pool_short}",
        f"   테마 풀캡 적용 {d.get('THEMECAP', 0)}회 · floor-waive {waive}회 · 빈 슬롯 {empties}개",
        "",
        "*▸ 리팩터 효과:*",
        f"   anthropic propose 콜:  {_arrow(PRIOR['anthropic_propose'], d['ANTHRO'])}",
        f"   S1 구간중복: 위임(verify-only) {d.get('SEG_DELEGATE', 0)} · 재작성(레거시) {d.get('SEG_REWRITE', 0)}",
        f"   테마쿨다운 재작성(재호출): {d.get('THEMECD_REWRITE', 0)}",
        f"   S2 '고양이 고양이' 잔존: {d.get('CATCAT', 0)}건 "
        + ("✅" if d.get("CATCAT", 0) == 0 else "⚠️"),
        f"   relaxing: {_arrow(PRIOR['relaxing'], d.get('RELAX', 0))}",
        "",
        "*배치 써머리:*",
    ] + [f"   {s}" for s in d["summaries"][:12]]
    _finish("\n".join(lines))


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
    try:
        from agents.progress_log import log_progress
        log_progress("CLI", "RF 리팩터 12-07 배치 측정 — " + report.split("\n")[3].strip())
    except Exception:
        pass
    try:
        if PLIST.exists():
            subprocess.run(["launchctl", "unload", str(PLIST)], capture_output=True)
            PLIST.unlink()
    except Exception:
        pass


if __name__ == "__main__":
    main()
