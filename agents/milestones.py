"""Pet "첫 경험" milestone grounding (PD 2026-12-01).

Makes "첫 ○○" a VERIFIABLE fact instead of an unverifiable superlative we must forbid:
observe the earliest clip of an experience per pet from footage, persist it as a milestone,
and let the generator claim "첫 눈 / 첫 드라이브" ONLY when this episode uses that milestone
clip (Giri caps unverified claims). Mirrors agents/geo.py: observe → ground → persist → verify.

OUR RECORD IS THE TRUTH (PD): the earliest clip WE have of an experience is "첫" — no "(기록상)"
hedging. We only claim what our footage supports, and we say it plainly.

CANON GUARD (PD): never record a "첫" that CHARACTER_FACTS contradicts. Ryani is the lifelong
original (water-maniac, loves snow/ice-sled, veteran of outings) — common experiences are NOT
her firsts, so she is excluded from this taxonomy. Leo (joined 2025 autumn) is the newcomer whose
firsts are real. This is the same "no grounding on a FALSE premise" rule the geo work established.
"""
from __future__ import annotations
import os, sqlite3, datetime as dt, re

# Fixed taxonomy (start safe — low false-positive; extend later). Each: KO label + the cues we
# detect it by from the clip's EXISTING tags (no new VLM call — PD: 무료 경로 우선). Snow cues
# avoid bare "눈" (= eye); water/beach lean on activity='swimming' + geo_water='ocean' (grounded).
TAXONOMY: dict[str, dict] = {
    "snow":  {"ko": "눈", "cues": ("눈밭", "눈사람", "눈놀이", "설경", "첫눈", "눈 내", "눈이 쌓",
                                   "눈 속", "눈 위", "snow", "눈 구경")},
    "beach": {"ko": "바다", "cues": ("바다", "해변", "해안", "모래사장", "백사장", "beach"),
              "geo_water": "ocean"},
    "water": {"ko": "물놀이", "cues": ("물놀이", "계곡", "개울", "splash"), "activity": ("swimming",)},
    "leaf":  {"ko": "낙엽", "cues": ("낙엽", "단풍", "leaf", "autumn leaves")},
    "drive": {"ko": "드라이브", "cues": ("드라이브", "카시트", "차 안", "차에서", "car ride", "보닛")},
    "sled":  {"ko": "눈썰매", "cues": ("눈썰매", "썰매", "sled")},
}

# CHARACTER_FACTS-driven: pets that have canonically DONE an experience lifelong → not a "first".
# Ryani = original/lifelong (water-maniac, loves snow/ice-sled, outing veteran) → excluded from
# the whole common taxonomy; her "firsts" for these don't exist. Leo = newcomer → eligible.
CANON_NO_FIRST: dict[str, set[str]] = {
    "ryani": {"snow", "beach", "water", "leaf", "drive", "sled"},
}

PETS = ("leo", "ryani")


def ensure_table(con: sqlite3.Connection) -> None:
    con.execute("""
        CREATE TABLE IF NOT EXISTS pet_milestones (
            pet          TEXT NOT NULL,
            experience   TEXT NOT NULL,
            first_date   TEXT,
            first_asset_id TEXT,
            evidence     TEXT,
            confidence   REAL,
            created      TEXT,
            PRIMARY KEY (pet, experience)
        )""")
    con.commit()


def _clip_text(row) -> str:
    keys = ("notes", "pd_notes", "activity", "location_tag", "geo_place")
    parts = []
    for k in keys:
        try:
            v = row[k]
        except Exception:
            v = None
        if v:
            parts.append(str(v))
    return " ".join(parts).lower()


def _subjects(row) -> list[str]:
    try:
        csv = (row["subjects_csv"] or "")
    except Exception:
        csv = ""
    return [s.strip().lower() for s in csv.split(",") if s.strip()]


def detect_experiences(row) -> list[tuple[str, str, float]]:
    """From a clip's EXISTING tags, which experiences does it show? Returns
    [(experience, evidence, confidence)]. Free — no VLM. Conservative cues."""
    text = _clip_text(row)
    try:
        gw = (row["geo_water"] or "").lower()
    except Exception:
        gw = ""
    try:
        act = (row["activity"] or "").lower()
    except Exception:
        act = ""
    out: list[tuple[str, str, float]] = []
    for exp, spec in TAXONOMY.items():
        hit = None
        conf = 0.0
        # strongest: grounded geo / structured activity
        if spec.get("geo_water") and gw == spec["geo_water"]:
            hit, conf = f"geo_water={gw}", 0.9
        elif spec.get("activity") and act in spec["activity"]:
            hit, conf = f"activity={act}", 0.85
        else:
            cue = next((c for c in spec["cues"] if c.lower() in text), None)
            if cue:
                hit, conf = f"cue:{cue}", 0.6
        if hit:
            out.append((exp, hit, conf))
    return out


def backfill(con: sqlite3.Connection, *, min_conf: float = 0.6) -> dict:
    """Scan all video clips oldest-first; record the EARLIEST clip per (pet, experience) as the
    milestone, respecting the canon guard and requiring the pet to be IN the clip. Idempotent
    (REPLACE keeps the earliest). Returns a summary. Free — reads existing tags only."""
    ensure_table(con)
    rows = con.execute(
        "SELECT asset_id, captured_iso, subjects_csv, activity, notes, pd_notes, "
        "location_tag, geo_place, geo_water FROM assets "
        "WHERE kind='video' AND captured_iso IS NOT NULL AND captured_iso!='' "
        "ORDER BY captured_iso ASC").fetchall()
    best: dict[tuple[str, str], dict] = {}
    for r in rows:
        date = (r["captured_iso"] or "")[:10]
        if not date:
            continue
        subs = _subjects(r)
        exps = [(e, ev, c) for (e, ev, c) in detect_experiences(r) if c >= min_conf]
        if not exps:
            continue
        for pet in subs:
            if pet not in PETS:
                continue
            # Canon existence guard: a clip BEFORE a pet joined (Leo ~2025-09) tagged with that
            # pet is a pre-era mis-tag (the recurring "2024 클립의 '레오'→'원두'"). It cannot be
            # that pet's "first" — skip. Same grounding the존재-시점 gate uses.
            try:
                from agents import canon as _canon
                if not _canon.pet_exists_on(pet, r["captured_iso"]):
                    continue
            except Exception:
                pass
            for exp, ev, conf in exps:
                if exp in CANON_NO_FIRST.get(pet, set()):
                    continue  # canon: not a first for this pet
                key = (pet, exp)
                if key not in best:  # rows are oldest-first → first seen = earliest
                    best[key] = {"date": date, "asset": r["asset_id"], "ev": ev, "conf": conf}
    now = dt.datetime.now().isoformat(timespec="seconds")
    for (pet, exp), m in best.items():
        con.execute(
            "INSERT OR REPLACE INTO pet_milestones "
            "(pet, experience, first_date, first_asset_id, evidence, confidence, created) "
            "VALUES (?,?,?,?,?,?,?)",
            (pet, exp, m["date"], m["asset"], m["ev"], m["conf"], now))
    con.commit()
    return {"recorded": len(best), "milestones": {f"{p}:{e}": m["date"] for (p, e), m in best.items()}}


def list_milestones(con: sqlite3.Connection) -> list[dict]:
    try:
        ensure_table(con)
        return [dict(r) for r in con.execute(
            "SELECT pet, experience, first_date, first_asset_id FROM pet_milestones "
            "ORDER BY pet, first_date").fetchall()]
    except Exception:
        return []


def milestones_block(con: sqlite3.Connection, episode_asset_ids: list[str] | None = None) -> str:
    """Generator-side: the verified firsts, and — if this episode's clips are given — WHICH are
    claimable as '첫' this episode (the episode uses the milestone clip). Injected into the
    Cameraman front source so the Writer claims '첫' only when grounded."""
    ms = list_milestones(con)
    if not ms:
        # Lazy build on first use (free — reads existing tags). A periodic/nightly refresh (geo
        # pattern) picks up new clips later; milestones are historical EARLIESTS so they rarely
        # change once set. RF_MILESTONES_LAZY_BACKFILL=0 disables the on-empty build.
        if os.getenv("RF_MILESTONES_LAZY_BACKFILL", "1") != "0":
            try:
                backfill(con)
                ms = list_milestones(con)
            except Exception:
                ms = []
    if not ms:
        return ""
    ep = set(episode_asset_ids or [])
    lines = ["## 🥇 검증된 '첫' 마일스톤 (우리 기록상 최초 — 이게 진실이다):"]
    for m in ms:
        ko = TAXONOMY.get(m["experience"], {}).get("ko", m["experience"])
        pet_ko = "레오" if m["pet"] == "leo" else "랴니"
        claimable = (not ep) or (m["first_asset_id"] in ep)
        tag = "" if not ep else ("  ← 이 회차에 그 클립 있음 → '첫' 써도 됨" if claimable
                                 else "  (이 회차엔 그 클립 없음 → '첫' 금지)")
        lines.append(f"- {pet_ko}의 첫 {ko}: {m['first_date']} ({m['first_asset_id']}){tag}")
    lines.append("★ 규칙: '첫/처음/최초'는 **위 마일스톤에 있고 이 회차가 그 클립을 쓸 때만** 써라. "
                 "그 외 '첫' 주장은 금지 — 대신 시기/행동으로(우리 기록에 없으면 처음인지 알 수 없다). "
                 "날씨 '첫눈'(계절)·canon(레오 합류 첫날 등)은 예외.")
    return "\n".join(lines)


# --- Giri-side deterministic verification -------------------------------------------------
_FIRST_TOKENS = ("첫", "처음", "최초", "생애 첫", "생애첫", "first-ever", "first ever", "데뷔")
# season/weather or canon firsts that are legitimately verifiable independent of our ledger.
_FIRST_EXEMPT = ("첫눈", "합류 첫날", "입양 첫날", "만난 첫날", "온 첫날")


def first_claims(text: str) -> list[str]:
    """Surface '첫 <experience>' superlative claims in a title/caption blob (for Giri).
    HIGH-PRECISION on purpose (a false positive = a false reject): fire ONLY when a first-token
    (첫/처음/최초…) co-occurs with a KNOWN taxonomy experience, and never on the weather/canon
    exemptions. A bare '첫' with no recognized experience is left to Giri's LLM, not capped here."""
    t = text or ""
    tl = t.lower()
    if not any(tok in t for tok in _FIRST_TOKENS):
        return []
    claims = []
    for exp, spec in TAXONOMY.items():
        if not (spec["ko"] in t or any(c.lower() in tl for c in spec["cues"])):
            continue
        # exempt: '첫눈' = the season's first snowfall (weather), not a pet's first-ever snow.
        # (a spaced '첫 눈' about a pet is NOT exempt.)
        if exp == "snow" and "첫눈" in t and "첫 눈" not in t:
            continue
        if any(ex in t for ex in _FIRST_EXEMPT):
            # canon firsts (합류/입양/만난 첫날) are legitimately verifiable — don't cap.
            continue
        claims.append(exp)
    return claims


def claim_is_grounded(con: sqlite3.Connection, pet: str, exp: str,
                      episode_asset_ids: list[str]) -> bool:
    """True iff a '첫 <exp>' claim for `pet` is backed by a milestone whose clip this episode uses."""
    if exp == "_generic":
        return False
    try:
        ensure_table(con)
        r = con.execute(
            "SELECT first_asset_id FROM pet_milestones WHERE pet=? AND experience=?",
            (pet, exp)).fetchone()
    except Exception:
        return False
    if not r or not r[0]:
        return False
    return r[0] in set(episode_asset_ids or [])
