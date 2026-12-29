"""Regression for the 6 Giri self-audit gaps (PD pd_selections 2026-12-29).
Each gate is a pure (concept, report) mutation → unit-testable with NO paid render.
Known-bad MUST cap; known-good MUST pass untouched. Uses real asset_ids so the
kind/activity DB joins exercise the real path."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agents import reviewer as rv

PHOTO = "med_2022_01_20_164928_icloud_885dfe7a"
WALK1 = "med_2026_04_04_211911_icloud_64bab879"
WALK2 = "med_2020_09_26_103926_icloud_e3ea2778"
GRASS = "med_2026_05_05_124151_icloud_1dd62157"
SIT   = "med_2026_05_02_154328_icloud_1a52c320"
RUN   = "med_2016_01_13_083258_icloud_bb5c837c"
SWIM  = "med_2016_07_11_101048_icloud_a69e5965"

PASS = {"판정": "업로드", "점수": 9, "가장_큰_문제": "없음"}
def fresh(): return dict(PASS)
def capped(r): return int(r.get("점수", 10)) <= 7 and r.get("판정") not in ("업로드", "즉시 업로드")

results = []
def check(name, cond):
    results.append((name, cond))
    print(f"  {'✅' if cond else '❌ FAIL'}  {name}")

def cap(c):  # video cut helper
    return {"ko": c, "en": c}

# ── Gap 1: RF photo-first ──────────────────────────────────────────────────
print("Gap 1 — RF photo-first (edge-only)")
# known-bad: photo as CLOSER
bad = {"render_style": "real_footage", "cuts": [
    {"asset_id": WALK1, "edit_effect": "speed_1.0", "duration_seconds": 5, "captions": [cap("열기")]},
    {"asset_id": PHOTO, "edit_effect": "ken_burns", "duration_seconds": 3, "captions": [cap("마지막 사진")]},
]}
r = fresh(); rv._rf_photo_first_gate(bad, r)
check("photo CLOSER → cap", capped(r) and "_photo_first_gate_override" in r)
# known-bad: photo as OPENING
bad2 = {"render_style": "real_footage", "cuts": [
    {"asset_id": PHOTO, "edit_effect": "ken_burns", "duration_seconds": 3, "captions": [cap("사진 오프닝")]},
    {"asset_id": WALK1, "edit_effect": "speed_1.0", "duration_seconds": 5, "captions": [cap("영상")]},
]}
r = fresh(); rv._rf_photo_first_gate(bad2, r)
check("photo OPENING → cap", capped(r))
# known-good: all-video RF
good = {"render_style": "real_footage", "cuts": [
    {"asset_id": WALK1, "edit_effect": "speed_1.0", "duration_seconds": 5, "captions": [cap("a")]},
    {"asset_id": WALK2, "edit_effect": "speed_1.0", "duration_seconds": 5, "captions": [cap("b")]},
    {"asset_id": SIT, "edit_effect": "speed_1.0", "duration_seconds": 5, "captions": [cap("c")]},
]}
r = fresh(); rv._rf_photo_first_gate(good, r)
check("all-video RF → pass", not capped(r))
# known-good: ONE mid ≤0.5s uncaptioned photo flash (allowed)
good2 = {"render_style": "real_footage", "cuts": [
    {"asset_id": WALK1, "edit_effect": "speed_1.0", "duration_seconds": 5, "captions": [cap("a")]},
    {"asset_id": PHOTO, "edit_effect": "ken_burns", "duration_seconds": 0.4, "captions": []},
    {"asset_id": WALK2, "edit_effect": "speed_1.0", "duration_seconds": 5, "captions": [cap("c")]},
]}
r = fresh(); rv._rf_photo_first_gate(good2, r)
check("one ≤0.5s mid flash → pass", not capped(r))
# known-good: photo_i2v animated (exempt) even at edge
good3 = {"render_style": "real_footage", "cuts": [
    {"asset_id": WALK1, "edit_effect": "speed_1.0", "duration_seconds": 5, "captions": [cap("a")]},
    {"asset_id": PHOTO, "source_hint": "photo_i2v", "duration_seconds": 3, "captions": [cap("애니")]},
]}
r = fresh(); rv._rf_photo_first_gate(good3, r)
check("photo_i2v closer → pass (animated)", not capped(r))
# AV with photo stills → gate is RF-only, must not fire
av = {"render_style": "ai_vtuber", "cuts": [
    {"asset_id": PHOTO, "duration_seconds": 3, "captions": [cap("av")]},
    {"asset_id": PHOTO, "duration_seconds": 3, "captions": [cap("av2")]},
]}
r = fresh(); rv._rf_photo_first_gate(av, r)
check("AV photo cuts → pass (RF-only)", not capped(r))

# ── Gap 2: concept fidelity ────────────────────────────────────────────────
print("Gap 2 — concept fidelity")
bad = {"render_style": "real_footage", "title": "풀먹방 챔피언 랴니",
       "cuts": [{"asset_id": WALK1, "captions": [cap("산책")]},
                {"asset_id": WALK2, "captions": [cap("또 산책")]},
                {"asset_id": SIT, "captions": [cap("앉기")]}]}
r = fresh(); rv._concept_fidelity_gate(bad, r)
check("풀먹방 title + walking clips → cap", capped(r) and "_concept_fidelity_gate_override" in r)
good = {"render_style": "real_footage", "title": "풀먹방 챔피언 랴니",
        "cuts": [{"asset_id": GRASS, "captions": [cap("풀 뜯기")]},
                 {"asset_id": GRASS, "captions": [cap("더")]},
                 {"asset_id": SIT, "captions": [cap("앉기")]}]}
r = fresh(); rv._concept_fidelity_gate(good, r)
check("풀먹방 title + grass clips → pass", not capped(r))
# no designated activity in title → never fires
neutral = {"render_style": "real_footage", "title": "오늘의 레오와 랴니",
           "cuts": [{"asset_id": WALK1}, {"asset_id": WALK2}, {"asset_id": SIT}]}
r = fresh(); rv._concept_fidelity_gate(neutral, r)
check("no designated activity → pass", not capped(r))

# ── Gap 4: PD-veto echo ────────────────────────────────────────────────────
print("Gap 4 — PD-veto echo")
# vetoed: "카페 테이블의 숨은 챔피언 — 레오 vs 랴니, 간식 대전"
bad = {"render_style": "real_footage", "title": "카페 테이블 간식 챔피언 대전",
       "theme": "간식 대전", "cuts": [{"asset_id": SIT}]}
r = fresh(); rv._pd_veto_echo_gate(bad, r)
check("카페 간식대전 echo → cap", capped(r) and "_pd_veto_gate_override" in r)
good = {"render_style": "real_footage", "title": "창밖 첫눈 구경하는 랴니",
        "theme": "첫눈", "cuts": [{"asset_id": SIT}]}
r = fresh(); rv._pd_veto_echo_gate(good, r)
check("fresh concept → pass", not capped(r))

# ── Gap 5: memory-lane structure ───────────────────────────────────────────
print("Gap 5 — memory-lane structure")
bad = {"render_style": "real_footage", "card_type": "memory_lane", "cuts": [
    {"captions": [cap("5년 전 그 시절의 랴니")]},
    {"captions": [cap("3년 전에도 이러고 있었죠")]},   # MIDDLE anchor = defect
    {"captions": [cap("지금도 여전해요")]}]}
r = fresh(); rv._memory_lane_structure_gate(bad, r)
check("mid-cut time anchor → cap", capped(r) and "_memlane_struct_gate_override" in r)
good = {"render_style": "real_footage", "card_type": "memory_lane", "cuts": [
    {"captions": [cap("그 시절, 작은 랴니")]},
    {"captions": [cap("공을 쫓아 달렸어요")]},          # MIDDLE = action, no anchor
    {"captions": [cap("지금도 똑같이 달려요")]}]}
r = fresh(); rv._memory_lane_structure_gate(good, r)
check("anchors at ends only → pass", not capped(r))
# non-memory-lane never fires
daily = {"render_style": "real_footage", "card_type": "daily", "cuts": [
    {"captions": [cap("레오가 앉아요")]}, {"captions": [cap("랴니가 와요")]}, {"captions": [cap("둘이 놀아요")]}]}
r = fresh(); rv._memory_lane_structure_gate(daily, r)
check("daily (no era) → pass", not capped(r))

# ── Gap 6: device repeat ───────────────────────────────────────────────────
print("Gap 6 — device repeat")
bad = {"cuts": [{"captions": [cap("7년차 베테랑 랴니 등장")]},
                {"captions": [cap("산책")]},
                {"captions": [cap("베테랑 프로토콜 가동")]}]}
r = fresh(); rv._device_repeat_gate(bad, r)
check("résumé device ×2 cuts → cap", capped(r) and "_device_repeat_gate_override" in r)
bad2 = {"cuts": [{"captions": [cap("탐험 모드 ON")]},
                 {"captions": [cap("간식 모드 ON")]}]}
r = fresh(); rv._device_repeat_gate(bad2, r)
check("~모드 device ×2 cuts → cap", capped(r))
good = {"cuts": [{"captions": [cap("7년차 베테랑 랴니")]},   # ONE résumé line only
                 {"captions": [cap("신나게 뛰어요")]},
                 {"captions": [cap("행복한 하루")]}]}
r = fresh(); rv._device_repeat_gate(good, r)
check("single device instance → pass", not capped(r))

# ── Gap 3: activity-repeat advisory (macro) ────────────────────────────────
print("Gap 3 — activity-repeat advisory (macro)")
from agents import reviewer_macro as rm
draft = {"cuts": [{"asset_id": WALK1}, {"asset_id": WALK2}]}
ctx_same = {"recent_episodes": [{"title": "어제의 산책", "asset_ids": [WALK1, WALK2]}]}
ar = rm.activity_repeat([draft], ctx_same)
check("same activity (walk~walk) → advisory note", ar.get("activity") == "walking")
ctx_diff = {"recent_episodes": [{"title": "어제 풀뜯기", "asset_ids": [GRASS, GRASS]}]}
ar = rm.activity_repeat([draft], ctx_diff)
check("different recent activity → no note", not ar.get("activity"))

print()
n_fail = sum(1 for _, ok in results if not ok)
print(f"{'='*50}\n{len(results)-n_fail}/{len(results)} passed, {n_fail} failed")
sys.exit(1 if n_fail else 0)
