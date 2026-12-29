"""Shared activity lexicon — one source of truth for the Giri concept-fidelity gate
(reviewer.py, gap 2) and the footage-diversity advisory (reviewer_macro.py, gap 3).

The asset VLM tags `assets.activity` from a controlled vocabulary. We split it into:
  • SALIENT  — activities a title would DESIGNATE and that matter for cross-slot
               variety (산책/수영/먹방…). A collision between these is meaningful.
  • AMBIENT  — generic postures a title rarely names and that are NOT a distinctive
               concept nor a diversity collision (sitting/looking/resting…). An
               ambient cut in a 먹방 episode is normal setup, not a drift.

ACTIVITY_KEYWORDS maps a HIGH-PRECISION title/theme token → the canonical activity it
designates. Kept deliberately narrow (unambiguous words only) so the fidelity gate
never false-fires on a vague title. Both consumers read THIS file so a lexicon edit
updates the gate and the advisory in lockstep.
"""
from __future__ import annotations

# Controlled asset.activity vocabulary (grounded in the live DB distribution).
SALIENT_ACTIVITIES = {
    "walking", "swimming", "eating", "eating_grass", "drinking", "playing",
    "running", "sleeping", "grooming", "climbing", "jumping", "stalking",
    "belly_up", "play_bow", "stretching", "hiding",
}
AMBIENT_ACTIVITIES = {
    "sitting", "resting", "looking", "exploring", "standing", "watching",
    "being_held", "being_petted", "being_groomed", "cuddling", "loaf_pose",
    "other", "unclear", "none", "lying", "crouching", "seeking_attention",
}

# Title/theme token (KO substring / EN word) → the canonical EPISODE-LEVEL activity it
# designates. NARROW ON PURPOSE: only words that unambiguously name ONE sustained activity
# the whole episode is ABOUT, so the fidelity gate (gap 2) stays precise. Deliberately EXCLUDES
#   • vague outing words (나들이/outing) and bare 잠, and
#   • momentary KICK moments (발라당/belly, 점프/jump, 그루밍) — a title selling those is a
#     claimed-payoff question handled by the "CLAIMED PAYOFF/KICK MUST BE VISIBLE" rubric, not an
#     episode-activity-fidelity question (and belly_up/grooming are VLM-tag-noisy as cut activities).
ACTIVITY_KEYWORDS = {
    "산책": "walking", "walk": "walking",
    "수영": "swimming", "물놀이": "swimming", "swim": "swimming", "풍덩": "swimming",
    "먹방": "eating", "밥먹": "eating", "사료": "eating", "간식": "eating",
    "풀먹": "eating_grass", "풀뜯": "eating_grass",
    "낮잠": "sleeping", "쌔근": "sleeping", "nap": "sleeping",
    "놀이": "playing", "장난감": "playing",
    "달리기": "running", "우다다": "running",
}


def norm_activity(a: str | None) -> str:
    """Lower-strip an asset.activity tag."""
    return (a or "").strip().lower()


def designated_activities(*texts: str) -> set[str]:
    """Which salient activity(ies) the title/theme text designates (keyword hits)."""
    blob = " ".join(t for t in texts if t).lower()
    hits = {act for tok, act in ACTIVITY_KEYWORDS.items() if tok.lower() in blob}
    return hits & SALIENT_ACTIVITIES
