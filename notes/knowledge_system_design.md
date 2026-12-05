# Knowledge System Design — ending "newborn regression"

> **Status:** DRAFT for PD review (2026-12-05). Research-informed, not yet decided.
> Author: CLI. Partner-decision required before any build (per retro §6 #20 "단정 말고 협의").

## 1. The problem (why this doc exists)

Every fresh session/agent tends to **reinvent instead of reusing** our accumulated
experience, records, and existing code — "신생아 회귀." Symptoms this session alone:
rewrote a banner collage in PIL when `build_bumpers.py` existed; invented an
`RF_XFADE_LEN_CAP` tuning without first reading the existing `RF_CHAIN_TRANSITION`
flag / retro / memory. Result = **dice-roll quality** session to session (PD: "주사위
던지듯 어떤 세션은 잘하고 어떤 세션은 못하고").

Root causes (from the 2026-12-05 infra survey):
- **Records are front-loaded verbatim, then truncated.** MEMORY.md is 168KB (~42K
  tokens); the SessionStart hook injects the latest handoff + last-15 progress +
  giri-audit *verbatim*. Big files get cut → each session sees a different slice.
- **No search over text knowledge.** 269 memory files, 13 handoffs, the retrospective,
  and CLAUDE.md are grep-only. The one working semantic engine (`asset_embed.py`:
  Gemini `text-embedding-004` → `.npz` → cosine `find_similar`) indexes **video assets
  only**, not text/docs/code.
- **No code/architecture map.** No agent registry (68 modules → grep), no env-flag doc
  (209 `os.getenv` kill-switches, undocumented), no scripts catalog (281 scripts, 109
  reusable — so `build_bumpers.py` is invisible unless you `ls` and read).
- **Nothing forces consultation.** Even loaded context is passive; no step makes an
  agent retrieve prior-art before building.

## 2. What the research says (2026 sources; cited)

> Caveat: the deep-research run's adversarial-verify stage failed mechanically (verifier
> subagents didn't emit structured verdicts → all "abstain", mislabeled "killed"). The
> **sources themselves are primary/authoritative**; claims below are taken from them
> directly, not from the broken vote.

**RAG retrieval — what actually moves quality**
- Anthropic *Contextual Retrieval*: prepending an LLM-written context blurb to each chunk
  before embedding cuts retrieval-failure ~35%; **+ contextual BM25 (hybrid lexical+dense)
  ~49%; + a reranker ~67%** (best). → hybrid + rerank >> plain cosine. [anthropic.com/engineering/contextual-retrieval]
- Benchmarks: hybrid (BM25+dense via RRF) **+ cross-encoder reranker** tops single-stage
  (Recall@5 0.816); **the reranker is the single highest-impact add (+17.2pp MRR@3)**;
  BM25 alone can *beat* dense on domain-specific jargon. [arxiv 2604.01733]
- **Chunking matters as much as the embedding model; fixed-size beat "semantic" chunking.** [premai.io 2026 chunking benchmark]
- **★ Under ~200K tokens, skip RAG — put the whole corpus in the prompt.** [anthropic.com/engineering/contextual-retrieval]

**Agent long-term memory**
- *Mem0*: extract→consolidate→retrieve salient memory; **−91% p95 latency, −90% tokens vs
  full-context**, +26% vs OpenAI memory on LOCOMO; optional graph variant for relations. [arxiv 2504.19413]
- *Anthropic memory tool*: **client-side, file-based** (`/memories` dir, create/view/
  str_replace/insert/delete), **just-in-time retrieval** (pull on demand, not front-load),
  and a **forcing function = an auto-injected system-prompt protocol that makes the model
  VIEW memory before acting + record progress as if context can reset any time.** For
  multi-session *software dev* specifically, Anthropic prescribes **pre-structured memory
  files (progress log, checklist, startup/architecture reference)** that each session reads
  to resume *without re-exploring the codebase*. Memory tool + context editing = **+39%**. [platform.claude.com memory-tool; claude.com/blog/context-management]
- Practitioner consensus: **keep agent memory under a token budget** — a bloated CLAUDE.md
  "eats your context." [dev.to gabrielanhaia; orchestrator.dev]

**Codebase retrieval for coding agents**
- *SuperCoder* structural index (tree-sitter AST → symbol/call-graph + BM25 + vector, built
  once, incremental via Merkle diffs): localization acc@5 **44.3%→84.5%**, resolve
  **41.9%→50.4%**, *lower* cost-per-solve. But it **did not beat agentic grep on resolve for
  single-file changes** — it wins on **multi-file** localization. [arxiv 2606.22417]
- aider's **repomap** (tree-sitter symbols + PageRank ranking) is the lightweight,
  widely-used pattern. [anishgandhi.com; aider docs]
- Active debate: **grep/agentic search is competitive with embeddings at small scale**;
  embeddings pay off as repos grow. [dbggr.dev; sourcegraph; augmentcode]

## 3. The key insight for OUR repo (right-sizing)

Our **text** corpus is small: MEMORY.md ~42K tok + handoffs + retrospective + CLAUDE.md ≈
well under 200K tokens. So the research says **a heavy vector-RAG + knowledge-graph build is
likely OVERKILL.** Our actual failures are (a) **front-load-then-truncate** and (b) **no
forcing function** and (c) **no cheap code/arch map** — none of which a vector DB fixes best.

So the research redirects me *away* from my first instinct ("just extend `asset_embed` to
text"). Pure cosine over text is the *weakest* of the options; the leverage is: **just-in-time
retrieval + a forcing function + cheap structured indexes**, and *if* we do retrieval, make it
**hybrid (BM25+dense) + rerank**, not plain cosine.

## 4. Recommended direction — phased, right-sized (to co-decide)

**Phase 0 — cheap structured indexes + curation (highest value / lowest risk)**
- `agents/REGISTRY.md` (what each module owns), `ENV_FLAGS.md` (209 flags: name|default|
  module|purpose), `scripts/CATALOG.md` (reusable scripts + usage). Mostly grep-generated,
  human-curated. *This alone would have stopped the `build_bumpers.py` reinvention.*
- A compact **repo map** (aider-style tree-sitter symbol list) if cheap.
- **Budget MEMORY.md**: keep the index lean; detail already lives in per-topic files.

**Phase 1 — just-in-time retrieval (stop front-loading)**
- A `knowledge_search("<task>")` tool over text records (memory, handoffs, retrospective,
  CLAUDE.md, design docs, module docstrings) returning top-k with `file:line`.
- Retrieval = **hybrid**: BM25 (cheap, local, great for our jargon/flag names) **+** the
  existing Gemini-embedding engine, fused (RRF), **optional rerank** later. Reuse
  `asset_embed.py` for the dense half; add a BM25 index. *Do NOT* just cosine-extend.
- Shift SessionStart from "dump verbatim" → "load a lean curated core + let the agent pull
  the rest on demand."

**Phase 2 — the forcing function (what ensures use)**
- A hook + CLAUDE.md protocol (mirroring Anthropic's memory-tool pattern): **before building
  anything non-trivial, run `knowledge_search` + grep existing code, and state what you
  found / what you're building on.** Enforced by the harness, not agent discretion.

**Phase 3 — (maybe) structural code index**
- Only if multi-file localization keeps hurting. tree-sitter symbol/call-graph index.
  Likely **overkill now** — agentic grep is competitive at our size.

## 5. What to SKIP as overkill (for a solo, small repo)
- Heavy memory frameworks as infra (Mem0/Letta/Zep servers) — file-based is enough; borrow
  their *patterns* (extract/consolidate, just-in-time), not their stacks.
- Knowledge graph — not worth the build/maintenance at this scale.
- Full code-embedding index — grep + repo map first.

## 6. Open decisions for PD (co-decide — I will not pick alone)
1. **Start where?** Phase 0 (structured indexes, immediate anti-reinvention) vs Phase 1
   (retrieval) first. My lean: **Phase 0 first** (cheapest, directly fixes this session's
   failure) — but your call.
2. **How hard is the forcing function?** Hook (harness-enforced) vs CLAUDE.md rule + skill
   (softer). Anthropic's evidence favors an enforced protocol.
3. **Retrieval scope** when we get there: text-only, or also code symbols?
4. **Where it runs:** Mac dev + VM. BM25 is local/free; Gemini embeddings already used on VM.

## 7. Sources
Primary: anthropic.com/engineering/contextual-retrieval · platform.claude.com memory-tool ·
claude.com/blog/context-management · arxiv 2504.19413 (Mem0) · arxiv 2606.22417 (SuperCoder) ·
arxiv 2604.01733 (hybrid+rerank benchmark). Secondary/practitioner: premai.io chunking
benchmark · theaiengineer (Cognee/Zep/Mem0/Letta) · dosu.dev (vector vs KG) · aider repomap
(anishgandhi) · dbggr.dev (embeddings vs grep) · dev.to/orchestrator (CLAUDE.md token budget).
