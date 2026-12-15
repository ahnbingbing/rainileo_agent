"""agents/mv_entities.py — MV cast single-source (roster-aware entity resolution).

One place that answers "who can appear in THIS MV, and how is each one locked / referenced / checked".
Kills the solo-summon / wrong-animal drift class: the per-subject derivations — lock phrasing
(scripts.mv_render._lock), still refs + identity (scripts.mv_still._refs_and_identity), and the VLM
gate cast + checks (agents.mv_physics_gate.cast_and_checks_for) — each ASSUMED the channel default
cast = Ryani + Leo. So a solo or ambiguous cut on a guest-character MV (Taepoong, no Leo) could summon
the wrong animal (the c01 taepoong-solo bug, patched case-by-case in the driver's own _mv_cast). Here
the MV declares a ROSTER — a HARD ALLOWLIST of character keys — and every derivation reads it:
  • an ambiguous subject ("both"/None) expands to the roster (Leo CANNOT appear if not in the roster);
  • a named-but-off-roster character is a contract violation (warned + dropped), never silently drawn.

DESIGN (notes/mv_consistency_plan.md Phase B①):
  • Per-character DETAIL (ref image, identity text, locks, cast fragment) lives ONCE — referenced from
    the existing constants (mv_render.LOCK_*, mv_still.RYA/LEO/TAE/…, mv_principles.VLM_FIDELITY_*) via
    lazy import, so NO string is duplicated and the DEFAULT roster output is BYTE-IDENTICAL to today.
  • ROSTER is only a switch over which characters are active; default = channel pets (leo, ryani). Most
    MVs declare nothing. A guest MV declares one line: roster=["ryani", "taepoong"]. The roster is the
    superset of every cut's subject characters (auto-derivable), so a named off-roster key means a real
    data error, not a normal case.
  • Props / places stay in art_direction + canonical_ref (NOT the roster) — a v2 may absorb them.

Kill-switch MV_ENTITY_BANK=0 → roster is ignored (treated as the channel default), reverting the
roster behaviour to the legacy subject-driven path for an emergency rollback.
"""
from __future__ import annotations

import logging
import os

log = logging.getLogger("agents.mv_entities")

# Channel core pets. Order mirrors mv_still._refs_and_identity('both') == [LEO, RYANI] and the legacy
# _lock('both') == LOCK_BOTH, so the default roster reproduces today's output exactly.
DEFAULT_ROSTER = ("leo", "ryani")

_ALIAS = {"rya": "ryani", "ryan": "ryani", "tae": "taepoong", "taepung": "taepoong", "cat": "leo"}

# Solo-Ryani cast fragment for a Leo-less roster — the inspector's built-in default (Ryani+Leo) would
# EXPECT a cat on a solo-Ryani cut (the false-negative _mv_cast fixed). Mirrors the driver's string.
_RYA_SOLO = ("one small BLACK TAILLESS French bulldog (bat ears, a generous white chest bib, white chin "
             "and paws, NO tail)")
_LEO_SOLO = "one orange tabby cat (dark M-forehead, chartreuse eyes)"


def _bank_on() -> bool:
    return os.getenv("MV_ENTITY_BANK", "1") != "0"


def normalize_roster(roster) -> tuple:
    """A list/tuple/str of character keys → a de-duplicated, alias-resolved tuple. Empty → channel default."""
    if not roster:
        return DEFAULT_ROSTER
    if isinstance(roster, str):
        roster = roster.replace("+", "_").split("_")
    out: list[str] = []
    for r in roster:
        k = _ALIAS.get(str(r).lower().strip(), str(r).lower().strip())
        if k and k not in out:
            out.append(k)
    return tuple(out) if out else DEFAULT_ROSTER


def _subject_keys(subject):
    """Subject string → list of entity keys, or None if AMBIGUOUS ('both'/''/None/'pair')."""
    s = (subject or "").lower().replace("+", "_").strip()
    if s in ("", "both", "pair", "all", "duo", "together"):
        return None
    return [_ALIAS.get(p, p) for p in s.split("_") if p]


def resolve(subject, roster=None) -> list:
    """Entity keys present in a cut, gated by the roster (see module docstring).

      • ambiguous ('both'/None)        → the whole roster (Leo excluded if the roster has no Leo)
      • named & in roster              → honoured
      • named & off-roster:
          – roster EXPLICITLY declared → HARD ALLOWLIST: log.warning + DROP (never summon) — a declared
            roster is an intentional contract, so an off-roster name is a stale/typo data error;
          – roster DEFAULTED (none given) → LENIENT: honour it (byte-identical to the roster-unaware
            legacy, so an undeclared guest cut is not silently dropped). Declaring a roster opts in to
            the hard allowlist.
      • dropped to empty               → fall back to the roster (resilience, no crash)
    MV_ENTITY_BANK=0 ignores the declared roster (channel default) = legacy behaviour."""
    explicit = roster is not None and _bank_on()
    rost = normalize_roster(roster) if _bank_on() else DEFAULT_ROSTER
    keys = _subject_keys(subject)
    if keys is None:
        return list(rost)
    off = [k for k in keys if k not in rost]
    if not off or not explicit:
        return keys                         # all in roster, OR lenient defaulted roster → honour as-is
    log.warning("mv_entities: subject %r names off-roster %s (declared roster=%s) — dropped (never summoned)",
                subject, off, list(rost))
    return [k for k in keys if k in rost] or list(rost)


def is_default_roster(roster) -> bool:
    """True iff `roster` is (a permutation of) the channel default — ORDER-INDEPENDENT. The gate uses
    this to decide the channel cast path, so a derived roster like ('ryani','leo') must read as default
    just like ('leo','ryani'); a plain tuple `==` would miss the permutation and wrongly take the
    non-default path. MV_ENTITY_BANK=0 → always default (channel) for an emergency rollback."""
    if not _bank_on():
        return True
    return set(normalize_roster(roster)) == set(DEFAULT_ROSTER)


def roster_from_subjects(subjects) -> tuple:
    """Derive an MV roster = the union of the named characters across its cut subjects (ambiguous
    'both'/None contribute nothing). Empty → channel default. Self-constructing: the result is always a
    SUPERSET of what the cuts name (so it never drops a legit subject), yet a guest/solo concept whose
    cuts name the guest (or only one pet) yields a roster that correctly excludes the absent channel pet
    — cuts of ryani + taepoong (never leo) → ('ryani','taepoong'), so an ambiguous 'both' can't summon
    Leo. Normal both-pets MVs (subjects ryani/leo/both) → the channel default."""
    keys: list[str] = []
    for s in (subjects or []):
        for k in (_subject_keys(s) or []):
            if k not in keys:
                keys.append(k)
    return normalize_roster(keys) if keys else DEFAULT_ROSTER


def canonical_subject(subject, roster=None) -> str:
    """Resolved keys → the subject TOKEN the legacy per-subject dispatch understands. Byte-identical for
    the default roster + standard subjects; pairs use the established order/spelling."""
    keys = resolve(subject, roster)
    if len(keys) == 1:
        return keys[0]
    ks = set(keys)
    if ks == {"leo", "ryani"}:
        return "both"
    if ks == {"ryani", "taepoong"}:
        return "ryani_taepoong"
    return "_".join(keys)


def locks(subject, shot="", roster=None) -> str:
    """Shot-aware character lock for the i2v motion prompt — the roster-driven home of mv_render._lock.
    Mirrors its branching exactly, but on the roster-resolved canonical subject (so 'both' on a Leo-less
    MV locks the roster pair, never Leo). Byte-identical for the default roster."""
    from scripts import mv_render as M
    sh = (shot or "").strip().lower()
    if sh == "insert":
        return ""
    canon = canonical_subject(subject, roster)
    has_tae = "taepoong" in canon
    if sh in ("ws", "aerial"):
        if canon == "taepoong":
            return M.LOCK_WS_TAE
        if canon == "ryani":
            return M.LOCK_WS_RYA
        return M.LOCK_WS_RT if has_tae else M.LOCK_WS
    if canon == "ryani":
        return M.LOCK_RYANI
    if canon == "leo":
        return M.LOCK_LEO
    if canon == "taepoong":
        return M.LOCK_TAEPOONG
    if canon in ("ryani_taepoong", "taepoong_ryani", "rya_tae"):
        return M.LOCK_RYA_TAE
    return M.LOCK_BOTH


def refs_and_identity(subject, roster=None):
    """Reference image list + identity text for the still — the roster-driven home of
    mv_still._refs_and_identity. Byte-identical for the default roster + standard subjects."""
    from scripts import mv_still as S
    canon = canonical_subject(subject, roster)
    if canon == "ryani":
        return [S.RYAP], f"Ryani is {S.RYA}. {S.RYA_ANAT}"
    if canon == "leo":
        return [S.LEOP], f"Leo is {S.LEO}. {S.LEO_TAIL}"
    if canon == "taepoong":
        return [S.TAEP], f"Taepoong is {S.TAE}. {S.TAE_ANAT}"
    if canon in ("ryani_taepoong", "taepoong_ryani", "rya_tae"):
        return [S.RYAP, S.TAEP], (f"Ryani is {S.RYA}. {S.RYA_ANAT} Taepoong is {S.TAE}. {S.TAE_ANAT} "
                                  "Ryani the French bulldog is a bit SMALLER and shorter than Taepoong "
                                  "the taller athletic Jindo.")
    return [S.LEOP, S.RYAP], (f"Leo is {S.LEO}. {S.LEO_TAIL} Ryani is {S.RYA}. {S.RYA_ANAT} Ryani the "
                              "French bulldog is SLIGHTLY BIGGER / a bit larger than Leo the cat.")


def cast_and_checks(subject, roster=None):
    """VLM gate cast string + guest extra-checks for a NON-DEFAULT roster (the default roster keeps the
    channel path in mv_physics_gate, which returns (None, None) = inspector built-in). Reproduces the
    driver's hand _mv_cast for the Taepoong roster on the real subjects {taepoong, ryani, ryani_taepoong}:
      • a taepoong-bearing subject → the channel taepoong cast + TAE checks (correct already);
      • a solo Ryani on a Leo-less roster → an EXPLICIT 'only animal' cast (so the inspector does not
        expect a cat — the false-negative fix), no extra checks;
      • solo Leo likewise explicit."""
    from agents import mv_physics_gate as G
    canon = canonical_subject(subject, roster)
    if "taepoong" in canon:
        return G._channel_cast_and_checks({"subject": canon})
    if canon == "ryani":
        return _RYA_SOLO + " — the only animal", None
    if canon == "leo":
        return _LEO_SOLO + " — the only animal", None
    return G._channel_cast_and_checks({"subject": canon})
