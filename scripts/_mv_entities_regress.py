#!/usr/bin/env python3
"""Regression harness for the MV entity bank (Phase B①, notes/mv_consistency_plan.md).

Two guarantees, both FREE (pure string comparison, no API):
  A. BYTE-IDENTICAL for the channel default roster — agents.mv_entities.{locks,refs_and_identity}
     reproduce the legacy scripts.mv_render._lock / scripts.mv_still._refs_and_identity EXACTLY for
     every (subject × shot), and the channel cast path is unchanged. So existing MVs are untouched.
  B. ROSTER ALLOWLIST works — for the Taepoong roster (ryani, taepoong; NO Leo):
     - cast matches the driver's hand _mv_cast on the real subjects {taepoong, ryani, ryani_taepoong};
     - an ambiguous 'both' resolves to the roster pair (never Leo); locks/refs never mention Leo/cat;
     - a named off-roster 'leo' is dropped (never summoned).

Run BEFORE rewiring the consumers (while _lock/_refs are still legacy and the driver still has
_mv_cast) to prove equivalence, then again after the rewire. Exit non-zero on any mismatch.

    python3 scripts/_mv_entities_regress.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agents import mv_entities as E
from scripts import mv_render as M
from scripts import mv_still as S

SUBJECTS = ["ryani", "leo", "taepoong", "both", "ryani_taepoong", "ryani+leo", "", None]
SHOTS = ["CU", "MS", "WS", "aerial", "ECU", "insert", ""]

fails: list[str] = []


def check(name, got, want):
    if got != want:
        fails.append(f"{name}\n    GOT : {got!r}\n    WANT: {want!r}")


# ── A. default roster = byte-identical to legacy ─────────────────────────────────────────────
for subj in SUBJECTS:
    for shot in SHOTS:
        check(f"locks({subj!r}, {shot!r})", E.locks(subj, shot), M._lock(subj, shot))
    check(f"refs_and_identity({subj!r})", E.refs_and_identity(subj), S._refs_and_identity(subj))

# channel cast path unchanged (dispatcher with no roster → _channel_cast_and_checks)
from agents import mv_physics_gate as G

for subj in SUBJECTS + ["taepoong_ryani"]:
    check(f"cast_and_checks_for(no-roster {subj!r})",
          G.cast_and_checks_for({"subject": subj}),
          G._channel_cast_and_checks({"subject": subj}))

# ── B. Taepoong roster = allowlist (Leo excluded) ────────────────────────────────────────────
TAE_ROSTER = ["ryani", "taepoong"]

# B1. cast on the Taepoong roster — golden semantics (replaces the one-time equivalence to the old hand
# _mv_cast, which the pre-rewire run already proved). A solo Ryani must be EXPLICIT ('only animal', no
# cat expected); a taepoong-bearing cut gets the Jindo cast + its fidelity checks; never a tabby.
def _cast_has(subj, must, must_not=(), checks=None):
    cast, chk = E.cast_and_checks(subj, TAE_ROSTER)
    cast_l = (cast or "").lower()
    for m in must:
        if m.lower() not in cast_l:
            fails.append(f"cast_and_checks({subj!r}, taepoong-roster) missing {m!r}:\n    {cast}")
    for m in must_not:
        if m.lower() in cast_l:
            fails.append(f"cast_and_checks({subj!r}, taepoong-roster) leaked {m!r}:\n    {cast}")
    if checks == "none" and chk is not None:
        fails.append(f"cast_and_checks({subj!r}) expected no extra checks, got {len(chk)}")
    if checks == "some" and not chk:
        fails.append(f"cast_and_checks({subj!r}) expected guest fidelity checks, got none")

_cast_has("ryani", must=["French bulldog", "only animal"], must_not=["tabby", "cat", "Jindo"], checks="none")
_cast_has("taepoong", must=["Jindo", "BLACK nose"], must_not=["tabby", "French bulldog"], checks="some")
_cast_has("ryani_taepoong", must=["French bulldog", "Jindo"], must_not=["tabby", "orange"], checks="some")

# B2. ambiguous 'both' on the Taepoong roster → the roster pair, NEVER Leo
check("resolve('both', taepoong-roster)", set(E.resolve("both", TAE_ROSTER)), {"ryani", "taepoong"})
check("canonical_subject('both', taepoong-roster)", E.canonical_subject("both", TAE_ROSTER), "ryani_taepoong")
for probe in ("both", None, "ryani", "ryani_taepoong"):
    lk = E.locks(probe, "MS", TAE_ROSTER).lower()
    if "cat" in lk or "orange" in lk or "leo" in lk:
        fails.append(f"locks({probe!r}, taepoong-roster) leaked Leo/cat:\n    {lk}")
    rf, ident = E.refs_and_identity(probe, TAE_ROSTER)
    if "leo_real" in " ".join(rf) or "Leo" in ident or "tabby" in ident:
        fails.append(f"refs_and_identity({probe!r}, taepoong-roster) leaked Leo:\n    {rf} / {ident[:80]}")

# B3. named off-roster 'leo' on the Taepoong roster is dropped (never summoned)
check("resolve('leo', taepoong-roster) drops off-roster", set(E.resolve("leo", TAE_ROSTER)), {"ryani", "taepoong"})

# ── C. producer-lane roster emit (roster_from_subjects + is_default_roster) ───────────────────
check("roster_from_subjects(all 'both') → default", set(E.roster_from_subjects(["both", "both"])), {"leo", "ryani"})
check("roster_from_subjects(ryani/leo/both) → channel set", set(E.roster_from_subjects(["ryani", "leo", "both"])), {"leo", "ryani"})
check("roster_from_subjects(taepoong cuts) excludes leo", set(E.roster_from_subjects(["taepoong", "ryani", "ryani_taepoong"])), {"ryani", "taepoong"})
check("roster_from_subjects(leo-only) → solo", set(E.roster_from_subjects(["leo", "leo"])), {"leo"})
# is_default_roster is ORDER-INDEPENDENT (a derived roster is often ryani-first)
check("is_default_roster(['ryani','leo']) True", E.is_default_roster(["ryani", "leo"]), True)
check("is_default_roster(None) True", E.is_default_roster(None), True)
check("is_default_roster(['ryani','taepoong']) False", E.is_default_roster(["ryani", "taepoong"]), False)
check("is_default_roster(['leo']) False", E.is_default_roster(["leo"]), False)
# ★the regression that motivated is_default_roster: a derived ryani-first roster must STILL take the
# channel cast path (byte-identical), not the non-default path
for subj in ["ryani", "leo", "both", "ryani_leo"]:
    check(f"cast(derived ['ryani','leo'] roster, {subj!r}) == channel",
          G.cast_and_checks_for({"subject": subj, "roster": ["ryani", "leo"]}),
          G._channel_cast_and_checks({"subject": subj}))

# ── report ───────────────────────────────────────────────────────────────────────────────────
if fails:
    print(f"\n❌ {len(fails)} MISMATCH:\n")
    for f in fails:
        print("  " + f + "\n")
    sys.exit(1)
print(f"✅ entity-bank regression PASS — {len(SUBJECTS)}×{len(SHOTS)} lock combos + refs + cast "
      "byte-identical for default roster; Taepoong roster excludes Leo (allowlist).")
