"""Nightly refresh of pet "첫 경험" milestones (PD 2026-12-01).

Mirrors scripts/backfill_durations + backfill_actions: a safe, idempotent, local-tag-only
pass that keeps agents/milestones.py:pet_milestones current as new clips arrive. It records
the EARLIEST clip per (pet, experience) from the clips' EXISTING tags — no VLM, no API, no
paid calls — so a newly-ingested clip that predates a recorded milestone corrects it, and a
newly-recognised experience is added.

WHERE THIS RUNS: on the VM, against the production DB, because that is where RF propose reads
pet_milestones AND where the full assets table lives (ingest_register import). The table does
NOT travel over the Mac→VM assets.jsonl export (that snapshot is the `assets` table only), so
building it on the Mac would leave the VM stale — the backfill must run where it is consumed.

Idempotent: milestones.backfill() does INSERT OR REPLACE keyed on (pet, experience) while
scanning oldest-first, so re-running only ever keeps/advances the earliest. Canon-guarded
(Ryani excluded from the common taxonomy; a pet's pre-join clips skipped). Safe to repeat.

    python -m scripts.backfill_milestones            # write + print summary
    python -m scripts.backfill_milestones --dry-run  # compute + print, write nothing
"""
import argparse

from agents.producer import _db
from agents import milestones as M


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true",
                    help="compute the milestones and print them, but do not write the table")
    ap.add_argument("--min-conf", type=float, default=0.6,
                    help="minimum detection confidence to record (default 0.6)")
    args = ap.parse_args()

    con = _db()
    M.ensure_table(con)
    before = {f"{m['pet']}:{m['experience']}": m["first_date"] for m in M.list_milestones(con)}

    if args.dry_run:
        # Replicate detection without persisting: scan oldest-first, keep earliest per key.
        rows = con.execute(
            "SELECT asset_id, captured_iso, subjects_csv, activity, notes, pd_notes, "
            "location_tag, geo_place, geo_water FROM assets "
            "WHERE kind='video' AND captured_iso IS NOT NULL AND captured_iso!='' "
            "ORDER BY captured_iso ASC").fetchall()
        best: dict = {}
        try:
            from agents import canon as _canon
        except Exception:
            _canon = None
        for r in rows:
            date = (r["captured_iso"] or "")[:10]
            if not date:
                continue
            subs = M._subjects(r)
            exps = [(e, ev, c) for (e, ev, c) in M.detect_experiences(r) if c >= args.min_conf]
            if not exps:
                continue
            for pet in subs:
                if pet not in M.PETS:
                    continue
                if _canon is not None:
                    try:
                        if not _canon.pet_exists_on(pet, r["captured_iso"]):
                            continue
                    except Exception:
                        pass
                for exp, ev, conf in exps:
                    if exp in M.CANON_NO_FIRST.get(pet, set()):
                        continue
                    key = f"{pet}:{exp}"
                    best.setdefault(key, date)
        print(f"[dry-run] would record {len(best)} milestones (min_conf={args.min_conf}):")
        for k in sorted(best):
            mark = "" if k in before else "  (NEW)"
            print(f"  {k}: {best[k]}{mark}")
        con.close()
        return 0

    summary = M.backfill(con, min_conf=args.min_conf)
    after = {f"{m['pet']}:{m['experience']}": m["first_date"] for m in M.list_milestones(con)}
    new = [k for k in after if k not in before]
    moved = [k for k in after if k in before and after[k] != before[k]]
    print(f"recorded {summary['recorded']} milestones "
          f"({len(new)} new, {len(moved)} earliest-advanced):")
    for k in sorted(after):
        tag = "  (NEW)" if k in new else ("  (← earlier)" if k in moved else "")
        print(f"  {k}: {after[k]}{tag}")
    con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
