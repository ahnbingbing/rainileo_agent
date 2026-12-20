#!/usr/bin/env python3
"""scripts/_cache_cost_beforeafter.py — confirm the RF prompt-cache fix from the LEDGER.

One-shot before/after of the 2026-12-20 batch-cost fixes (commits 22e7594 #1 off →
2304f81 #2 two-breakpoint cache → 6a4f31e #3 retread steering). Reads the PRODUCTION
ledger on the VM (local agent.db is stale — WHERE-THIS-RUNS rule) over gcloud+IAP, so it
MUST run locally where the gcloud auth lives; a cloud routine cannot reach the VM.

For each KST day it reports the RF propose stage (producer._propose_realfootage_singlepass,
anthropic/text): call count, est cost, and the cache hit-ratio from the ledger meta
(cache_read / (cache_read + cache_write)) — the ground truth that showed the pre-fix cache
was ~0-7% (net-negative). After the fix we expect hit-ratio UP (static template read
batch-wide + within-slot pool reads) and cost DOWN; #3 may also cut the call count.

Run:  .venv/bin/python -m scripts._cache_cost_beforeafter            # before=12-20, after=today, post
      .venv/bin/python -m scripts._cache_cost_beforeafter --before 2026-12-20 --after 2026-12-21 --no-post
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
KST = dt.timezone(dt.timedelta(hours=9))

# Resolve gcloud to an absolute path — under launchd PATH is minimal and a bare "gcloud"
# silently fails (the 2026-12-07 measure-rf launchd gotcha). [[vm_ssh_controlmaster]]
_GCLOUD = shutil.which("gcloud") or "/opt/homebrew/bin/gcloud"
VM = [_GCLOUD, "compute", "ssh", "rianileo-brain", "--zone=asia-northeast3-a",
      "--project=rianileo-veo", "--tunnel-through-iap", "--command"]
VM_DB = "/home/rianileo/rianileo-agent/data/agent.db"
VM_PY = "/home/rianileo/rianileo-agent/.venv/bin/python"

# Remote query: emit one JSON line (sentinel-wrapped) with per-day RF-propose stats.
_REMOTE = r'''
import sqlite3, json
c = sqlite3.connect("%s")
days = %s
out = {}
for d in days:
    rows = c.execute(
        """SELECT est_cost_usd, tokens, meta FROM api_calls
           WHERE stage='producer._propose_realfootage_singlepass'
           AND provider='anthropic' AND service='text'
           AND substr(datetime(ts,'+9 hours'),1,10)=?""", (d,)).fetchall()
    n = len(rows); cost = 0.0; cr = 0; cw = 0; tok = 0
    for est, t, m in rows:
        cost += est or 0.0; tok += t or 0
        try:
            j = json.loads(m) if m else {}
        except Exception:
            j = {}
        cr += j.get("cache_read", 0) or 0
        cw += j.get("cache_write", 0) or 0
    hit = (cr / (cr + cw)) if (cr + cw) else 0.0
    out[d] = {"calls": n, "cost": round(cost, 2), "cache_read": cr,
              "cache_write": cw, "hit_ratio": round(hit, 4), "tokens": tok}
print("<<JSON>>" + json.dumps(out) + "<<END>>")
'''


def _vm_stats(days: list[str]) -> dict:
    remote = _REMOTE % (VM_DB, json.dumps(days))
    cmd = VM + [f"sudo -u rianileo {VM_PY} - <<'PYEOF'\n{remote}\nPYEOF"]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    blob = res.stdout
    if "<<JSON>>" not in blob:
        raise RuntimeError(f"VM query returned no JSON.\nstdout:{res.stdout[-500:]}\nstderr:{res.stderr[-500:]}")
    return json.loads(blob.split("<<JSON>>")[1].split("<<END>>")[0])


def _fmt_day(label: str, d: str, s: dict) -> str:
    return (f"*{label}* ({d}): {s['calls']}콜 · ${s['cost']} · "
            f"캐시적중 {s['hit_ratio']*100:.0f}% "
            f"(read {s['cache_read']/1e6:.1f}M / write {s['cache_write']/1e6:.1f}M)")


def build_report(before: str, after: str, stats: dict) -> str:
    b, a = stats.get(before), stats.get(after)
    L = [":bar_chart: *RF propose 캐시 비용 before/after* (VM 원장 — producer._propose_realfootage_singlepass)"]
    L.append(_fmt_day("BEFORE(수정 전)", before, b))
    L.append(_fmt_day("AFTER(수정 후)", after, a))
    if not a or a["calls"] == 0:
        L.append("\n:warning: AFTER 날짜에 RF propose 기록이 아직 없음 — 배치가 안 돌았거나 시각이 이름. 나중에 다시.")
        return "\n".join(L)
    # Deltas + verdict (ground truth, not design intent).
    dhit = (a["hit_ratio"] - b["hit_ratio"]) * 100 if b else 0.0
    L.append("")
    L.append(f":arrows_counterclockwise: 적중률 {b['hit_ratio']*100:.0f}% → {a['hit_ratio']*100:.0f}% "
             f"({dhit:+.0f}pt) · 콜 {b['calls']}→{a['calls']} · 비용 ${b['cost']}→${a['cost']}")
    ok_hit = a["hit_ratio"] >= 0.30          # was ~0-7%; two-breakpoint should lift well above
    ok_cost = b and a["cost"] < b["cost"]
    if ok_hit and ok_cost:
        L.append(":white_check_mark: 확정: 캐시가 실제로 적중(net-positive)하고 비용 내려감. 수정 유효.")
    elif ok_hit:
        L.append(":white_check_mark: 캐시 적중 회복. 비용은 그날 grind 빈도에 좌우되니 며칠 더 관찰.")
    else:
        L.append(":mag: 적중률이 기대만큼 안 올랐다 — AFTER가 전부 cross-slot 첫-write인 저-churn 날일 수 있음. "
                 "날짜별 콜 타임스탬프로 slot내 재시도 유무 확인 필요.")
    L.append("_추정 $는 호출수×단가(원장). 적중률은 ledger meta cache_read/write — 설계 의도 아닌 실측._")
    return "\n".join(L)


def _post_workroom(text: str) -> None:
    chan = os.getenv("SLACK_WORKROOM_CHANNEL")
    tok = os.getenv("SLACK_BOT_TOKEN")
    if not chan or not tok:
        print("no SLACK_WORKROOM_CHANNEL/SLACK_BOT_TOKEN — skipping post", file=sys.stderr)
        return
    from slack_sdk import WebClient
    WebClient(token=tok).chat_postMessage(channel=chan, text=text, unfurl_links=False)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", default="2026-12-20", help="baseline KST day (pre-fix)")
    ap.add_argument("--after", default=dt.datetime.now(KST).date().isoformat(),
                    help="post-fix KST day (default: today KST)")
    ap.add_argument("--no-post", action="store_true", help="print only, don't post to workroom")
    a = ap.parse_args()
    try:
        stats = _vm_stats([a.before, a.after])
    except Exception as e:
        msg = f":warning: 캐시 before/after 확인 실패 (VM 원장 조회 에러): {e}"
        print(msg, file=sys.stderr)
        if not a.no_post:
            _post_workroom(msg)
        return 1
    report = build_report(a.before, a.after, stats)
    print(report)
    if not a.no_post:
        _post_workroom(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
