"""One-shot LOCAL no-upload RF E2E for Director-led roundtable Phase 1.

Proves: propose (Cameraman voice ON) → render → coherence gate DEMOTED (speaks, no gut)
→ Giri. Bounded cost: RF_GIRI_MAX_ATTEMPTS=2, no upload. Not for production.
"""
import os, sys, datetime as dt, json, traceback
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ["YOUTUBE_AUTO_UPLOAD"] = "0"           # never upload from an E2E
os.environ.setdefault("RF_EXISTENCE_MAP", "1")  # step 2 (front existence map)
os.environ.setdefault("RF_CAMERAMAN_VOICE", "1")  # step 1 fallback
os.environ.setdefault("RF_COHERENCE_GATE_DEMOTE", "1")  # Phase 1 step 3 (demote drop)
os.environ.setdefault("RF_GIRI_MAX_ATTEMPTS", "2")  # cost bound

from agents import producer as P

def main() -> int:
    target = dt.date(2026, 12, 1)
    msgs = []
    def cb(s):
        msgs.append(str(s))
        print("  ·", s, flush=True)
    con = P._db()
    print("== gather context ==", flush=True)
    ctx = P._gather_context(con, target)
    print(f"   pool: avail={len(ctx.get('available_videos') or [])} "
          f"archive={len(ctx.get('archive_videos') or [])}", flush=True)
    print("== propose (real_footage, voice ON) ==", flush=True)
    concepts = P.propose_concepts(target, ctx, style_filter="real_footage", progress_cb=cb)
    if not concepts:
        print("!! propose returned nothing", flush=True)
        return 2
    c = concepts[0]
    print(f"   concept: title={c.get('title')!r} cuts={len(c.get('cuts') or [])} "
          f"subjects={c.get('subjects')}", flush=True)
    # confirm the brief reached the room
    cb_brief = ctx.get("cameraman_brief") or (c.get("_debug") or {})
    print(f"   cameraman_brief in context: {bool(ctx.get('cameraman_brief'))}", flush=True)
    print("== render + Giri (max 2 attempts, no upload) ==", flush=True)
    out = P._render_realfootage_with_retry(c, target, con, ctx, progress_cb=cb)
    print("== RESULT ==", flush=True)
    print("   output:", out, flush=True)
    # surface the coherence-demote fact if it fired
    demote_lines = [m for m in msgs if "일관성(발언)" in m or "유지" in m]
    if demote_lines:
        print("   coherence DEMOTE fired:", demote_lines, flush=True)
    else:
        print("   coherence DEMOTE: not triggered (concept was single-outing/coherent)", flush=True)
    con.close()
    return 0 if out else 1

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(3)
