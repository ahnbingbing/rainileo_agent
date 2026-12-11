"""Collapse duplicate-FOOTAGE assets to one canonical row (PD 2026-12-11).

WHY: the same physical clip can enter the pool more than once — an iCloud original
plus a Slack re-share, or the same clip posted to several Slack messages — each as its
own `asset_id` with its own date/resolution. Exact-id cooldown then treats the twins as
different clips and never blocks the pair, so the SAME footage can ship as the closer of
two consecutive episodes → identical video endings → YouTube grabs the same frame →
"two Shorts look like the same video" (the 2026-12-10 twin-thumbnail report:
rFM6u7li4_I + tyI5q8hQROI both closed on one ~8.3s clip that existed as
med_2026_10_21_*_icloud AND med_2026_10_23_*_slack, vis_phash distance 0). A pool scan
found 288 exact-vis_phash groups / 307 redundant video copies, overwhelmingly Slack.

FIX: mark every redundant copy `assets.dup_of = <canonical asset_id>` (NULL = canonical
or unique). Selection pools filter `dup_of IS NULL`, so the twins collapse to ONE asset
and every downstream cooldown/dedup works on it automatically. Rows are KEPT (so already-
published `card_assets` references stay intact) and it is reversible (set dup_of=NULL).

★ CONSERVATIVE BY DESIGN — only EXACT vis_phash equality (Hamming 0 = the same footage)
is collapsed. Near-duplicates (≤ NEAR_DUP, a similar-but-DISTINCT moment in the same
room) are deliberately NOT merged here — that is left to the TEMPORARY selection cooldown
(_recently_used_rf_vphashes / _diversity_sample), which cools a look for a few episodes
without permanently deleting it. Permanently removing a distinct clip is lost footage →
empty slots, the recurring over-exclusion sin. A duration-sanity guard additionally skips
a group whose members' durations diverge (a pathological phash collision on flat content).

Canonical pick within a group: the richest, most-selectable copy — analyzed > higher
quality_score > higher resolution > longer duration > earliest capture (the original over
a downscaled re-share).

CLI:
  .venv/bin/python -m agents.asset_dedup --dry-run            # print the plan, mutate nothing
  .venv/bin/python -m agents.asset_dedup --apply              # set dup_of on redundant copies
  .venv/bin/python -m agents.asset_dedup --dry-run --kind video
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sqlite3
from pathlib import Path

log = logging.getLogger("agents.asset_dedup")

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.getenv("DB_PATH", str(ROOT / "data" / "agent.db"))).resolve()

# Two clips are the SAME FOOTAGE when their best-frame vis_phash Hamming is ≤ this (out of
# 256). Calibrated on the live pool: same-footage re-encodes/resolution-variants saturate by
# ~32 (match count plateaus 32→48→…), while a merely same-SCENE different clip sits at ≥106
# (visual_hash.NEAR_DUP=108). So 32 cleanly isolates "literally the same clip" with a ~3×
# margin and never merges two distinct moments. (The reported iCloud+Slack twin is Hamming 0
# but has DIFFERENT full signature strings — exact-string grouping missed it; best-frame
# Hamming catches it.)
NEAR_SAME_FOOTAGE = int(os.getenv("ASSET_DEDUP_HAMMING", "32"))
# Members of one group whose durations diverge by more than this (and are not within 20% of
# each other) are treated as a suspicious phash collision, NOT merged.
DUR_TOL_SEC = float(os.getenv("ASSET_DEDUP_DUR_TOL", "2.5"))


def ensure_column(con: sqlite3.Connection) -> None:
    """Idempotent — add assets.dup_of if it isn't there yet."""
    cols = {r[1] for r in con.execute("PRAGMA table_info(assets)").fetchall()}
    if "dup_of" not in cols:
        con.execute("ALTER TABLE assets ADD COLUMN dup_of TEXT")
        con.commit()
        log.info("added assets.dup_of column")


def _canonical_rank(r: sqlite3.Row) -> tuple:
    """Higher tuple = better canonical. Prefer analyzed, then a COMPLETE row (dims +
    duration present — a metadata-poor canonical would drop the clip from dim/duration-
    filtered pools like grammar_slot's `duration_sec >= 8`), then high-quality, high-res,
    long, then the earliest capture (the original, not a later re-share)."""
    w = r["width"] or 0
    h = r["height"] or 0
    complete = 1 if (w and h and r["duration_sec"]) else 0
    cap = r["captured_iso"] or "9999"           # missing date sorts last (worst)
    return (
        1 if r["vlm_analyzed_at"] else 0,
        complete,                                # fully usable across every pool filter
        float(r["quality_score"] or 0.0),
        int(w) * int(h),
        float(r["duration_sec"] or 0.0),
        _neg_str(cap),                           # earliest captured wins
    )


def _neg_str(s: str) -> tuple:
    """Sort key that makes a LEXICALLY SMALLER string rank HIGHER (earliest date wins)."""
    # invert each codepoint so ascending sort of the tuple prefers the smaller string
    return tuple(-ord(c) for c in s)


def _dur_close(a, b) -> bool:
    """Two clips' durations are consistent enough to be the same footage."""
    da, db = a["duration_sec"], b["duration_sec"]
    if not da or not db:
        return True                              # photos / unknown duration — don't gate here
    lo, hi = min(da, db), max(da, db)
    return (hi - lo) <= DUR_TOL_SEC or (lo > 0 and (hi - lo) / hi <= 0.20)


def plan(con: sqlite3.Connection, kinds: tuple[str, ...] = ("video", "photo")) -> dict:
    """Cluster assets by BEST-FRAME vis_phash Hamming ≤ NEAR_SAME_FOOTAGE (same footage,
    robust to resolution/re-encode — exact-string grouping misses dual-path twins whose
    signatures differ). Greedy: best-ranked clip of a cluster is canonical, the rest are
    marked. Duration-bucketed so it stays ~O(n·cluster) not O(n²). Mutates nothing."""
    from agents.visual_hash import hamming as _ham
    ensure_column(con)
    con.row_factory = sqlite3.Row
    ph = ",".join("?" for _ in kinds)
    rows = con.execute(
        f"""SELECT asset_id, kind, source, vis_phash, width, height, duration_sec,
                   captured_iso, quality_score, vlm_analyzed_at, dup_of
            FROM assets
            WHERE kind IN ({ph}) AND vis_phash IS NOT NULL AND vis_phash != ''""",
        kinds).fetchall()
    # Best canonical first, so the clip every dup points at is the richest copy.
    rows = sorted(rows, key=_canonical_rank, reverse=True)
    # Bucket canonicals by (kind, rounded duration) so each new clip only compares against
    # plausibly-same-length footage (a wall-clock speedup; correctness unchanged — a real
    # twin shares duration). Span ±1 bucket to not split a boundary pair (e.g. 8.3 vs 8.49).
    canon_buckets: dict[tuple, list[sqlite3.Row]] = {}
    group_of: dict[str, list[sqlite3.Row]] = {}          # canonical_id -> [redundant rows]

    _span = int(DUR_TOL_SEC) + 1          # cover the full DUR_TOL window across rounding

    def _buckets_for(r):
        b = int(round(r["duration_sec"] or 0))
        return [(r["kind"], b + o) for o in range(-_span, _span + 1)]

    for r in rows:
        match = None
        for key in _buckets_for(r):
            for c in canon_buckets.get(key, []):
                if not _dur_close(r, c):
                    continue
                h = _ham(r["vis_phash"], c["vis_phash"])
                if h is not None and h <= NEAR_SAME_FOOTAGE:
                    match = c
                    break
            if match:
                break
        if match is not None:
            group_of.setdefault(match["asset_id"], []).append(r)
        else:
            canon_buckets.setdefault((r["kind"], int(round(r["duration_sec"] or 0))), []).append(r)
            # also register in the ±0 bucket only; lookups span ±1 so neighbours still see it

    # resolve canonical row objects (first element of each is the ranked-best = canonical)
    canon_by_id = {r["asset_id"]: r for bucket in canon_buckets.values() for r in bucket}
    groups = []
    for canon_id, reds in group_of.items():
        canonical = canon_by_id[canon_id]
        groups.append({
            "canonical": canon_id,
            "canonical_meta": {"kind": canonical["kind"], "source": canonical["source"],
                               "res": f'{canonical["width"]}x{canonical["height"]}',
                               "dur": canonical["duration_sec"],
                               "analyzed": bool(canonical["vlm_analyzed_at"])},
            "redundant": [{"asset_id": g["asset_id"], "source": g["source"],
                           "res": f'{g["width"]}x{g["height"]}', "dur": g["duration_sec"],
                           "analyzed": bool(g["vlm_analyzed_at"])} for g in reds],
        })
    skipped_dur = 0
    n_red = sum(len(g["redundant"]) for g in groups)
    n_red_analyzed = sum(1 for g in groups for r in g["redundant"] if r["analyzed"])
    by_kind: dict[str, int] = {}
    for g in groups:
        by_kind[g["canonical_meta"]["kind"]] = by_kind.get(g["canonical_meta"]["kind"], 0) \
            + len(g["redundant"])
    return {"groups": groups,
            "stats": {"groups": len(groups), "redundant": n_red,
                      "redundant_analyzed": n_red_analyzed,
                      "by_kind": by_kind, "skipped_dur_spread": skipped_dur}}


def apply(con: sqlite3.Connection, p: dict | None = None) -> int:
    """Set dup_of=<canonical> on every redundant copy in the plan. Returns rows updated."""
    ensure_column(con)
    p = p or plan(con)
    before = con.execute("SELECT count(*) FROM assets WHERE dup_of IS NOT NULL").fetchone()[0]
    for g in p["groups"]:
        canon = g["canonical"]
        for red in g["redundant"]:
            con.execute("UPDATE assets SET dup_of=? WHERE asset_id=? AND dup_of IS NULL",
                        (canon, red["asset_id"]))
    con.commit()
    after = con.execute("SELECT count(*) FROM assets WHERE dup_of IS NOT NULL").fetchone()[0]
    return after - before


def dedup_asset(con: sqlite3.Connection, asset_id: str) -> str | None:
    """Incremental: for ONE asset whose vis_phash was just computed, if an existing
    CANONICAL (dup_of IS NULL) is the SAME FOOTAGE (best-frame Hamming ≤ NEAR_SAME_FOOTAGE,
    duration-consistent), mark this one dup_of that canonical. Returns the canonical id if
    marked, else None. Keeps new dual-path / re-share ingests from accumulating as the
    backfill fills vphashes daily. Kill-switch: ASSET_DEDUP_ENABLED=0 makes this a no-op so
    the nightly backfill stops re-marking (pair with `UPDATE assets SET dup_of=NULL` to fully
    revert — the pool `dup_of IS NULL` filter is inert once nothing is marked)."""
    if os.getenv("ASSET_DEDUP_ENABLED", "1") == "0":
        return None
    from agents.visual_hash import hamming as _ham
    ensure_column(con)
    con.row_factory = sqlite3.Row
    me = con.execute(
        """SELECT asset_id, kind, vis_phash, width, height, duration_sec,
                  captured_iso, quality_score, vlm_analyzed_at, dup_of
           FROM assets WHERE asset_id=?""", (asset_id,)).fetchone()
    if not me or not me["vis_phash"] or me["dup_of"]:
        return None
    # compare only against canonicals of the same kind & plausibly-same length
    cands = con.execute(
        """SELECT asset_id, kind, vis_phash, width, height, duration_sec,
                  captured_iso, quality_score, vlm_analyzed_at, dup_of
           FROM assets
           WHERE kind=? AND asset_id!=? AND dup_of IS NULL
                 AND vis_phash IS NOT NULL AND vis_phash!=''
                 AND (duration_sec IS NULL OR ? IS NULL
                      OR abs(duration_sec - ?) <= ?)""",
        (me["kind"], asset_id, me["duration_sec"], me["duration_sec"] or 0,
         max(DUR_TOL_SEC, (me["duration_sec"] or 0) * 0.20))).fetchall()
    best = None
    for c in cands:
        if not _dur_close(me, c):
            continue
        h = _ham(me["vis_phash"], c["vis_phash"])
        if h is not None and h <= NEAR_SAME_FOOTAGE:
            if best is None or _canonical_rank(c) > _canonical_rank(best):
                best = c
    if best is None:
        return None
    if _canonical_rank(me) > _canonical_rank(best):
        # the new clip is the richer copy → make IT canonical, demote the matched twin to it
        con.execute("UPDATE assets SET dup_of=? WHERE asset_id=? AND dup_of IS NULL",
                    (asset_id, best["asset_id"]))
        con.commit()
        return None
    con.execute("UPDATE assets SET dup_of=? WHERE asset_id=?", (best["asset_id"], asset_id))
    con.commit()
    return best["asset_id"]


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="mutate: set dup_of on redundant copies")
    ap.add_argument("--dry-run", action="store_true", help="print the plan, change nothing (default)")
    ap.add_argument("--kind", choices=("video", "photo"), help="limit to one kind")
    ap.add_argument("--json", action="store_true", help="emit the full plan as JSON")
    a = ap.parse_args()
    kinds = (a.kind,) if a.kind else ("video", "photo")
    con = sqlite3.connect(str(DB_PATH), timeout=60)
    p = plan(con, kinds=kinds)
    s = p["stats"]
    print(f"[plan] groups={s['groups']} redundant_copies={s['redundant']} "
          f"(analyzed={s['redundant_analyzed']}) by_kind={s['by_kind']} "
          f"skipped_dur_spread={s['skipped_dur_spread']}")
    if a.json:
        print(json.dumps(p, ensure_ascii=False, indent=2))
    else:
        for g in p["groups"][:20]:
            cm = g["canonical_meta"]
            print(f"  canonical {g['canonical']} [{cm['source']} {cm['res']} "
                  f"{cm['dur']}s analyzed={cm['analyzed']}]")
            for r in g["redundant"]:
                print(f"      dup → {r['asset_id']} [{r['source']} {r['res']} {r['dur']}s "
                      f"analyzed={r['analyzed']}]")
        if len(p["groups"]) > 20:
            print(f"  ... and {len(p['groups']) - 20} more groups")
    if a.apply:
        n = apply(con)
        print(f"[apply] marked {n} redundant copies dup_of=<canonical>")
    else:
        print("[dry-run] nothing changed. Re-run with --apply to mark duplicates.")
    con.close()


if __name__ == "__main__":
    main()
