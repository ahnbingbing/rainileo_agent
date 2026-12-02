"""Self-heal feedback-learning loop (PD 2026-12-02).

The launch self-heal loop (agents/launch_selfheal.py) classifies a failed slot, remediates
with safe env knobs, and — for persistent failures — writes an LLM DIAGNOSIS artifact for a
human to apply. But it never LEARNED: the same failure CLASS (content_gutted, giri_fail)
recurred batch after batch, and self-heal kept paying to re-roll an unsatisfiable concept
(the ~$14 grind). PD 2026-12-02: "실패-회피 메모리를 generator에 넣되 3번 이상 반복되면
중단하고 파이프라인 보강이 필요해. 바로."

So close the loop in TWO halves — and NEVER auto-edit source (self-heal's standing rule):

  1. AVOIDANCE (soft, 1st..(escalate_at-1)th occurrence) — record each terminal failure
     (lane + category + theme + root cause) and inject a category-specific avoidance note
     into the NEXT batch's proposer, so the generator steers away from the failing shape from
     its very first draft. This is a DATA channel the generator reads (parity with
     exclude_concepts), not a prompt edit.

  2. ESCALATION (hard, >= escalate_at occurrences) — a soft nudge that fails N times is PROVEN
     not to work (the project's recurring lesson: 소프트룰은 샌다 → 결정론). STOP soft-injecting
     that class and raise a LOUD escalation: this failure needs a DETERMINISTIC pipeline
     reinforcement (a gate/schema fix, not another nudge), surfaced to PD/CLI immediately.

Store: data/selfheal_feedback.jsonl (append-only, one JSON record per terminal failure).
Signature = f"{lane}|{category}" — the recurring failure class the window counts.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
from pathlib import Path

log = logging.getLogger("agents.selfheal_feedback")
ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "data" / "selfheal_feedback.jsonl"
KST = dt.timezone(dt.timedelta(hours=9))

# How the proposer should AVOID re-producing each failure class. Phrased as forward guidance
# to the Writer (not a diagnosis). Keep each one concrete and footage-first. Unknown categories
# fall back to a generic "this shape failed recently" note.
_AVOID_GUIDANCE = {
    "content_gutted":
        "최근 회차들이 '여러 나들이·흩어진 장면을 한 회차에 섞어' coherence 게이트에 컷이 드롭돼 "
        "너무 짧아졌다(stub). 이번엔 **한 번의 나들이·한 사건**으로 컷을 모아 짜라 — 장소·시간이 "
        "흩어진 선택 금지, 한 outing의 처음→중간→끝.",
    "giri_fail":
        "최근 회차들이 Giri 반려(캡션↔footage 불일치·제목 과약속)로 반복 실패했다. 제목·캡션은 "
        "**클립에 실제로 보이는 것만** 말하고, 화면에 없는 동작·사건을 헤드라인으로 쓰지 마라.",
    "asset_not_found":
        "최근 회차들이 소스 클립 부재/다운로드 실패로 실패했다. 확실히 가용한 클립 위주로 짜라.",
    "face_defect":
        "최근 회차들이 얼굴 무결성 게이트로 실패했다. 얼굴 정면 클로즈업 과다 컷을 피하라.",
    "render_error":
        "최근 회차들이 렌더 예외로 실패했다. 표준적이고 단순한 컷 구성으로 짜라.",
    "no_concept":
        "최근 회차들이 컨셉 생성 실패로 비었다.",
}


def _store_path() -> Path:
    return Path(os.getenv("SELFHEAL_FEEDBACK_STORE", str(STORE)))


def signature(lane: str, category: str) -> str:
    """The recurring failure CLASS the window counts. Lane + category — a content_gutted RF is
    the same class whatever the theme, which is exactly the '같은 실패' PD wants spaced/escalated."""
    return f"{(lane or '?').strip()}|{(category or '?').strip()}"


def _load(window_days: int, *, now: dt.date | None = None) -> list[dict]:
    """Records whose `date` falls within the last `window_days` (inclusive of today)."""
    p = _store_path()
    if not p.exists():
        return []
    cutoff = ((now or dt.datetime.now(KST).date()) - dt.timedelta(days=max(1, window_days))).isoformat()
    out: list[dict] = []
    try:
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            if str(r.get("date", ""))[:10] >= cutoff:
                out.append(r)
    except Exception as e:
        log.warning("selfheal_feedback load failed: %s", e)
    return out


def record(date, lane: str, slot: str, category: str, *, theme: str = "",
           root_cause: str = "", window_days: int | None = None) -> dict:
    """Append ONE terminal-failure record and return {signature, count} where count = how many
    times this signature has occurred within the window (THIS one included). Called by
    launch_selfheal when a slot goes terminal. Never raises — a logging failure must not break
    the batch summary."""
    window_days = int(os.getenv("SELFHEAL_FEEDBACK_WINDOW_DAYS", "14")) if window_days is None else window_days
    d = (date.isoformat() if hasattr(date, "isoformat") else str(date))[:10]
    sig = signature(lane, category)
    rec = {"date": d, "lane": lane, "slot": slot, "category": category,
           "theme": (theme or "")[:160], "root_cause": (root_cause or "")[:300], "signature": sig}
    try:
        p = _store_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as e:
        log.warning("selfheal_feedback record failed: %s", e)
    count = sum(1 for r in _load(window_days, now=dt.date.fromisoformat(d))
                if r.get("signature") == sig)
    return {"signature": sig, "count": count}


def _agg(window_days: int, now: dt.date | None = None) -> dict:
    """signature → {count, category, lane, themes[], root_causes[]} over the window."""
    agg: dict = {}
    for r in _load(window_days, now=now):
        sig = r.get("signature") or signature(r.get("lane", "?"), r.get("category", "?"))
        a = agg.setdefault(sig, {"count": 0, "category": r.get("category", "?"),
                                 "lane": r.get("lane", "?"), "themes": [], "root_causes": []})
        a["count"] += 1
        if r.get("theme"):
            a["themes"].append(r["theme"])
        if r.get("root_cause"):
            a["root_causes"].append(r["root_cause"])
    return agg


def avoidance_note(*, lane: str | None = None, window_days: int | None = None,
                   escalate_at: int | None = None, now: dt.date | None = None) -> str:
    """Build the proposer-facing AVOIDANCE note from failure classes that have recurred but NOT
    yet hit the escalation threshold (1 <= count < escalate_at). Classes AT/over the threshold
    are deliberately EXCLUDED — the soft nudge is proven insufficient for them, so they go to
    escalations() for a hard pipeline fix instead of being nudged again. Returns '' when nothing
    to inject. `lane` filters to that lane's failures (RF proposer sees RF failures), with
    lane-agnostic classes (no lane recorded) always included."""
    window_days = int(os.getenv("SELFHEAL_FEEDBACK_WINDOW_DAYS", "14")) if window_days is None else window_days
    escalate_at = int(os.getenv("SELFHEAL_ESCALATE_AT", "3")) if escalate_at is None else escalate_at
    agg = _agg(window_days, now=now)
    lines: list[str] = []
    for sig, a in sorted(agg.items(), key=lambda kv: -kv[1]["count"]):
        if not (1 <= a["count"] < escalate_at):
            continue
        if lane and a["lane"] not in (lane, "?", "", None):
            continue
        guide = _AVOID_GUIDANCE.get(a["category"],
                                    f"최근 '{a['category']}' 모양이 반복 실패했다 — 같은 전개를 피하라.")
        themes = [t for t in dict.fromkeys(a["themes"]) if t][:3]
        th = f" (최근 실패 테마: {', '.join(themes)})" if themes else ""
        lines.append(f"- {guide}{th}")
    if not lines:
        return ""
    return ("[자가치유 피드백] 최근 배치의 self-heal이 반복 실패한 모양이다 — 이번엔 처음부터 "
            "피하거나 보강하라:\n" + "\n".join(lines))


def escalations(*, window_days: int | None = None, escalate_at: int | None = None,
                now: dt.date | None = None) -> list[dict]:
    """Failure classes that hit the escalation threshold (>= escalate_at within the window).
    Each needs a DETERMINISTIC pipeline reinforcement — a soft nudge has demonstrably failed.
    Returns [{signature, lane, category, count, themes, root_cause}], loudest first."""
    window_days = int(os.getenv("SELFHEAL_FEEDBACK_WINDOW_DAYS", "14")) if window_days is None else window_days
    escalate_at = int(os.getenv("SELFHEAL_ESCALATE_AT", "3")) if escalate_at is None else escalate_at
    out: list[dict] = []
    for sig, a in _agg(window_days, now=now).items():
        if a["count"] >= escalate_at:
            out.append({"signature": sig, "lane": a["lane"], "category": a["category"],
                        "count": a["count"],
                        "themes": list(dict.fromkeys(a["themes"]))[:5],
                        "root_cause": (a["root_causes"][-1] if a["root_causes"] else "")})
    return sorted(out, key=lambda e: -e["count"])
