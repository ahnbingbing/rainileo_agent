"""Macro Reviewer agent (PD 2026-06-13).

A SECOND opinion that complements Giri (single-episode, post-render, tactical QC).
The Reviewer is MACRO + audience-aware: it reads real YouTube comments, recent
performance, and the LAST ~7 days of episodes, and judges a Writer DRAFT for
audience-fit and FRESHNESS (is this too similar to what we already shipped?). Its
feedback flows back to the Writer for up to N rewrites, and its macro guidance is
also injected into the Writer's initial draft.

Public API:
  fetch_macro_context(con, days=7) -> dict          # once per run; cache it
  macro_context_text(ctx) -> str                    # compact text for prompts
  run_reviewer(drafts, ctx, lane) -> dict           # {pass, rewrite_directive, macro_notes}

All sources are best-effort: on a cold start (no uploads / no comments) the context
is empty and the Reviewer passes (never blocks the very first episodes).
"""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import datetime as dt
from pathlib import Path

log = logging.getLogger("agents.reviewer_macro")
ROOT = Path(__file__).resolve().parent.parent

# PD 2026-06-16: motif-level dedup for ai_vtuber. The footage-overlap (vhash)
# check is blind for AV (generated cuts have no real-clip (location,activity)
# tags → comparable=0), so AV dedup relied entirely on the LLM's text opinion —
# which inconsistently caught "바닷가" but passed a "분수→모래성/바다" re-run. This
# adds a deterministic guard: if the candidate's title/logline shares ≥N salient
# motif tokens with a recently-PUBLISHED episode, flag it as a theme repeat.
_MOTIF_STOP = {
    "랴니", "레오", "랴니의", "레오의", "ryani", "leo", "vs", "the", "and", "with",
    "오늘", "오늘도", "우리", "아기", "첫", "도전", "도전기", "이야기", "시간", "그리고",
    "함께", "되는", "하는", "이번", "에피소드", "shorts", "short",
    # generic time/place/activity words — too common to signal a theme repeat
    # (a second 산책 episode is fine; a second 카페-도둑-레오 episode is not).
    "산책", "공원", "여름", "겨울", "봄", "가을", "하루", "아침", "저녁", "오후",
    "집", "거실", "주방", "마음", "각자", "동행", "리듬", "순간", "방식", "기다림",
    # generic adnominals/connectives/quantifiers — a shared "같은"/"다른" is NOT a theme repeat (it
    # fired a spurious 구별-테마 쿨다운 on '같은 집, 각자의 겨울' → needless rewrite churn). The
    # tokenizer grabs any ≥2-char Hangul run, so numeral+particle connectors ('하나로' = 하나+로,
    # "with one ~") and bare quantifiers leak in as if they were distinctive PROPS. They're
    # structural filler, not motifs — exclude them (PD 2026-12-05, '하나로' false-reject).
    "같은", "다른", "모든", "어떤",
    "하나로", "하나", "둘이", "모두", "전부", "가득", "그대로", "제대로",
    # abstract/stock-phrase nouns — '세상 다 가졌어요' / '최고의 모습' are stock captions, not a
    # distinctive 소재 reused; they tripped the cooldown on incidental overlap.
    "세상", "세계", "모습", "표정", "최고", "진짜", "완전", "대박", "느낌",
}
# Channel-constant pet names carry a particle in almost every title ('레오가'/'랴니는'/'레오를'),
# and the ≥2-char tokenizer keeps the name+josa as ONE token the bare "레오"/"랴니" stopword misses
# — so '레오가' tripped a spurious 구별-테마 쿨다운 (same class as '하나로'). Generate every
# name+josa form so the names never read as a distinctive 소재 (PD 2026-12-05).
_MOTIF_STOP |= {n + j for n in ("랴니", "레오") for j in (
    "", "가", "는", "도", "를", "을", "와", "과", "랑", "이랑", "에게", "한테", "에겐",
    "의", "이", "야", "아", "만", "까지", "부터", "처럼", "보다", "네", "넨", "은", "랜")}
# Korean sentence-final predicate (verb/adjective) inflections. A reused PROP/소재 is a NOUN
# (곶감꼭지·수영·제습기·카페), never a conjugated verb — but the ≥2-char tokenizer grabs
# '가졌어요'/'지켜봤습니다'/'기다렸거든요' as if they were motifs, so a shared verb-ending trips a
# spurious 구별-테마 쿨다운. Strip these forms (PD 2026-12-05). Noun props never match these tails.
_MOTIF_VERB_END = re.compile(
    r"(어요|아요|에요|예요|거든요?|습니다|았어요?|었어요?|였어요?|했어요?|해요|네요|더라|"
    r"잖아요?|겠어요?|봤어요?|봤다|았다|었다|였다|했다|한다|된다|냈다|"
    # verb ADNOMINAL/continuative forms ('시작하는'/'기다리는'/'달려가는'/'지켜보던') — a 하-verb or
    # motion-verb stem + 는/던; also still a conjugated verb, never a noun prop. (PD 2026-12-05)
    r"하는|하던|하며|하고|하기|가는|오는|리는|지는|기는|드는|치는|우는|뜨는|타는|자는|쉬는|"
    r"노는|찾는|주는|보는|나는|사는|대는|미는|드리는|리던|지던|가던|오던|보던)$")
_MOTIF_MIN_SHARED = 2  # ≥ this many shared salient tokens = a theme repeat


def _motif_tokens(text: str) -> set:
    """Salient motif tokens from a title/logline: Hangul runs ≥2 chars and
    English words ≥4 chars, minus channel-constant stopwords (랴니/레오/…)."""
    if not text:
        return set()
    toks = re.findall(r"[가-힣]{2,}|[A-Za-z]{4,}", text.lower())
    return {t for t in toks if t not in _MOTIF_STOP and not _MOTIF_VERB_END.search(t)}


def motif_overlap(drafts: list, ctx: dict) -> dict:
    """Best theme-overlap between any candidate draft and any recently-published
    episode. Returns {shared:set, episode:str} for the strongest match (≥
    _MOTIF_MIN_SHARED shared tokens), else {shared:set(), episode:''}."""
    recent = (ctx or {}).get("recent_episodes") or []
    if not recent or not drafts:
        return {"shared": set(), "episode": ""}
    ep_tokens = []
    for ep in recent:
        toks = _motif_tokens(str(ep.get("title", ""))) | _motif_tokens(str(ep.get("oneliner", "")))
        if toks:
            ep_tokens.append((ep.get("title", ""), toks))
    best = {"shared": set(), "episode": ""}
    for c in drafts:
        t = c.get("title")
        t = t.get("ko") if isinstance(t, dict) else (t or "")
        cand = _motif_tokens(t) | _motif_tokens(c.get("narrative_oneliner", ""))
        for cut in (c.get("cuts") or [])[:6]:
            cand |= _motif_tokens(cut.get("beat") or "")
        for ep_title, toks in ep_tokens:
            shared = cand & toks
            if len(shared) > len(best["shared"]):
                best = {"shared": shared, "episode": ep_title}
    return best


# PD 2026-06-30: freshness vs PUBLISHED-only (above) deliberately ignores unreleased
# renders so we don't reject a concept no viewer has seen. But a DISTINCTIVE signature
# gimmick (a specific named prop like 곶감꼭지) shipped twice within two weeks reads as a
# re-run even before the first is public — PD flagged exactly this (a 4th 곶감꼭지 episode
# passed because the earlier ones weren't public). This is the narrow refinement: for
# STRONG distinctive signals only, also dedup against recently RENDERED/SCHEDULED cards.
# Substring-aware so 곶감 ⊂ 곶감꼭지 matches (plain token sets miss it).
def _recent_rendered_signatures(con, days: int) -> list[tuple]:
    try:
        cutoff = con.execute(
            "SELECT strftime('%Y-%m-%dT%H:%M:%SZ','now', ?)", (f"-{days} days",)).fetchone()[0]
        rows = con.execute(
            "SELECT payload_json, theme FROM cards "
            "WHERE state IN ('rendered','approved','published') "
            "AND COALESCE(updated_at, created_at) >= ? "
            "ORDER BY COALESCE(updated_at, created_at) DESC LIMIT 80", (cutoff,)).fetchall()
    except Exception:
        return []
    out = []
    for pj, theme in rows:
        try:
            pl = json.loads(pj or "{}")
        except Exception:
            pl = {}
        title = pl.get("title") or theme or ""
        if isinstance(title, dict):
            title = title.get("ko") or ""
        # TITLE-only (PD 2026-06-30): the title names the episode's TOPIC, where a
        # distinctive prop (곶감꼭지/제습기) lives. The action/oneliner fields are full of
        # generic pet-video vocabulary (엉덩이/카메라/실룩이며) shared by EVERY episode →
        # they made this a false-positive machine. Title-only keeps the signal clean.
        toks = _motif_tokens(title)
        if toks and title:
            out.append((title, toks))
    return out


def _recent_theme_cluster_hits(con, days: int) -> dict:
    """{theme-cluster → most-recent episode title} for cards AIRED (rendered/approved/published)
    in the last `days` days. Lane-agnostic. This is the CHECKER half of the generator's theme
    cooldown (producer._recent_theme_clusters): the distinctive-TOKEN cooldown below compares
    surface words, so 수영장 vs 바다 vs 계곡 (one '물' theme) never collide and water re-treads
    slip. Canonicalizing the title to its theme CLUSTER catches them. SHORT window (default 3d,
    PD 2026-12-02 "물을 아예 막으면 안 돼 — 3일만") — a broad theme just needs spacing, not a ban,
    unlike a rare distinctive gag (14d). Title-only; cheap."""
    from agents.concept_brainstorm import episode_theme_clusters
    out: dict = {}
    try:
        cutoff = con.execute(
            "SELECT strftime('%Y-%m-%dT%H:%M:%SZ','now', ?)", (f"-{max(1, days)} days",)).fetchone()[0]
        rows = con.execute(
            "SELECT payload_json, theme FROM cards "
            "WHERE state IN ('rendered','approved','published') "
            "AND COALESCE(updated_at, created_at) >= ? "
            "ORDER BY COALESCE(updated_at, created_at) DESC LIMIT 60", (cutoff,)).fetchall()
    except Exception:
        return out
    for pj, theme in rows:
        try:
            pl = json.loads(pj or "{}")
        except Exception:
            pl = {}
        title = pl.get("title") or theme or ""
        if isinstance(title, dict):
            title = title.get("ko") or ""
        # FOOTAGE-GROUNDED: read the aired episode's cluster from its CLIPS (scene_description +
        # geo/activity over its cuts), not just the title — a pool episode the title misses is
        # still caught. con is live here.
        for cl in episode_theme_clusters(con, pl, title_text=title):
            out.setdefault(cl, title)
    return out


def theme_cluster_cooldown(drafts: list, recent_clusters: dict) -> dict:
    """Theme-CLUSTER recency cooldown — the checker twin of producer's propose-time gate. If a
    draft's theme cluster (water/…) AIRED within the short window (recent_clusters from
    _recent_theme_cluster_hits), it's a re-tread the distinctive-token cooldown misses (different
    water word, no shared token). FOOTAGE-GROUNDED: the draft's cluster is read from its CUTS'
    clips (scene_description + geo/activity), not just the title — a pool episode the title
    keyword misses is still caught. Returns {cluster, episode} on a hit, else {}. Spacing nudge
    (rewrite), not a hard ban."""
    if not drafts or not recent_clusters:
        return {}
    from agents.concept_brainstorm import episode_theme_clusters
    con = None
    try:
        con = sqlite3.connect(str(DB_PATH), timeout=30)
    except Exception:
        con = None
    try:
        for c in drafts:
            t = c.get("title")
            t = t.get("ko") if isinstance(t, dict) else (t or "")
            hit = episode_theme_clusters(con, c, title_text=t) & set(recent_clusters)
            if hit:
                cl = sorted(hit)[0]
                return {"cluster": cl, "episode": recent_clusters[cl]}
    finally:
        if con is not None:
            con.close()
    return {}


_SIG_MIN_LEN = 4         # distinctive compound noun; 3-char tokens (패션쇼/레오가) too generic
_SIG_NAME_FRAG = ("레오", "랴니", "leo", "ryani")


def _sig_eligible(t: str) -> bool:
    """A signature token must be a distinctive HANGUL compound ≥4 chars with no pet
    name. Hangul-only deliberately excludes English structural/beat words (develop,
    intro, hook…) and generic English — distinctive props on this channel are Korean
    nouns (곶감꼭지, 제습기, 삼계탕). 'develop' (every card's beat) and conjugated verbs from
    the action field (올라간다·기다린다) were false-positives — so also drop tokens ending in
    다 (verb/adjective forms). A signature is a PROP NOUN, not a verb or a beat name."""
    return (len(t) >= _SIG_MIN_LEN
            and all("가" <= ch <= "힣" for ch in t)
            and not t.endswith("다")
            and not any(n in t for n in _SIG_NAME_FRAG))


def _signature_overlap(cand: set, hist: set) -> set:
    """Distinctive tokens shared by candidate & a history entry, counting substring
    overlap (곶감 ⊂ 곶감꼭지). Only eligible Hangul compounds count (see _sig_eligible)."""
    hits = set()
    for c in cand:
        if not _sig_eligible(c):
            continue
        for h in hist:
            if not _sig_eligible(h):
                continue
            if c == h or c in h or h in c:
                hits.add(c if len(c) <= len(h) else h)
                break
    return hits


def signature_repeat(drafts: list, days: int) -> dict:
    """Best distinctive-signature overlap between any candidate and a recently RENDERED
    card. Opens its own short-lived DB connection (the caller's may be closed by here).
    Returns {token:str, episode:str} for the strongest match, else empty."""
    if not drafts:
        return {"token": "", "episode": ""}
    con = sqlite3.connect(str(DB_PATH), timeout=30)
    try:
        hist = _recent_rendered_signatures(con, days)
    finally:
        con.close()
    if not hist:
        return {"token": "", "episode": ""}
    for c in drafts:
        t = c.get("title")
        t = t.get("ko") if isinstance(t, dict) else (t or "")
        cand = _motif_tokens(t)  # title-only, see _recent_rendered_signatures
        for ep_title, toks in hist:
            hit = _signature_overlap(cand, toks)
            if hit:
                return {"token": sorted(hit, key=len, reverse=True)[0], "episode": ep_title}
    return {"token": "", "episode": ""}


def _published_corpus(con, limit: int) -> list[tuple]:
    """The FULL published/queued title corpus for distinctiveness scoring — "그동안 올린
    ~500편을 RAG로 놓고 본다"(PD 2026-11-17). Unlike _recent_rendered_signatures (a recency
    WINDOW), this is the whole history: it exists only to compute each title-token's document
    frequency (how many episodes ever used it), which is what separates a STAPLE motif (산책·
    낮잠 — in many episodes) from a DISTINCTIVE one (수영 — in a handful). Title-only, same as
    the signature gate. Returns [(title, token_set), …]."""
    try:
        rows = con.execute(
            "SELECT payload_json, theme FROM cards "
            "WHERE state IN ('rendered','approved','published') OR uploaded=1 "
            "ORDER BY COALESCE(updated_at, created_at) DESC LIMIT ?", (limit,)).fetchall()
    except Exception:
        return []
    out = []
    for pj, theme in rows:
        try:
            pl = json.loads(pj or "{}")
        except Exception:
            pl = {}
        title = pl.get("title") or theme or ""
        if isinstance(title, dict):
            title = title.get("ko") or ""
        toks = _motif_tokens(title)
        if toks and title:
            out.append((title, toks))
    return out


def distinctive_theme_cooldown(drafts: list, corpus: list, recent: list,
                               distinctive_max: int) -> dict:
    """Distinctive-theme recency cooldown (PD 2026-11-17, reconciling the 2026-07-05 rule
    that theme-repeat is NOT a hard fail). The freshness unit stays the actual VIDEO, so a
    STAPLE motif (산책·낮잠·간식) recurring with fresh footage still passes. But a DISTINCTIVE
    소재 (수영 — 11-12 published, proposed again 11-17) reads as "또 그거" even with a different
    clip. The CORPUS itself decides staple vs distinctive: a title-token whose document
    frequency across the whole published history is ≤ distinctive_max is 'distinctive'; a
    high-DF token (a daily staple) is exempt — no hand-curated vocab. A distinctive token
    shared between a candidate and an episode published within the cooldown window → fail.
    Returns {token, episode, df} on a hit, else {}."""
    if not drafts or not recent:
        return {}
    from collections import Counter
    df: Counter = Counter()
    for _title, toks in corpus:
        for t in set(toks):
            df[t] += 1
    for c in drafts:
        t = c.get("title")
        t = t.get("ko") if isinstance(t, dict) else (t or "")
        cand = _motif_tokens(t)
        # distinctive = rare in the corpus (but seen at least once — a brand-new token is
        # novel, not a repeat). df==0 (never used) is skipped by the `0 <` guard.
        distinctive = {x for x in cand if 0 < df.get(x, 0) <= distinctive_max}
        if not distinctive:
            continue
        for ep_title, ep_toks in recent:
            hit = distinctive & ep_toks
            if hit:
                tok = sorted(hit, key=lambda z: (df.get(z, 0), -len(z)))[0]  # rarest, then longest
                return {"token": tok, "episode": ep_title, "df": df.get(tok, 0)}
    return {}


DB_PATH = Path(os.getenv("DB_PATH", str(ROOT / "data" / "agent.db"))).resolve()

_CACHE: dict = {}  # keyed by (date, days) so a launch run fetches once


_PUB_CACHE_DDL = """
CREATE TABLE IF NOT EXISTS youtube_published_videos (
    video_id      TEXT PRIMARY KEY,
    title         TEXT,
    description   TEXT,
    published_at  TEXT,
    privacy_status TEXT,
    synced_at     TEXT
)"""


def _ensure_pub_cache(con) -> None:
    con.execute(_PUB_CACHE_DDL)
    con.commit()


def _fetch_published_from_api(max_n: int = 50) -> list[dict] | None:
    """Pull the channel's PUBLIC uploads from the YouTube API (source of truth for
    what the audience has actually seen). Returns dicts, or None if the API is
    unavailable so the caller keeps the existing cache."""
    try:
        from youtube.oauth import get_youtube
        yt = get_youtube()
        ch = yt.channels().list(part="contentDetails", mine=True).execute()
        uploads = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
        pl = yt.playlistItems().list(
            part="contentDetails", playlistId=uploads, maxResults=max_n).execute()
        vid_ids = [it["contentDetails"]["videoId"] for it in pl.get("items", [])]
        if not vid_ids:
            return []
        out: list[dict] = []
        vids = yt.videos().list(part="status,snippet", id=",".join(vid_ids)).execute()
        for v in vids.get("items", []):
            if v.get("status", {}).get("privacyStatus") != "public":
                continue  # drafts + scheduled-private excluded — audience hasn't seen them
            sn = v.get("snippet", {})
            out.append({"video_id": v.get("id"), "title": sn.get("title", ""),
                        "description": (sn.get("description") or "")[:200],
                        "published_at": sn.get("publishedAt", "") or "",
                        "privacy_status": "public"})
        return out
    except Exception as e:
        log.info("YouTube freshness source unavailable: %s", e)
        return None


def sync_published_cache(con, *, ttl_hours: int = 6, force: bool = False) -> int | None:
    """Refresh the local `youtube_published_videos` cache from the API. Skips the
    network call if the cache was synced within `ttl_hours` (unless force). Returns
    the public-video count, or None if the API was unavailable (cache left intact).
    Called lazily by the reviewer and can be scheduled (cron / post-upload) so reviews
    read the DB instead of hitting the API every time."""
    _ensure_pub_cache(con)
    if not force:
        last = con.execute(
            "SELECT max(synced_at) FROM youtube_published_videos").fetchone()[0]
        if last:
            fresh = con.execute(
                "SELECT (strftime('%s','now') - strftime('%s', ?)) < ?",
                (last, ttl_hours * 3600)).fetchone()[0]
            if fresh:
                return None  # cache still warm — no API call
    vids = _fetch_published_from_api()
    if vids is None:
        return None  # API down — keep whatever is cached
    now = con.execute("SELECT strftime('%Y-%m-%dT%H:%M:%SZ','now')").fetchone()[0]
    for v in vids:
        con.execute(
            "INSERT INTO youtube_published_videos"
            "(video_id,title,description,published_at,privacy_status,synced_at) "
            "VALUES(?,?,?,?,?,?) ON CONFLICT(video_id) DO UPDATE SET "
            "title=excluded.title, description=excluded.description, "
            "published_at=excluded.published_at, privacy_status=excluded.privacy_status, "
            "synced_at=excluded.synced_at",
            (v["video_id"], v["title"], v["description"], v["published_at"],
             v["privacy_status"], now))
    # Drop rows no longer public (vetoed / deleted / privated since last sync).
    ids = [v["video_id"] for v in vids]
    if ids:
        con.execute(
            f"DELETE FROM youtube_published_videos WHERE video_id NOT IN "
            f"({','.join('?' * len(ids))})", ids)
    else:
        con.execute("DELETE FROM youtube_published_videos")
    con.commit()
    return len(vids)


def _recent_episodes(con, days: int) -> list[dict]:
    """Recent episodes for freshness / overlap judgement.

    Freshness is judged ONLY against what the audience has actually seen — videos
    LIVE (public) on YouTube — never local drafts or scheduled-private renders. A
    draft counted as "already done" would reject a concept no viewer has seen (it
    rejected a PD-requested 곶감꼭지 because same-day unreleased renders existed).
    Reads the `youtube_published_videos` cache (refreshed lazily via TTL, or by a
    scheduled sync) and enriches each live video with its card's title/oneliner/
    asset_ids by youtube_video_id. If the cache is empty (API never reachable), falls
    back to local cards that are genuinely uploaded AND already public."""
    def _from_card(pj: str, theme: str) -> dict:
        try:
            pl = json.loads(pj or "{}")
        except Exception:
            pl = {}
        title = pl.get("title") or theme or ""
        if isinstance(title, dict):
            title = title.get("ko") or ""
        return {"title": title,
                "oneliner": (pl.get("narrative_oneliner") or "")[:80],
                # PD 2026-11-26: include BOTH halves of a split cut so the freshness/overlap gate
                # isn't blind to a recent episode's secondary clip (same re-use blind spot the
                # launch cooldown had).
                "asset_ids": [a for c in (pl.get("cuts") or [])
                              for a in (c.get("asset_id"), c.get("secondary_asset_id")) if a]}

    out: list[dict] = []
    if os.getenv("REVIEWER_FRESHNESS_YOUTUBE", "1") != "0":
        try:
            sync_published_cache(con)  # lazy TTL refresh — no API call when warm
        except Exception as e:
            log.info("published cache sync skipped: %s", e)
    _ensure_pub_cache(con)
    cutoff = con.execute(
        "SELECT strftime('%Y-%m-%dT%H:%M:%SZ','now', ?)", (f"-{days} days",)).fetchone()[0]
    rows = con.execute(
        "SELECT video_id, title, description, published_at FROM youtube_published_videos "
        "WHERE published_at >= ? ORDER BY published_at DESC LIMIT 60", (cutoff,)).fetchall()
    if rows:
        for vid, ytitle, ydesc, pub in rows:
            card = con.execute(
                "SELECT render_style, theme, payload_json FROM cards "
                "WHERE youtube_video_id=? LIMIT 1", (vid,)).fetchone()
            if card:
                style, theme, pj = card
                e = _from_card(pj, theme)
            else:  # uploaded outside our DB — use the YouTube metadata directly
                style = ""
                e = {"title": ytitle or "", "oneliner": (ydesc or "")[:80], "asset_ids": []}
            out.append({"date": (pub or "")[:10], "lane": style or "", **e, "uploaded": True})
        return out

    # Fallback (cache empty / API never reachable): local cards uploaded AND public.
    try:
        rows = con.execute(
            "SELECT created_at, render_style, theme, payload_json FROM cards "
            "WHERE uploaded=1 AND youtube_video_id IS NOT NULL "
            "AND youtube_publish_at IS NOT NULL "
            "AND youtube_publish_at <= strftime('%Y-%m-%dT%H:%M:%SZ','now') "
            "AND youtube_publish_at >= strftime('%Y-%m-%dT%H:%M:%SZ','now', ?) "
            "ORDER BY youtube_publish_at DESC LIMIT 60", (f"-{days} days",)).fetchall()
        for created, style, theme, pj in rows:
            out.append({"date": (created or "")[:10], "lane": style or "",
                        **_from_card(pj, theme), "uploaded": True})
    except Exception as e:
        log.warning("recent episodes fetch failed: %s", e)
    return out


def _performance(con, limit: int = 12) -> list[dict]:
    try:
        rows = con.execute(
            "SELECT video_id, lane, timeslot, views_48h, retention_pct "
            "FROM video_performance ORDER BY publish_at DESC LIMIT ?", (limit,)).fetchall()
        return [{"video_id": v, "lane": l, "timeslot": t,
                 "views_48h": vi, "retention_pct": r} for v, l, t, vi, r in rows]
    except Exception as e:
        log.info("performance fetch skipped: %s", e)
        return []


def _comments(con, max_videos: int = 6, per_video: int = 8) -> list[str]:
    """Top recent YouTube comments on our last few uploads (audience voice)."""
    if os.getenv("REVIEWER_FETCH_COMMENTS", "1") == "0":
        return []
    vids = []
    try:
        vids = [r[0] for r in con.execute(
            "SELECT youtube_video_id FROM cards WHERE youtube_video_id IS NOT NULL "
            "AND uploaded=1 ORDER BY youtube_publish_at DESC LIMIT ?", (max_videos,)).fetchall()
            if r[0]]
    except Exception:
        vids = []
    if not vids:
        return []
    out: list[str] = []
    try:
        from youtube.oauth import get_youtube
        yt = get_youtube()
        for vid in vids:
            try:
                resp = yt.commentThreads().list(
                    part="snippet", videoId=vid, maxResults=per_video,
                    order="relevance", textFormat="plainText").execute()
                for it in resp.get("items", []):
                    txt = (it["snippet"]["topLevelComment"]["snippet"]
                           .get("textDisplay") or "").strip().replace("\n", " ")
                    if txt:
                        out.append(txt[:160])
            except Exception as e:
                log.info("comments for %s skipped: %s", vid, e)
    except Exception as e:
        log.info("YouTube comments unavailable: %s", e)
    return out[:40]


def fetch_macro_context(con, days: int | None = None) -> dict:
    """Fetch (once, cached) the macro context: recent episodes + performance +
    audience comments. Cold-start safe (empty pieces).

    PD 2026-06-16: the dedup window was a hard 7 days, so a theme already used
    >1 week ago slipped back in (a 'fountain'/'beach' episode re-proposed). Now
    env-tunable via MACRO_REVIEW_DAYS (default 21) so the freshness check looks
    back far enough to catch re-runs."""
    if days is None:
        days = int(os.getenv("MACRO_REVIEW_DAYS", "21"))
    key = (dt.date.today().isoformat() if False else "_run", days)  # no Date.now in tests
    if key in _CACHE:
        return _CACHE[key]
    ctx = {
        "recent_episodes": _recent_episodes(con, days),
        "performance": _performance(con),
        "comments": _comments(con),
        "days": days,
        # PD 2026-11-17 distinctive-theme cooldown inputs: the full-history corpus (for
        # token document-frequency → staple vs distinctive) + the recency window a repeat
        # must fall within. Cheap (title-only); see distinctive_theme_cooldown.
        "published_corpus": _published_corpus(con, int(os.getenv("PUBLISHED_CORPUS_N", "500"))),
        "cooldown_recent": _recent_rendered_signatures(con, int(os.getenv("THEME_COOLDOWN_DAYS", "14"))),
        # PD 2026-12-02 theme-CLUSTER cooldown input: clusters (water/…) aired in the SHORT window
        # (3d), canonicalized so 수영장/바다/계곡 count as one '물' theme the token cooldown misses.
        "theme_cluster_recent": _recent_theme_cluster_hits(
            con, int(os.getenv("THEME_CLUSTER_COOLDOWN_DAYS",
                               os.getenv("RF_THEME_COOLDOWN_DAYS", "3")))),
    }
    _CACHE[key] = ctx
    log.info("macro context: %d recent eps, %d perf rows, %d comments",
             len(ctx["recent_episodes"]), len(ctx["performance"]), len(ctx["comments"]))
    return ctx


def macro_context_text(ctx: dict) -> str:
    """Compact human-readable macro context for the Writer/Reviewer prompts."""
    if not ctx:
        return ""
    lines: list[str] = []
    eps = ctx.get("recent_episodes") or []
    if eps:
        lines.append(f"[최근 {ctx.get('days', 7)}일 에피소드 — 중복 회피용]")
        for e in eps[:20]:
            lines.append(f"- {e['date']} {e['lane']}: {e['title']} | {e['oneliner']}")
    perf = ctx.get("performance") or []
    if perf:
        lines.append("\n[최근 성과 (views_48h / retention%)]")
        for p in perf[:10]:
            lines.append(f"- {p['lane']} {p['timeslot']}: {p['views_48h']} views, "
                         f"{p['retention_pct']}% ret")
    cm = ctx.get("comments") or []
    if cm:
        lines.append("\n[시청자 댓글 (오디언스 목소리)]")
        for c in cm[:20]:
            lines.append(f"- {c}")
    return "\n".join(lines).strip()


def is_empty(ctx: dict) -> bool:
    return not (ctx and (ctx.get("recent_episodes") or ctx.get("performance")
                         or ctx.get("comments")))


_REVIEWER_PROMPT = ROOT / "agents" / "prompts" / "reviewer_agent.md"


# ──────────────────────────────────────────────────────────────────────
# Quantitative visual-overlap (PD 2026-06-13)
# ──────────────────────────────────────────────────────────────────────
# PD: "리뷰어가 볼 것은 컨셉이 아니고 동영상 사이의 유사성이야." — but crucially (PD 2026-07-05)
# the unit is the ACTUAL VIDEO, not the theme: "소재가 문제가 아니라 동일 동영상을 빼는 게 포인트.
# 시간이 다르면 소재가 같아도 다른 내용이잖아." So a cut "repeats" ONLY when it is literally the same
# footage as a recent upload — the SAME asset reused, or a near-identical pixel duplicate. The same
# (location, activity) on a DIFFERENT clip / different era is DIFFERENT content and must pass.
#
# Theme variety is a SELECTION concern (broaden the pool — producer._over_represented biases clip
# picking toward under-used places), NOT a reviewer rejection. The reviewer's job is only "did this
# reuse the same video?". (Earlier this counted (loc,act) over-representation as a repeat — that
# rejected fresh footage of a common home activity and starved RF; reversed here.)
#
# phash calibration: on moving-pet footage a loose threshold false-positives (~17% at 114/256), so
# the pixel-dup check runs only at a TIGHT threshold (high precision) — it confirms "same footage,
# different file". VLM tags cover ~all assets, so this has no iCloud coverage gap.
_VIS_TIGHT = int(os.getenv("REVIEWER_VHASH_TIGHT", "96"))
# A (loc, act) pair counts as over-represented if it is ≥ this share of recent cuts.
# ~15% ≈ 4–5× a uniform baseline (~30 realistic combos), so only genuinely over-used
# pairs flag; (outdoor, walking) at ~10% passes, (home, resting) at ~32% does not.
_OVERUSE_FRAC = float(os.getenv("REVIEWER_OVERUSE_FRAC", "0.15"))
# A LOCATION alone is over-represented if it is ≥ this share of recent cuts. Catches
# "전부 집안" monotony that the (loc,act) check misses (home is ~56% of recent cuts →
# over-used; outdoor ~28% → fine). This is the literal "집/실내" half of PD's complaint.
_LOC_OVERUSE_FRAC = float(os.getenv("REVIEWER_LOC_OVERUSE_FRAC", "0.40"))


def _cut_asset_ids(draft: dict) -> list[str]:
    # PD 2026-11-26: both halves of a split cut (secondary_asset_id) count toward visual overlap.
    return [a for c in (draft.get("cuts") or [])
            for a in (c.get("asset_id"), c.get("secondary_asset_id")) if a]


def visual_overlap(drafts: list, ctx: dict, *, tight: int | None = None) -> dict:
    """Count draft cuts that repeat recently-used footage.

    Returns {comparable, repeats, repeat_ratio, pixel_dups, examples, recent_cuts,
    overused}.
      comparable — draft cuts with a known (location, activity) to judge
      repeats    — of those, how many reuse an OVER-REPRESENTED (location, activity)
                   from recent uploads (drives the override) OR are a tight pixel dup
      pixel_dups — draft cuts confirmed near-IDENTICAL to a recent clip (tight phash)
      overused   — the over-represented (loc, act) pairs and their recent share
    Fail-safe → zeros on any error."""
    empty = {"comparable": 0, "repeats": 0, "repeat_ratio": 0.0, "pixel_dups": 0,
             "examples": [], "recent_cuts": 0, "overused": [], "overused_loc": []}
    try:
        from collections import Counter
        from agents.visual_hash import hamming as _ham
        tt = _VIS_TIGHT if tight is None else tight
        recent_ids = [aid for e in (ctx.get("recent_episodes") or [])
                      for aid in (e.get("asset_ids") or [])]
        draft_ids: list[str] = []
        for d in (drafts or []):
            draft_ids += _cut_asset_ids(d)
        draft_ids = list(dict.fromkeys(draft_ids))  # de-dup, keep order
        if not recent_ids or not draft_ids:
            return empty
        want = set(recent_ids) | set(draft_ids)
        con = sqlite3.connect(str(DB_PATH), timeout=30)
        try:
            ph = "(" + ",".join("?" for _ in want) + ")"
            rows = con.execute(
                f"SELECT asset_id, location_type, activity, vis_phash "
                f"FROM assets WHERE asset_id IN {ph}", list(want)).fetchall()
        finally:
            con.close()
        meta = {a: {"loc": loc, "act": act, "h": h} for a, loc, act, h in rows}
        # OVER-REPRESENTATION: count recent cut (loc,act) frequency; a pair is overused
        # if its share ≥ _OVERUSE_FRAC. (frequency, not membership — see module note.)
        recent_la = [(meta[a]["loc"], meta[a]["act"]) for a in recent_ids
                     if a in meta and meta[a]["loc"] and meta[a]["act"]]
        freq = Counter(recent_la)
        tot_la = sum(freq.values()) or 1
        overused = {la for la, n in freq.items() if n / tot_la >= _OVERUSE_FRAC}
        # location-level over-representation (catches all-one-place monotony)
        loc_freq = Counter(loc for loc, _ in recent_la)
        overused_loc = {loc for loc, n in loc_freq.items()
                        if n / tot_la >= _LOC_OVERUSE_FRAC}
        recent_id_set = set(recent_ids)
        recent_h = [meta[a]["h"] for a in recent_id_set if a in meta and meta[a]["h"]]
        comparable = repeats = pixel_dups = same_clip = 0
        examples: list[dict] = []
        for a in draft_ids:
            m = meta.get(a)
            if not m:
                continue
            comparable += 1
            is_same = a in recent_id_set          # the EXACT clip a recent episode used
            pix = None
            if m["h"] and recent_h:
                pix = min((d for d in (_ham(m["h"], rh) for rh in recent_h)
                           if d is not None), default=None)
            is_pixdup = pix is not None and pix <= tt
            if is_pixdup:
                pixel_dups += 1
            if is_same:
                same_clip += 1
            # PD 2026-07-05: a "repeat" is the SAME ACTUAL FOOTAGE — the exact clip reused, or a
            # near-identical duplicate (tight phash). A (loc,act) THEME match is NOT a repeat: the
            # same activity on a DIFFERENT clip / different era is different content ("시간이 다르면
            # 소재가 같아도 다른 내용"). Theme variety is a SELECTION concern (look across more
            # pools), never a reviewer rejection — the whole point is to exclude the same video.
            if is_same or is_pixdup:
                repeats += 1
                if len(examples) < 4:
                    examples.append({"asset_id": a, "loc": m["loc"], "act": m["act"],
                                     "same_clip": is_same, "pixel_dist": pix})
        return {
            "comparable": comparable,
            "repeats": repeats,
            "repeat_ratio": round(repeats / comparable, 2) if comparable else 0.0,
            "pixel_dups": pixel_dups,
            "same_clip": same_clip,
            "examples": examples,
            "recent_cuts": len(recent_ids),
            "overused": sorted(((f"{loc}/{act}", round(freq[(loc, act)] / tot_la, 2))
                                for (loc, act) in overused),
                               key=lambda x: -x[1]),
            "overused_loc": sorted(((loc, round(loc_freq[loc] / tot_la, 2))
                                    for loc in overused_loc), key=lambda x: -x[1]),
        }
    except Exception as e:
        log.warning("visual_overlap failed: %s", e)
        return empty


def _dominant_salient(asset_ids: list, meta: dict) -> str | None:
    """The single salient activity carried by ≥2 of these assets (the episode's main
    activity), or None. Ambient postures (sitting/looking…) never count."""
    from collections import Counter
    from agents import activity_lexicon as actlex
    c = Counter(meta[a] for a in asset_ids
                if meta.get(a) in actlex.SALIENT_ACTIVITIES)
    if not c:
        return None
    act, n = c.most_common(1)[0]
    return act if n >= 2 else None


def activity_repeat(drafts: list, ctx: dict) -> dict:
    """Footage-diversity ADVISORY (PD pd_selections pick): "같은 활동(산책) 반복 편성 금지 — 비-산책
    신선 소재를 슬롯에 우선". clip/outing-reuse match the same FOOTAGE; this surfaces the same
    ACTIVITY scheduled back-to-back (two different walk clips on consecutive slots).

    ADVISORY ONLY — never flips the verdict. PD 2026-07-05 is explicit that theme/activity variety
    is a SELECTION concern, not a reviewer rejection ("같은 소재라도 다른 클립/시기면 다른 내용"); a hard
    cap here would contradict the standing "three walks is fine" standard (footage_diversity.py). So
    it nudges selection toward non-repeating activity, nothing more.
    Returns {"activity", "episode"} when this draft's dominant salient activity equals the MOST
    RECENT published episode's dominant salient activity; else {}. Fail-safe → {}."""
    try:
        from agents import activity_lexicon as actlex  # noqa: F401 (ensures lexicon importable)
        draft_ids: list[str] = []
        for d in (drafts or []):
            draft_ids += _cut_asset_ids(d)
        draft_ids = list(dict.fromkeys(draft_ids))
        recent = ctx.get("recent_episodes") or []
        if not draft_ids or not recent:
            return {}
        recent_ids = [a for e in recent for a in (e.get("asset_ids") or [])]
        want = set(draft_ids) | set(recent_ids)
        if not want:
            return {}
        con = sqlite3.connect(str(DB_PATH), timeout=30)
        try:
            ph = "(" + ",".join("?" for _ in want) + ")"
            rows = con.execute(
                f"SELECT asset_id, activity FROM assets WHERE asset_id IN {ph}", list(want)).fetchall()
        finally:
            con.close()
        meta = {a: (act or "").strip().lower() for a, act in rows}
        draft_dom = _dominant_salient(draft_ids, meta)
        if not draft_dom:
            return {}
        # recent is ordered most-recent-first; find the latest episode with a dominant salient activity
        for e in recent:
            dom = _dominant_salient(e.get("asset_ids") or [], meta)
            if dom:
                if dom == draft_dom:
                    return {"activity": draft_dom, "episode": e.get("title") or e.get("date") or ""}
                return {}  # most-recent episode's activity differs → no collision
        return {}
    except Exception as e:
        log.info("activity_repeat skipped: %s", e)
        return {}


def run_reviewer(drafts: list, ctx: dict, lane: str, progress_cb=None) -> dict:
    """Macro review of the Writer's draft concept(s). Returns
    {pass: bool, rewrite_directive: str, macro_notes: str}. Cold-start (empty macro
    context) → pass. Fail-safe → pass (never block on a Reviewer error)."""
    if os.getenv("REVIEWER_AGENT", "1") == "0" or is_empty(ctx):
        return {"pass": True, "rewrite_directive": "", "macro_notes": "(macro context empty — pass)"}
    try:
        system = _REVIEWER_PROMPT.read_text(encoding="utf-8")
    except Exception as e:
        log.warning("reviewer prompt unreadable: %s", e)
        return {"pass": True, "rewrite_directive": "", "macro_notes": ""}
    # Compact the drafts to titles + onelines + beats so the Reviewer judges direction.
    def _d(c):
        t = c.get("title")
        t = t.get("ko") if isinstance(t, dict) else (t or "")
        beats = " / ".join((cut.get("beat") or cut.get("action") or "")[:40]
                            for cut in (c.get("cuts") or [])[:6])
        return f"제목: {t}\n한줄: {c.get('narrative_oneliner','')}\n비트: {beats}"
    # PD 2026-06-13: objective visual-overlap — how many draft cuts LOOK like recently
    # used footage (best-frame perceptual-hash distance), independent of the concept text.
    vo = visual_overlap(drafts, ctx)
    vo_line = ""
    if vo["comparable"]:
        vo_line = (f"\n\n[footage 중복 — 객관 지표]\n"
                   f"- 비교가능 컷 {vo['comparable']}개 중 {vo['repeats']}개가 최근 업로드와 "
                   f"**동일한 실제 영상**(같은 클립 {vo.get('same_clip', 0)}개 + 화면동일 "
                   f"{vo['pixel_dups']}개, 중복률 {vo['repeat_ratio']}).\n"
                   f"- 판단 기준은 오직 '같은 실제 영상을 다시 썼는가'다. 테마·장소·활동이 비슷해도 "
                   f"다른 클립이거나 다른 시기면 다른 내용이니 **중복 아님**. 같은 영상 재사용만 교체하라.")
    user = ("[이번 후보 초안]\n" + "\n---\n".join(_d(c) for c in (drafts or [])) +
            "\n\n[채널 거시 컨텍스트]\n" + macro_context_text(ctx) + vo_line +
            "\n\nlane: " + lane + "\n\n위 초안을 거시 관점에서 검수하고 JSON으로 답하라.")
    try:
        from agents.llm_cascade import call_text_cascade
        import re as _re
        txt = call_text_cascade(system, user, max_tokens=500).strip()
        txt = _re.sub(r"^```(?:json)?\s*", "", txt)
        txt = _re.sub(r"\s*```$", "", txt)
        d = json.loads(txt)
        if isinstance(d, list):
            d = next((x for x in d if isinstance(x, dict)), {})
        verdict = {
            "pass": bool(d.get("pass", True)),
            "rewrite_directive": (d.get("rewrite_directive") or "").strip(),
            "macro_notes": (d.get("macro_notes") or "").strip(),
        }
        # PD 2026-06-13: the DECISION criterion is footage similarity, not concept text.
        # So the objective footage-overlap number is decisive at both ends, and the LLM's
        # thematic read only breaks ties in the middle:
        #   • ratio ≥ FAIL_RATIO  → FAIL even if the LLM passed (footage too repetitive)
        #   • ratio ≤ PASS_RATIO  → PASS even if the LLM failed (footage is FRESH — don't
        #     let the LLM churn on "테마가 비슷" when the actual video is different)
        # Both need enough comparable cuts to trust the number.
        min_cmp = int(os.getenv("REVIEWER_VHASH_MIN_COMPARABLE", "2"))
        fail_ratio = float(os.getenv("REVIEWER_VHASH_FAIL_RATIO", "0.5"))
        pass_ratio = float(os.getenv("REVIEWER_VHASH_PASS_RATIO", "0.34"))
        pass_min_cmp = int(os.getenv("REVIEWER_VHASH_PASS_MIN_COMPARABLE", "3"))
        if (verdict["pass"] and vo["comparable"] >= min_cmp
                and vo["repeat_ratio"] >= fail_ratio):
            verdict["pass"] = False
            od = (f"footage 중복 과다: 비교 {vo['comparable']}컷 중 {vo['repeats']}컷이 최근 "
                  f"업로드와 **동일한 실제 영상** 재사용(같은 클립 {vo.get('same_clip', 0)}, 화면동일 "
                  f"{vo['pixel_dups']}컷, 중복률 {vo['repeat_ratio']}). 해당 컷을 다른 실제 클립으로 교체하라.")
            verdict["rewrite_directive"] = (
                (verdict["rewrite_directive"] + " " if verdict["rewrite_directive"] else "") + od)
            verdict["macro_notes"] = (verdict.get("macro_notes") or "") + " [vhash-override:fail]"
            log.info("reviewer vhash override → fail (ratio=%s comparable=%d)",
                     vo["repeat_ratio"], vo["comparable"])
        elif (not verdict["pass"] and (
                (vo["comparable"] >= pass_min_cmp and vo["repeat_ratio"] <= pass_ratio)
                # ZERO over-used cuts = fully fresh footage. Pass even on a thin (1-2 cut)
                # draft — otherwise a draft that collapses to 1 distinct clip can never
                # clear the comparable≥3 bar and the over-strict LLM churns it forever.
                or (vo["comparable"] >= 1 and vo["repeats"] == 0))):
            verdict["pass"] = True
            verdict["rewrite_directive"] = ""
            verdict["macro_notes"] = ((verdict.get("macro_notes") or "")
                                      + f" [vhash-override:pass — footage fresh, "
                                        f"중복률 {vo['repeat_ratio']} ({vo['repeats']}/{vo['comparable']})]")
            log.info("reviewer vhash override → pass (fresh footage ratio=%s repeats=%d comparable=%d; "
                     "LLM theme-reject demoted)", vo["repeat_ratio"], vo["repeats"], vo["comparable"])
        # PD 2026-06-16: motif-level dedup in BOTH lanes. The footage-overlap check
        # is clip-level, so the SAME concept with slightly different clips passes —
        # that's how "카페-도둑-레오-기다리는-랴니" shipped repeatedly (and 분수→모래성
        # for AV where vhash is blind entirely). Theme repeat is an INDEPENDENT fail:
        # even with fresh footage, reusing a recently-PUBLISHED episode's salient
        # motifs demotes to fail so the rewrite loop diversifies.
        # PD 2026-07-05: theme/motif repetition is NO LONGER a hard fail. The freshness unit is
        # the actual VIDEO, not the theme ("소재가 문제가 아니라 동일 동영상을 빼는 게 포인트. 시간이
        # 다르면 소재가 같아도 다른 내용"). Fresh footage of a recurring motif (간식·루틴·카페…) is
        # different content and MUST pass — visual_overlap above already blocks same-video reuse.
        # So motif overlap is ADVISORY: surfaced for PD's visibility, never a rejection. (Theme
        # variety is pursued in SELECTION via broader pools, not enforced by the reviewer.)
        if os.getenv("REVIEWER_MOTIF_DEDUP", "1") != "0":
            try:
                mo = motif_overlap(drafts, ctx)
                if len(mo["shared"]) >= _MOTIF_MIN_SHARED:
                    shared = ", ".join(sorted(mo["shared"]))
                    verdict["macro_notes"] = ((verdict.get("macro_notes") or "")
                        + f" [motif-dejavu(advisory): [{shared}]~{mo['episode'][:16]}]")
                    log.info("reviewer motif dejavu (advisory, not a fail — shared=%s ep=%s)",
                             shared, mo["episode"])
            except Exception as e:
                log.info("motif dedup skipped: %s", e)
        # PD 2026-06-30: signature-prop dedup vs recently RENDERED cards (not just
        # public). Catches a distinctive gimmick (곶감꼭지 등) re-run that the public-only
        # motif gate misses because the earlier episode isn't public yet, and that token
        # sets miss because 곶감 ⊄ 곶감꼭지 as equal tokens. Strong signal → independent fail.
        if verdict["pass"] and os.getenv("REVIEWER_SIGNATURE_DEDUP", "1") != "0":
            try:
                sig = signature_repeat(drafts, int(os.getenv("REVIEWER_SIGNATURE_DAYS", "30")))
            except Exception as e:
                sig = {"token": "", "episode": ""}
                log.info("signature dedup skipped: %s", e)
            if sig.get("token"):
                # ADVISORY, not a hard fail (PD 2026-06-30). A title-token signature is a
                # useful dejavu signal but too fuzzy to AUTO-FAIL a concept in the launch
                # pipeline — a false positive would silently degrade/empty a slot. So we
                # surface it (note + log) for PD/visibility and let the LLM verdict +
                # motif gate decide. Hard blocking needs a real distinctive-token model
                # (TF-IDF over the corpus / curated prop vocab) — tracked as follow-up.
                verdict["macro_notes"] = ((verdict.get("macro_notes") or "")
                                          + f" [signature-dejavu:{sig['token']}~{sig['episode'][:16]}]")
                log.info("reviewer signature dejavu (advisory, token=%s ep=%s)",
                         sig["token"], sig["episode"])
        # PD pd_selections (footage diversity): same ACTIVITY scheduled back-to-back. ADVISORY ONLY
        # — PD 2026-07-05 makes activity/theme variety a SELECTION concern, never a reviewer fail
        # ("three walks is fine" when the clips differ). Surface it so selection prefers a non-repeat.
        if os.getenv("REVIEWER_ACTIVITY_DIVERSITY", "1") != "0":
            try:
                ar = activity_repeat(drafts, ctx)
            except Exception as e:
                ar = {}
                log.info("activity-repeat advisory skipped: %s", e)
            if ar.get("activity"):
                verdict["macro_notes"] = ((verdict.get("macro_notes") or "")
                    + f" [activity-repeat(advisory):{ar['activity']}~{str(ar['episode'])[:16]}]")
                log.info("reviewer activity-repeat (advisory, not a fail — activity=%s ep=%s)",
                         ar["activity"], ar["episode"])
        # PD 2026-11-17 distinctive-theme cooldown. The July rule (theme-repeat is not a hard
        # fail; footage is the freshness unit) is respected — this fires ONLY for a DISTINCTIVE
        # 소재 (corpus-rare token, e.g. 수영) that a within-window published episode already used.
        # Staples (high-DF: 산책·낮잠·간식) are exempt and still pass on fresh footage. It runs
        # AFTER the vhash overrides and is NOT subject to the fresh-footage pass-override — a
        # different clip of the SAME distinctive-recent 소재 still reads as "또 그거" to a viewer.
        # THEME_COOLDOWN=0 reverts; THEME_COOLDOWN_DAYS / _DISTINCTIVE_MAX tune it.
        # PD 2026-12-03: lockstep with the generator's exhaustion waiver. When the producer
        # relaxed the clip pool to its floor (<6 fresh), it stamped the concept _pool_exhausted
        # and let a same-theme concept through rather than empty the slot. The checker must honor
        # that — otherwise it re-fails exactly what the generator could not avoid ("못 맞추면 빔").
        # Under exhaustion both theme cooldowns demote to ADVISORY. RF_THEME_COOLDOWN_EXHAUST_WAIVE=0 reverts.
        _exhausted = (os.getenv("RF_THEME_COOLDOWN_EXHAUST_WAIVE", "1") != "0"
                      and any((d or {}).get("_pool_exhausted") for d in (drafts or [])))
        if os.getenv("THEME_COOLDOWN", "1") != "0":
            try:
                cd = distinctive_theme_cooldown(
                    drafts, ctx.get("published_corpus") or [], ctx.get("cooldown_recent") or [],
                    int(os.getenv("THEME_COOLDOWN_DISTINCTIVE_MAX", "6")))
            except Exception as e:
                cd = {}
                log.info("theme cooldown skipped: %s", e)
            if cd.get("token") and _exhausted:
                verdict["macro_notes"] = ((verdict.get("macro_notes") or "")
                                          + f" [theme-cooldown-waived-exhausted:{cd['token']}]")
                log.info("reviewer theme-cooldown WAIVED under pool exhaustion (token=%s)", cd["token"])
            elif cd.get("token"):
                _cd_days = os.getenv("THEME_COOLDOWN_DAYS", "14")
                od = (f"구별-테마 쿨다운: '{cd['token']}'은(는) 최근 {_cd_days}일 내 공개된 "
                      f"「{cd['episode'][:24]}」와 같은 '구별되는 소재'다(전체 코퍼스 {cd['df']}편에만 "
                      f"등장=주력 모티프 아님). footage가 달라도 시청자에겐 '또 그거'다 — 같은 소재를 "
                      f"반복하지 말고 다른 소재/훅으로 바꿔라(산책·낮잠 같은 주력은 반복 OK).")
                verdict["pass"] = False
                verdict["rewrite_directive"] = (
                    (verdict["rewrite_directive"] + " " if verdict["rewrite_directive"] else "") + od)
                verdict["macro_notes"] = (verdict.get("macro_notes") or "") + f" [theme-cooldown:{cd['token']}]"
                log.info("reviewer theme-cooldown → fail (token=%s df=%d ep=%s)",
                         cd["token"], cd["df"], cd["episode"])
        # PD 2026-12-02 theme-CLUSTER cooldown (the checker twin of producer's propose gate). The
        # token cooldown above compares surface words, so a water re-tread under a different word
        # (수영장 → 바다 → 계곡) slips it — exactly the "쿨다운이 물/수영 못 잡음" PD flagged. Canonicalize
        # the title to its theme CLUSTER and nudge a rewrite if that cluster aired within the SHORT
        # window (3d). Spacing, not a ban — after the window the theme is welcome again (seasonal
        # revisits fine). THEME_CLUSTER_COOLDOWN=0 reverts; _DAYS tunes the window.
        if os.getenv("THEME_CLUSTER_COOLDOWN", "1") != "0":
            try:
                tcc = theme_cluster_cooldown(drafts, ctx.get("theme_cluster_recent") or {})
            except Exception as e:
                tcc = {}
                log.info("theme-cluster cooldown skipped: %s", e)
            if tcc.get("cluster") and _exhausted:
                verdict["macro_notes"] = ((verdict.get("macro_notes") or "")
                                          + f" [theme-cluster-cooldown-waived-exhausted:{tcc['cluster']}]")
                log.info("reviewer theme-cluster cooldown WAIVED under pool exhaustion (cluster=%s)", tcc["cluster"])
            elif tcc.get("cluster"):
                _tc_days = os.getenv("THEME_CLUSTER_COOLDOWN_DAYS",
                                     os.getenv("RF_THEME_COOLDOWN_DAYS", "3"))
                od = (f"테마 쿨다운(묶음): 이 제목은 최근 {_tc_days}일 내 공개된 「{tcc['episode'][:24]}」와 "
                      f"같은 '{tcc['cluster']}' 테마다 — 물놀이/수영/수영장/바다/계곡은 전부 한 테마라 장소·"
                      f"단어만 바꿔도 시청자에겐 '또 그거'다. 영구 금지가 아니라 {_tc_days}일 간격만 두는 것 — "
                      f"이번엔 완전히 다른 테마(간식·장난·나들이·낮잠·새 물건 탐험 등)로 바꿔라.")
                verdict["pass"] = False
                verdict["rewrite_directive"] = (
                    (verdict["rewrite_directive"] + " " if verdict["rewrite_directive"] else "") + od)
                verdict["macro_notes"] = (verdict.get("macro_notes") or "") + f" [theme-cluster-cooldown:{tcc['cluster']}]"
                log.info("reviewer theme-cluster cooldown → fail (cluster=%s ep=%s)",
                         tcc["cluster"], tcc["episode"])
        if progress_cb:
            extra = ""
            if vo["comparable"]:
                extra = f" · footage중복 {vo['repeats']}/{vo['comparable']}"
            progress_cb(f":satellite: Reviewer(거시): {'통과' if verdict['pass'] else '재작성'}"
                        + (f" — {verdict['rewrite_directive'][:50]}" if not verdict['pass'] else "")
                        + extra)
        log.info("reviewer verdict: pass=%s — %s (vo=%s)", verdict["pass"],
                 (verdict["rewrite_directive"] or verdict["macro_notes"])[:120],
                 {k: vo[k] for k in ("comparable", "repeats", "repeat_ratio")})
        return verdict
    except Exception as e:
        log.warning("reviewer failed (%s) → pass", e)
        return {"pass": True, "rewrite_directive": "", "macro_notes": ""}


# ── CLI: refresh the YouTube published-videos cache (for cron / manual) ──────────
def main(argv: list[str] | None = None) -> int:
    import argparse, logging as _lg
    ap = argparse.ArgumentParser(description="reviewer macro — YouTube freshness cache")
    ap.add_argument("--sync-cache", action="store_true",
                    help="force-refresh youtube_published_videos from the YouTube API")
    a = ap.parse_args(argv)
    _lg.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    con = sqlite3.connect(str(DB_PATH))
    if a.sync_cache:
        n = sync_published_cache(con, force=True)
        print(f"published cache synced: {n} public videos" if n is not None
              else "published cache: API unavailable, kept existing")
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
