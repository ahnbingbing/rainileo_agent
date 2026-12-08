"""
agents/arc.py — Episode ARC: a unified, LLM-driven story spine across BOTH
lanes (ai_vtuber + real_footage). PD 2026-06-06.

The daily pipeline used to emit standalone gags with no memory. PD wants the
channel to BUILD a cumulative story (EP01 = the two meet, then spotlights, then
ongoing threads) — and it must be **LLM-driven and span both lanes as ONE
series**. Two layers:

1. LEDGER (`episode_arc`) — what already aired (LLM summary + threads), av + rf
   together.
2. SEASON PLAN (`arc_plan`) — a rolling ~1-MONTH rough roadmap the showrunner
   LLM drafts AHEAD of time and FLEXIBLY revises as episodes air. Not rigid:
   beats can shift. Both lanes draw from the same plan.

Per episode: `next_directive()` (showrunner LLM) reads the plan + the ledger and
emits a short directive for THIS episode — what it should contribute — which is
injected into that lane's writer. After render, `record_episode()` appends to
the ledger so the next directive sees it.

FUTURE (PD 2026-06-06): once the YouTube upload pipeline exists, the showrunner
should also weigh real engagement (which threads/characters performed) when
revising the plan. Hook: pass a `performance` summary into `_refresh_plan`.
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
from typing import Any

log = logging.getLogger("arc")


def enabled() -> bool:
    """PD 2026-06-06: arc is a POST-UPLOAD concern. Built and ready, but gated
    OFF by default so it adds no LLM cost/latency to current quality work.
    Flip ARC_ENABLED=1 once the YouTube upload pipeline (and its feedback) lands."""
    return os.getenv("ARC_ENABLED", "0") == "1"

# Regenerate the rolling month plan when it's older than this (days) or empty.
PLAN_MAX_AGE_DAYS = 7


def ensure_tables(con: sqlite3.Connection) -> None:
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS episode_arc (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            card_id      TEXT,
            date         TEXT,
            render_style TEXT,
            title        TEXT,
            arc_summary  TEXT,
            threads      TEXT,   -- JSON {introduced:[],advanced:[],paid_off:[]}
            created_at   TEXT DEFAULT (datetime('now'))
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS arc_plan (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            plan_json  TEXT,     -- LLM ~1-month rolling plan (beats, arcs, threads)
            updated_at TEXT DEFAULT (datetime('now'))
        )
        """
    )
    # PD-scheduled concept directives (PD 2026-06-07 /concept): on target_date the
    # day's production uses this PD-authored direction (highest priority).
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS pd_concept_directives (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            target_date TEXT,
            directive   TEXT,
            created_at  TEXT DEFAULT (datetime('now')),
            used_at     TEXT
        )
        """
    )
    con.commit()


# ── PD-scheduled concept (/concept <date> <text>) ─────────────────────
def _batch_already_ran(con: sqlite3.Connection, date_iso: str) -> bool:
    """Has the launch batch for `date_iso` already been produced? (launch_batch_videos
    gets a row per rendered slot.) If so, a directive for that date arrived too late."""
    try:
        return con.execute(
            "SELECT 1 FROM launch_batch_videos WHERE target=? LIMIT 1",
            (date_iso[:10],)).fetchone() is not None
    except Exception:
        return False


def _next_open_batch_date(con: sqlite3.Connection, start_iso: str, horizon: int = 21) -> str:
    """Earliest date >= start whose batch has NOT been produced yet (so a directive can
    still land on it). Falls back to start if all within horizon already ran."""
    import datetime as dt
    d = dt.date.fromisoformat(start_iso[:10])
    for _ in range(horizon):
        if not _batch_already_ran(con, d.isoformat()):
            return d.isoformat()
        d += dt.timedelta(days=1)
    return start_iso[:10]


def set_concept_directive(con: sqlite3.Connection, target_date: str, directive: str,
                          *, roll_if_late: bool = False) -> str:
    """Store a PD-authored concept direction for a date (latest wins). Returns the
    EFFECTIVE date it will apply to.

    `roll_if_late` (PD 2026-08-02): a directive that arrives AFTER its target date's batch
    already ran (LAUNCH_LEAD_DAYS lead = batch produced ~2 days early) used to be stored
    with used_at=None and silently NEVER applied — the board's "아이스크림 행성" request landed
    the same morning its target batch had already been produced. When True (the interactive
    /concept path, which relies on the batch to pick the directive up), detect that and roll
    the directive to the next date whose batch hasn't been produced yet, so a late request
    still lands and the caller can tell PD the effective date. Default False so the manual
    render scripts — which set the directive for a date they then render IMMEDIATELY, batch
    or no batch — keep storing verbatim. CONCEPT_DIRECTIVE_ROLL=0 also reverts."""
    ensure_tables(con)
    eff = target_date[:10]
    if (roll_if_late and os.getenv("CONCEPT_DIRECTIVE_ROLL", "1") == "1"
            and _batch_already_ran(con, eff)):
        rolled = _next_open_batch_date(con, eff)
        if rolled != eff:
            log.info("concept directive for %s: batch already produced → rolled to %s",
                     eff, rolled)
            eff = rolled
    con.execute(
        "INSERT INTO pd_concept_directives (target_date, directive) VALUES (?,?)",
        (eff, directive),
    )
    con.commit()
    return eff


def get_concept_directive(con: sqlite3.Connection, target_date: str) -> str | None:
    """Most recent PD concept directive for the date, if any."""
    try:
        ensure_tables(con)
        row = con.execute(
            "SELECT directive FROM pd_concept_directives WHERE target_date=? "
            "ORDER BY id DESC LIMIT 1", (target_date[:10],),
        ).fetchone()
        return row[0] if row else None
    except Exception:
        return None


def list_concept_directives(con: sqlite3.Connection, from_date: str) -> list[dict]:
    ensure_tables(con)
    return [dict(r) for r in con.execute(
        "SELECT target_date, directive FROM pd_concept_directives "
        "WHERE target_date >= ? GROUP BY target_date ORDER BY target_date",
        (from_date[:10],))]


# ── Ledger ────────────────────────────────────────────────────────────
def series_so_far(con: sqlite3.Connection, n: int = 12) -> str:
    """Recent ledger (both lanes) as a compact Korean briefing + open threads."""
    if not enabled():
        return ""
    try:
        ensure_tables(con)
        rows = con.execute(
            "SELECT date, render_style, title, arc_summary, threads "
            "FROM episode_arc ORDER BY id DESC LIMIT ?", (n,),
        ).fetchall()
    except Exception as e:
        log.warning("series_so_far failed: %s", e)
        return ""
    if not rows:
        return "## 지금까지의 시리즈: (아직 없음 — 이번이 초반 회차다)"
    lines = ["## 지금까지의 시리즈 (오래된→최신, av+rf 통합):"]
    open_threads: list[str] = []
    for r in reversed(rows):
        date, style, title, summary, threads = r
        lines.append(f"- [{date}] ({style}) 「{title}」 — {summary or ''}")
        try:
            t = json.loads(threads or "{}")
            open_threads += (t.get("introduced") or []) + (t.get("advanced") or [])
            for th in (t.get("paid_off") or []):
                while th in open_threads:
                    open_threads.remove(th)
        except Exception:
            pass
    if open_threads:
        lines.append("열린 떡밥/진행 중: " + ", ".join(dict.fromkeys(open_threads)))
    return "\n".join(lines)


def record_episode(con: sqlite3.Connection, *, card_id: str, date: str,
                   render_style: str, title: str, concept: dict[str, Any]) -> None:
    """LLM-summarize this episode's contribution to the (shared) series; store."""
    if not enabled():
        return
    try:
        ensure_tables(con)
        prior = series_so_far(con, n=12)
        caps = [sc["ko"] for c in (concept.get("cuts") or [])
                for sc in (c.get("captions") or []) if sc.get("ko")]
        system = (
            "너는 'Ryani & Leo' 채널 showrunner다. 방금 나간 에피소드가 "
            "시리즈(ai_vtuber+real_footage 통합)에 무엇을 기여했는지 요약하라. JSON만:\n"
            '{"arc_summary":"1-2문장","threads":{"introduced":[],"advanced":[],"paid_off":[]}}'
        )
        user = json.dumps({
            "this_episode": {"title": title, "render_style": render_style,
                             "narrative_oneliner": concept.get("narrative_oneliner") or "",
                             "captions": caps[:20]},
            "series_so_far": prior,
        }, ensure_ascii=False)
        from agents.llm_cascade import call_text_cascade
        txt = _strip_fence(call_text_cascade(system, user, max_tokens=600).strip())
        data = json.loads(txt)
        arc_summary = (data.get("arc_summary") or "")[:600]
        threads = json.dumps(data.get("threads") or {}, ensure_ascii=False)
    except Exception as e:
        log.warning("arc summary failed (%s) — minimal entry", e)
        arc_summary = (concept.get("narrative_oneliner") or title or "")[:600]
        threads = "{}"
    try:
        con.execute(
            "INSERT INTO episode_arc (card_id,date,render_style,title,arc_summary,threads)"
            " VALUES (?,?,?,?,?,?)",
            (card_id, date, render_style, title, arc_summary, threads),
        )
        con.commit()
        log.info("arc recorded [%s] %s — %s", render_style, title, arc_summary[:80])
    except Exception as e:
        log.warning("arc insert failed: %s", e)


# ── Season plan (rolling ~1 month) ────────────────────────────────────
def _get_plan_row(con: sqlite3.Connection):
    ensure_tables(con)
    return con.execute(
        "SELECT plan_json, updated_at FROM arc_plan ORDER BY id DESC LIMIT 1"
    ).fetchone()


def _plan_stale(updated_at: str | None, today: str) -> bool:
    if not updated_at:
        return True
    try:
        import datetime as dt
        d0 = dt.date.fromisoformat(str(updated_at)[:10])
        d1 = dt.date.fromisoformat(today[:10])
        return (d1 - d0).days >= PLAN_MAX_AGE_DAYS
    except Exception:
        return True


def _season_context(con: sqlite3.Connection, today: str) -> dict:
    """Season + upcoming holidays/milestones + live trends for the planner.
    Season is offered as OPTIONAL flavor, not a forced driver — leaning on it
    every episode bred repetitive clichés (every summer = 물놀이/수영)."""
    import datetime as dt
    out: dict = {}
    try:
        d = dt.date.fromisoformat(today[:10])
        m = d.month
        season = ("겨울" if m in (12, 1, 2) else "봄" if m in (3, 4, 5)
                  else "여름" if m in (6, 7, 8) else "가을")
        out["season"] = f"{season} ({m}월)"
        out["season_hint"] = (
            "계절은 '선택적 양념'이지 엔진이 아니다. 이번 이야기를 실제로 더 강하게 만들 "
            "때만 계절 소재(과일/음식/장소/활동)를 엮어라 — 매 회 계절에 기대면 '여름=물놀이/"
            "수영' 같은 반복 클리셰가 되고 시청자가 질린다. 계절보다 참신한 앵글(메모리레인, "
            "반사실 상상, 사소한 일상의 과장, 장르 패러디)을 먼저 고려하고, 계절은 그중 "
            "자연스러울 때만 양념으로 쓴다. 자산에 있을 법한 것 위주, 무리한 촬영 강요 금지 "
            "— ai_vtuber는 상상 가능, real_footage는 실제 클립 필요."
        )
        # Upcoming milestones within ~5 weeks (month/day recurrence table).
        ups = []
        for off in range(0, 36):
            dd = d + dt.timedelta(days=off)
            for r in con.execute(
                "SELECT tag, subjects_csv, notes FROM milestones WHERE month=? AND day=?",
                (dd.month, dd.day),
            ).fetchall():
                ups.append({"date": dd.isoformat(), "tag": r[0],
                            "subjects": r[1], "notes": (r[2] or "")[:80]})
        out["upcoming_milestones"] = ups
    except Exception as e:
        log.warning("season ctx failed: %s", e)
    try:
        rows = con.execute(
            "SELECT category, title, notes FROM trends "
            "WHERE expiry_date IS NULL OR expiry_date >= ? "
            "ORDER BY fit_score DESC, discovered_at DESC LIMIT 8", (today[:10],),
        ).fetchall()
        out["trends"] = [{"category": r[0], "title": r[1], "notes": (r[2] or "")[:80]}
                         for r in rows]
    except Exception:
        out["trends"] = []
    return out


def _asset_inventory(con: sqlite3.Connection) -> dict:
    """PD 2026-06-07: real_footage can ONLY do topics that actually exist in the
    clip archive (e.g. there is NO watermelon footage — so no rf 수박 episode).
    Summarize what's really there so the planner grounds rf beats in real
    clips. (ai_vtuber can still imagine anything.)"""
    import json as _json, collections
    out: dict = {"video_count": 0, "activities": {}, "locations": {}, "props": {}}
    try:
        rows = con.execute(
            "SELECT activity, location_type, notes FROM assets "
            "WHERE kind='video' AND vlm_analyzed_at IS NOT NULL"
        ).fetchall()
        out["video_count"] = len(rows)
        acts, locs, props = collections.Counter(), collections.Counter(), collections.Counter()
        for r in rows:
            if r[0]:
                acts[r[0]] += 1
            if r[1]:
                locs[r[1]] += 1
            try:
                for p in (_json.loads(r[2] or "{}").get("contextual_props") or []):
                    props[p] += 1
            except Exception:
                pass
        out["activities"] = dict(acts.most_common(15))
        out["locations"] = dict(locs.most_common(10))
        out["props"] = dict(props.most_common(20))
    except Exception as e:
        log.warning("asset inventory failed: %s", e)
    return out


# Authoritative character facts for the showrunner — personality / ability /
# age that planning needs (visual markings live in character_sheets.md, the full
# source). PD 2026-06-07: the planner was INVENTING traits (e.g. "랴니 물 공포
# 극복") because no real facts were fed. Keep this in sync with character_sheets.md.
# Character authority facts — central source of truth (agents/canon.py).
# PD 2026-06-09: de-duplicated from arc/cameraman/generate_character_scene.
# Edit the facts in agents/canon.py; this stays importable as arc.CHARACTER_FACTS.
from agents import canon as _canon
CHARACTER_FACTS = _canon.CHARACTER_FACTS


def _learned_facts(con: sqlite3.Connection) -> str:
    """Layer ③ PD-confirmed facts + Layer ① VLM observed profile, injected
    alongside CHARACTER_FACTS. Order = authority: PD facts first, observed last."""
    out = ""
    try:
        from agents import knowledge
        out += knowledge.facts_block(con)
    except Exception:
        pass
    try:
        from agents import pet_profile
        out += pet_profile.profile_block(con)
    except Exception:
        pass
    return out


def _refresh_plan(con: sqlite3.Connection, today: str) -> str:
    """(Re)draft the rolling ~1-month plan from ledger + season/holiday/trend
    + REAL clip inventory (so rf beats are grounded in footage that exists)."""
    prior = series_so_far(con, n=20)
    existing = _get_plan_row(con)
    existing_plan = existing[0] if existing else ""
    season = _season_context(con, today)
    inventory = _asset_inventory(con)
    system = (
        "너는 'Ryani & Leo' 채널 showrunner다. 앞으로 약 한 달(대략 4주)의 "
        "느슨한 시즌 플랜을 한국어로 짜라. ai_vtuber와 real_footage를 하나의 "
        "시리즈로 아우른다(둘이 같은 세계관/스토리를 공유). 규칙:\n"
        "- 캐릭터 소개→관계→성장→떡밥 회수처럼 큰 호를 그려라. 단 날짜별로 "
        "  못박지 말고 '주차/단계' 단위의 느슨한 흐름으로 (유연하게 바뀔 수 있음).\n"
        "- 계절/공휴일/트렌드는 '선택적 양념'이다(아래 season_context). 이번 단계 "
        "  이야기를 실제로 더 좋게 만들 때만 엮어라 — 매 회 계절에 기대면 '여름이니 "
        "  물놀이/수영' 식 반복 클리셰가 된다. 참신한 앵글(메모리레인·반사실·일상 "
        "  과장·장르 패러디)을 먼저 고려하고, 계절·공휴일 타이인은 자연스러울 때만 "
        "  비트에 녹여라.\n"
        "- ★★ 캐릭터의 성격·능력·공포는 아래 CHARACTER_FACTS에 적힌 것만 써라. "
        "  없는 트레잇(없는 공포/능력)을 지어내지 마라. (예: '랴니 물 공포 극복'은 거짓 — "
        "  랴니는 수영을 잘한다.)\n"
        + CHARACTER_FACTS + _learned_facts(con) +
        "- ★ 한 달에 한 번은 '랴니&레오 재소개' 회차를 넣어라(정기 리프레시). "
        "  과거 부처님오신날 회차처럼 ai_vtuber로 AI 배경을 전환하며 보여주는 "
        "  연출이 좋다.\n"
        "- ★ ai_vtuber 레인은 상상/판타지 컨셉을 적극 활용하라 — 가본 적 없는 "
        "  곳(서핑, 하와이 여행, 우주 등)에 둘을 배치하는 컨셉, AI 배경전환 연출. "
        "  real_footage 레인은 실제 클립 기반이라 판타지 금지(현실 일상만). "
        "  즉 판타지/여행/배경전환 비트는 ai_vtuber에 배정.\n"
        "- ★★ real_footage 비트는 반드시 아래 asset_inventory(실제 보유 클립)에 "
        "  있는 활동/장소/소품에서만 뽑아라. 인벤토리에 없는 소재(예: 수박 클립이 "
        "  없으면 rf 수박 회차 금지)는 rf에 쓰지 마라 — 만들 수 없다. 계절 소재라도 "
        "  실제 footage가 없으면 rf 불가(그건 ai_vtuber 상상으로만). 인벤토리에 "
        "  풍부한 것(예: 산책/외출/카페/먹방/장난감/낮잠)을 계절 톤으로 엮어라.\n"
        "- 이미 한 것(series_so_far)은 반복하지 말고 그 위에 쌓아라.\n"
        "- 기존 플랜이 있으면 실제 나간 회차에 맞춰 유연하게 갱신(틀어진 건 조정).\n"
        "출력 JSON만: {\"arc_theme\":\"이번 시즌 큰 줄기 한 줄\","
        "\"phases\":[{\"phase\":\"1주차 등\",\"goal\":\"...\",\"beats\":[\"...\"],"
        "\"seasonal\":\"이 단계의 계절/공휴일/트렌드 요소\"}],"
        "\"open_threads\":[\"진행/회수할 떡밥\"],\"notes\":\"유연성 메모\"}"
    )
    user = json.dumps({"today": today, "season_context": season,
                       "asset_inventory": inventory,
                       "series_so_far": prior, "existing_plan": existing_plan},
                      ensure_ascii=False)
    from agents.llm_cascade import call_text_cascade
    # PD 2026-06-16: 1500 truncated the multi-phase plan JSON mid-string →
    # json.loads always failed → the plan could NEVER refresh and the pipeline
    # ran on a permanently-stale (summer/water-biased) plan. 4000 fits a full
    # ~4-week plan with beats.
    txt = _strip_fence(call_text_cascade(system, user, max_tokens=4000).strip())
    json.loads(txt)  # validate
    con.execute("INSERT INTO arc_plan (plan_json) VALUES (?)", (txt,))
    con.commit()
    log.info("arc season plan refreshed")
    return txt


def get_or_refresh_plan(con: sqlite3.Connection, today: str) -> str:
    try:
        row = _get_plan_row(con)
        if row and not _plan_stale(row[1], today):
            return row[0]
        return _refresh_plan(con, today)
    except Exception as e:
        log.warning("get_or_refresh_plan failed: %s", e)
        row = _get_plan_row(con)
        return row[0] if row else ""


# Launch week intro schedule (PD 2026-06-07): the first days are DETERMINISTIC —
# both-together intro, then individual character intros with past⇄present
# memory-lane — so a new audience meets the two leads. Set LAUNCH_START_DATE
# (YYYY-MM-DD) = Day 1; offsets 0/1/2 below. Empty env → no overlay (plan-driven).
def _launch_start_date(con: sqlite3.Connection | None) -> str:
    """PD 2026-06-09: Day1 = the FIRST day a video actually went up — anchor the
    intro sequence to that, not a fixed pre-set date (so a slipped launch keeps
    Day1/2/3 correct). DB-first: earliest `cards.date` that has a youtube_video_id.
    Falls back to LAUNCH_START_DATE env (used on Day1 itself, before any upload
    exists). Empty string if neither."""
    if con is not None:
        try:
            row = con.execute(
                "SELECT MIN(date) FROM cards WHERE youtube_video_id IS NOT NULL "
                "AND youtube_video_id != ''").fetchone()
            if row and row[0]:
                return str(row[0])[:10]
        except Exception as e:
            log.warning("launch_start_date DB lookup failed: %s", e)
    return os.getenv("LAUNCH_START_DATE", "").strip()


def _launch_intro_directive(today: str, render_style: str,
                            start: str | None = None) -> str | None:
    import datetime as dt
    start = (start or os.getenv("LAUNCH_START_DATE", "")).strip()
    if not start:
        return None
    try:
        d0 = dt.date.fromisoformat(start)
        dnow = dt.date.fromisoformat(today[:10])
        offset = (dnow - d0).days
    except Exception:
        return None
    rf = render_style == "real_footage"
    # PD 2026-06-09: '어둡다'는 루미넌스가 아니라 **찍힌 시간(`tod`)**으로 본다.
    _day1_time = (" 첫날(Day1)은 **낮/노멀 시점(`tod`=낮)** 클립으로 — 늦은 저녁/밤(`tod`=저녁/밤) 클립은 피해라."
                  if offset == 0 else
                  " 저녁/밤(`tod`=저녁/밤) 클립도 OK — '저녁엔 이래요!' 식으로 시간대를 살려도 좋다(낮 클립과 섞을 땐 시점 명시).")
    inter = (" 런칭=소개 회차이니 둘이 뽀뽀·핥기·장난·나란히 붙기 등 **서로 상호작용**하는 "
             "순간을 우선 골라 관계를 보여줘라(솔로 컷 나열 금지). "
             "⚠️ 클립은 **둘이 한 프레임에 같이 있는(`both:true`) 클립을 최우선**으로(혼자 있는 클립 지양; "
             "기준작 ep_20260519: 둘이 나란히 걷고 붙어있음)." + _day1_time +
             " 캡션 톤은 **vlog 캐주얼 우대**"
             "(1인칭·친근, 동물농장 나레이터체보다), 단 단순한 묘사 금지 — 위트·속마음으로 풍부하게.")
    # EP1 '첫 만남'처럼 캐릭터가 직접 자기소개하는 포맷 — 두 레인 다 가능(PD 2026-06-07:
    # EP1-03도 사실 rf 실사인데 스티커 입히려 i2v를 거친 것뿐. rf=실제 클립 + 1인칭 펫
    # 자기소개 캡션, av=상상 연출 + 자기소개). 날짜별 주인공에 맞춘 자기소개 예시.
    _greet = {0: "'안녕! 나는 랴니예요(11살)', '나는 레오예요(사춘기 고양이)' 둘 다 인사",
              1: "'안녕! 나는 레오예요! 사춘기 장난꾸러기 고양이예요'",
              2: "'안녕! 나는 랴니예요! 11살 누나예요'"}.get(offset, "")
    ep1 = (f" ⚠️ 이 회차는 **반드시 캐릭터 자기소개 회차**다 (EP1 '첫 만남' 포맷): 캐릭터가 "
           f"자기 이름·나이·성격을 **직접 소개**한다({_greet}). **개그·사건·플롯 중심 금지** — "
           f"few-shot 예시(높은 점수 개그들)는 톤·리듬 참고용일 뿐, 반드시 자기소개 구조를 따르라. "
           f"제목/스토리가 '레오 회 도둑' 같은 개그면 런칭 자기소개가 아니다(틀림). "
           + ("rf=실제 클립에 **1인칭 펫 자기소개 캡션**을 얹어라(실제 펫이 인사하는 진정성)."
              if rf else "av=상상 연출로 캐릭터가 등장해 **자기소개**(개그 플롯 아님)."))
    if offset == 0:  # Day 1 — 둘 함께 채널 첫인사
        return ("[런칭 Day1 — 둘 함께 첫인사] 채널 첫 등장. 랴니(11살 의젓한 누나/엄마)와 "
                "레오(사춘기 장난꾸러기 아들) **둘을 함께** 소개하는 따뜻한 첫인사 + 여름 시즌 "
                "가벼운 훅." + ep1 + inter)
    if offset == 1:  # Day 2 — 레오 집중
        return ("[런칭 Day2 — 레오 집중 소개] 오늘은 **레오** 중심. 장난꾸러기·사냥꾼·매복 전문, "
                "2025-11-15 떠돌이로 구조돼 랴니를 엄마로 여기는 origin. " + ep1 +
                ("**과거⇄현재 메모리레인**: 아기/구조 직후 레오 아카이브 클립(archive_videos) → "
                 "지금은 사춘기 고양이. 시점 명시 필수('구조된 날', '지금은'). 과거를 꺼내면 현재로 의미 연결."
                 if rf else " 레오의 성격·구조 origin을 상상 연출로. 랴니는 보조.") + inter)
    if offset == 2:  # Day 3 — 랴니 집중
        return ("[런칭 Day3 — 랴니 집중 소개] 오늘은 **랴니** 중심. 의젓·현명한 누나, "
                "**수영을 아주 잘하는(펠프스급) 면모**(물 공포 아님). " + ep1 +
                ("**과거⇄현재 메모리레인**: 과거 랴니 아카이브(archive_videos) → 지금 11살. "
                 "시점 명시 필수. 과거를 꺼내면 현재로 의미 연결. 물놀이 클립이 **실제 있을 때만** "
                 "수영 강조(없으면 물 얘기 억지로 넣지 마라)."
                 if rf else " 랴니의 의젓함·물 좋아하는 면을 상상 연출로. 레오는 보조.") + inter)
    return None


# Human labels for milestone tags (the DB stores machine tags; the directive speaks Korean).
_MILESTONE_LABEL = {
    "leo_adoption_anniversary": "레오 입양 기념일",
    "channel_anniversary": "채널 개설 기념일",
    "leo_birthday": "레오 생일",
    "ryani_birthday": "랴니 생일",
    "children_day": "어린이날",
}


def _milestone_directive(con: sqlite3.Connection, today: str, render_style: str) -> str:
    """A dated milestone (adoption anniversary / birthday / channel anniversary) is a
    ONCE-A-YEAR can't-miss hook — unlike season, which is optional flavor. So on its date a
    milestone FORCES a memory-lane directive, so the arc never again ships generic daily
    content on Leo's adoption day while the first-day footage sits unused (PD 2026-11-16:
    "레오가 작년 11/15에 왔는데 그날 첫날 내용으로… 이미 다 아는 정보인데 왜 안 써"). Fires below
    PD /concept (PD still wins) but above season-plan, and independent of ARC enabled() — a
    birthday is a birthday even with the showrunner off. '' when today is no milestone.
    Kill switch MILESTONE_FORCE=0."""
    import datetime as _dt
    if os.getenv("MILESTONE_FORCE", "1") == "0":
        return ""
    try:
        d = _dt.date.fromisoformat(today[:10])
    except Exception:
        return ""
    try:
        rows = con.execute(
            "SELECT tag, subjects_csv, notes, memory_lane_default_variant "
            "FROM milestones WHERE month=? AND day=?", (d.month, d.day)).fetchall()
    except Exception as e:  # noqa: BLE001
        log.warning("milestone lookup failed: %s", e)
        return ""
    if not rows:
        return ""
    labels = " · ".join(_MILESTONE_LABEL.get(r[0], r[0]) for r in rows)
    notes = "; ".join((r[2] or "").strip() for r in rows if (r[2] or "").strip())
    subjects = ",".join(sorted({s for r in rows for s in (r[1] or "").split(",") if s}))
    rf = render_style == "real_footage"
    era = (
        "해당 시점(입양 첫날/과거/아기 시절)의 **아카이브 footage를 반드시 캐스팅**해 지금과 "
        "side_by_side로 대조하는 메모리레인으로 — 캡션에 시점을 또렷이 명시(예: '그때, 1년 전' ↔ "
        "'지금'). 실제 과거 클립이 있으니 임의 메모리레인이 아니라 바로 그 시점을 꺼내라."
        if rf else
        "과거(입양 첫날/아기 시절)를 상상+아카이브 레퍼런스로 재현해 현재와 대조하라 — 시점을 또렷이."
    )
    return (
        f"[기념일 강제 컨셉 — 이 방향을 최우선으로] ★오늘은 {labels}. 이 날을 정면 훅/제목으로 "
        f"다뤄라(일반 일상 금지). {era} 대상: {subjects or 'leo,ryani'}. "
        f"{('참고: ' + notes) if notes else ''} (캐릭터 사실·자산 충실도는 그대로.)"
    )


def next_directive(con: sqlite3.Connection, *, today: str, render_style: str) -> str:
    """Showrunner directive for THIS episode: what it should contribute to the
    shared arc, given the rolling plan + what already aired. Injected into the
    lane's writer. Empty string on failure (writer just falls back to grounded)."""
    # An explicit board-bot re-render direction is PD's top authority — it wins over
    # everything, ARC on or off. It travels via env (set on the re-render subprocess)
    # rather than the date-scoped pd_concept_directives table, so it is per-process:
    # two concurrent same-lane re-renders each carry their OWN direction with no
    # collision, and it is never blocked by the "earliest applicable date" guard (that
    # guard belongs to the passive /concept-for-future-batch flow, not to re-rolling an
    # existing slot on demand).
    _rr = os.environ.get("PD_RERENDER_DIRECTIVE", "").strip()
    if _rr:
        return ("[PD 지정 컨셉 — 이 방향을 최우선으로] " + _rr +
                " (단 캐릭터 사실/자산 충실도는 그대로 지켜라.)")
    # PD-scheduled concept (/concept <date> <text>) — highest priority, applies
    # even when ARC is off (it's PD's explicit instruction for that date).
    pd = get_concept_directive(con, today)
    if pd:
        return ("[PD 지정 컨셉 — 이 방향을 최우선으로] " + pd +
                " (단 캐릭터 사실/자산 충실도는 그대로 지켜라.)")
    # A dated milestone (adoption anniversary / birthday) FORCES its concept — a once-a-year
    # hook is not optional flavor. Fires even when ARC is off (a birthday is a birthday), but
    # still yields to an explicit PD /concept above. Season stays optional in the plan below.
    ms = _milestone_directive(con, today, render_style)
    if ms:
        return ms
    if not enabled():
        return ""
    # Launch-week intro overlay takes precedence (deterministic — no LLM
    # re-hallucination during the critical first impressions).
    overlay = _launch_intro_directive(today, render_style,
                                      start=_launch_start_date(con))
    if overlay:
        return overlay
    try:
        plan = get_or_refresh_plan(con, today)
        prior = series_so_far(con, n=12)
        system = (
            "너는 'Ryani & Leo' showrunner다. 아래 '시즌 플랜'과 '지금까지의 "
            f"시리즈'를 보고, 오늘의 {render_style} 에피소드가 시리즈상 무엇을 "
            "해야 할지 1-3문장 한국어 디렉티브로 줘라. 구체적 컨셉을 못박지 말고 "
            "'방향'만(예: 이번엔 레오의 호기심 떡밥을 한 단계 진전 / 랴니와의 관계 "
            "에 작은 변화). 자산에 없는 걸 강요하지 말고 유연하게. "
            "캐릭터 성격·능력·공포는 아래 CHARACTER_FACTS에 있는 것만(없는 트레잇 발명 금지). "
            "디렉티브 텍스트만 출력.\n" + CHARACTER_FACTS + _learned_facts(con)
        )
        user = json.dumps({"today": today, "render_style": render_style,
                           "season_plan": plan, "series_so_far": prior},
                          ensure_ascii=False)
        from agents.llm_cascade import call_text_cascade
        d = call_text_cascade(system, user, max_tokens=400).strip()
        return _strip_fence(d)
    except Exception as e:
        log.warning("next_directive failed: %s", e)
        return ""


def _strip_fence(txt: str) -> str:
    if txt.startswith("```"):
        txt = txt.split("\n", 1)[1] if "\n" in txt else txt[3:]
        if txt.rstrip().endswith("```"):
            txt = txt.rstrip()[:-3]
    return txt.strip()
