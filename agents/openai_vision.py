"""agents/openai_vision.py — pd_notes-authoritative multi-frame grounding VLM.

WHY THIS EXISTS (PD 2026-09-20)
-------------------------------
Captions/titles were betraying the footage: a two-pet cafe-terrace outing got
titled "레오가 나무를 짚었다" (Ryani erased) and an outdoor scene got called "우리 집
일상" (outdoor → home). Root: the generators + the grammar render path grounded on
a SINGLE flash frame, and flash (a) misses the smaller/darker subject on a mid
frame and (b) can't read an ambiguous location (a cafe terrace is neither clearly
indoor nor outdoor — the open sky is only in SOME frames).

Two things fix this and this module provides both:
  1. **Multi-frame span** — sample the whole cut, not one frame, so the subject
     UNION (a pet that only appears in frame 3) and the location (open sky in frame
     5) are recoverable. All frames go in ONE call so the model reasons across them.
  2. **pd_notes as ground truth** — 함미하비 (grandma) writes a human description
     when she sends a clip on Slack; it lands in `assets.pd_notes` and is the single
     most reliable source ("카페에서 레오랑 랴니…밖에 나가서 레오는 나무도 타고" =
     both pets + outdoor, which every VLM got wrong from pixels alone). flash IGNORES
     this override in practice; gpt-4o-mini OBEYS it. So the grounding model is
     `models.VLM_GROUNDING` (gpt-4o-mini), NOT the flash tagger.

Used by:
  - scripts/tag_assets_vlm.py  — the pd_notes re-tag path (bulk, slack+pd_notes assets)
  - agents/cameraman.py        — the render-time per-cut grounding gate (a few clips
                                 an episode actually uses; cheap + output-direct)

This is deliberately model-agnostic on the transport (OpenAI chat vision) so a swap
is one env var (VLM_GROUNDING_MODEL). No DB writes happen here — callers map the
returned dict into their own schema.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import subprocess
from pathlib import Path

log = logging.getLogger("openai_vision")

try:
    from agents import models as _models
    _GROUNDING_MODEL = _models.VLM_GROUNDING
except Exception:  # pragma: no cover — models canon should always import
    _GROUNDING_MODEL = os.getenv("VLM_GROUNDING_MODEL", "gpt-4o-mini")


# ── Process-level grounding cache (PD 2026-11-30 cost runaway) ───────────────
# A self-heal grind re-proposes the SAME RF slot up to ~36× (REVIEWER_MAX_REWRITES ×
# RF_SELFHEAL_ROUNDS), and every re-proposal re-grounded the SAME clips from scratch —
# the uninstrumented bulk of the OpenAI bill. Frames are deterministic from a clip's
# path, so grounding is a PURE function of (path, pd_notes, captured_iso, model-config):
# memoize it for the life of the process (one batch run) so a re-grounded clip is free.
# Bounded + kill-switchable (VLM_GROUNDING_CACHE=0). Keyed on the asset identity, NOT the
# frame bytes, so it survives re-extraction to a different tmp path.
_GROUNDING_CACHE: dict[str, dict | None] = {}


def _cache_on() -> bool:
    return os.getenv("VLM_GROUNDING_CACHE", "1") != "0"


def _oai_client():
    """Shared singleton OpenAI client (FD-leak fix) — one connection pool, reused across
    all grounding calls. Falls back to a fresh client if the shared helper is unavailable."""
    try:
        from agents.llm_cascade import _openai_client
        return _openai_client()
    except Exception:
        from openai import OpenAI
        return OpenAI(max_retries=0)


def _ground_cache_key(ident: str, pd_notes, captured_iso, tag: str) -> str:
    cfg = (os.getenv("VLM_GROUNDING_MODEL_2", "gpt-4o-mini"),
           os.getenv("VLM_GROUNDING_ENSEMBLE", "1"),
           os.getenv("VLM_GROUNDING_IMG_DETAIL", "high"),
           os.getenv("VLM_GROUNDING_MAX_FRAMES", "10"), _GROUNDING_MODEL)
    import hashlib
    raw = "|".join(str(x) for x in (tag, ident, pd_notes or "", captured_iso or "", cfg))
    return hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()


# ── Frame sampling across the full span ─────────────────────────────────────
# 5 fractions across the clip. The endpoints are pulled in slightly (0.05/0.95)
# to dodge black lead-in / trailing frames. A cafe terrace's open sky, or a pet
# that only walks into frame late, shows up in exactly these off-center samples —
# a single mid frame (0.50) misses both. Env-tunable for cost/accuracy.
def _fracs() -> list[float]:
    raw = os.getenv("VLM_GROUNDING_FRACS", "0.05,0.30,0.50,0.70,0.95")
    out = []
    for tok in raw.split(","):
        tok = tok.strip()
        if not tok:
            continue
        try:
            out.append(max(0.0, min(1.0, float(tok))))
        except ValueError:
            continue
    return out or [0.05, 0.30, 0.50, 0.70, 0.95]


def _duration_sec(video_path: Path) -> float:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nk=1:nw=1", str(video_path)],
            capture_output=True, text=True, timeout=30).stdout.strip()
        return float(out)
    except Exception:
        return 10.0


def frames_from_video(video_path: Path, n: int | None = None,
                      tmp_prefix: str = "ovground") -> list[Path]:
    """Extract N frames evenly across the clip's span. Returns the JPG paths that
    were successfully written (may be fewer than requested on a very short clip)."""
    video_path = Path(video_path)
    dur = _duration_sec(video_path)
    if n is None:
        # PD 2026-10-06: duration-aware frame FREQUENCY. A fixed 5-frame even sample is too sparse
        # on a long clip and misses a BRIEF pet appearance — the occluded orange cat that is only
        # in frame for ~2s falls BETWEEN the sampled frames, so no model (however big) can see him.
        # Sample ~1 frame per SEC_PER_FRAME so longer clips get DENSER temporal coverage; clamp to
        # [MIN, MAX]. (Resolution + model size help a frame we HAVE; frequency decides which frames
        # we have at all.)
        spf = max(0.5, float(os.getenv("VLM_GROUNDING_SEC_PER_FRAME", "2.0")))
        _min = int(os.getenv("VLM_GROUNDING_MIN_FRAMES", "6"))
        _max = int(os.getenv("VLM_GROUNDING_MAX_FRAMES", "10"))
        n = max(_min, min(_max, round((dur or 10.0) / spf)))
    if n <= 1:
        fracs = [0.5]
    else:
        fracs = [0.05 + (0.90 * i / (n - 1)) for i in range(n)]
    tmp = Path(os.getenv("TMPDIR", "/tmp"))
    stem = re.sub(r"[^A-Za-z0-9_]", "", video_path.stem)[-16:] or "clip"
    out: list[Path] = []
    for i, fr in enumerate(fracs):
        p = tmp / f"{tmp_prefix}_{stem}_{i}.jpg"
        try:
            _fw = os.getenv("VLM_GROUNDING_FRAME_WIDTH", "1024")  # PD 2026-10-06: bigger frames so
            subprocess.run(                                       # the small/occluded orange cat is resolvable
                ["ffmpeg", "-y", "-ss", str(round(dur * fr, 2)), "-i", str(video_path),
                 "-frames:v", "1", "-vf", f"scale={_fw}:-1", str(p)],
                capture_output=True, timeout=30)
            if p.exists() and p.stat().st_size > 0:
                out.append(p)
        except Exception:
            continue
    return out


def _resolve_asset_frames(file_path: str, kind: str = "video",
                          n: int | None = None) -> list[Path]:
    """Frames for an asset row. Downloads from GCS if the local copy is missing
    (VM runs the batch; the file may only be in the bucket)."""
    lp: Path
    try:
        from icloud import gcs
        lp = Path(gcs.local_path(file_path))
        if not lp.exists():
            got = gcs.download_to(file_path)
            if got:
                lp = Path(got)
    except Exception:
        lp = Path(file_path)
    if not lp.exists():
        return []
    if kind == "photo":
        return [lp]
    return frames_from_video(lp, n=n)


# ── Prompt ──────────────────────────────────────────────────────────────────
_BASE_PROMPT = """\
You are grounding a real pet video clip for a YouTube Shorts channel with TWO pets:
- **Ryani (랴니)**: small BLACK French Bulldog, NO tail, thin white markings on
  chin/chest/paws, spayed FEMALE, senior (11yo).
- **Leo (레오)**: ORANGE tabby CAT, young (born ~2025-09), male, prankster.

You are shown MULTIPLE frames sampled across the SAME clip's timeline (start→end).
Reason about the WHOLE clip, not any single frame:
- A pet counts as PRESENT if it appears in ANY frame (union across frames). A small
  or dark pet may only be visible in one frame — still count it.
- ★BOTH PETS ARE USUALLY TOGETHER, especially on an outing. Actively hunt for BOTH in
  EVERY frame before deciding one is absent. Leo (orange cat) is SMALL and very often
  sits BEHIND, BESIDE, under, or partly hidden by Ryani (the bigger black dog) — a patch
  of orange tabby fur, a cat ear, or a striped tail is enough to count him PRESENT. The
  single most common error here is reporting "Ryani only" when the orange cat is right
  there but small/occluded. Only say one pet is absent if you are confident it is in NONE
  of the frames. (But count a pet ONLY on REAL evidence of THAT animal — orange-tabby fur
  for Leo, a black bat-eared dog for Ryani; never invent a pet from a shadow, a dark bag,
  or the owner's hand/arm.) When you DO see both, set ryani_present AND leo_present true.
- Attribute nothing — you only report WHO is present and WHERE, not who did what.
- Judge location from ALL frames together. A cafe TERRACE or a patio is OUTDOOR even
  if one frame looks enclosed — look for open sky, street, trees, railings, exterior.
- HOME vs CAFE — judge by the ACTUAL signals, don't default either way. COMMERCIAL cafe:
  other customers, a menu/counter, cafe signage, rows of matching service tables/chairs on
  a wooden deck/terrace. The owner's HOME: home furnishings, an indoor room, or especially
  a HOME FLOOR MAT/RUG — e.g. a sky-blue diamond-pattern mat is their home floor. These
  owners genuinely go to cafes often, so a deck/terrace with scattered cafe tables IS
  usually "cafe terrace" (correct) — call it "home" ONLY when a home signal (that mat, a
  room, home furniture) is actually visible.
- Do NOT invent. If the frames genuinely don't show something, say so.

Return ONLY valid JSON (no markdown fences):
{
  "ryani_present": true|false,
  "leo_present": true|false,
  "other_animal": "none" | "cat" | "dog" | "...",
  "indoor_outdoor": "indoor" | "outdoor" | "ambiguous",
  "location_type": "home" | "cafe" | "outdoor" | "vet" | "car" | "other",
  "location_specific": "short phrase, e.g. 'cafe terrace', 'apartment living room', 'park path'",
  "scene_ko": "1-2 factual Korean sentences: who is present (BOTH if both) and where. No embellishment.",
  "confidence": 0.0-1.0,
  "notes": "anything the frames make uncertain (e.g. 'terrace only visible frame 5')"
}
"""


# OpenAI Structured Outputs (notes/model_prompting_guides.md §VLM: "always use Structured Outputs
# instead of JSON mode"). strict mode requires every property in `required` + additionalProperties
# false — mirrors _BASE_PROMPT's shape exactly. Kill-switch STRUCT_OUT_OPENAI=0 reverts to the
# prompt-asked JSON + regex-strip parser (kept below as the fallback).
_GROUNDING_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "ryani_present": {"type": "boolean"},
        "leo_present": {"type": "boolean"},
        "other_animal": {"type": "string"},
        "indoor_outdoor": {"type": "string", "enum": ["indoor", "outdoor", "ambiguous"]},
        "location_type": {"type": "string",
                          "enum": ["home", "cafe", "outdoor", "vet", "car", "other"]},
        "location_specific": {"type": "string"},
        "scene_ko": {"type": "string"},
        "confidence": {"type": "number"},
        "notes": {"type": "string"},
    },
    "required": ["ryani_present", "leo_present", "other_animal", "indoor_outdoor",
                 "location_type", "location_specific", "scene_ko", "confidence", "notes"],
}


def _pd_notes_clause(pd_notes: str | None) -> str:
    pdn = (pd_notes or "").strip()
    if not pdn:
        return ""
    # Strip pipeline markers, keep the human story.
    for mk in ("[BRANDING]", "[EXCLUDE]"):
        pdn = pdn.replace(mk, "")
    pdn = pdn.strip()
    if not pdn:
        return ""
    return (
        "\n\n★AUTHORITATIVE GROUND TRUTH — the pet owner (grandma) wrote this "
        "description when she sent the clip. It is TRUE and OVERRIDES what any single "
        "frame appears to show. If it says both pets are present, both are present. If "
        "it says they went outside / a cafe / a park, the location is OUTDOOR even if a "
        "frame looks enclosed. Use it to resolve every ambiguity:\n"
        f'  "{pdn}"\n'
        "Reconcile the frames WITH this note; never contradict it.")


def _temporal_clause(captured_iso: str | None) -> str:
    date = (captured_iso or "")[:10]
    if not date:
        return ""
    try:
        from agents import canon
        pre_leo = not canon.pet_exists_on("leo", captured_iso)
    except Exception:
        pre_leo = date < "2025-09-25"
    if pre_leo:
        return (f"\n\n(This clip was captured on {date}. Leo the orange cat did NOT "
                "exist yet — set leo_present=false; any orange cat here is an unknown "
                "cat, not Leo.)")
    return f"\n\n(This clip was captured on {date}.)"


# ── The call ────────────────────────────────────────────────────────────────
def ground_frames(frames: list[Path], pd_notes: str | None = None,
                  captured_iso: str | None = None, model: str | None = None) -> dict | None:
    """Send all frames in one vision call with pd_notes as ground truth.
    Returns the parsed dict (see _BASE_PROMPT schema) or None on failure."""
    frames = [Path(f) for f in frames if Path(f).exists()]
    if not frames:
        return None
    try:
        from openai import OpenAI
    except Exception as e:  # pragma: no cover
        log.warning("openai SDK unavailable: %s", e)
        return None

    prompt = _BASE_PROMPT + _pd_notes_clause(pd_notes) + _temporal_clause(captured_iso)
    content: list[dict] = [{"type": "text", "text": prompt}]
    # Cap frames sent to keep cost bounded (union rarely needs >6).
    max_imgs = int(os.getenv("VLM_GROUNDING_MAX_FRAMES", "10"))  # match the duration-aware sample ceiling
    # PD 2026-10-06: 'high' detail tiles each frame so gpt-4o can resolve a SMALL / occluded
    # subject (Leo the orange cat behind the black dog) instead of averaging it away at low-res.
    # This matches the official VLM best practice (notes/model_prompting_guides.md §VLM:
    # resolution is the binding constraint for small subjects — never ground off 'low'/thumbnails).
    # ☐ FUTURE improvement (flag, not forced): switch the JSON contract from prompt+regex-strip
    #   to OpenAI Structured Outputs (response_format json_schema strict) for guaranteed valid
    #   JSON. Deferred — this is a load-bearing grounding gate; change needs its own test pass.
    _detail = os.getenv("VLM_GROUNDING_IMG_DETAIL", "high")
    for f in frames[:max_imgs]:
        b64 = base64.b64encode(f.read_bytes()).decode()
        content.append({"type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": _detail}})

    # Reuse the singleton OpenAI client (PD 2026-11-30 FD-leak root): a fresh client per
    # grounding call leaked an httpx connection pool; grounding runs × cuts × frames ×
    # reproposes, so it was a top FD leaker → [Errno 24] → propose failed → self-heal grind.
    cl = _oai_client().with_options(
        timeout=int(os.getenv("VLM_GROUNDING_TIMEOUT", "90")), max_retries=2)

    def _create(with_schema: bool):
        kw = dict(model=model or _GROUNDING_MODEL, max_tokens=500,
                  messages=[{"role": "user", "content": content}])
        if with_schema:
            kw["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "grounding", "strict": True, "schema": _GROUNDING_SCHEMA}}
        return cl.chat.completions.create(**kw)

    _schema_on = os.getenv("STRUCT_OUT_OPENAI", "1") != "0"
    try:
        r = _create(_schema_on)
    except Exception as e:  # noqa: BLE001
        if _schema_on:  # schema unsupported by the model/snapshot → retry prompt-only
            try:
                r = _create(False)
            except Exception as e2:  # noqa: BLE001
                log.warning("grounding VLM call failed: %s", str(e2)[:200])
                return None
        else:
            log.warning("grounding VLM call failed: %s", str(e)[:200])
            return None
    # Cost visibility (PD 2026-11-30): grounding VLM was the UNINSTRUMENTED bulk of the
    # Anthropic/OpenAI bill — the api_ledger only taped a few chokepoints, so a self-heal
    # grind re-grounding the same clips 30+× was INVISIBLE in the cost report. Log every
    # billable vision hop (token-priced) so "어디서 돈이 샜나" finally sees it.
    try:
        from agents.api_ledger import log_call as _log_call
        _u = getattr(r, "usage", None)
        _tok = int(getattr(_u, "total_tokens", 0) or 0) if _u is not None else 0
        _log_call("openai", "text", model=(model or _GROUNDING_MODEL),
                  stage="openai_vision.ground_frames", meta={"tokens": _tok,
                  "frames": len(frames[:max_imgs])})
    except Exception:
        pass
    txt = (r.choices[0].message.content or "").strip()
    txt = re.sub(r"^```(?:json)?\s*", "", txt)
    txt = re.sub(r"\s*```$", "", txt)
    try:
        out = json.loads(txt)
    except Exception:
        log.warning("grounding VLM non-JSON: %s", txt[:120])
        return None
    return _normalize(out)


def _merge_grounding(g1: dict | None, g2: dict | None) -> dict | None:
    """Ensemble merge of two grounding passes (PD 2026-10-06). The dominant error is pet
    UNDER-detection — a bigger model isn't a reliable fix (gpt-4o and gpt-4o-mini each miss the
    small occluded orange cat on DIFFERENT clips). So UNION the pets: if EITHER pass sees a pet,
    trust it (over-detection is guarded in the prompt). Location is taken from the MORE CONFIDENT
    / more specific pass (location rarely under-detects, so union would add noise there)."""
    if not g1:
        return g2
    if not g2:
        return g1
    ry = bool(g1.get("ryani_present") or g2.get("ryani_present"))
    le = bool(g1.get("leo_present") or g2.get("leo_present"))
    subjects = [s for s, on in (("ryani", ry), ("leo", le)) if on]

    def _loc_score(g: dict) -> float:
        s = float(g.get("confidence") or 0.5)
        if g.get("location_type") not in ("other", None, ""):
            s += 0.3
        if g.get("indoor_outdoor") in ("indoor", "outdoor"):
            s += 0.1
        return s

    base = g1 if _loc_score(g1) >= _loc_score(g2) else g2
    out = dict(base)
    out.update(ryani_present=ry, leo_present=le, subjects=subjects,
               subjects_csv=(",".join(subjects) or None),
               focus_subject=("both" if len(subjects) == 2
                              else (subjects[0] if subjects else "neither")))
    return out


def _ground_ensemble(frames: list[Path], pd_notes: str | None,
                     captured_iso: str | None) -> dict | None:
    """Ground with the primary model, then (unless disabled) a SECOND model and union the pets —
    the robust fix for occluded-pet under-detection (VLM_GROUNDING_ENSEMBLE=0 → single pass)."""
    g1 = ground_frames(frames, pd_notes=pd_notes, captured_iso=captured_iso, model=_GROUNDING_MODEL)
    if os.getenv("VLM_GROUNDING_ENSEMBLE", "1") != "1":
        return g1
    m2 = os.getenv("VLM_GROUNDING_MODEL_2", "gpt-4o-mini")
    if not m2 or m2 == _GROUNDING_MODEL:
        return g1
    try:
        g2 = ground_frames(frames, pd_notes=pd_notes, captured_iso=captured_iso, model=m2)
    except Exception as e:  # noqa: BLE001
        log.warning("ensemble 2nd pass failed (%s) — using primary only", str(e)[:100])
        return g1
    return _merge_grounding(g1, g2)


def ground_video(video_path: Path, pd_notes: str | None = None,
                 captured_iso: str | None = None, n: int | None = None) -> dict | None:
    """Convenience: extract frames from a clip on disk, then ground them (ensemble)."""
    key = _ground_cache_key(str(video_path), pd_notes, captured_iso, "video")
    if _cache_on() and key in _GROUNDING_CACHE:
        c = _GROUNDING_CACHE[key]
        return dict(c) if c is not None else None  # copy: callers mutate (grammar: motion_peak)
    frames = frames_from_video(Path(video_path), n=n)
    out = _ground_ensemble(frames, pd_notes, captured_iso)
    if _cache_on():
        _GROUNDING_CACHE[key] = dict(out) if out is not None else None
    return out


def ground_asset(file_path: str, kind: str = "video", pd_notes: str | None = None,
                 captured_iso: str | None = None, n: int | None = None) -> dict | None:
    """Convenience for a DB asset row: resolve GCS path, extract, ground (ensemble)."""
    key = _ground_cache_key(str(file_path), pd_notes, captured_iso, f"asset:{kind}")
    if _cache_on() and key in _GROUNDING_CACHE:
        c = _GROUNDING_CACHE[key]
        return dict(c) if c is not None else None  # copy: callers mutate (grammar: motion_peak)
    frames = _resolve_asset_frames(file_path, kind=kind, n=n)
    out = _ground_ensemble(frames, pd_notes, captured_iso)
    if _cache_on():
        _GROUNDING_CACHE[key] = dict(out) if out is not None else None
    return out


_ACTION_PROMPT = """\
You see frames IN TIME ORDER from ONE short pet clip. Report the KEY ACTIONS in time order and
WHICH pet does each — captioning needs this: a caption that says the wrong pet did the move
(e.g. "Leo turned around" when it was the black dog) is the error to prevent.
Pets: Ryani (랴니, BLACK French Bulldog, no tail) · Leo (레오, ORANGE tabby cat).
Rules: describe ONLY what the frames show, in time order; attribute each action to the RIGHT pet
by its look (orange cat = Leo, black dog = Ryani); if only one pet acts, describe only that one;
do not invent an action or a pet.
Return ONLY JSON: {"action_ko": "1-2 Korean sentences, time-ordered who-does-what"}"""


def read_action(file_path: str, kind: str = "video", pd_notes: str | None = None) -> str | None:
    """PD 2026-10-06: a DENSE per-clip action read for CAPTIONING (grammar has no frame-grounded
    captioner, so its Writer guessed who did what → 레오↔랴니 attribution bugs). Sample the clip
    finely (~1 fps) and return a short time-ordered 'who does what' line to feed the copy Writer.
    Photos / failures → None. GRAMMAR_ACTION_READ=0 (checked by the caller) disables."""
    if kind == "photo":
        return None
    try:
        from pathlib import Path as _P
        src = file_path                                   # resolve local path (download if needed)
        try:
            from icloud import gcs
            src = gcs.local_path(file_path)
            if not _P(src).exists():
                src = gcs.download_to(file_path) or file_path
        except Exception:
            src = file_path
        dur = _duration_sec(_P(src))
        n = max(6, min(int(os.getenv("GRAMMAR_ACTION_MAX_FRAMES", "16")),
                       round((dur or 8.0) / max(0.3, float(os.getenv("GRAMMAR_ACTION_SEC_PER_FRAME", "1.0"))))))
        frames = frames_from_video(_P(src), n=n)
        if not frames:
            return None
    except Exception as e:  # noqa: BLE001
        log.warning("action-read frame extract failed: %s", str(e)[:100])
        return None
    try:
        from openai import OpenAI
    except Exception:
        return None
    prompt = _ACTION_PROMPT + _pd_notes_clause(pd_notes)
    content: list[dict] = [{"type": "text", "text": prompt}]
    _detail = os.getenv("VLM_GROUNDING_IMG_DETAIL", "high")
    for f in frames:
        b64 = base64.b64encode(f.read_bytes()).decode()
        content.append({"type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": _detail}})
    try:
        cl = _oai_client().with_options(
            timeout=int(os.getenv("VLM_GROUNDING_TIMEOUT", "90")), max_retries=2)
        r = cl.chat.completions.create(model=_GROUNDING_MODEL, max_tokens=300,
                                       messages=[{"role": "user", "content": content}])
        txt = (r.choices[0].message.content or "").strip()
        txt = re.sub(r"^```(?:json)?\s*", "", txt); txt = re.sub(r"\s*```$", "", txt)
        return (json.loads(txt).get("action_ko") or "").strip() or None
    except Exception as e:  # noqa: BLE001
        log.warning("action-read VLM failed: %s", str(e)[:120])
        return None


def _normalize(d: dict) -> dict:
    """Coerce the raw model dict into a stable shape + derive convenience fields."""
    def _b(k):
        v = d.get(k)
        return bool(v) if isinstance(v, bool) else str(v).strip().lower() in ("true", "yes", "1")
    ryani = _b("ryani_present")
    leo = _b("leo_present")
    subjects = [s for s, on in (("ryani", ryani), ("leo", leo)) if on]
    io = str(d.get("indoor_outdoor") or "").strip().lower()
    if io not in ("indoor", "outdoor", "ambiguous"):
        io = "ambiguous"
    loc = str(d.get("location_type") or "").strip().lower()
    if loc not in ("home", "cafe", "outdoor", "vet", "car", "other"):
        loc = "other"
    try:
        conf = float(d.get("confidence"))
    except Exception:
        conf = 0.5
    return {
        "ryani_present": ryani,
        "leo_present": leo,
        "subjects": subjects,                # ['ryani','leo'] union
        "subjects_csv": ",".join(subjects) or None,
        "focus_subject": ("both" if len(subjects) == 2 else (subjects[0] if subjects else "neither")),
        "indoor_outdoor": io,
        "location_type": loc,
        "location_specific": str(d.get("location_specific") or "").strip() or None,
        "scene_ko": str(d.get("scene_ko") or "").strip() or None,
        "other_animal": str(d.get("other_animal") or "none").strip().lower(),
        "confidence": max(0.0, min(1.0, conf)),
        "notes": str(d.get("notes") or "").strip(),
    }
