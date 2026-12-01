"""Local, no-upload RF multi-slot validation for the roundtable existence-map + interaction
binding. Runs N RF slots (different dates → different directives + sequential cooldown =
variety), collects per-slot Giri verdict + the existence-map / interaction / coherence
signals. Bounded cost (RF_GIRI_MAX_ATTEMPTS=2). Not for production; no upload.
"""
import os, sys, datetime as dt, json, traceback
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ["YOUTUBE_AUTO_UPLOAD"] = "0"
os.environ.setdefault("RF_EXISTENCE_MAP", "1")
os.environ.setdefault("RF_COHERENCE_GATE_DEMOTE", "1")
os.environ.setdefault("RF_GIRI_MAX_ATTEMPTS", "2")

from agents import producer as P

DATES = [dt.date(2026, 12, 2), dt.date(2026, 12, 3), dt.date(2026, 12, 4)]
results = []

for i, target in enumerate(DATES, 1):
    slot = {"n": i, "date": target.isoformat(), "msgs": []}
    def cb(s, _slot=slot):
        _slot["msgs"].append(str(s))
        print(f"[slot{_slot['n']}] · {s}", flush=True)
    try:
        con = P._db()
        ctx = P._gather_context(con, target)
        print(f"\n===== SLOT {i} ({target}) — propose =====", flush=True)
        concepts = P.propose_concepts(target, ctx, style_filter="real_footage", progress_cb=cb)
        if not concepts:
            slot["status"] = "no_concept"
            results.append(slot); con.close(); continue
        c = concepts[0]
        slot["title"] = c.get("title")
        slot["n_cuts"] = len(c.get("cuts") or [])
        slot["subjects"] = c.get("subjects")
        print(f"[slot{i}] concept: {slot['title']!r} cuts={slot['n_cuts']} subj={slot['subjects']}", flush=True)
        print(f"===== SLOT {i} — render + Giri =====", flush=True)
        out = P._render_realfootage_with_retry(c, target, con, ctx, progress_cb=cb)
        slot["output"] = str(out) if out else None
        slot["status"] = "shipped" if out else "skipped"
        con.close()
    except Exception as e:
        slot["status"] = "error"
        slot["error"] = repr(e)[:200]
        print(f"[slot{i}] ERROR: {e}", flush=True)
        traceback.print_exc()
    # distill signals
    m = "\n".join(slot.get("msgs", []))
    slot["signals"] = {
        "coherence_demote_fired": "컷간 일관성(발언)" in m,
        "split_autocompose": "split" in m.lower(),
        "giri_verdict": next((x for x in slot.get("msgs", []) if "검수 결과" in x or "기리 통과" in x or "슬롯 비움" in x), None),
        "errno24": m.count("Errno 24") + m.count("Too many open"),
    }
    results.append(slot)

print("\n\n===== SUMMARY =====", flush=True)
for s in results:
    print(json.dumps({k: v for k, v in s.items() if k != "msgs"}, ensure_ascii=False), flush=True)
open("/tmp/rf_multislot_summary.json", "w").write(
    json.dumps([{k: v for k, v in s.items() if k != "msgs"} for s in results], ensure_ascii=False, indent=2))
print("\nwrote /tmp/rf_multislot_summary.json", flush=True)
