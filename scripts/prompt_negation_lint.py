#!/usr/bin/env python3
"""Negation lint for generator prompts (rule → executable check).

Why: the 2026-12-05 태풍이 MV shipped a stray cat because the motion/still prompts said
"no cat" to models that render the negated noun instead of suppressing it
(notes/session_handoff_2026-12-05_mv_taepoong_negation.md; T2I-NSI arXiv:2611.09304:
models rarely invert negation but often fail to suppress the negated concept).
The rule lived only in prose. This module turns it into a check that can run before spend.

Policy is ONE table (MODEL_POLICY) so prose docs cannot silently disagree with it:
  positive_only → negation tokens are an ERROR (describe the wanted state instead)
  contested     → WARN: repo docs disagree (gpt-image); PD decision pending
Not wired into any production path yet (see notes/ENV_FLAGS / handoff for the decision).

CLI:
  python3 scripts/prompt_negation_lint.py --model seedance --text "..."
  python3 scripts/prompt_negation_lint.py --model seedance --meta data/tmp/mv/<mv>/*.meta.json
  python3 scripts/prompt_negation_lint.py --audit     # cross-doc contradiction report
Exit code 1 when any ERROR is found (usable as a gate).
"""
from __future__ import annotations

import argparse
import glob
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Single source of truth for how each generator family treats negation.
MODEL_POLICY: dict[str, str] = {
    "seedance": "positive_only",
    "dreamina": "positive_only",
    "nano-banana": "positive_only",
    "gemini-3-pro-image": "positive_only",
    "flux": "positive_only",
    "veo": "positive_only",
    "gpt-image": "contested",
}

_EN = r"\b(no|not|never|without|none|nothing|nobody|don't|doesn't|avoid|exclude|excluding)\b"
_KO = r"(없이|없는|없음|말고|금지|하지\s*마|안\s*나오|빼고)"
_NEG_RE = re.compile(f"{_EN}|{_KO}", re.IGNORECASE)


def policy_for(model: str) -> str:
    m = (model or "").lower()
    for key, pol in MODEL_POLICY.items():
        if key in m:
            return pol
    return "unknown"


def find_negations(text: str, ctx: int = 40) -> list[dict]:
    hits = []
    for mt in _NEG_RE.finditer(text or ""):
        a, b = max(0, mt.start() - ctx), min(len(text), mt.end() + ctx)
        hits.append({"term": mt.group(0), "pos": mt.start(), "snippet": text[a:b].replace("\n", " ")})
    return hits


def check(model: str, text: str) -> dict:
    pol = policy_for(model)
    hits = find_negations(text)
    if not hits or pol == "unknown":
        level = "ok" if not hits else "info"
    elif pol == "positive_only":
        level = "error"
    else:
        level = "warn"
    return {"model": model, "policy": pol, "level": level, "count": len(hits), "hits": hits}


def _prompts_from_meta(path: str) -> list[tuple[str, str]]:
    d = json.loads(Path(path).read_text())
    model = d.get("model") or d.get("generator") or ""
    out = []
    for k in ("prompt", "motion_prompt", "still_prompt"):
        if isinstance(d.get(k), str):
            out.append((model, d[k]))
    return out


def audit() -> list[str]:
    """Executable cross-doc consistency check for the negation policy."""
    findings = []
    guards = ROOT / "scripts" / "mv_prompt_guards.py"
    if guards.exists() and re.search(r"GPT-IMAGE.*부정이 \*\*1급 지원", guards.read_text()):
        findings.append("mv_prompt_guards.py: gpt-image treated as negation-safe "
                        "(conflicts with 12/05 handoff + T2I-NSI) → MODEL_POLICY marks 'contested'")
    cam = ROOT / "agents" / "cameraman.py"
    if cam.exists() and '"no tail" not in pl' in cam.read_text():
        findings.append("cameraman._lint_seedance_prompt REQUIRES 'no tail' in Seedance prompts, "
                        "but Seedance is positive_only (mv_prompt_guards: 'no tail' summons a tail)")
    cm = ROOT / "CLAUDE.md"
    if cm.exists() and 'Mention "no tail" for Ryani' in cm.read_text():
        findings.append("CLAUDE.md motion rules: 'Mention \"no tail\" for Ryani' (Veo) vs positive-only policy")
    return findings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="")
    ap.add_argument("--text")
    ap.add_argument("--meta", nargs="*", help="generator .meta.json files (globs ok)")
    ap.add_argument("--audit", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    if a.audit:
        f = audit()
        print(f"negation-policy audit: {len(f)} contradiction(s)")
        for x in f:
            print("  -", x)
        return 1 if f else 0

    items: list[tuple[str, str, str]] = []
    if a.text is not None:
        items.append(("<text>", a.model, a.text))
    for pat in a.meta or []:
        for p in sorted(glob.glob(pat)):
            for model, txt in _prompts_from_meta(p):
                items.append((p, a.model or model, txt))

    worst = 0
    results = []
    for src, model, txt in items:
        r = check(model, txt)
        r["source"] = src
        results.append(r)
        if r["level"] == "error":
            worst = 1
    if a.json:
        print(json.dumps(results, ensure_ascii=False, indent=1))
    else:
        for r in results:
            print(f"[{r['level'].upper():5}] {r['source']} model={r['model']} policy={r['policy']} negations={r['count']}")
            for h in r["hits"][:6]:
                print(f"         '{h['term']}': …{h['snippet']}…")
    return worst


if __name__ == "__main__":
    sys.exit(main())
