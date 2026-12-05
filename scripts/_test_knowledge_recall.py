#!/usr/bin/env python3
"""Regression test: does knowledge_search surface the prior-art that THIS session's real
failures needed? (notes/knowledge_system_design.md — "증명하겠습니다, not 약속").

Each case = a query an agent would plausibly form at the moment it was ABOUT to reinvent,
and the substring that proves the right record surfaced in the top-k. If these pass, the
"can't find / keeps forgetting" failure is actually caught by the system, not just claimed.

    python3 scripts/_test_knowledge_recall.py
"""
from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from knowledge_search import search  # noqa: E402

# (query, must-appear-substring in top-k snippets or file paths, why)
CASES = [
    ("render channel bumper banner collage", "build_bumpers",
     "I rewrote a PIL collage instead of using build_bumpers.py"),
    ("RF transition dissolve crossfade ghosting", "RF_CHAIN_TRANSITION",
     "I invented RF_XFADE_LEN_CAP without finding the existing RF_CHAIN_TRANSITION flag"),
    ("don't reinvent reuse existing brand bumper each episode", "reinvent",
     "the 'don't reinvent the brand layer' lesson already existed and I violated it"),
    ("cap still photo on-screen duration length memory lane", "RF_PHOTO_MAX_SEC",
     "finding a knob by the BEHAVIOUR you want, not its name"),
    ("which module runs the real footage pipeline render", "cameraman",
     "finding which agent/module owns a job before grepping blind"),
]


def main() -> int:
    k = 6
    failed = 0
    for query, needle, why in CASES:
        hits = search(query, k=k)
        hay = "\n".join(h["file"] + " " + h["snippet"] for h in hits).lower()
        ok = needle.lower() in hay
        mark = "PASS" if ok else "FAIL"
        if not ok:
            failed += 1
        top = hits[0]["file"] + ":" + str(hits[0]["line"]) if hits else "(none)"
        print(f"[{mark}] '{query[:42]}' → needs '{needle}'  (top: {top})")
        if not ok:
            print(f"        WHY: {why}")
            for h in hits:
                print(f"        - {h['file']}:{h['line']}  {h['snippet'][:90]}")
    total = len(CASES)
    print(f"\n{total - failed}/{total} recall cases pass"
          + ("" if not failed else f" — {failed} FAILED"))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
