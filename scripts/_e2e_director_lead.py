"""Propose-only check of the Director-on-map framing (no render — fast/cheap). For 1-2 RF
slots: does the Director lead set cut1=hook / title=arc / era-label, and does the resulting
concept reflect it (title, cut1 caption)? Verifies defects #1/#3/#4 at the concept layer.
"""
import os, sys, datetime as dt, json, traceback
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["YOUTUBE_AUTO_UPLOAD"] = "0"
os.environ.setdefault("RF_EXISTENCE_MAP", "1")
os.environ.setdefault("RF_DIRECTOR_LEAD", "1")
os.environ.setdefault("RF_MILESTONES", "1")

from agents import producer as P

DATES = [dt.date(2026, 12, 2), dt.date(2026, 12, 4)]
for i, target in enumerate(DATES, 1):
    print(f"\n===== SLOT {i} ({target}) — propose only =====", flush=True)
    try:
        con = P._db()
        ctx = P._gather_context(con, target)
        concepts = P.propose_concepts(target, ctx, style_filter="real_footage",
                                      progress_cb=lambda s: None)
        fr = ctx.get("rf_director_framing") or {}
        print("--- 감독 framing (Director lead) ---", flush=True)
        for k in ("central_arc", "title_direction", "cut1_hook", "coherence", "era_labeling"):
            if fr.get(k):
                print(f"  {k}: {fr.get(k)}", flush=True)
        if not fr:
            print("  (감독 리드 없음 — 폴백?)", flush=True)
        if concepts:
            c = concepts[0]
            cuts = c.get("cuts") or []
            cut1 = cuts[0] if cuts else {}
            cap1 = " / ".join(
                (sc.get("ko", "") if isinstance(sc, dict) else str(sc))
                for sc in (cut1.get("captions") or []))
            print("--- 결과 컨셉 ---", flush=True)
            print(f"  제목: {c.get('title')!r}", flush=True)
            print(f"  컷수: {len(cuts)} · subjects: {c.get('subjects')}", flush=True)
            print(f"  cut1 캡션: {cap1!r}", flush=True)
        else:
            print("  (컨셉 없음)", flush=True)
        con.close()
    except Exception as e:
        print("ERROR:", repr(e)[:160], flush=True)
        traceback.print_exc()
print("\nDONE", flush=True)
