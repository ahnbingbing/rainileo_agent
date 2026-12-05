#!/usr/bin/env python3
"""knowledge_search — find prior-art before reinventing (notes/knowledge_system_design.md P1).

The fresh-session "newborn regression" fix: instead of loading 168KB of MEMORY.md verbatim
(→ truncated → dice-roll), SEARCH the records on demand. Covers our whole text knowledge:
  - lessons:   the auto-memory dir (MEMORY.md + memory/*.md)
  - records:   notes/*.md (session handoffs, retrospective, design docs, guides)
  - code map:  notes/ENV_FLAGS.md, notes/AGENT_REGISTRY.md, scripts/CATALOG.md (gen_knowledge_index.py)
  - the north star doc: CLAUDE.md

Minimal engine = BM25 over heading/paragraph chunks (no deps, no API cost; strong on exact
jargon — flag names, function names). Hybrid dense (reuse agents/asset_embed Gemini vectors)
+ rerank is the documented upgrade, deliberately deferred (our text corpus is <200K tokens).

    python3 scripts/knowledge_search.py "render a channel bumper"
    python3 scripts/knowledge_search.py "RF transition dissolve" -k 8
    python3 scripts/knowledge_search.py --json "don't reinvent, use existing"

Importable: from knowledge_search import search ; search("query", k=5) -> [hit, ...]
Env: KNOWLEDGE_MEMORY_DIR overrides the auto-memory path (default: this repo's Claude dir).
"""
from __future__ import annotations
import json
import math
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# The auto-memory lives in the Claude projects dir keyed by repo path; overridable.
_DEFAULT_MEM = Path.home() / ".claude" / "projects" / \
    "-Users-ahnbingbing-code-rianileo-agent" / "memory"
MEM_DIR = Path(os.getenv("KNOWLEDGE_MEMORY_DIR", str(_DEFAULT_MEM)))

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[가-힣]+")


def _tokenize(text: str) -> list[str]:
    """Lowercase tokens; also split snake/camel so RF_CHAIN_TRANSITION matches 'chain transition'."""
    out: list[str] = []
    for tok in _TOKEN_RE.findall(text.lower()):
        out.append(tok)
        if "_" in tok:
            out.extend(p for p in tok.split("_") if p)
    return out


def _sources() -> list[Path]:
    paths: list[Path] = []
    if MEM_DIR.is_dir():
        paths += sorted(MEM_DIR.glob("*.md"))
    paths += sorted((ROOT / "notes").glob("*.md"))
    for extra in ("CLAUDE.md", "scripts/CATALOG.md"):
        p = ROOT / extra
        if p.exists():
            paths.append(p)
    return paths


def _chunks(path: Path):
    """Yield (start_line, text) chunks split on markdown headings / blank-line paragraphs,
    windowed so no chunk is tiny or huge."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except Exception:
        return
    buf: list[str] = []
    start = 1
    for i, line in enumerate(lines, 1):
        # a markdown TABLE row is its own unit (so one flag/script/agent row is findable,
        # not diluted inside an 18-line window) — skip header-separator rows
        st = line.strip()
        if st.startswith("|") and st.count("|") >= 2 and not set(st) <= set("|-: "):
            if buf and sum(len(b) for b in buf) > 20:
                yield start, "\n".join(buf)
                buf = []
            yield i, line
            start = i + 1
            continue
        is_head = line.startswith("#") or line.startswith("- [")
        if (is_head or not line.strip()) and buf and sum(len(b) for b in buf) > 60:
            yield start, "\n".join(buf)
            buf, start = [], i
        if line.strip():
            if not buf:
                start = i
            buf.append(line)
        # cap chunk growth
        if len(buf) >= 18:
            yield start, "\n".join(buf)
            buf, start = [], i + 1
    if buf and sum(len(b) for b in buf) > 20:
        yield start, "\n".join(buf)


def _build():
    docs = []  # (path, start_line, text, tokens)
    for p in _sources():
        for start, text in _chunks(p):
            docs.append((p, start, text, _tokenize(text)))
    N = len(docs)
    df: dict[str, int] = {}
    for *_rest, toks in docs:
        for t in set(toks):
            df[t] = df.get(t, 0) + 1
    idf = {t: math.log(1 + (N - n + 0.5) / (n + 0.5)) for t, n in df.items()}
    avg_len = (sum(len(d[3]) for d in docs) / N) if N else 1.0
    return docs, idf, avg_len


# The purpose-built "what exists" indexes are the canonical findability source — weight
# their rows up so a "does X already exist?" query surfaces the index over incidental prose.
_AUTHORITY = {"ENV_FLAGS.md": 1.4, "AGENT_REGISTRY.md": 1.4, "CATALOG.md": 1.4}


def search(query: str, k: int = 5) -> list[dict]:
    docs, idf, avg_len = _build()
    q = _tokenize(query)
    k1, b = 1.5, 0.75
    scored = []
    for (path, start, text, toks) in docs:
        if not toks:
            continue
        tf: dict[str, int] = {}
        for t in toks:
            tf[t] = tf.get(t, 0) + 1
        dl = len(toks)
        s = 0.0
        for t in q:
            if t not in tf:
                continue
            f = tf[t]
            s += idf.get(t, 0.0) * (f * (k1 + 1)) / (f + k1 * (1 - b + b * dl / avg_len))
        s *= _AUTHORITY.get(path.name, 1.0)
        if s > 0:
            scored.append((s, path, start, text))
    scored.sort(key=lambda x: -x[0])
    hits = []
    for s, path, start, text in scored[:k]:
        try:
            rel = str(path.relative_to(ROOT))
        except ValueError:
            rel = ("memory/" + path.name) if path.parent == MEM_DIR else str(path)
        snippet = re.sub(r"\n+", " ⏎ ", text.strip())[:280]
        hits.append({"file": rel, "line": start, "score": round(s, 2), "snippet": snippet})
    return hits


def main() -> int:
    args = [a for a in sys.argv[1:]]
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    k = 5
    if "-k" in args:
        i = args.index("-k")
        try:
            k = int(args[i + 1])
            del args[i:i + 2]
        except (ValueError, IndexError):
            pass
    query = " ".join(args).strip()
    if not query:
        print(__doc__.strip().splitlines()[0])
        print("usage: knowledge_search.py \"<query>\" [-k N] [--json]")
        return 2
    hits = search(query, k=k)
    if as_json:
        print(json.dumps(hits, ensure_ascii=False, indent=2))
        return 0
    if not hits:
        print("(no matches — try different terms, or grep directly)")
        return 0
    print(f"🔎 '{query}' — top {len(hits)}:")
    for h in hits:
        print(f"\n  {h['file']}:{h['line']}  (score {h['score']})")
        print(f"    {h['snippet']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
