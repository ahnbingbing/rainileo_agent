"""Shared LLM cascade (PD 2026-06-02): OpenAI gpt-4.1 → Gemini 2.5 Pro →
Anthropic (last resort). Used everywhere in the codebase that previously
called anthropic.Anthropic() directly. PD strict rule: NO Anthropic for
text generation when other providers are available.
"""
from __future__ import annotations
import logging
import os

from agents import models as _models
from typing import Optional

log = logging.getLogger("agents.llm_cascade")


# ── Singleton LLM clients (PD 2026-11-30 FD-leak root) ───────────────────────
# WHY self-heal was grinding: every LLM/VLM call built a NEW provider client (new httpx
# connection pool → sockets) and never closed it. Across a self-heal grind — thousands of
# cascade + grounding calls in one process — file descriptors climbed until [Errno 24]
# Too many open files, at which point even open('realfootage_concept.md') failed → propose
# failed → self-heal re-ran the leaky process → compounded. Reuse ONE client per provider
# (the SDK-recommended pattern): the connection pool is shared & bounded, per-call timeout
# is passed via .with_options() which shares the same transport (no new FD). Kill:
# LLM_CLIENT_REUSE=0 reverts to per-call construction.
_OAI_CLIENT = None
_ANTHROPIC_CLIENT = None
_GENAI_CLIENTS: dict = {}


def _reuse_clients() -> bool:
    return os.getenv("LLM_CLIENT_REUSE", "1") != "0"


def _openai_client():
    global _OAI_CLIENT
    from openai import OpenAI
    if not _reuse_clients():
        return OpenAI(max_retries=0)
    if _OAI_CLIENT is None:
        _OAI_CLIENT = OpenAI(max_retries=0)
    return _OAI_CLIENT


def _anthropic_client():
    global _ANTHROPIC_CLIENT
    import anthropic
    if not _reuse_clients():
        return anthropic.Anthropic()
    if _ANTHROPIC_CLIENT is None:
        _ANTHROPIC_CLIENT = anthropic.Anthropic()
    return _ANTHROPIC_CLIENT


def _genai_client(api_key: str, timeout_ms: int):
    from google import genai as _genai
    from google.genai import types as _gtypes
    if not _reuse_clients():
        return _genai.Client(api_key=api_key,
                             http_options=_gtypes.HttpOptions(timeout=timeout_ms))
    key = (api_key, timeout_ms)
    c = _GENAI_CLIENTS.get(key)
    if c is None:
        c = _genai.Client(api_key=api_key,
                          http_options=_gtypes.HttpOptions(timeout=timeout_ms))
        _GENAI_CLIENTS[key] = c
    return c


def call_text_cascade(system: str, user: str, *,
                      max_tokens: int = 8000,
                      anthropic_model: str | None = None) -> str:
    """Try OpenAI gpt-4.1 → Gemini 2.5 Pro → Anthropic, in that order.
    Returns the first successful response text. Raises if all three fail.
    `anthropic_model` is only used on the last fallback hop.
    """
    # 1. OpenAI — fail FAST to Gemini. NEVER use a reasoning model (gpt-5) here: it
    # returned empty output + timed out, silently dropping the whole cascade to
    # Anthropic (PD 2026-06-08/11). Model = models.OPENAI_TEXT (gpt-4.1). Short
    # timeout + no SDK retries so a slow provider can't stall the launch batch.
    _llm_timeout = int(os.environ.get("LLM_TIMEOUT_S", "90"))
    from agents import circuit
    # PD 2026-06-08: circuit breaker — skip a provider that just failed (cooldown)
    # instead of wasting the 45s timeout on every one of an av concept's ~9 calls.
    if circuit.is_down("openai"):
        log.info("LLM cascade: skip OpenAI (circuit open) → Gemini")
    else:
        try:
            client = _openai_client().with_options(timeout=_llm_timeout, max_retries=0)
            resp = client.chat.completions.create(
                model=_models.OPENAI_TEXT,
                messages=([
                    {"role": "system", "content": system}
                ] if system else []) + [
                    {"role": "user", "content": user}
                ],
                max_completion_tokens=max_tokens,  # PD 2026-06-09: was unset → truncation
            )
            if resp.choices and resp.choices[0].finish_reason == "length":
                raise RuntimeError("openai output truncated")
            log.info("LLM cascade: OpenAI used")
            circuit.mark_up("openai")
            _log_text("openai", _models.OPENAI_TEXT, "openai_text", resp)
            return (resp.choices[0].message.content or "").strip()
        except Exception as e:
            circuit.mark_down("openai")
            log.warning("OpenAI failed (%s) — circuit open, trying Gemini", e)
    # 2. Gemini
    try:
        if circuit.is_down("gemini"):
            log.info("LLM cascade: skip Gemini (circuit open) → Anthropic")
            raise RuntimeError("gemini circuit open")
        # PD 2026-06-08: use the NEW google.genai SDK with an http_options timeout.
        # The legacy google.generativeai SDK ignored the timeout on DNS failures and
        # hung 600s per call (intermittent googleapis DNS flakiness) — that single
        # bug made each proposal take 10+ min and stalled the whole launch batch.
        from google.genai import types as _gtypes
        api_key = os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise RuntimeError("GOOGLE_API_KEY missing")
        gclient = _genai_client(api_key, int(os.getenv("LLM_TIMEOUT_S", "90")) * 1000)
        model_name = _models.GEMINI_TEXT
        resp = gclient.models.generate_content(
            model=model_name,
            contents=user,
            config=_gtypes.GenerateContentConfig(
                system_instruction=system or None,
                max_output_tokens=max_tokens),  # PD 2026-06-09: was unset → ~8k truncation
        )
        try:
            fr = str((resp.candidates or [{}])[0].finish_reason or "")
            if "MAX_TOKENS" in fr.upper():
                raise RuntimeError("gemini output truncated")
        except (IndexError, AttributeError):
            pass
        log.info("LLM cascade: Gemini used")
        circuit.mark_up("gemini")
        _log_text("google", model_name, "gemini_text", resp)
        return (resp.text or "").strip()
    except Exception as e:
        if "circuit open" not in str(e):   # real failure, not a skip → open circuit
            circuit.mark_down("gemini")
        log.warning("Gemini failed (%s) — last fallback Anthropic", e)
    # 3. Anthropic last resort. Stream, not create(): with max_tokens up to 16k the
    # non-streaming SDK raises "Streaming is required …" and this last-resort hop would
    # itself fail, collapsing the cascade. Streaming returns the same final Message.
    client = _anthropic_client()
    _akw = dict(model=(anthropic_model or _models.ANTHROPIC_TEXT),
                max_tokens=max_tokens,
                messages=[{"role": "user", "content": user}])
    if system:
        _akw["system"] = system
    with client.messages.stream(**_akw) as _stream:
        msg = _stream.get_final_message()
    log.info("LLM cascade: Anthropic last-resort used")
    if getattr(msg, "stop_reason", "") == "max_tokens":
        log.warning("cascade Anthropic output truncated (max_tokens=%s)", max_tokens)
    _log_text("anthropic", (anthropic_model or _models.ANTHROPIC_TEXT), "anthropic_text", msg)
    parts = [b.text for b in msg.content if getattr(b, "type", "") == "text"]
    return "".join(parts).strip()


def _caller_label() -> str:
    """First frame OUTSIDE this module = the agent that made the cascade call.
    Attributes the ledger `stage` per-caller (was flat 'cascade' → all 234 calls/day
    lumped, so we couldn't see WHICH 40k-token prompt drove the $). Best-effort:
    'module.func' (e.g. 'producer._propose_realfootage_singlepass'); 'cascade' on any
    failure. CURRENT_STAGE env still wins when a caller sets it explicitly."""
    try:
        import sys
        f = sys._getframe(1)  # start above _caller_label; skip all in-module frames below
        while f is not None:
            mod = f.f_globals.get("__name__", "")
            if mod != __name__:  # left llm_cascade
                return f"{mod.rsplit('.', 1)[-1]}.{f.f_code.co_name}"
            f = f.f_back
    except Exception:
        pass
    return "cascade"


def _log_text(provider: str, model: str, price_key: str, resp) -> None:
    """Best-effort cost-ledger entry for one text call; pulls token usage when present."""
    try:
        from agents import api_ledger as _led
        meta = None
        u = getattr(resp, "usage", None)
        if u is not None:
            tot = (getattr(u, "total_tokens", None)
                   or ((getattr(u, "input_tokens", 0) or 0) + (getattr(u, "output_tokens", 0) or 0)))
            if tot:
                meta = {"tokens": int(tot)}
        _led.log_call(provider, "text", price_key=price_key, model=model,
                      stage=os.getenv("CURRENT_STAGE") or _caller_label(),
                      card_id=os.getenv("CURRENT_CARD_ID") or None, meta=meta)
    except Exception:
        pass


def call_user_only(prompt: str, *, max_tokens: int = 4000) -> str:
    """Convenience for one-shot prompt without a system message."""
    return call_text_cascade("", prompt, max_tokens=max_tokens)


# Anthropic $/1M tokens by TIER: (input, cache-write-5m, cache-read, output). The cached cost
# MUST be priced by the ACTUAL model — a hardcoded Sonnet rate silently under-counts ~5× when the
# call ran on Opus (RF_CACHE_MODEL override), which made the ledger/cost-report lie and an
# auto-recharge look unexplained (PD 2026-12-07). Pick the tier from the model string.
_CACHE_RATES = {
    "opus":   (15.0, 18.75, 1.50, 75.0),
    "sonnet": (3.0, 3.75, 0.30, 15.0),
    "haiku":  (0.80, 1.0, 0.08, 4.0),
}


def _cache_rate_for(model: str) -> tuple:
    m = (model or "").lower()
    if "opus" in m:
        return _CACHE_RATES["opus"]
    if "haiku" in m:
        return _CACHE_RATES["haiku"]
    return _CACHE_RATES["sonnet"]  # sonnet / unknown default


_CACHED_RATE = _CACHE_RATES["sonnet"]  # back-compat alias (sonnet default)


def _log_cached(model: str, u) -> None:
    """Ledger entry for a cached Anthropic call — cost accounts for the cache
    discount (read ≈ 0.1× input), and meta carries cache_read/write so the report
    can SHOW the cache actually hitting."""
    try:
        from agents import api_ledger as _led
        inp = int(getattr(u, "input_tokens", 0) or 0)
        cw = int(getattr(u, "cache_creation_input_tokens", 0) or 0)
        cr = int(getattr(u, "cache_read_input_tokens", 0) or 0)
        out = int(getattr(u, "output_tokens", 0) or 0)
        ri, rw, rr, ro = _cache_rate_for(model)   # price by the ACTUAL model, not a fixed tier
        cost = (inp * ri + cw * rw + cr * rr + out * ro) / 1_000_000.0
        _led.log_call("anthropic", "text", price_key="anthropic_text_cached", model=model,
                      stage=os.getenv("CURRENT_STAGE") or _caller_label(),
                      card_id=os.getenv("CURRENT_CARD_ID") or None, est_cost=cost,
                      meta={"tokens": inp + cw + cr + out, "cache_read": cr, "cache_write": cw})
    except Exception:
        pass


def _dump_truncated(model: str, max_tokens: int, msg) -> None:
    """Save an output that hit max_tokens. Escalating the ceiling only re-rolls the
    sample; the cut-off text is the only evidence of WHY it ran long (e.g. the model
    narrating every pool clip before the JSON), so keep it for diagnosis."""
    try:
        import datetime as _dt
        from pathlib import Path as _P
        d = _P(__file__).resolve().parent.parent / "data" / "output" / "artifacts"
        d.mkdir(parents=True, exist_ok=True)
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        f = d / f"truncated_{_dt.datetime.now():%Y%m%d_%H%M%S}_{max_tokens}.txt"
        f.write_text(f"# model={model} max_tokens={max_tokens} "
                     f"stage={os.getenv('CURRENT_STAGE') or _caller_label()}\n{text}",
                     encoding="utf-8")
        log.warning("truncated output saved: %s (%d chars, head=%r)", f, len(text), text[:160])
    except Exception as e:  # noqa: BLE001 — diagnosis must never break the call
        log.warning("truncated-output dump failed: %s", e)


def call_text_cached(system: str, user: str, *, max_tokens: int = 12000,
                     model: str | None = None, cache_prefix: str | None = None,
                     ttl: str | None = None) -> str:
    """Anthropic-PRIMARY variant of call_text_cascade for HEAVY, REPEATED prompts.

    The large STATIC `system` is sent with cache_control=ephemeral, so a retry loop that
    re-sends the same context (the RF single-pass pool on every re-proposal) pays full
    price ONCE (cache write) then ~90% off on each re-send (cache read). Put everything
    STABLE in `system`; put only the per-attempt dynamic bit (Giri feedback) in `user`.

    `cache_prefix` (PD 2026-12-20): a leading slice of `system` that is identical across
    EVERY call (not just one slot's retries) — e.g. the static prompt TEMPLATE, shared by
    all RF slots in a batch. When given (and `system` starts with it), it becomes its OWN
    cache breakpoint, so that common template is cache-READ batch-wide even when the slot's
    pool (the rest of `system`) differs per slot and forces a fresh write. Two breakpoints:
    [prefix] hits across slots, [prefix+rest] hits within one slot's retries. Without it a
    single block means a per-slot pool diff busts the whole cache incl. the shared template
    (that was the measured ~0% hit-ratio: see producer.RF_PROMPT_CACHE).

    `ttl` ("5m" default, or "1h" for the extended-cache beta) widens the window so retries
    that straddle the render/review gap (>5min apart) still read instead of re-writing.

    Falls back to the normal OpenAI→Gemini cascade (same content) on ANY Anthropic failure,
    so it degrades to today's exact path. Caller opts in via its own flag (e.g.
    RF_PROMPT_CACHE)."""
    from agents import circuit
    model = model or os.getenv("RF_CACHE_MODEL", "claude-sonnet-4-6")
    ttl = ttl or os.getenv("RF_CACHE_TTL", "5m")
    # Build the system blocks. A `cache_prefix` that is a true leading slice of `system`
    # is split off as its own cached breakpoint (shared-template read across slots); the
    # remainder is a second cached breakpoint (per-slot pool read within a slot's retries).
    _cc = {"type": "ephemeral"}
    if ttl and ttl != "5m":
        _cc["ttl"] = ttl  # "1h" requires the extended-cache-ttl beta header (added below)
    if cache_prefix and system.startswith(cache_prefix) and len(system) > len(cache_prefix):
        _sys_blocks = [
            {"type": "text", "text": cache_prefix, "cache_control": dict(_cc)},
            {"type": "text", "text": system[len(cache_prefix):], "cache_control": dict(_cc)},
        ]
    else:
        _sys_blocks = [{"type": "text", "text": system, "cache_control": dict(_cc)}]
    _extra = ({"extra_headers": {"anthropic-beta": "extended-cache-ttl-2025-04-11"}}
              if _cc.get("ttl") else {})
    if not circuit.is_down("anthropic"):
        client = _anthropic_client()
        _mt = max_tokens
        _cap = int(os.getenv("CACHED_MAX_TOKENS_CAP", "24000"))
        while True:
            try:
                # Stream, not create(): anthropic SDK rejects a non-streaming call whose
                # max_tokens implies a >10-min generation ("Streaming is required …"). Our
                # RF pool prompts run max_tokens 12k–24k, so every cached call was raising
                # that guard and silently falling back to the un-cached cascade (defeating
                # the whole point of this path). Streaming carries cache_control + usage
                # identically; get_final_message() returns the same Message we inspect below.
                with client.messages.stream(
                    model=model, max_tokens=_mt,
                    system=_sys_blocks,
                    messages=[{"role": "user", "content": user or "위 지침대로 지금 작성하라."}],
                    **_extra,
                ) as _stream:
                    msg = _stream.get_final_message()
                # Truncation is NOT an outage — escalate the ceiling and retry the SAME (cached)
                # call so we keep the ~90% cache-read discount instead of losing it to the
                # cascade (PD 2026-09-07: RF cached calls were truncating at 12k → falling back to
                # the expensive un-cached cascade every re-proposal).
                if getattr(msg, "stop_reason", "") == "max_tokens":
                    _dump_truncated(model, _mt, msg)
                if getattr(msg, "stop_reason", "") == "max_tokens" and _mt < _cap:
                    _mt = min(_cap, _mt * 2)
                    log.warning("cached Anthropic truncated — retrying at max_tokens=%d", _mt)
                    continue
                if getattr(msg, "stop_reason", "") == "max_tokens":
                    raise RuntimeError("anthropic output truncated at cap")
                circuit.mark_up("anthropic")
                _log_cached(model, getattr(msg, "usage", None))
                return "".join(b.text for b in msg.content
                               if getattr(b, "type", "") == "text").strip()
            except Exception as e:
                if "truncated" not in str(e):
                    circuit.mark_down("anthropic")
                log.warning("cached Anthropic failed (%s) — falling back to cascade", e)
                break
    return call_text_cascade(system, user, max_tokens=max_tokens)
