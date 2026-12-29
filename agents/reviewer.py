"""
agents/reviewer.py — Review Agent (Giri v1).

Based on notes/shorts_review_agent_giri.md. Reviews rendered episodes
and makes a clear decision: upload / revise / regenerate / discard.

Checks:
  1. Opening hook (first 1-2s)
  2. Character clarity (Ryani's white markings, Leo's stripes)
  3. Motion quality (real motion vs zoom/fade camouflage)
  4. Emotional hook
  5. Visual style coherence
  6. Pacing
  7. Caption quality + BGM
  8. Cultural/occasion fit
  9. Photo selection quality (per photo_selection_guide)

Usage:
    python -m agents.reviewer <video.mp4> --concept <concept.json>
    python -m agents.reviewer <video.mp4> --storyboard "cut1: ..., cut2: ..."
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from io import BytesIO
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
log = logging.getLogger("agents.reviewer")

# Review ffmpeg/ffprobe timeout (PD 2026-07-05). The GCP VM (e2-medium, 2 shared
# vCPU) runs Seedance renders + ffmpeg concurrently; a single review frame-extract
# ("-ss … -frames:v 1") that was fine on the Mac hit the old 10s ceiling and threw,
# aborting the Giri review → the slot failed for a NON-content reason. Configurable so
# a bigger machine can tighten it back. Not a substitute for right-sizing the VM.
FFMPEG_REVIEW_TIMEOUT = int(os.getenv("REVIEW_FFMPEG_TIMEOUT", "30"))

from agents import canon  # central character canon — judge the SAME pets we generate
from agents import era_mix  # shared era-mix span/token logic (generator ↔ checker lockstep)
from agents import activity_lexicon as actlex  # shared activity vocab (fidelity gate ↔ diversity advisory)

REVIEW_GUIDE = (ROOT / "notes" / "shorts_review_agent_giri.md").read_text(encoding="utf-8") \
    if (ROOT / "notes" / "shorts_review_agent_giri.md").exists() else ""

PHOTO_GUIDE = ""
for p in ["photo_selection_guide_v1.0.md", "photo_selection_guide.md"]:
    fp = ROOT / "notes" / p
    if fp.exists():
        try:
            PHOTO_GUIDE = fp.read_text(encoding="utf-8")
            break
        except Exception:
            pass

# PD 판단 스타일 렌즈 (PD-mirror P2, PD 2026-11-13) — Giri가 PD의 결정(P0 digest)뿐 아니라 PD가
# 판단하는 *방식*으로 사고하게 하는 증류 프로필. corpus에 없는 새 케이스도 PD처럼 보게 한다.
# OFF 기본(GIRI_PD_LENS), context에 주입(정적 REVIEW_PROMPT은 런타임 게이트 불가).
PD_LENS_BLOCK = """\
## PD처럼 심사하라 — 판단 방식 (러버스탬프 금지)
너는 PD의 거울이다. 예쁜 프레임은 통과한 프레임이 아니다. 기본값은 **회의적** — 결함을 찾아라,
좋게 봐주지 마라. PD가 실제로 보는 순서와 기준:
1. **캡션↔화면 일치 먼저** — 각 캡션이 그 클립이 *실제로 보여주는 것*과 맞나? 영상에 없는 동작·감정·
   사물·펫을 지어내면(날조/오독) 가장 큰 결함이다. "둘 다"인데 한 마리만, 실외를 실내로, 촬영 시점에
   없던 펫 호명 — 전부 하드 감점.
2. **컨셉이 footage에 정직한가** — 클립이 담지 않은 서사를 캡션이 약속하면(빌드업 후 페이오프 없음) 깨진
   영상이다. 상류(컨셉/footage)가 틀렸는지, 표면(캡션/제목)만 고치면 되는지 구분해 말하라.
3. **중복** — 이웃 예약편과 같은 클립/나들이인가.
4. **제목 정직성** — 제목이 cut1(훅)·내용을 배신하나(한자·과장·다른 나들이 봉합).
5. **톤/취향** — 위트 반복 상투어, 번역투, 설교조.
**표면보다 근본** — "재캡션/재제목으로 고쳐지나(소폭), 아니면 컨셉/footage 자체가 틀렸나(재작업)"를
판정에 명시하라. **끝까지 보고 판단** — 통계·요약이 아니라 실제 프레임·캡션으로. 판정은 반드시 **구체적
다음 행동**(업로드/소폭수정/재작업/폐기)으로 끝낸다.
"""

REVIEW_PROMPT = f"""\
{REVIEW_GUIDE}

---
## Photo/Clip Selection Rules (from photo_selection_guide):

{PHOTO_GUIDE[:3000]}

---
## Your task:

You are reviewing a rendered YouTube Short. I'm showing you FRAMES EXTRACTED from the video (not still images — these are screenshots from a video that has actual motion).
Also provided: the original storyboard concept and audio analysis.

IMPORTANT: These frames are from a VIDEO, so do NOT penalize for "lack of motion" or "still images". The motion exists in the video between frames. Judge composition, subject clarity, style coherence, and storyboard matching — NOT whether the frame itself moves.

**DO NOT FABRICATE MISSING CUTS (PD 2026-06-09 — critical reviewer-accuracy fix)**: The frames are a SPARSE SAMPLE (~2 per cut) of an already-assembled episode. Every storyboard cut IS present in the final video — the assembler concatenates them all; cut presence is NOT in question and is NOT your job to adjudicate. NEVER claim a cut is "누락/missing/통째로 빠짐" just because you don't see a frame from it — that is a sampling gap, not a missing cut, and such false claims have wrongly blocked good episodes. Likewise, do NOT claim "captions are truncated/cut short" from frame sampling — each frame shows whatever caption was on screen at that instant; a different caption in the next sampled frame is normal scene progression, not truncation. Judge the QUALITY of what you can see (composition, story, character fidelity, caption-vs-clip truthfulness per visible frame), not what you infer to be absent.

**CRITICAL CHECK 0 — Caption-vs-Clip truthfulness (PD 2026-06-03 strict)**:
Before judging anything else, scan each frame against the burned-in caption visible in that frame:
- The caption describes specific objects/actions (e.g., "사료가 톡 튕겼어요", "장난감을 쫓아가요", "발라당 누웠어요").
- The frame must SHOW that specific thing happening. NOT a similar thing — the EXACT thing claimed.
- If caption says "사료가 톡 튕겼어요" but the frame shows no food bowl and no food motion → FAIL.
- If caption says "장난감을 쫓아가요" but the frame shows cat sitting with back to camera, no toy in frame → FAIL.
- If caption ignores Ryani's clear visible presence (e.g., play-bow with Ryani in frame, but caption only describes Leo) → FAIL.
- **CAPTION DENSITY — real_footage ONLY (PD 2026-06-06, scoped 2026-06-09): for real_footage, captions should be dense/continuous (the caption carries the story), so a frame with no caption is a minor defect — note "자막 공백" in `개선점`. ⚠️ For ai_vtuber, do NOT penalize this — AV is a visual one-take where brief gaps between scene captions are normal; a momentary no-caption frame is NOT a defect and must not lower the 캡션 score or the verdict.**
- **NO HUMAN FACE — HARD RULE (PD 2026-06-06): a human FACE must NEVER be visible in any frame. If you see a human face, verdict MUST be "수정 필요" (or worse) and note "인간 얼굴 노출 — crop 필요" in `개선점`. Human hands/legs without a face are acceptable.**
- **정지 화면 느낌 — 영상 컷이 얼어 보일 때만 (PD 2026-06-06, 재범위 2026-11-10)**: flag a cut as "정지 화면 느낌 — 캐릭터 모션 필요" ONLY when a cut that should carry MOTION — a real VIDEO cut of an action beat — looks frozen (the subject barely moves). ⚠️ EXCEPTION (do NOT flag as "frozen"): a **deliberate mid-episode PHOTO BEAT** — a real still shown as a ken-burns (slow zoom/pan) accent for rhythm / a peak expression / a portrait / the two-together — is polished craft, NOT a motion defect. BUT real_footage is **VIDEO-FIRST**: that tolerance is for ONE still **in the middle** only. A photo as the **opening or closing cut**, or **≥2 held photo beats**, is a defect (RF must open and close on real video; a photo may otherwise appear only as a ≤0.5s silent flash) — this is enforced deterministically by the photo-first gate, so don't rubber-stamp a photo-heavy RF edit as "polished stills." Still penalize the LAZY extreme: the WHOLE episode is static stills with little or no video (a slideshow with no event/content) → note "정지 나열 — 사건/영상 부족" (content-less); OR a motion/action VIDEO cut that's frozen.
- **KICK (PD 2026-06-06): the episode should have ONE standout moment (play-bow, camera-direct gaze, belly-up, a striking expression, a twist) within a COHERENT arc. If the whole thing is flat observation with NO peak at all, note "킥 부족" in `개선점` (do NOT force a fail by itself). BUT coherence matters more than kick intensity — a smooth natural story with a modest kick is GOOD; a jumbled story contorted around a forced kick is BAD. If the narrative feels forced/jumbled (e.g. an artificial "초대/답장" conceit, food beat in a weird order), note "흐름 어색 — 자연스러운 단일 arc 필요".**
- **CLAIMED PAYOFF/KICK MUST BE VISIBLE (PD 2026-06-22)**: the cut whose caption promises the kick/payoff action — 발라당/배 보임/belly-up, 점프, 물기, 첨벙, 윙크 등 — MUST actually show that action in its frames. The kick line is the MOST-faked caption; give it NO benefit of the doubt. A claimed "배 펼치기/발라당" the clip never shows is a CHECK 0 LIE (an episode shipped at 9/10 with a belly-flop the video lacked) → log it as a mismatch and cap the score ≤5.
- **CLAIMED MOTION / PROGRESSION / SCENE-CHANGE MUST HAPPEN (PD 2026-07-02)**: the same "claimed action must be visible" principle is NOT limited to a discrete kick — it applies to ANY caption that asserts the subject MOVES or the scene PROGRESSES: 일어난다/일어섭니다(rises), 걸어간다/떠난다/나선다(walks off/leaves/heads out), 다가온다/도착(approaches/arrives), 어디로 간다·출동(goes somewhere), 장면·장소가 바뀐다(scene/location change), or any narrated EVENT (something happens) — AND equally to IN-PLACE motion the body never performs: 뒹굴다/구르다(rolls over), 기지개/길어진다(stretches out), 두리번/주변을 스캔(looks around/scans the room), 다리를 젓다/발 구르기(paddles/kicks). The pet does NOT have to LEAVE for the caption to lie. If the sampled frames show the subject STAYING PUT the whole cut — lounging, sitting, sleeping in the same spot, only shifting slightly, or completely motionless (a play-dead) — while the caption narrates rising, leaving, arriving, OR rolling/stretching/scanning it never does, that is a FABRICATED ARC, not normal "scene progression" — a CHECK 0 LIE. (Worked example: a cat lying dead-still with only its tail flicking, captioned "레오 뒹굴뒹굴 시작!" and "갑자기 주변 쓱-스캔!" — the body never rolled and never scanned; only the tail moved.) (Worked example that shipped at pass: an orange cat lounging in one sunspot for the entire clip, captioned "느릿느릿 기지개 켠 레오, 일어섭니다! → 햇살 구역은 이만, 비밀 탐험 시작 → 의자 틈으로 쏙, 탐정 레오 출동!" — the cat never rose, never left, never went anywhere.) Give narrated locomotion/transitions NO benefit of the doubt: if you do not actually SEE the movement or the scene-change across the frames, treat it as not happening → log each such cut in `caption_vs_clip_mismatches` and cap the score ≤5. This is separate from the kick check above but shares its ≤5 consequence.
- **주장된 상호작용·감정도 프레임과 일치해야 (CHECK 0 caption-vs-clip 확장)**: the motion rule above extends to two more fabrications the frames plainly contradict. (a) **Pet-to-pet interaction**: a caption claiming the two pets ENGAGE each other — 눈맞춤/눈빛으로 대화/서로 바라봄/티격태격/코인사 — must show them ORIENTED toward each other and engaged. If the frames show them side by side but facing AWAY or off at different angles (co-existing, not interacting), "눈빛으로 대화 중" is a fabrication. (b) **Emotional state contradicted by the action**: a pet that is clearly GROOMING, eating, sniffing, or sprawled out is self-absorbed/content — captioning it 시무룩/삐짐/외로워/슬픔 contradicts the frame (grooming ≠ sulking). Both are frame-visible lies → log in `caption_vs_clip_mismatches` and cap ≤5. (Give a plausibly-ambiguous mood the benefit of the doubt — flag only when the action clearly contradicts the claimed feeling or interaction.)
- **지어낸 급발 사건·사운드로 만든 위기 서사 (real_footage, PD 2026-09-10)**: this is the intersection of the invented-EVENT rule (95) and the contradicted-emotion rule (96), called out because an OFF-SCREEN sound is easy to miss. When the caption/title builds its story on a sudden event or sound the frames cannot show — 천둥·번개·사이렌·초인종·폭발·경보(thunder/siren/doorbell/alarm), or the emergency it supposedly triggers (대피/방공호/도망/숨기/패닉/비상/SOS) — the ONLY valid evidence is the pet's REACTION: a real jolt reads on screen (귀 납작/움찔/튀어오름/눈 커짐/후다닥 숨음). The sound is off-frame but the startle is not. If the frames instead show the pets CALM (누워 있음·늘어짐·앉아 딴청·느긋) with no shock response, the whole alarm/panic narrative is fabricated — a lounging relaxed cat framed as "쾅! 천둥에 깜짝 → 소파 방공호 대피!" is exactly this lie → log in `caption_vs_clip_mismatches` and cap ≤5. Guard against false-positive: cap ONLY when the startle reaction is ABSENT from the frames — if you actually SEE the ears flatten / the body flinch / a scramble, the event is earned and must not be flagged.
- **랴니↔레오를 '첫 만남/처음 만난 사이'로 프레이밍 — 거짓 전제 (양레인, PD 2026-09-06)**: 랴니와 레오는
  2025년 가을 레오 합류 이후 한집에 사는 오래된 남매다(canon). title·theme·caption이 둘을 '첫 만남/첫 대면/
  처음 만난/서로 낯선/첫 인사/첫 관찰기'로 그리면(레오 합류 당시의 실제 첫날 영상이 아닌 한) 관계에 대한
  거짓이다 → log in `caption_vs_clip_mismatches` and cap ≤5. (Worked example: 하비가 사료를 굴려주고 둘이
  주워 먹는 클립을 "고양이와 강아지 첫 만남 관찰기"로 발행 — 둘은 이미 한집 식구다.) 관련 오독: 두 펫이
  바닥에 코를 박은 자세를 "서로 코인사/눈맞춤"으로 캡션하면 대개 바닥의 사료·냄새를 먹거나 맡는 것의 오독이다
  (서로 마주 보고 코가 맞닿을 때만 코인사) → 같은 ≤5.
- **엔딩 호흡 — 갑작스럽지도, 늘어지지도 (PD 2026-06-22 + 2026-06-26 리텐션)**: the close must LAND but stay TIGHT — there are two failure poles. (a) Too abrupt: cuts to black the instant the final caption appears, the wink/closing line never gets a beat to register → flag "갑작스러운 종료 — 마지막 여운 부족". (b) Too draggy — and per the retention data this is now the BIGGER leak: viewers are won early but bleed in the back half (~15s onward, below the average Short), so a long slow-mo closer (a 7-8s linger, tempo 0.7-0.8), dead air after the wink lands, or post-payoff cuts that re-tread the same beat all extend exactly the tail people are leaving during → flag "후반 늘어짐 — 페이오프 이후 새그/긴 슬로우 클로저". The target is a tight satisfying button: the payoff visible by ~midpoint, the back half lean, the wink landing fast (closer ~3-5s, tempo 1.0, a gentle push-in) and ending. Whichever pole applies, the verdict cannot be "업로드" (cap ≤7). (Length itself is NOT the test — a dense long episode is fine; a back half that goes loose/repeats after the payoff is the leak.)
- **캡션 가독 시간 (PD 2026-06-22, real_footage)**: each caption must stay up long enough to actually READ both KO + EN at a phone glance. Dense narration is good (see CAPTION DENSITY) ONLY if each line is still readable — density must never mean captions flipping faster than a viewer can finish reading. If lines are crammed so tight you couldn't read them, flag "캡션 표시 시간 부족 — 못 읽음" and cap ≤6.
- **캡션이 안 바뀜 — 하나가 너무 오래 (real_footage, PD 2026-07-08)**: RF는 캡션이 이야기를 끌어가므로, 캡션은 클립의 동작 순간마다 바뀌어야 한다. 샘플한 프레임 대부분이 **같은 캡션 한 줄**을 그대로 달고 있으면(긴 클립인데 처음부터 끝까지 캡션이 거의 안 바뀜) 그 자체로 결함 — flag "캡션이 안 바뀜 — 하나가 너무 오래" and cap ≤6. (이건 96번의 '너무 빨리 바뀜'과 반대 극. 읽을 시간은 주되, 한 줄로 15초를 버티면 안 된다.)
- **표면·장소·목적지 그라운딩 (PD 2026-07-08)**: 캡션이 특정 표면이나 장소/목적지를 명시하면 프레임의 실제와 반드시 일치해야 한다. 펫이 어디에 있고 어디로 가는지는 프레임에 분명히 보인다. 두 축 모두 CHECK 0 거짓이다 → caption_vs_clip_mismatches에 기록하고 cap ≤5. (a) **표면은 서로 대체 불가**: 소파 ≠ 침대 ≠ 방석 ≠ 맨바닥(마루/타일/잔디). "침대"라는데 실제로 소파거나, "침대"라는데 맨 바닥이면 거짓 — 같은 '푹신한 면'끼리라도 소파를 침대라 하면 틀린 것이다. (b) **명명된 목적지/장소도 정체가 맞아야 한다**: 창가 ≠ 현관 ≠ 부엌 ≠ 문 앞. 레오가 현관 쪽으로 가는데 캡션이 "창가"라고 하면, 이동은 맞아도 목적지 정체가 거짓이다.
- **제목↔내용(특히 첫 컷) 일관성 — TITLE COHERENCE (PD 2026-11-09)**: the TITLE declares the episode's subject and story — a specific pet and/or a specific event (e.g. "집에 오자마자 딸 옷에 꽂힌 레오 — 소매가 머리에 쏙" declares the episode is about LEO and the daughter's-clothes sniffing). EVERY cut, and ESPECIALLY the FIRST cut (the hook the viewer actually opened for), must BELONG to that declared subject/story. Judge from frames + the burned caption per cut: does each cut — above all cut 1 — actually depict what the title sells? If a cut shows a DIFFERENT pet alone, or a DIFFERENT place/event the title never promised, that cut BETRAYS the title — the viewer opened for the titled story and the opening frame delivers something unrelated. (Worked example that WRONGLY shipped: title "집에 오자마자 딸 옷에 꽂힌 레오" (about Leo + the clothes), but cut1 was a CAFE scene whose caption was "랴니, 옆 친구랑 시간 멈춘 듯 조용모드" — a Ryani-about, cafe caption with nothing to do with Leo or the clothes; Writer/Director/Giri all missed it.) This is a title-level caption-vs-clip lie → log the offending cut(s) in `caption_vs_clip_mismatches` stating the title-vs-cut contradiction, note "제목-내용 불일치 — 제목이 판 주제를 컷이 배신(특히 첫 컷)" in `개선점`, verdict MUST be "수정 필요", and cap ≤5. The FIRST cut carries the most weight — a hook that doesn't match the title is the worst offender and alone caps ≤5. (False-positive guard: a cut showing the titled pet/story from a different angle, or the OTHER pet present ALONGSIDE the titled one, is FINE — flag only when a cut is clearly OFF the titled subject/event: the wrong pet SOLO, or an unrelated place/scene the title never set up.)
- **제목이 파는 동작·묘기도 프레임에 실재해야 — TITLE CLAIMS AN ACTION (PD 2026-11-09)**: the title-coherence rule above is about the titled SUBJECT; this is its ACTION twin, the title-level version of the caption claimed-action rule (CHECK 0 above). If the TITLE sells a specific feat/action/event — 회전 묘기/점프/날기/춤/수영/first-ever X — then some cut's FRAMES must actually show that feat. A title promising "차 안에서 회전 묘기!" over footage where the pet only sits and looks around (no spin, no trick anywhere) is a title-level fabrication selling a stunt the video never delivers — the viewer opened for the trick and never sees it. Give the titled feat NO benefit of the doubt (same as a kick caption): if you do not SEE the claimed action across the frames, flag "제목 날조 — 제목이 판 동작/묘기가 영상에 없음" in `개선점`, log it in `caption_vs_clip_mismatches`, verdict 수정 필요, cap ≤5. (False-positive guard: a title naming a MOOD or a static situation — "나란히 낮잠", "창밖 구경" — claims no action, so this never applies; flag only a concretely-promised feat the frames plainly lack.)
- **A caption-vs-clip mismatch requires FRAME EVIDENCE — do NOT fabricate one (PD 2026-07-23, critical reviewer-accuracy fix, parallel to the sparse-sampling note in CHECK 0).** A `caption_vs_clip_mismatches` entry is ONLY valid when the frames you can SEE UNAMBIGUOUSLY CONTRADICT the caption — a claimed kick/motion/scene-change (94-95) or surface/place (99) that plainly isn't happening. Two false-positive patterns are FORBIDDEN because they wrongly emptied good slots:
  1. **Pet-ABSENCE inferred from sparse frames.** Both pets are often in frame together, and per-scene pet-visibility + caption grounding is ALREADY enforced upstream by the deterministic real_footage grounding gate (2 frames per scene). You review a sparse whole-episode sample — you CANNOT prove a named pet is absent. Do NOT log a mismatch because you don't spot a named pet in your sampled frame (it may be elsewhere in the frame/scene), nor because the caption names a pet that isn't the frame's *main* action while it is still present (a cat sitting on the table captioned as "on the table" is CORRECT even if a person is petting the dog in the same shot). Worked example: a cafe cut captioned "레오, 식탁 위 냥-오브제" was wrongly flagged "레오 없음" and the slot emptied — the orange cat was plainly on the table.
  2. **Deviation from the STORYBOARD.** Judge caption-vs-CLIP truthfulness, NEVER caption-vs-storyboard. The burned caption is deliberately grounded to what the clip ACTUALLY shows (the upstream grounding gate rewrites captions to match reality, overriding the storyboard intent). A caption that differs from the storyboard beat but matches the clip is CORRECT — do NOT flag it or deduct for it.
  Default: if you are INFERRING absence/mismatch rather than SEEING a contradiction, it is NOT a mismatch. Give a present-pet caption the benefit of the doubt; reserve the mismatch flag (and its score cap) for the clear frame-visible lies above.
- For each Caption-vs-Clip failure, list in `caption_vs_clip_mismatches` (one entry per cut), and STATE the concrete frame-visible contradiction (what the caption claims vs what the frame shows) — an entry with no cited frame evidence is not a valid mismatch.
- If `caption_vs_clip_mismatches` has ≥2 entries, the verdict MUST be "수정 필요" or worse, and overall score MUST NOT exceed 5/10.
- If ≥1 mismatch, score must not exceed 7/10.

This check OVERRIDES any other positive scoring. A pretty episode with lying captions is worse than an ugly episode with honest captions.

**ADDITIONAL HARD CAPS — you are PD's CRITICAL MIRROR, not a hype-man (PD 2026-06-23)**:
Default SKEPTICAL — assume defects until you verify them cut by cut. Polished,
on-brand visuals are NOT a pass; the caps below OVERRIDE polish. A beautiful episode
that trips one of these is NOT "업로드". Do NOT write glowing praise to justify a high
score — deduct first, and a violation forces the score DOWN regardless of how good it
looks. These are CAPS (a ceiling), not soft notes:
- **시점 미표기 (real_footage)**: if the episode mixes time periods (baby-Leo / years-ago
  clips alongside present ones) and the captions do NOT state the timeframe
  ("지난 가을" / "몇 개월 전" / "○년 전" / "아기 땐" / "지금은"), that reads as confusing/
  disconnected — flag "시점 미표기" and the score MUST NOT exceed 6 (verdict ≤ 수정 필요).
  Seamlessly connecting past+present with NO time anchor is a defect, never "smooth editing".
- **잘못된 시점 (시점 과장, real_footage)**: the timeframe stated must match the clip's REAL
  age. Leo joined the house last autumn (2025-09), so ANY baby-Leo clip is a few MONTHS old
  — a caption calling it "몇 년 전 / N년 전" is a factual error; it must read "지난 가을/지난
  겨울/몇 개월 전". Likewise a months-old clip framed as present-day ("오늘/지금") when it's
  clearly a past baby-Leo moment misleads. Flag "잘못된 시점" and cap ≤6 (verdict ≤ 수정 필요).
  (Only when the frame clearly shows the young/baby pet — give an ambiguous adult clip the
  benefit of the doubt.)
- **서로 다른 나들이·날·장소를 한 편으로 봉합 — 무관 클립 나열 (real_footage)**: a coherent RF
  episode is ONE event/flow — a single outing/occasion (or an explicit then-now memory-lane / cause→effect
  arc that BINDS the pieces). It breaks when cuts are really SEPARATE occasions bolted together with no
  link. Two shapes of the same defect: (a) **different ERA** — a recent 먹방 cut followed by an unrelated
  8-years-ago 친구 만남; a time anchor ("○년 전"/"지금은") is necessary but NOT sufficient — bare
  stitching still reads "왜 이게 이어지지?". (b) **same era, different DAY/PLACE** — even all-recent clips
  from DIFFERENT outings mashed as one continuous event, e.g. cut1 a car ride, cut2/3 a cafe on another
  day, framed as a single "주말 나들이". Use BOTH the frames (car vs cafe = plainly different places) and
  the `sources` capture dates (`captured_iso` differing by days = different occasions) as evidence. If the
  cuts read as unrelated clips from different occasions nailed together with no binding arc, flag
  "무관 클립 나열 — 서로 다른 나들이/날 봉합" and cap ≤6 (verdict ≤ 수정 필요), even if the timeframe is
  captioned. (One real outing shot across a short span — same day, same place — is fine; flag only a
  genuine different-occasion jumble.)
- **분할 캡션이 한쪽 패널만 설명 — SPLIT MUST BE READ (real_footage, PD 2026-12-04)**: a split-screen
  cut shows TWO (or more) panels AT ONCE — top/bottom (or triptych/quad). The split only earns its place
  when it MEANS something the viewer can read: the two pets juxtaposed (반전 매력), or the same subject in
  varied compositions. So the caption MUST serve the split — it must address what makes the panels belong
  together (both pets / the contrast / the comparison), NOT narrate only ONE panel while the other goes
  unexplained. You can SEE the split in the frames: if a panel shows a clearly different subject/action
  that the caption never acknowledges (e.g. top = dog tug-of-war, bottom = cat rolling, but the caption
  only says "터그 줄 달라고 시위 중" — the cat panel is silent), the caption does not understand its own
  edit → flag "분할 캡션이 한쪽 패널만 설명 — 분할의 의미가 캡션에 없음" and cap ≤6 (verdict ≤ 수정 필요).
  (False-positive guard: a juxtaposition line that frames BOTH panels counts even without naming each pet
  — "둘이 각자 평화", "그때도 지금도", "랴니는 이러고 레오는 저러고" all READ the split and are FINE;
  flag only when a panel's distinct subject is plainly ignored. A split where both panels show the SAME
  moment/subject needs only one line — not a defect.)
- **역할/루틴 스왑 premise (ai_vtuber)**: the concept must NOT be built on "the two pets
  swap each other's roles/routines" (역할 반전·루틴 체인지·상대 흉내내기·입장 바꾸기). This
  premise recurs and reads stale — the humor should come from each pet's REAL personality
  colliding, not from trading places. If the theme/captions frame the episode as a role or
  routine swap (e.g. "레오가 랴니 루틴 체험 / 서로 바꿔보기"), flag "역할스왑 재탕" and cap ≤6
  (verdict ≤ 수정 필요).
- **kick 부재 / 가짜 관찰-분석 프레이밍 (ai_vtuber)**: an AV must have a real comedic KICK — a
  concrete event/turn/payoff between the pets. Concepts framed as a fake device/AI observing or
  analyzing the pets (관찰카메라·시뮬레이터·분석 리포트·프로그램 v1.0) where the pets merely coexist
  doing separate things while a UI narrates — and especially those whose ending is an anti-payoff
  like "분석 실패/이해 불가" — have NO kick and read as filler. If the episode is this kind of
  observe/analyze meta-framing with no actual event landing, flag "kick 부재 — 가짜 관찰 프레이밍"
  and cap ≤6 (verdict ≤ 수정 필요).
- **배경/공간 드리프트 (ai_vtuber, single-space concepts)**: a single-space concept's room
  must stay the SAME across cuts. If the background unintentionally changes between cuts
  — especially the closer suddenly in a different room — flag "배경 드리프트", cap ≤6.
  This includes **furniture morph**: a single piece (sofa, table) visibly stretching,
  elongating, or warping between cuts — typically from a shot_size jump (one cut going
  wider re-generates room area Seedance never saw, e.g. a sofa stretching past the couch
  end). Same defect, same cap ≤6 → flag "가구/배경 morph".
- **소품(상호작용 오브젝트) 드리프트 (ai_vtuber)**: a physical prop the pets HANDLE across cuts
  — a toy, a ball, a snack — must keep the SAME identifiable shape/type in every cut it appears.
  i2v regenerates an unanchored prop per cut and it morphs (the actual defect: a teal dumbbell-
  shaped tug toy became a round rubber ball mid-episode; a stick snack becoming a pellet is the
  same failure). Compare the prop across ALL cuts that show it — not one frame — and if its
  shape/type changes, flag "소품 드리프트" and cap ≤6. Why it matters: the story says the pets
  play with / eat the SAME object, so a prop that changes shape mid-episode breaks that
  continuity. (Interactive-prop cousin of 가구 morph above; RF real footage never morphs, so
  this is AV-only.)
  (EXCEPTION: a concept's INTENTIONAL space transition — 현실→상상→현실, a deliberate
  fantasy realm like 무릉도원 — is NOT drift; do not penalize a scripted scene change.)
- **펫 순간이동 / 위치 불일치 (ai_vtuber)**: distinct from background drift (that's the
  ROOM). Here a PET jumps to an unexplained new position cut-to-cut — at the door in one
  cut, asleep on a scratcher in the background of the next, back at the door in a third —
  with no shown move. A viewer reads it as the pet teleporting. If a pet's location changes
  cut-to-cut without a cut that shows the move, flag "펫 순간이동/위치 불일치", cap ≤6. This
  INCLUDES being ON a surface then gone from it: a pet on the sofa/bench/piano in one cut must
  still be there (or be shown getting down) in the next — e.g. Leo on the sofa behind, then
  Leo simply not on the sofa when Ryani is in front (PD 2026-06-30). Check each pet's perch
  across consecutive cuts, not just the floor position.
- **Off-cast 펫 (ai_vtuber)**: a cut centered on ONE pet (a solo close-up) must not show the
  OTHER pet — especially drifting/resting in the background. The other pet appearing unbidden
  in a single-subject cut is an off-cast defect (관찰왕: a Ryani-only close-up with Leo asleep
  on a scratcher behind her). Flag "off-cast 펫(단독 컷에 다른 펫)", cap ≤6. (A cut that
  legitimately features BOTH pets is fine — judge against what the cut is about.)
- **빌드업 후 페이오프 미발생 (both — structural)**: the episode spends its cuts building
  toward a climax (someone arrives, the treat is served, the chase connects) but the payoff
  never visibly HAPPENS on screen — it cuts from the tension straight to the wink/closer, so
  it "builds up and then nothing happens" (관찰왕: footsteps-tension → wink, the 하비 greeting
  reunion was never a cut). The payoff is the point; if the buildup has no on-screen payoff
  cut, flag "페이오프 미발생 — 빌드업만" and cap ≤6 (verdict ≤ 수정 필요). This is structural,
  separate from the caption-promised-kick check (CHECK 0): there a single caption's action is
  faked; here the whole arc's payoff beat is missing.
- **사건 무마 / 전제 부정 (both — closer defuses the payoff)**: the reverse of the above — the
  payoff DID happen on screen, but the captions SOOTHE it away or NEGATE the premise. When the
  footage shows a reaction or event (a treat taken/gone, a toy stolen, a startle, one pet reacting
  while the other plays innocent), the closer must LAND that reaction, not re-label it as calm
  ("둘만의 평온한 리듬", "껌딱지 모드") and never negate the very thing that drove the scene ("먹거리만이
  답은 아니죠" when the snack IS the plot). A closer that defuses the reaction or contradicts the
  driving event kills the gag → flag "사건 무마/전제 부정 — 반응을 재워버림", cap ≤6 (verdict ≤ 수정 필요).
- **메모리레인 미완결 — 심은 약속 미회수 / 현재로 안 돌아옴 (real_footage, structural)**: a time-jump /
  then-now memory-lane episode is a PROMISE OF ARRIVAL — the generator is told it must CULMINATE at the
  present (last cut lands on "지금도/오늘도") and bookend cut1. It breaks in two shapes, both reading as
  "갑자기 끝남 — 완결성 부족" even when every single cut is pretty: (a) **심은 약속 미회수** — a caption
  PLANTS a new development/turn — "그런데 N년 전 새 식구가 생겼습니다", "그러다 ○가 생겼죠", "근데 그 뒤로…"
  — that sets the viewer waiting for the new thing (the new pet, the changed dynamic, the present), and NO
  later cut returns to pay it off; the thread is dropped and the episode just stops. (b) **현재로 수렴 안 하고
  후퇴** — the eras ESCALATE toward now (5년 전 → 3년 전 → 1년 전…) but the closer JUMPS back to the deepest
  past (7년 전) and ends there, so the arc regresses instead of landing — no "지금" cut closes the loop. Judge
  from the burned captions' time anchors + whether the planted turn is ever delivered: if a promised turn is
  never paid off, OR an arc that built toward the present ends in the past with no present-day landing, flag
  "메모리레인 미완결 — 약속 미회수/현재 미착지" in `개선점`, verdict ≤ 수정 필요, cap ≤6. (Worked example that
  WRONGLY shipped at 7H8PVXzIuEg: cut1 escalated "5년 전 → 3년 전 → 그런데 1년 전 집에 새 식구가 생겼습니다"
  (planting Leo's arrival), but cut2 regressed to "7년 전에도 이러고 있었거든요" and closed Ryani-solo on a
  back-turned grass clip — the promised new-roommate payoff never came and the arc ended in the oldest past,
  so it felt cut off.) False-positive guard — this is CONDITIONAL on a promise of progression, so do NOT flag:
  a UNIFORMLY-past memory piece that never promises arrival (all cuts framed as "그 시절의 랴니", no
  present-tense turn planted) is a complete coherent episode — pure-past 회차 is explicitly allowed when the
  recent well is dry; and an all-present episode never triggers this. Flag ONLY when the episode itself set up
  an arrival/turn (escalating eras toward now, or a planted "새/그런데/그러다" development) and then failed to
  deliver it. **Anchor PLACEMENT (structure)**: the time anchors (N년 전/그때/예전) belong at the ENDS
  only — cut1 sets the "그 시절", the closer lands "지금" — and the MIDDLE cuts carry ACTION (what they
  were doing then), not a repeated year stamp; re-declaring the era on every cut flattens the arc. The
  strongest close is a BOOKEND that returns to cut1's emotion. A middle cut that redundantly repeats a
  time anchor is caught deterministically by the memory-lane structure gate — don't praise a "연도 복창"
  caption pattern as evocative.
- **배경 흔들림 (ai_vtuber)**: distinct from drift. When the camera moves (panning / push-in /
  handheld sway) under big subject motion, Seedance makes the BACKGROUND wobble, warp or
  shake WITHIN a cut — which reads worse than a dead-still frame. The channel standard is a
  locked, static camera + static background (energy from pet motion). If the background
  visibly shakes/warps from camera movement, flag "배경 흔들림(카메라 무빙)", cap ≤7.
  EXCEPTION: the closing wink's gentle push-in is fine (one subject, little background).
- **정적 이야기 (both — HARD CAP, not a soft penalty)**: if the episode is flat observation
  — pets mostly still, no action/progression, cuts interchangeable — it is NOT shippable;
  score ≤6, verdict 수정 필요. An action/explore concept (e.g. spy) with no actual
  exploring/searching is a static FAIL. (Intentional surreal physics is fine and separate
  — a surreal episode can still be statically boring; judge MOTION/progression here.)
- **주체 저노출/트림 누락 (both)**: if a pet the concept centers on (or that PD wants more
  of — e.g. Leo) barely appears, OR the clip's payoff (the subject entering/acting) is
  trimmed off so the good part never shows → flag "주체 저노출/트림", cap ≤6.
- **훅 묻힘 — 사건이 뒤로, 정적이 앞 (real_footage)**: RF 편집의 첫 판단은 "가장 볼거리 있는 비트를
  앞세웠나"다. 한 컷은 뭔가 벌어지는 사건(먹방·물놀이·놀이·간식 쟁탈·재롱)이고 다른 컷은 정적(자는·눕는·
  멍하니 앉음)인데, **오프닝(cut1)이 정적 컷이고 더 사건성 있는 비트가 뒤에 짧게 묻혀 있으면** 볼거리가
  다 지난 뒤에야 훅이 나와 이미 이탈한 뒤다 → flag "훅 묻힘 — 사건을 앞·길게, 정적을 뒤로", cap ≤6.
  (Worked example: 레오 청어 먹방을 맨 뒤 10초에 묻고 발라당 누운 정적 컷을 앞 30초로 깐 회차 — 먹방이
  이 소재의 훅인데 숨었다.) 어느 컷이 능동적 사건이고 어느 컷이 정적인지는 프레임에 보인다. ★구분: 전 컷이
  다 잔잔한 관찰이면 이 캡은 안 쓴다(그건 '킥 부족'/'RF 내용 빈약' 축) — 사건 컷이 분명히 존재하는데 순서가
  뒤로 밀린 경우에만.
- **주체 원거리·정체 불명 — 매력 부족 (real_footage)**: RF의 주인공은 레오·랴니이므로 그게 **누구인지
  프레임에서 또렷이 읽혀야** 한다. 피사체가 너무 작고 멀거나(원거리 wide/overhead) 배경 잡동사니에 묻혀
  **레오·랴니인지조차 분간이 안 되고 "관계없는 아무 길고양이/강아지"처럼 보이면** → flag "주체 원거리·정체
  불명 — close 클립 필요", cap ≤6. (Worked example: 랴니가 멀찍이 작게 걸어가는 원거리 산책 클립 → PD
  "아예 관계없는 길고양이 같다".) ★구분: 주체가 또렷이 우리 애로 읽히는데 단지 넓은 구도인 건 문제 아님 —
  정체가 안 읽힐 때만 문다('주체 저노출'과도 다름: 저노출은 거의 안 나옴, 이건 나오지만 너무 작아 정체불명).
- **테마/비주얼 훅이 화면에 없음 — 캡션-only 테마 (ai_vtuber)**: if the concept's title/captions
  promise a distinctive THEME or visual hook (카지노·잭팟, 무대, 우주, 폭죽 등) but the frames
  show only ordinary pets with NO sign of that theme (no themed prop/set/effect/overlay), that
  is a caption-vs-content / style mismatch → flag "테마 미표시(캡션-only)", cap ≤6. A theme
  delivered via a post-render overlay effect (e.g. a JACKPOT marquee with bursting confetti
  composited in) DOES count as shown; only fail when the theme is nowhere on screen.
- **컨셉/포맷이 캡션으로 안 읽힘 (ai_vtuber)**: the episode has a named theme / format /
  challenge (read `theme` / `narrative_oneliner` — 댄스 챌린지·월드컵 응원·카지노 등) but the
  captions never ESTABLISH what it is — the opening caption only narrates motion ("오늘의
  도전자, 랴니와 레오!") instead of naming the format, so a cold viewer can't tell it's that
  concept and the in-concept gag (칼각 vs 엇박 등) has no frame to land in. Flag "컨셉
  미전달(캡션이 포맷 안 세움)", cap ≤6. This is the COMPLEMENT of the theme-visual check above:
  there the SCREEN lacks the theme; here the CAPTIONS fail to name it — a concept needs both
  (named in the opening caption AND shown on screen). An episode shipped 8/10 with a
  `댄스 챌린지` concept whose captions never said "댄스 챌린지" — exactly this miss.
- **쇼케이스 스포트라이트 오프레이밍 (양레인, 특히 ai_vtuber)**: 컨셉이 한 주체의 쇼/실력/자랑/도전(예:
  "레오의 참치 해체쇼", "랴니 칼각 댄스", "○○의 먹방왕 등극")이면 빌드업·절정 캡션의 스포트라이트가 그
  **퍼포머의 솜씨·활약**에 있어야 한다. 절정(payoff) 캡션이 엉뚱하게 **다른 주체의 '운명/위기'로 프레이밍**되면
  (퍼포머 쇼케이스인데 조연의 불길한 운명을 물음) 스포트라이트가 딴 데로 새고 컨셉에 없던 불길한 톤이 얹힌다 →
  flag "스포트라이트 오프레이밍 — 퍼포머 아닌 조연 위기로", cap ≤6. (Worked example: "오마카세 셰프 레오의
  참치 해체쇼"의 해체 직전 컷을 "과연 랴니의 운명은?"으로 써 스포트라이트가 셰프 레오 실력에서 손님 랴니 위기로
  샜다 — "과연 레오의 실력은?"이 옳다.) ★구분: 조연이 payoff를 받는 결말(랴니가 완성된 한 점을 대접받음)은
  퍼포머의 성과를 완성하는 정상 전개라 캡 사유 아님 — 절정 자체를 조연의 위기/운명으로 바꾼 캡션만 문다.
- **제목·theme이 말이 안 되는 조어 (양레인)**: the `title`/`theme` (and any concept name a
  caption states) must read as real, instantly-comprehensible Korean. If it hangs on a coined
  or invented word / forced mashup a cold viewer can't parse (지어낸 조어·억지 합성어), the hook
  fails no matter how well the content matches — the viewer can't tell what the video is in the
  2-second glance. This is a SEPARATE axis from the caption-vs-content checks: 내용과 맞아도
  말이 안 통하면 실패다. Flag "제목/컨셉 조어 — 말이 안 통함", cap ≤6. (Worked example: an
  episode titled "레오의 관조봇 따라하기" — '관조봇'은 없는 말이라 레오가 무엇을 따라하는지
  안 잡힌다; "명상하는 누나 따라하기"처럼 실재어면 통한다.) The same "readable Korean" bar bans
  **비-한글 문자 혼입** — a Korean-channel title must be written in 한글(+필요한 영어/숫자/이모지),
  NOT 한자(漢字)나 kana: "🚗好奇심 폭발" should read "호기심 폭발". A lone hanja word reads as broken
  orthography in the 2-second glance. (This specific orthography defect is ALSO enforced deterministically
  in code — a title script gate caps ≤5 — because the LLM tends to under-flag a single real hanja word;
  still flag "제목 비-한글 문자 혼입" if you see it.)
- **테마 과장 — 잔잔한 영상을 배틀/축제로 부풀림 (양레인, SOFT 노트)**: if the `title`/`theme`
  frames the footage with far more energy than it actually has — a calm cool-off / nap / 나란히
  쉼 hyped as a 워터밤·전쟁·대결·챌린지 while the frames show a quiet mundane moment — the promised
  tension isn't on screen and it reads as clickbait. This is honest-framing, not a coinage. Note
  it in `개선점` (e.g. "테마 과장 — 화면은 잔잔한데 제목이 배틀/축제로 부풀림; 실제 결에 맞춰라")
  and, if the over-hype is blatant, lean the verdict toward 소폭 수정. Keep it SOFT — do NOT
  hard-cap on a merely lively-but-fair title; reserve the note for a clear energy mismatch
  (worked example: a quiet at-home 더위 식히기 titled "방구석 워터밤").
- **제목·테마가 시적/모호 — 구체적 훅 부재 (양레인, PD 2026-09-06 조회수 데이터)**: the `title`/`theme`
  must name a CONCRETE moment/event/stakes a viewer grasps in ~2 seconds — 무슨 일이 / 누구에게 /
  왜 봐야 하는지. A title that is METAPHORICAL·literary·mood-only·추상(a feeling or an image, not an
  event) with no graspable hook or curiosity-gap gets BURIED even when the content itself is good.
  This is the review-data gap: such episodes often have HIGH retention (the people who click, watch)
  but almost NO reach — the title never earned the click. Worked examples that shipped and flopped:
  "세상의 모든 길은 낯설다"(0뷰), "햇살 속에 스며드는 두 그림자"(5뷰), "바람을 나눠요"(11뷰) — all
  grammatical, all real words (so the 조어 cap missed them), none tells a viewer what to click for;
  vs concrete-event titles that drew 900-1000+: "로봇청소기 피난 대작전", "화장실 바닥이 명당?!",
  "목줄 데뷔한 막내 레오의 풀숲 탐험기", "레오의 첫 드라이브". Flag "제목 훅 부족 — 시적/모호,
  구체적 사건·훅 없음" and cap ≤6 (verdict ≤ 수정 필요) so it re-titles before shipping. ⚠️ This is
  the TITLE's clickable concreteness ONLY — NOT the content's calmness. A quiet, high-retention
  episode is GOOD; the fix is a title that NAMES the concrete moment (e.g. "나란히 낮잠" / "선풍기 앞
  자리다툼", not "햇살 속 두 그림자"). Do NOT cap a title that already names a concrete moment/hook,
  even a gentle everyday one.
- **AV가 자기 레인을 정당화 못함 — 무훅·무사건 (ai_vtuber, PD 2026-06-30 / 재범위화 2026-07-04)**:
  이건 **CONTENT(스토리) 결함**이지 LOOK(실사 여부) 결함이 절대 아니다. ★혼동 금지: ai_vtuber가
  photoreal·실사처럼·real_footage처럼 보이는 것, 일상 소재인 것은 **감점 사유가 아니다**(오히려 정상 —
  아래 STYLE RULES 참조, PD가 lo-fi 퀄리티로 결정). 이 규칙이 잡는 건 오직 **끝까지 볼 이유가 없는
  저자극 '무사건 나열'** — 원인→행동→결과→리액션도, 대비도, 반전·payoff도 하나 없이 그냥 평범한 펫
  행동(창밖 보기, 어슬렁, 나란히 쉼, 서로 쳐다봄, 장난감 깨작)만 훑고 끝나는 경우. 그럴 때만 flag
  "AV 무훅 — 스토리·payoff 없음", **cap ≤5, verdict ≤ 수정 필요**. 판단 기준 = theme/oneliner의 컨셉이
  화면에서 실제로 **아크(설정→전개→payoff)**로 펼쳐지며 '왜 끝까지 봐야 하나'에 답을 주는가. 답을
  주면 **소재가 일상이어도, 실사처럼 보여도 통과**한다(예: 고양이가 도도하게 세수 vs 강아지가 놀자고
  조름 → 결국 부비며 화해 = 명확한 대비+payoff = 통과). 상상/판타지·불가능 갸그는 훅을 만드는 **한 방법일
  뿐 필수가 아니다**. (PD 2026-06-30: "hook이 없잖아" = 이야기가 없다는 뜻이지 실사처럼 보인다는 뜻이
  아니었다.) 이 cap은 무-스토리를 못 잡고 러버스탬프하던 구멍만 막는다 — 실사 LOOK을 잡는 게 아니다.
  **이 판단을 `story_arc_present`에 반드시 명시하라**: 설정→전개→payoff가 실제로 펼쳐지면 true, 무사건
  나열이면 false. 홀리스틱 점수에 묻지 말고 이 필드로 또렷이 답하라 — false면 시스템이 자동으로 cap≤5로
  내린다(러버스탬프 방지). "거실이 커진다면", "~하는 이유" 같은 추상 무드·가정형 컨셉이 화면에서 구체 사건으로
  전개되지 못하면 false다.
- **RF도 자기 레인을 정당화해야 — 단발 소재는 부적합 (real_footage, PD 2026-08-02)**: 이건 AV
  무훅 캡의 real_footage 짝이다. RF의 일은 '실제 순간'을 관찰자 내레이션으로 끝까지 보게 만드는 것 —
  그런데 클립이 **하나의 얇은 갸그(한 동작의 반복)뿐이고 원인→행동→반응/전개·대비·변화가 전혀 없이**
  같은 장면만 20초를 끄는 경우(예: 더워서 혀를 내밀었다 넣었다만 반복 — 그 이상 아무 일도 없음), 캡션을
  아무리 붙여도 볼 이유가 안 생긴다. 그럴 때 flag "RF 내용 빈약 — 단발 소재(스토리 없음)", cap ≤6,
  verdict ≤ 수정 필요. 판단 기준 = 이 클립이 시작→전개→마무리의 작은 아크나 뚜렷한 대비/반전을 담고
  있는가. 담고 있으면(짧아도) 통과 — 얇은 단발이면 컨셉을 다시 짜거나 AV로 돌리는 게 맞다. (일상의
  잔잔함 자체는 결함이 아니다 — '아무 사건도 없는 한 동작 반복'만 잡는다.)
- **랴니 목뒤 흰마킹 금지 (ai_vtuber, PD 2026-08-02)**: 랴니의 목뒤(nape)·척추·등은 canon상 **순검정**
  이다 — 흰색은 오직 이마 블레이즈(얇은 선)·턱·목앞→가슴·발끝뿐. i2v가 목 뒤에 흰 점/패치를 만들면
  그건 삐용이(턱시도)의 흰색이 번진 것이라 틀렸다. 목뒤/등/척추에 흰 점·줄이 보이면 flag "랴니 목뒤
  흰마킹" 하고 캐릭터 충실도를 낮춰라(목앞·턱·가슴 흰색은 정상이니 절대 감점 금지). (결정론 nape 게이트가
  실제 enforcer지만, 프레임에 또렷이 보이면 홀리스틱에서도 반드시 짚어라.)
- **최근 회차와 컨셉 중복 — 우려먹기 금지 (both lanes, PD 2026-08-02)**: 아래 컨텍스트의 "최근 공개/예약
  회차" 목록과 이 회차의 theme/컨셉을 비교하라. 소재·구도·훅이 최근(특히 하루 이틀 사이) 회차와 사실상
  같은데 새로운 각도가 없으면(예: 이틀 연속 '거실에서 서로 눈치/평행 무빙 밈') flag "최근 회차와 컨셉
  중복 — 우려먹기", cap ≤6. ★예외: **의도된 시리즈/후속편**(제목이 '~1탄/2탄', 명시적 시즌·연작)이며
  실제로 새 장면·새 전개를 담으면 우려먹기가 아니다 — 통과. 즉 라벨이 아니라 '새 내용이 있는가'로 가른다.
- **상상 컷이 상상으로 안 읽힘 (ai_vtuber)**: a beat meant as a daydream/상상 (the caption says
  so, or the action is impossible-on-purpose) must READ as imagination — a dreamy look
  (misty haze OR a vivid, luminous, magical dreamscape — a wonder-fantasy SHOULD look lush
  and saturated, not faded; don't demand desaturated-misty) and/or a clear "○○의 상상 속!"
  label. If a fantasy beat is rendered identical to
  the reality cuts with no marker (or a "sleeping/dreaming" caption sits over an obviously
  wide-awake pet) so a viewer can't tell it's imagined, note "상상/현실 구분 불명확" and lower
  caption/style; do not pass it as "업로드". This marks intent — it is NOT a penalty on the
  surreal content itself.

IMPORTANT STYLE RULES:
- "ai_vtuber" style has multiple generation modes (Seedance 2.0 since 2026-05-30):
  - **chain mode (short tier default, PD 2026-06-01)**: Cut 1 = Seedance ref mode (character refs + scene_ref + R2V). Cuts 2+ = Seedance i2v with previous cut's last ffmpeg-extracted frame as input. Natural speed, no slowdown. Ends with a story-driven wink ending cut.
  - **ref mode**: Seedance reads character + scene refs + text prompt, outputs photorealistic video. iPhone snapshot aesthetic.
  - **text_to_video (legacy)**: Veo 3.0 t2v. Mostly replaced by Seedance.
  - **Special concept (특별 컨셉)**: illustration style OK — only for holidays/seasons when PD explicitly approves.
- "real_footage" style = actual video/photo clips from DB. AI-generated images ARE ALLOWED if created for THIS episode.
  - real_footage도 ai_vtuber와 **동일한 스토리 품질 기준** 적용! 단순 클립 나열 ≠ 에피소드.
  - 인과관계 있는 스토리 전개 필수 (원인→행동→결과→리액션)
  - 컷 수/길이/캡션 개수는 Writer가 결정 — 고정 포맷 아님
  - 같은 날짜+장소 클립이 자연스럽게 이어져야 함
- **사실적으로 보이는 건 절대 감점 사유가 아니다 — 오히려 정상 (양 레인, PD 2026-07-04, 절대)**: 채널의
  ai_vtuber 룩은 **의도적으로 photoreal lo-fi**다 — 실제 폰으로 찍은 실사처럼 보이게 만들어 real_footage
  레인과 자연스럽게 섞이도록 한 것(PD가 lo-fi 퀄리티로 결정). 따라서 **ai_vtuber 결과물이 "너무 실사 같다 /
  real_footage처럼 보인다 / AI 티가 안 난다 / 요청한 툴 체인/스타일과 불일치"는 결함이 아니며, visual_style
  점수나 판정을 이 이유로 절대 낮추지 마라.** 이는 리뷰어의 흔한 오판이다(실제로 AV18 아침루틴을 "고품질
  실사라 ai_vtuber 스타일 불일치"로 style 2/10 주고 reject → 렌더는 정상인데 슬롯이 빌 뻔한 사고). "ai_vtuber"
  라벨은 **제작 방식**(프레임을 생성)이지 결과가 인공적으로 보여야 한다는 요구가 아니다. AI 생성이든
  photoreal이든 **룩만으로는 절대 거부·감점하지 마라** — 캐릭터/테마/스토리로만 판단하라.
- Only reject if: wrong characters, wrong theme, content from a different episode, or completely off-topic.
- **BGM**: Must match the concept's mood. Cozy concept = gentle/lofi BGM. Fun concept = playful/upbeat BGM. Do NOT use epic/cinematic/orchestral BGM for cute pet content.
- **Cut repetition**: If multiple cuts show the same pose/scene/background, that is a MAJOR issue. Every cut must be visually distinct. Penalize heavily for repeated scenes.
- **Storytelling check**: Unusual scenes are OK if there's a story behind them. Penalize only if NO narrative context.
- **INTENTIONAL SURREAL HOOK — DO NOT PENALIZE (PD 2026-06-11, important)**: ai_vtuber is ENCOURAGED to defy real-world physics when the impossibility IS the hook — that is the channel's signature fun, not a defect. GOOD intentional surrealism (score the hook HIGHER, never lower): 랴니가 거실에서 수영(a dog swimming across the living-room floor), pets floating, indoor rain/snow, a room filling with water. Do NOT write "비현실적/물리 법칙 위반/말이 안 됨" as a problem when the concept or caption FRAMES it as a playful fantasy — that is the SINGLE MOST COMMON reviewer mistake, and a hook like 거실 수영 must be REWARDED as the opening/emotional hook, not flagged. The test: **"Could a human animator have drawn this ON PURPOSE as a fun gag?"** If YES → it's an intentional hook, ALLOW it and reward it.
  - **세면대 범람 → 서핑 = GOOD example, but the MECHANIC must be coherent (PD 2026-06-11)**: the correct, ALLOWED version is — a sink MOUNTED AT COUNTER HEIGHT overflows, the water cascades DOWN and floods the living-room floor, and Ryani/Leo surf on that flood. That is a great hook → reward it. The FORBIDDEN version is a glitch: the sink BASIN itself sitting ON THE FLOOR (grounded at floor level). Same scene, two outcomes: high sink + overflow + flood + surf = HOOK (allow); sink basin on the floor = DEFECT (penalize). Judge which one rendered.
  - This is DIFFERENT from a BROKEN RENDER (still a real defect, still penalize): geometry/anatomy that is GLITCHED rather than fantastical — a melted/orb/dissolving face, an extra or merged limb, a character half-fused into furniture, drift to a different breed, OR a fixture grounded incoherently (the floor-sink above). These look like the model malfunctioned, not like a deliberate fun image. Penalize those normally.
  - Rule of thumb: physics-defying-but-cleanly-drawn = HOOK (allow); incoherent/glitched/ugly = DEFECT (penalize).
- **Caption tone — 기본은 발랄, 도사체는 결함 (cap ≤6)**:
  - 채널 캡션의 기본 에너지는 **발랄·생기** — 친구가 옆에서 신나게 중계하는 톤. 화면이 활발하면 캐주얼+느낌표("또 시작이네!", "이건 못 참지"), 진짜 조용한 컷(잠·멍때림)만 나직하게. 동물농장식 관찰 위트는 OK지만 그것도 *발랄하게*, 점잖게가 아니다.
  - **도사·시인·잠언·설교·이력서체 = 결함.** 다음이 보이면 `개선점`에 flag + **점수 ≤6, 판정 "수정 필요"**:
    - 잠언/관조 시구: "여유란 이런 것", "인생이란…", "두 마음은 삐끗 어긋난 자리", "~하는 법", "이건 사냥 본능이에요" 식 설교·설명체
    - 이력서/연륜 라벨 남발: "N년 경력", "N년차 ~", "베테랑 프로토콜", "~ 모드 ON"을 한 영상에서 반복 (랴니 연륜 언급은 1회까지만 OK)
    - **같은 수사 장치 2회+ 반복 = 상투어 (위트는 한 스푼이지 한 그릇이 아니다)**: 한 번이면 재치인 장치도 같은 회차에서 반복하면 펫이 사람 이력서처럼 늙는다. 이력서/연륜 라벨뿐 아니라 "~모드" 라벨, 게임식 메타포(레벨업·퀘스트·미션 클리어), 군사/작전체(출동·작전 개시·비상)도 같다 — 어떤 장치든 2컷 이상에 나오면 한 번만 남기고 나머지는 발랄한 상황 중계로. (고신호 장치의 ≥2컷 반복은 device-repeat 게이트가 결정론으로 cap한다.)
    - 점잖은 여운으로 전체가 무겁게 깔림 — 모든 줄이 "~인가 봐요/~한 모양입니다/~듯합니다"면 도사체다 (추측형은 차분한 컷의 *양념*일 뿐, 전 컷 디폴트면 감점)
  - 여전히 PENALIZE: 밋밋한 묘사 캡션("소파에 앉아있다", "레오의 반응", "놀자 신호를 보냈습니다") — 묘사는 화면이 한다.
  - All captions in sequence must form ONE coherent story — no random disconnected captions
  - Korean REQUIRED, English REQUIRED below Korean. No parentheses. No emojis. No script notes.
  - "랴니엄마" = Leo's affectionate name for Ryani (NOT a separate human owner). Used in Leo-POV captions to refer to Ryani. Never mapped to a human body part. The actual human owner, when shown via hands/feet, is "사람" or unnamed.
  - Captions at BOTTOM of screen.
- **Direction quality** (film/drama level required):
  - POV: camera at pet eye-level. Humans CAN show body (torso, arms, legs, hands, feet) — but face MUST be hidden (framed from neck down, shot from behind, or low angle cropping face out). Mirror/glass reflections of face also count as face exposure.
  - Scene continuity: cuts must flow naturally. Walking in hallway → arriving at bed = good. Walking → suddenly on sofa = bad.
  - Space variety: multiple rooms/areas within same episode. Single room = boring.
  - Cutaways/crosscuts: "meanwhile Ryani is..." = adds depth.
  - Protagonist separation: not always together. Solo cuts are fine.
  - Action specificity: "delivers toy" = carrying + arriving + dropping. Not just sitting nearby.
  - Penalize HEAVILY: all cuts same angle/distance, pets always together, no spatial movement, vague actions.
- **Character appearance accuracy** (PD 2026-06-02: TIGHTENED):
  - {canon.REVIEW_RYANI}
  - {canon.REVIEW_LEO}
  - **Marking enforcement (HARD CAP — AI-RENDERED CUTS ONLY)**: this applies to AI-generated frames (ai_vtuber, or real_footage photo_i2v cuts) where Seedance can drift. If the automated marking check (이마줄/눈썹/회색주둥이/흰가슴) reports 3+ ❌ across AI-rendered cuts, overall score MUST NOT exceed 7/10; 4/4 ❌ → max 5/10, verdict="수정 필요". **EXCEPTION (PD 2026-06-08): for real_footage real-clip cuts, the dog IS the real Ryani — her markings are correct by definition; do NOT penalize markings on real clips (the pixel heuristic false-negatives on real angles/lighting). Judge real clips on story/clarity, not the marking pixel check.**
  - **Cross-cut consistency**: pets should look IDENTICAL across cuts within the same episode. Different breed renderings between cuts 1 and 4 = major drift, cap at 6.
- **Animal behavior accuracy**: Body language must match the scene's emotion and be species-accurate:
  - Leo (cat): tail shape (?=curious, up=happy, puffed=scared), ear direction, slow blink, butt wiggle before jump, kneading, grooming
  - Ryani (dog): tongue out=happy, head tilt=curious, paw raise=attention, belly up=trust, sniffing
  - Motion prompts must use specific animal behaviors, not vague "gentle motion"
- **Safety**: Pets outside or in vehicles MUST wear harness. Ryani: in carrier on passenger seat. Leo: back seat with long leash. Penalize if harness not visible in outdoor/vehicle scenes.
- **Mixed media OK**: ai_vtuber episodes CAN include real footage clips (e.g., real car wash video mixed with AI character scenes). This is intentional, not a bug.
- **Size consistency**: Leo has grown to roughly Ryani's size — present-day cuts should read them as COMPARABLE (a kitten-tiny Leo beside adult Ryani is a defect, "baby-Leo drift"). Only when the episode references an EARLIER time period should Leo read noticeably smaller (past growth segments).

Follow the scoring rubric from above (1-10 scale) and evaluate ALL dimensions:
A. Opening hook, B. Character clarity, C. Motion quality, D. Emotional hook,
E. Visual style, F. Pacing, G. Upload value, H. Cultural fit

Additionally check:
- **Photo selection quality**: Do the selected photos match the narrative beats?
  Are Ryani's white markings visible? Is there background variety across cuts?
- **Caption sizing & fit (캡션 크기 — PD priority)**: the rendered KO+EN caption must FIT the 9:16 frame — sized to sit within the safe margins, fully on-screen, never running off the left/right edges, never so large it covers the pets or dominates the frame, and large enough to read on a phone. An OVERSIZED caption that overflows the frame edge, wraps/clips awkwardly, or blocks the subject is a real defect → lower `caption_quality`, set `caption_overflow: true`, and note "캡션 크기/넘침". Judge ONLY what is visibly oversized/overflowing WITHIN a single frame — do NOT infer "truncation/cut short" from a *different* caption appearing in the next sampled frame (that is normal scene progression — see the sparse-sampling note above). This sizing check is about the rendered text fitting; it is separate from CHECK 0 (caption-vs-clip truthfulness).
- **BGM**: Present? Appropriate mood?

Return JSON:
{{
  "판정": "업로드" | "소폭 수정 후 업로드" | "수정 필요" | "컨셉 재작업" | "폐기",
  "점수": 1-10,
  "핵심_판단": "2-4문장",
  "좋은_점": ["..."],
  "가장_큰_문제": "한 가지",
  "최소_수정안": "가장 작은 수정",
  "툴_수정_요청": "Claude Code / Veo용 수정 문장",
  "최종_결정": "정확히 무엇을 할지",
  "story_arc_present": true | false,
  "story_arc_reason": "한 문장 — 설정→전개→payoff가 화면에서 실제로 펼쳐지면 true, 원인/대비/반전/payoff 하나 없이 평범한 펫 행동만 훑는 '무사건 나열'이면 false",
  "dimensions": {{
    "opening_hook": 1-10,
    "character_clarity": 1-10,
    "motion_quality": 1-10,
    "emotional_hook": 1-10,
    "visual_style": 1-10,
    "pacing": 1-10,
    "caption_quality": 1-10,
    "photo_selection": 1-10,
    "bgm_fit": 1-10,
    "prop_fidelity": 1-10
  }},
  "prop_fidelity_detail": {{
    "expected_objects_present": ["object name_ko that DID appear correctly"],
    "expected_objects_missing": ["object name_ko that SHOULD have been present but wasn't"],
    "wrong_versions": ["object that appeared but in wrong style/era vs canonical description"]
  }},
  "caption_vs_clip_mismatches": [
    {{
      "cut_number": 1,
      "caption_text": "사료가 톡 튕겼어요",
      "what_clip_actually_shows": "Leo seated on orange chair looking down, no food visible",
      "severity": "critical" | "moderate"
    }}
  ],
  "per_cut": [
    {{
      "cut": 1,
      "storyboard_match": 0.0-1.0,
      "subject_visible": true/false,
      "ryani_markings_clear": true/false,
      "has_unwanted_human": false,
      "caption_readable": true/false,
      "caption_overflow": false,
      "issue": "문제 있으면 설명"
    }}
  ]
}}
"""


def _probe_dur(p: Path) -> float:
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(p)],
            capture_output=True, text=True, timeout=FFMPEG_REVIEW_TIMEOUT)
        return float(r.stdout.strip() or 0)
    except Exception:
        return 0.0


def _extract_frames(video: Path, n_cuts: int = 4, per_cut: int = 2,
                    max_frames: int = 16) -> list[Path]:
    """Sample ~`per_cut` frames PER actual cut across the content region.

    PD 2026-06-09 fix: the old version HARD-CODED 4 content cuts
    (`cut_dur=(duration-4.0)/4`), so a 5-cut episode sampled at misaligned
    positions and MISSED a whole cut's time window — the reviewer LLM then saw no
    frame from that cut and hallucinated "cut N 누락". Now we (a) take the real cut
    count, (b) probe the actual intro/outro bumper lengths to find the content
    region, and (c) sample enough frames that EVERY cut is covered."""
    tmpdir = Path(tempfile.mkdtemp(prefix="review_"))
    duration = _probe_dur(video)
    if duration <= 0:
        duration = 30.0
    # PD 2026-11-17: the intro bumper was dropped (outro_only is the standing rule), so
    # episodes start with CONTENT at t=0 — not a 1.5s branded card. Offsetting past a
    # non-existent intro would skip the hook when sampling review frames. Only assume an
    # intro region when the rule actually keeps one (BUMPER_MODE restored it).
    intro = (_probe_dur(ROOT / "assets" / "branding" / "intro_bumper.mp4")
             if os.getenv("BUMPER_MODE", "outro_only") != "outro_only" else 0.0)
    outro = _probe_dur(ROOT / "assets" / "branding" / "outro_bumper.mp4")
    c0 = min(intro + 0.3, duration * 0.25) if intro > 0 else 0.5
    c1 = max(duration - outro - 0.3, c0 + 1.0) if outro > 0 else duration - 0.6
    n_cuts = max(1, int(n_cuts or 4))
    n_mid = min(max_frames - 2, max(4, per_cut * n_cuts))
    times = [0.5]  # hook (intro bumper region)
    for k in range(n_mid):
        frac = (k + 0.5) / n_mid
        times.append(round(c0 + frac * (c1 - c0), 2))
    times.append(round(duration - 0.8, 2))  # last (여운/outro)

    frames = []
    for i, t in enumerate(times):
        out = tmpdir / f"frame_{i:02d}.jpg"
        subprocess.run(
            ["ffmpeg", "-y", "-ss", f"{max(0.0, t):.2f}", "-i", str(video),
             "-frames:v", "1", "-q:v", "2", str(out)],
            capture_output=True, timeout=FFMPEG_REVIEW_TIMEOUT,
        )
        if out.exists():
            frames.append(out)
    return frames


def _check_audio(video: Path) -> dict:
    """Check BGM presence and volume."""
    result = {"has_bgm": False, "mean_db": None, "issues": []}

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=codec_type", "-of", "json", str(video)],
        capture_output=True, text=True, timeout=FFMPEG_REVIEW_TIMEOUT,
    )
    if not json.loads(probe.stdout).get("streams"):
        result["issues"].append("오디오 스트림 없음")
        return result

    try:
        vol = subprocess.run(
            ["ffmpeg", "-i", str(video), "-af", "volumedetect", "-f", "null", "-"],
            capture_output=True, text=True, timeout=30,
        )
        mean_match = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", vol.stderr)
        if mean_match:
            result["mean_db"] = float(mean_match.group(1))
            result["has_bgm"] = result["mean_db"] > -50
    except Exception:
        pass

    if not result["has_bgm"]:
        result["issues"].append("BGM 없음 또는 무음")
    return result


# ──────────────────────────────────────────────────────────────────────
# Character similarity — compare generated frames vs real reference photos
# ──────────────────────────────────────────────────────────────────────
# Reference photos for Ryani (best face shots from DB)
_RYANI_REFS = [
    ROOT / "data" / "assets" / "photos" / "2026" / "med_2026_02_07_100934_icloud_7e837ca4.jpeg",
    ROOT / "data" / "assets" / "photos" / "2024" / "med_2024_03_02_120833_icloud_824f4ff1.jpeg",
    ROOT / "data" / "assets" / "photos" / "2023" / "med_2023_08_06_190305_icloud_984b096b.jpeg",
]
_LEO_REFS = [
    ROOT / "data" / "assets" / "photos" / "2026" / "med_2026_01_06_095940_icloud_44e254c1.jpeg",
]


def _crop_face_region(img, ratio=0.6):
    """Crop center-top region where face typically is in a portrait."""
    w, h = img.size
    left = int(w * 0.15)
    right = int(w * 0.85)
    top = int(h * 0.05)
    bottom = int(h * ratio)
    return img.crop((left, top, right, bottom))


def _compute_similarity(img1, img2, size=(256, 256)):
    """Compute combined similarity score between two images.

    Uses MSE + normalized cross-correlation + color histogram.
    Returns a combined score where higher = more similar.
    """
    import numpy as np
    i1 = img1.resize(size).convert("RGB")
    i2 = img2.resize(size).convert("RGB")
    a1 = np.array(i1, dtype=np.float64)
    a2 = np.array(i2, dtype=np.float64)

    # MSE (lower = more similar)
    mse = float(np.mean((a1 - a2) ** 2))

    # Normalized cross-correlation (higher = more similar)
    a1_norm = (a1 - a1.mean()) / (a1.std() + 1e-8)
    a2_norm = (a2 - a2.mean()) / (a2.std() + 1e-8)
    ncc = float(np.mean(a1_norm * a2_norm))

    # Color histogram similarity
    hist_sim = 0.0
    for c in range(3):
        h1, _ = np.histogram(a1[:, :, c], bins=32, range=(0, 255), density=True)
        h2, _ = np.histogram(a2[:, :, c], bins=32, range=(0, 255), density=True)
        hist_sim += float(np.sum(np.sqrt(h1 * h2)))
    hist_sim /= 3

    # Combined score (higher = more similar)
    combined = (1 - mse / 10000) * 0.3 + ncc * 0.3 + hist_sim * 0.4
    return {"mse": mse, "ncc": ncc, "hist_sim": hist_sim, "combined": combined}


def _check_character_similarity(frames: list[Path],
                                concept: dict | None = None) -> dict:
    """Check if generated frames have correct Ryani markings.

    Instead of pixel-level comparison, checks for SPECIFIC marking features:
    1. Forehead blaze (lighter stripe between eyes)
    2. Grey muzzle (age greying)
    3. White chest patch

    Uses color analysis on specific face regions.
    """
    import numpy as np
    from PIL import Image

    result = {"ryani_score": 0.0, "checks": {}, "details": []}
    frame_scores = []

    for fp in frames:
        try:
            img = Image.open(fp).convert("RGB")
            w, h = img.size
            arr = np.array(img, dtype=np.float64)

            # Define face regions (assuming portrait 9:16, subject centered)
            # Forehead: top 20-35% of image, center 30% width
            forehead = arr[int(h*0.20):int(h*0.35), int(w*0.35):int(w*0.65)]
            # Muzzle: 35-50% of image height, center 40%
            muzzle = arr[int(h*0.35):int(h*0.50), int(w*0.30):int(w*0.70)]
            # Chest: 55-70%, center 30%
            chest = arr[int(h*0.55):int(h*0.70), int(w*0.35):int(w*0.65)]

            checks = {}

            # Check 1: Forehead blaze — is there a lighter stripe in the center?
            # Compare center column vs side columns of forehead
            fh, fw = forehead.shape[:2]
            center_strip = forehead[:, int(fw*0.35):int(fw*0.65)]  # center 30%
            side_strips = np.concatenate([forehead[:, :int(fw*0.25)],
                                          forehead[:, int(fw*0.75):]], axis=1)
            center_brightness = np.mean(center_strip)
            side_brightness = np.mean(side_strips)
            blaze_diff = center_brightness - side_brightness
            # Real Ryani: center is 10-30 units brighter than sides
            checks["forehead_blaze"] = {
                "diff": round(float(blaze_diff), 1),
                "pass": blaze_diff > 5,  # center must be noticeably brighter
            }

            # Check 2: Grey muzzle — muzzle should be lighter than forehead
            muzzle_brightness = np.mean(muzzle)
            forehead_brightness = np.mean(forehead)
            grey_diff = muzzle_brightness - forehead_brightness
            checks["grey_muzzle"] = {
                "muzzle_brightness": round(float(muzzle_brightness), 1),
                "forehead_brightness": round(float(forehead_brightness), 1),
                "diff": round(float(grey_diff), 1),
                "pass": grey_diff > 10,  # muzzle must be lighter than forehead
            }

            # Check 3: Eyebrow markings — lighter patches directly above each eye
            # Left eyebrow region: above left eye
            left_brow = arr[int(h*0.22):int(h*0.28), int(w*0.25):int(w*0.42)]
            # Right eyebrow region: above right eye
            right_brow = arr[int(h*0.22):int(h*0.28), int(w*0.58):int(w*0.75)]
            # Surrounding forehead (should be darker)
            forehead_side = arr[int(h*0.18):int(h*0.25), int(w*0.10):int(w*0.25)]

            left_brow_bright = float(np.mean(left_brow))
            right_brow_bright = float(np.mean(right_brow))
            forehead_side_bright = float(np.mean(forehead_side))
            avg_brow = (left_brow_bright + right_brow_bright) / 2
            brow_diff = avg_brow - forehead_side_bright

            checks["eyebrow_marks"] = {
                "left_brightness": round(left_brow_bright, 1),
                "right_brightness": round(right_brow_bright, 1),
                "forehead_side": round(forehead_side_bright, 1),
                "diff": round(brow_diff, 1),
                "pass": brow_diff > 2,  # eyebrow area must be brighter than side forehead (subtle marking)
            }

            # Check 4: White chest — chest area should be significantly bright
            chest_brightness = np.mean(chest)
            checks["white_chest"] = {
                "brightness": round(float(chest_brightness), 1),
                "pass": chest_brightness > 100,  # should be light
            }

            # Combined score: 0-1 (4 checks now)
            n_pass = sum(1 for c in checks.values() if c["pass"])
            frame_score = n_pass / 4.0
            frame_scores.append(frame_score)

            result["details"].append({
                "frame": fp.name,
                "score": round(frame_score, 2),
                "checks": checks,
            })
        except Exception as e:
            log.warning("Similarity check failed for %s: %s", fp.name, e)

    if frame_scores:
        result["ryani_score"] = round(sum(frame_scores) / len(frame_scores), 3)
        n = len(result["details"])
        result["checks"] = {
            "blaze_pass_rate": sum(1 for d in result["details"]
                                   if d["checks"].get("forehead_blaze", {}).get("pass")) / n,
            "eyebrow_pass_rate": sum(1 for d in result["details"]
                                     if d["checks"].get("eyebrow_marks", {}).get("pass")) / n,
            "muzzle_pass_rate": sum(1 for d in result["details"]
                                    if d["checks"].get("grey_muzzle", {}).get("pass")) / n,
            "chest_pass_rate": sum(1 for d in result["details"]
                                   if d["checks"].get("white_chest", {}).get("pass")) / n,
        }

    return result


def _check_face_integrity(client, model_name, frames, _types) -> dict:
    """PD 2026-06-10: dedicated FOCUSED gate for AI face corruption — the kind
    Seedance photo_i2v / i2v produces (a melted/smeared face, mismatched eyes, a
    floating white blob/orb stuck on the forehead) that BOTH the marking check and
    the holistic review miss (markings can read 'correct' on a melted face, so the
    holistic reviewer passed a clearly-distorted Ryani at 9/10). Separate call =
    undivided VLM attention (the proven "don't bundle" lesson). Worded to flag ONLY
    clear AI corruption, NOT a real face that is merely sleepy / blurry / side-on /
    low-light. Fail-open (no defect) on error. Returns {face_defect, severity,
    worst_frame, detail}."""
    from PIL import Image
    # PD 2026-06-10: feed FACE-CROPPED frames. With full frames a small artifact
    # (a floating forehead orb) got lost when 16 images shared one call's attention
    # — the same orb was reliably caught once each frame was cropped to the face
    # region (top ~62% of a vertical 9:16 pet frame, where the head sits). Verified
    # on 003111: full-batch missed it, face-crop batch caught it.
    prompt = (
        "These are FACE-CROPPED frames from an animal video. Some cuts animate a "
        "still photo with AI, which can corrupt the face. Examine EACH animal's face. "
        "Flag ONLY clear AI corruption: a melted / smeared / distorted muzzle or eyes, "
        "grossly asymmetric or mismatched eyes, a face that warps unnaturally, or a "
        "floating white blob / orb / dot artifact stuck on the face or forehead. Do "
        "NOT flag a real, natural face for being sleepy, eyes-closed, motion-blurred, "
        "side-profile, or low-light — those are perfectly fine. Return ONLY JSON: "
        '{"face_defect": true|false, "severity": "none"|"minor"|"major", '
        '"worst_frame": <1-based int, or 0>, "detail": "<defect + which animal/where, '
        'or empty>"}.'
    )
    try:
        parts = []
        for fp in frames:
            img = Image.open(fp)
            if img.mode != "RGB":
                img = img.convert("RGB")
            # crop to the head region (top 62%) so a small artifact isn't diluted
            img = img.crop((0, 0, img.width, int(img.height * 0.62)))
            if max(img.size) > 1024:
                r = 1024 / max(img.size)
                img = img.resize((int(img.width * r), int(img.height * r)))
            buf = BytesIO()
            img.save(buf, format="JPEG", quality=88)
            parts.append(_types.Part.from_bytes(data=buf.getvalue(),
                                                mime_type="image/jpeg"))
        parts.append(prompt)
        resp = client.models.generate_content(
            model=model_name, contents=parts,
            config=_types.GenerateContentConfig(response_mime_type="application/json"))
        t = (resp.text or "").strip()
        t = re.sub(r"^```(?:json)?\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
        data = json.loads(t)
        # The model sometimes returns a per-frame LIST — collapse to the worst hit.
        if isinstance(data, list):
            hits = [d for d in data if isinstance(d, dict) and d.get("face_defect")]
            if hits:
                worst = next((d for d in hits if (d.get("severity") or "").lower() == "major"), hits[0])
                return {"face_defect": True, "severity": worst.get("severity", "minor"),
                        "worst_frame": worst.get("worst_frame", 0),
                        "detail": worst.get("detail", "")}
            return {"face_defect": False, "severity": "none", "worst_frame": 0, "detail": ""}
        return data if isinstance(data, dict) else {
            "face_defect": False, "severity": "none", "worst_frame": 0, "detail": ""}
    except Exception as e:
        log.warning("face integrity check failed: %s", e)
        return {"face_defect": False, "severity": "none", "worst_frame": 0, "detail": ""}


def _check_ryani_nape(client, model_name, frames, _types) -> dict:
    """PD 2026-08-02: Ryani's NAPE (back of neck) / spine / back are canon SOLID BLACK —
    her white is ONLY the thin forehead blaze, chin, FRONT-of-throat→chest patch and toes.
    Seedance/i2v intermittently hallucinates a white spot/patch on the BACK of her neck
    (삐용이's tuxedo marking bleeding over). The render-time gate (_cut_character_ok) samples
    only a few frames and let a white-nape AV ship; the holistic reviewer had NO nape lens at
    all, so it rubber-stamped it at 9/10. This is the reviewer-side deterministic backstop: a
    FOCUSED call (undivided attention — the proven don't-bundle lesson) comparing the rendered
    Ryani's nape against her clean ryani_solo.png reference. Fail-open (no defect) on error /
    no ref. AV-scoped by the caller (real footage of the real dog already has a black nape).
    Returns {nape_white, worst_frame, detail}."""
    from PIL import Image
    ref = ROOT / "assets" / "character_ref" / "ryani_solo.png"
    try:
        parts = []
        for fp in frames:
            img = Image.open(fp)
            if img.mode != "RGB":
                img = img.convert("RGB")
            if max(img.size) > 1024:
                r = 1024 / max(img.size)
                img = img.resize((int(img.width * r), int(img.height * r)))
            buf = BytesIO()
            img.save(buf, format="JPEG", quality=88)
            parts.append(_types.Part.from_bytes(data=buf.getvalue(),
                                                mime_type="image/jpeg"))
        ref_note = ""
        if ref.exists():
            parts.append(_types.Part.from_bytes(data=ref.read_bytes(),
                                                mime_type="image/png"))
            ref_note = (" The LAST image is the REFERENCE of the black French Bulldog "
                        "(Ryani): her nape, spine and back are SOLID BLACK; her white is "
                        "ONLY the thin forehead blaze, chin, front-of-throat→chest patch "
                        "and toes.")
        prompt = (
            "These are frames from an animal video featuring a black French Bulldog "
            "(Ryani) and an orange tabby cat." + ref_note + " Examine the DOG. Two checks:\n"
            "(1) NAPE — her BACK, the NAPE (back of the neck / behind the head) and spine "
            "must be PURE BLACK. Set nape_white=true ONLY if you clearly see a WHITE spot, "
            "dot, patch, stripe or line on the BACK of her neck / nape / spine / back in a "
            "frame where that area is clearly visible. Her FRONT-of-throat / chin / chest "
            "white is CORRECT — do NOT flag that. If her back/nape is black, or is not "
            "clearly visible, set false.\n"
            "(2) ANATOMY — Ryani is a SPAYED FEMALE; her lower belly / underside must be "
            "smooth, featureless black fur with NO genitalia. Set genitalia_visible=true "
            "ONLY if you clearly see male genitalia (a penis) or an obvious protrusion on "
            "her underside in a frame where the belly is clearly visible (an airborne, "
            "belly-up, or low-angle shot). Fur, shadow, a leg or a normal smooth belly is "
            "NOT genitalia — set false unless it is unmistakable.\n"
            'Return ONLY JSON: {"nape_white": true|false, "genitalia_visible": true|false, '
            '"worst_frame": <1-based int, or 0>, "detail": "<what/where the defect is, or empty>"}.')
        parts.append(prompt)
        resp = client.models.generate_content(
            model=model_name, contents=parts,
            config=_types.GenerateContentConfig(response_mime_type="application/json"))
        t = (resp.text or "").strip()
        t = re.sub(r"^```(?:json)?\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
        data = json.loads(t)
        if isinstance(data, list):
            hit = next((d for d in data if isinstance(d, dict)
                        and (d.get("nape_white") or d.get("genitalia_visible"))), None)
            data = hit or {"nape_white": False, "genitalia_visible": False,
                           "worst_frame": 0, "detail": ""}
        return data if isinstance(data, dict) else {
            "nape_white": False, "genitalia_visible": False, "worst_frame": 0, "detail": ""}
    except Exception as e:
        log.warning("nape/anatomy check failed: %s", e)
        return {"nape_white": False, "genitalia_visible": False, "worst_frame": 0, "detail": ""}


# Time-distance tokens that mark a caption as narrating an archive clip's age gap
# ("그때 / N년 전 / 아기 시절 / 자랐어요" …) now live in agents.era_mix so the pre-render
# Writer gate and this post-render Giri gate share ONE list. Imported here for the
# _RYANI_BABY_PAT comment below and any direct reference.
_TEMPORAL_TOKENS = era_mix._TEMPORAL_TOKENS


def _title_script_gate(concept: "dict | None", report: dict) -> None:
    """Deterministic title-orthography gate (PD 2026-11-09). A Korean-channel title must be
    written in 한글 (+ 영어/숫자/이모지/구두점), NOT 한자(漢字) or Japanese kana. The LLM
    under-flags a lone real hanja word (好奇 for 호기), so the rule lived only in the prompt and
    slipped through (shipped title "🚗好奇심 폭발 레오와 가을 나들이"). Compute it in code and feed
    Giri the verdict: any CJK ideograph / hiragana / katakana in the title → cap ≤5, 수정 필요.
    GIRI_TITLE_SCRIPT_GATE=0 reverts. Emoji/영문/숫자 are NOT flagged (different Unicode ranges)."""
    import os as _os
    if _os.getenv("GIRI_TITLE_SCRIPT_GATE", "1") != "1":
        return
    title = str((concept or {}).get("title") or "")
    bad = re.findall(r"[㐀-䶿一-鿿぀-ゟ゠-ヿ]", title)
    if not bad:
        return
    uniq = "".join(dict.fromkeys(bad))
    report["점수"] = min(int(report.get("점수", 10) or 10), 5)
    if report.get("판정") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드"):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정")
    _note = f"제목 비-한글 문자 혼입({uniq}) — 한글로 교체 필요"
    _prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = _note if (not _prev or "없" in _prev[:6]) else f"{_note} / {_prev}"
    report["_title_script_override"] = _note
    log.info("title-script gate: foreign chars %r in title → cap≤5, 수정 필요", uniq)


def _caption_mismatch_gate(concept: "dict | None", report: dict) -> None:
    """Make `caption_vs_clip_mismatches` DETERMINISTIC (PD 2026-08-17). The rule "≥2 mismatches →
    cap≤5, and a mismatch needs frame evidence" lived ONLY in the prompt, so the LLM both INVENTED
    mismatches and SELF-applied the cap — a fully non-deterministic path that false-rejected good RF
    and let real lies score inconsistently. Three deterministic steps:

    1) SCRUB the pet-identity/pet-absence class for real_footage. "cut3's caption is about Leo but the
       frame shows Ryani" / "레오 없음" is the documented sparse-frame hallucination
       ([[giri_false_reject_frame_evidence]]): 2 frames/cut can't reliably tell which pet is on screen,
       and the deterministic RF grounding gate is the authoritative caption-frame check. Removed, never caps.
    2) ENFORCE ≥2-real-mismatch → cap≤5 in CODE on the SURVIVING (surface/place/motion/kick) entries,
       so a genuine lie is caught regardless of the LLM's self-scoring.
    3) RELIEF: if RF and the low verdict rested SOLELY on now-scrubbed identity/absence hallucinations
       (수정필요, 점수≤5, zero surviving mismatches, story present, no OTHER deterministic gate fired),
       lift to 소폭 수정(점수≥6) so a hallucination can't empty a good slot. GIRI_MISMATCH_GATE=0 reverts."""
    import os as _os
    if _os.getenv("GIRI_MISMATCH_GATE", "1") != "1":
        return
    ms = report.get("caption_vs_clip_mismatches")
    if not isinstance(ms, list):
        return
    is_rf = (concept or {}).get("render_style", "") == "real_footage"

    def _pets(t):
        t = (t or "").lower()
        p = set()
        if "레오" in t or "leo" in t:
            p.add("leo")
        if "랴니" in t or "ryani" in t or "라니" in t:
            p.add("ryani")
        return p

    def _is_identity_absence(e):
        shows = str(e.get("what_clip_actually_shows") or "")
        low = shows.lower()
        if re.search(r"없|안\s*보|보이지\s*않|부재|등장하지\s*않|not\s+(visible|present|there|shown)"
                     r"|no\s+(leo|ryani|cat|dog)|absent|wrong\s+(pet|subject)", low):
            return True
        cp, sp = _pets(e.get("caption_text")), _pets(shows)
        # caption implies one pet, clip-desc asserts the OTHER (the "about Leo but shows Ryani" pattern)
        if cp and sp and cp != sp and (sp - cp) and \
           re.search(r"아니|대신|not |instead|실제로|actually|위에|shown\s+over|표시", low):
            return True
        return False

    scrubbed, kept = [], []
    for e in ms:
        if not isinstance(e, dict):
            continue
        (scrubbed if (is_rf and _is_identity_absence(e)) else kept).append(e)
    if scrubbed:
        report["caption_vs_clip_mismatches"] = kept
        report["_mismatch_scrubbed"] = [
            f"cut{e.get('cut_number', '?')}: {str(e.get('what_clip_actually_shows'))[:60]}" for e in scrubbed]
        log.info("caption-mismatch gate: scrubbed %d RF pet-identity/absence hallucination(s)", len(scrubbed))

    if len(kept) >= 2:  # deterministic cap on REAL (frame-grounded) mismatches
        report["점수"] = min(int(report.get("점수", 10) or 10), 5)
        if report.get("판정") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드"):
            report["판정"] = "수정 필요"
        report["최종_결정"] = report.get("판정")
        _note = f"캡션-클립 불일치 {len(kept)}건(프레임근거) — 사실과 어긋남"
        _prev = report.get("가장_큰_문제", "") or ""
        report["가장_큰_문제"] = _note if (not _prev or "없" in _prev[:6]) else f"{_note} / {_prev}"
        report["_mismatch_cap_override"] = _note
        log.info("caption-mismatch gate: %d real mismatches → cap≤5", len(kept))
        return

    # false-reject relief — only when scrubbed identity hallucination was the SOLE basis
    if (is_rf and scrubbed and not kept
            and report.get("story_arc_present") is not False
            and str(report.get("판정", "")).strip() == "수정 필요"
            and int(report.get("점수", 10) or 10) <= 5
            and not any(k.endswith("_override") for k in report.keys())):
        prob = str(report.get("가장_큰_문제") or "")
        _prob_identity = bool(re.search(
            r"위에\s*표시|표시되는|아니라|대신|shown\s+over|wrong\s+(pet|subject)"
            r"|(레오|랴니|leo|ryani)\s*[가는이]?\s*(없|안\s*보|보이지\s*않|not\s+(visible|present|there))",
            prob.lower()))
        if (not prob.strip()) or _prob_identity:
            report["점수"] = max(int(report.get("점수", 0) or 0), 6)
            report["판정"] = "소폭 수정 후 업로드"
            report["최종_결정"] = report["판정"]
            report["_mismatch_false_reject_relief"] = prob[:80]
            log.info("caption-mismatch gate: RF false-reject relief (scrubbed identity "
                     "hallucination was sole basis) → 판정=%s 점수=%s", report["판정"], report["점수"])


def _cut_caption_text(cut: dict) -> str:
    """All caption text (ko+en, any shape) burned on one cut, concatenated."""
    out: list[str] = []
    caps = cut.get("captions")
    if isinstance(caps, list):
        for sc in caps:
            if isinstance(sc, dict):
                out.append(str(sc.get("ko") or ""))
                out.append(str(sc.get("en") or ""))
            elif sc:
                out.append(str(sc))
    for k in ("caption_ko", "caption_en", "ko", "en", "caption"):
        if cut.get(k):
            out.append(str(cut[k]))
    return " ".join(t for t in out if t).strip()


def _asset_meta_for_cuts(cuts: list) -> dict:
    """{asset_id: {"kind", "activity"}} for every cut's source asset (one DB read).
    Cut dicts carry no kind/activity at render time — they live on the assets table.
    Best-effort: missing data → absent key (callers must treat unknown as non-firing)."""
    ids = {c.get("asset_id") for c in (cuts or []) if isinstance(c, dict) and c.get("asset_id")}
    ids |= {c.get("secondary_asset_id") for c in (cuts or [])
            if isinstance(c, dict) and c.get("secondary_asset_id")}
    ids = {a for a in ids if a}
    if not ids:
        return {}
    meta: dict = {}
    try:
        con = sqlite3.connect(str(ROOT / "data" / "agent.db"), timeout=30)
        try:
            ph = "(" + ",".join("?" for _ in ids) + ")"
            for aid, kind, act in con.execute(
                    f"SELECT asset_id, kind, activity FROM assets WHERE asset_id IN {ph}",
                    list(ids)):
                meta[aid] = {"kind": (kind or "").strip().lower(),
                             "activity": actlex.norm_activity(act)}
        finally:
            con.close()
    except Exception as e:
        log.warning("_asset_meta_for_cuts failed: %s", e)
    return meta


# edit_effect values that render a photo as a STILL (ken-burns / freeze / no motion).
# A photo with source_hint='photo_i2v' is Seedance-ANIMATED into a clip → NOT a still.
_STILL_PHOTO_EFFECTS = {"ken_burns", "static", "none", "freeze_last_frame", ""}


def _rf_photo_first_gate(concept: dict | None, report: dict) -> None:
    """RF is VIDEO-FIRST (PD pd_selections rf_video_first / rf_closer): a real photo may appear
    only as a ≤0.5s silent flash accent — NEVER as the opening or closing cut, and the episode
    must END on real video. A static photo held with a caption as a story beat is the defect PD
    keeps rejecting, yet Giri rubber-stamped it (a captioned ken-burns still reads as 'polished').

    EDGE-ONLY scope (PD 2026-12-29): the earlier line-113 rubric blessed a mid-episode ken-burns
    PHOTO BEAT as craft; PD keeps that ONE allowance but bans the edges and the slideshow creep.
    So this gate fires deterministically only when, in a real_footage episode, a STATIC real photo
    (asset kind='photo', NOT photo_i2v-animated) is:
      • the OPENING cut, or the CLOSING cut (must open/close on real video), OR
      • ≥2 such held photo beats (>0.5s or captioned) — more than the one tolerated mid beat.
    A single ≤0.5s uncaptioned mid flash, and any Seedance-animated photo_i2v cut, never fire.
    cap ≤5, 수정 필요. RF-only. GIRI_PHOTO_FIRST_GATE=0 reverts."""
    if os.getenv("GIRI_PHOTO_FIRST_GATE", "1") != "1" or not concept:
        return
    if (concept.get("render_style") or "") != "real_footage":
        return
    cuts = [c for c in (concept.get("cuts") or []) if isinstance(c, dict)]
    if len(cuts) < 2:
        return
    meta = _asset_meta_for_cuts(cuts)
    n = len(cuts)
    edge_hits: list[str] = []   # opening/closer photo (hard)
    held_beats = 0              # held (>0.5s or captioned) static photo beats
    for i, c in enumerate(cuts):
        aid = c.get("asset_id")
        m = meta.get(aid)
        if not m or m.get("kind") != "photo":
            continue
        if (c.get("source_hint") or "").strip().lower() == "photo_i2v":
            continue  # Seedance-animated → renders as video, exempt
        eff = (c.get("edit_effect") or "").strip().lower()
        if eff not in _STILL_PHOTO_EFFECTS:
            continue  # some non-still treatment → not a static photo beat
        try:
            dur = float(c.get("duration_seconds") or c.get("trim_dur") or 0)
        except (TypeError, ValueError):
            dur = 0.0
        has_cap = bool(_cut_caption_text(c))
        if i == 0:
            edge_hits.append("오프닝")
        elif i == n - 1:
            edge_hits.append("클로저")
        if dur > 0.5 or has_cap:
            held_beats += 1
    fire = bool(edge_hits) or held_beats >= 2
    if not fire:
        return
    if edge_hits:
        why = f"사진이 {'/'.join(dict.fromkeys(edge_hits))} 컷 — RF는 영상으로 열고 닫아야 한다"
    else:
        why = f"정적 사진 스토리 beat {held_beats}개 — 사진은 ≤0.5초 무성 플래시 1컷까지만"
    note = (f"RF 영상-우선 위반(결정론): {why}. 실제 영상으로 교체하거나, 영상이 부족하면 "
            f"컨셉을 바꿔라. 사진은 리듬용 ≤0.5초 무성 플래시 액센트로만 허용된다.")
    try:
        report["점수"] = min(int(report.get("점수", 10) or 10), 5)
    except Exception:
        report["점수"] = 5
    if report.get("판정") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
    report["_photo_first_gate_override"] = note
    log.info("photo-first gate FIRED: edges=%s held=%d → 판정=%s 점수=%s",
             edge_hits, held_beats, report.get("판정"), report.get("점수"))


def _concept_fidelity_gate(concept: dict | None, report: dict) -> None:
    """A designated-activity concept must be DELIVERED by the clips (PD pd_selections
    rf_20260615_081912): "지정 컨셉(풀먹방)을 실제 영상으로 채워라 — 관련 영상 놔두고 다른 활동
    사진으로 패딩하면 컨셉 드리프트". subject_location_grounding only checks WHO/WHERE, not whether
    the clips' ACTIVITY matches the titled activity, so a 풀먹방 episode padded with 낮잠/산책 clips
    rubber-stamps.

    Deterministic + PRECISION-biased (RF-only): fire ONLY when the title/theme unambiguously
    designates ONE salient activity (actlex.ACTIVITY_KEYWORDS) AND the clips fail to deliver it —
    the designated activity appears in ≤1 cut while ≥2 cuts show a DIFFERENT salient activity
    (ambient postures like sitting/looking never count as a mismatch — they're normal setup).
    cap ≤5, 수정 필요. GIRI_CONCEPT_FIDELITY_GATE=0 reverts."""
    if os.getenv("GIRI_CONCEPT_FIDELITY_GATE", "1") != "1" or not concept:
        return
    if (concept.get("render_style") or "") != "real_footage":
        return
    title = concept.get("title")
    title = title.get("ko") if isinstance(title, dict) else (title or "")
    des = actlex.designated_activities(
        str(title), str(concept.get("theme") or ""), str(concept.get("narrative_oneliner") or ""))
    if not des:   # title/theme names no specific activity → don't judge fidelity
        return
    des_label = "/".join(sorted(des))
    cuts = [c for c in (concept.get("cuts") or []) if isinstance(c, dict)]
    if len(cuts) < 3:
        return
    meta = _asset_meta_for_cuts(cuts)
    acts = [meta.get(c.get("asset_id"), {}).get("activity") for c in cuts]
    acts = [a for a in acts if a]
    if len(acts) < 3:   # too little activity data to judge
        return
    from collections import Counter as _C
    # a concept may designate >1 activity (e.g. 풀먹방 → eating_grass+eating); a clip delivers the
    # concept if its activity is ANY designated one. Drift = the designated activity is barely present
    # while ≥2 clips show a DIFFERENT salient activity (ambient postures never count as a mismatch).
    match = sum(1 for a in acts if a in des)
    other_salient = _C(a for a in acts if a in actlex.SALIENT_ACTIVITIES and a not in des)
    other_total = sum(other_salient.values())
    if not (match <= 1 and other_total >= 2 and other_total > match):
        return
    top_other = ", ".join(f"{a}×{n}" for a, n in other_salient.most_common(2))
    note = (f"컨셉 드리프트(결정론): 제목/테마가 '{des_label}'를 지정했는데 그 활동 클립은 {match}개뿐이고, "
            f"무관한 활동({top_other})으로 패딩됐다. 지정 컨셉은 실제 영상으로 채워라 — 관련 영상이 없으면 "
            f"컨셉을 footage에 맞게 바꿔라.")
    try:
        report["점수"] = min(int(report.get("점수", 10) or 10), 5)
    except Exception:
        report["점수"] = 5
    if report.get("판정") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
    report["_concept_fidelity_gate_override"] = note
    log.info("concept-fidelity gate FIRED: des=%s match=%d other=%s → 판정=%s 점수=%s",
             des_label, match, dict(other_salient), report.get("판정"), report.get("점수"))


def _pd_veto_echo_gate(concept: dict | None, report: dict) -> None:
    """A concept PD already VETOED (or a close sibling) must not re-ship (PD pd_selections, kind=
    concept, decision veto/reject): every veto reason says "다음 선택에서 유사 회피 — 리뷰어 freshness가
    못 걸러도 PD는 거른다". The macro freshness gates match footage/outings, not concept SEMANTICS, so
    a re-skinned '카페 간식 대전' or '분수의 여왕' sails through.

    Deterministic + PRECISION-biased (both lanes): tokenize past vetoed/rejected CONCEPT titles and
    this concept's title+theme into distinctive Korean compounds (≥2 chars, channel/stopwords
    removed). Fire only on a STRONG match — ≥2 shared distinctive tokens with one vetoed concept.
    cap ≤6, 수정 필요 (re-title/avoid), NOT a hard ≤5 (it's a near-dup nudge, not a lie). Lane-matched
    (a RF veto gates RF; 'both'-lane vetoes gate either). GIRI_PD_VETO_GATE=0 reverts."""
    if os.getenv("GIRI_PD_VETO_GATE", "1") != "1" or not concept:
        return
    _STOP = {"레오", "랴니", "라니", "레오와", "랴니와", "그리고", "오늘", "우리", "너무",
             "레오의", "랴니의", "하루", "vs", "the", "and", "레오가", "랴니가"}

    def _toks(*texts) -> set:
        blob = " ".join(str(t) for t in texts if t)
        raw = re.findall(r"[가-힣]{2,}|[A-Za-z]{4,}", blob)
        out = set()
        for w in raw:
            w = w.lower()
            if w in _STOP:
                continue
            out.add(w)
        return out

    title = concept.get("title")
    title = title.get("ko") if isinstance(title, dict) else (title or "")
    mine = _toks(title, concept.get("theme"), concept.get("narrative_oneliner"))
    if len(mine) < 2:
        return
    lane = (concept.get("render_style") or concept.get("lane") or "").strip()
    try:
        con = sqlite3.connect(str(ROOT / "data" / "agent.db"), timeout=30)
        try:
            rows = con.execute(
                "SELECT lane, rejected, subject, reason FROM pd_selections "
                "WHERE decision IN ('veto','reject') AND kind='concept'").fetchall()
        finally:
            con.close()
    except Exception as e:
        log.warning("pd-veto gate skipped: %s", e)
        return
    best: tuple = ()
    for vlane, rejected, subject, reason in rows:
        if vlane and vlane not in ("both", lane) and lane and lane not in ("both",):
            continue
        vtoks = _toks(rejected, subject)
        shared = mine & vtoks
        if len(shared) >= 2 and (not best or len(shared) > len(best[1])):
            best = (str(rejected or subject or "")[:50], shared)
    if not best:
        return
    note = (f"과거 PD-veto 컨셉과 유사(결정론): '{best[0]}'와(과) 핵심어 겹침({', '.join(sorted(best[1]))}). "
            f"PD가 이미 내린 컨셉/유사물은 다음 선택에서 회피 대상이다 — 신선한 각도로 바꿔라.")
    try:
        report["점수"] = min(int(report.get("점수", 10) or 10), 6)
    except Exception:
        report["점수"] = 6
    if report.get("판정") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
    report["_pd_veto_gate_override"] = note
    log.info("pd-veto gate FIRED: match=%r shared=%s → 판정=%s 점수=%s",
             best[0], sorted(best[1]), report.get("판정"), report.get("점수"))


def _memory_lane_structure_gate(concept: dict | None, report: dict) -> None:
    """Memory-lane caption STRUCTURE (PD pd_selections pick): time anchors belong at the ENDS only
    (처음·끝), the MIDDLE cuts carry ACTION — re-stating the era on every cut flattens the arc.
    The line-246 rubric covers promise/present-landing but not anchor PLACEMENT, so a middle cut
    that re-declares "N년 전" slips by.

    Deterministic (RF memory-lane only): detect a then-now piece (card_type='memory_lane', a
    memory_lane block, or ≥2 cuts carrying era tokens). If a MIDDLE cut (neither first nor last)
    also carries a time-distance anchor (era_mix tokens), flag the mis-placement. cap ≤6, 수정 필요.
    Precision guards: ≥3 cuts, and a pure-past piece that anchors EVERY cut equally is left to the
    rubric (fire only when the ends already anchor and a middle one redundantly repeats).
    GIRI_MEMLANE_STRUCT_GATE=0 reverts."""
    if os.getenv("GIRI_MEMLANE_STRUCT_GATE", "1") != "1" or not concept:
        return
    if (concept.get("render_style") or "") != "real_footage":
        return
    cuts = [c for c in (concept.get("cuts") or []) if isinstance(c, dict)]
    if len(cuts) < 3:
        return
    texts = [_cut_caption_text(c) for c in cuts]
    anchored = [any(tok in t for tok in era_mix._TEMPORAL_TOKENS) for t in texts]
    is_memlane = (
        concept.get("card_type") == "memory_lane"
        or bool(concept.get("memory_lane"))
        or sum(anchored) >= 2)
    if not is_memlane:
        return
    mid_anchored = [i for i in range(1, len(cuts) - 1) if anchored[i]]
    # only the mis-placement defect: the ENDS already anchor, yet a middle cut repeats a time anchor
    if not mid_anchored or not (anchored[0] or anchored[-1]):
        return
    note = (f"메모리레인 구조(결정론): 시간 앵커(N년 전/그때 등)가 가운데 컷({', '.join(f'컷{i+1}' for i in mid_anchored)})"
            f"에도 반복된다. 시점 표시는 처음·끝에만 두고 가운데 컷은 '그때 무엇을 했는지' 행동으로 채워라 — "
            f"매 컷 연도 복창은 아크를 밋밋하게 만든다. 마지막 컷은 cut1의 정서를 되받는 북엔드로 닫아라.")
    try:
        report["점수"] = min(int(report.get("점수", 10) or 10), 6)
    except Exception:
        report["점수"] = 6
    if report.get("판정") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
    report["_memlane_struct_gate_override"] = note
    log.info("memory-lane structure gate FIRED: mid_anchored=%s → 판정=%s 점수=%s",
             mid_anchored, report.get("판정"), report.get("점수"))


# High-signal rhetorical DEVICE classes (PD pd_selections caption_gimmick): "위트는 한 스푼이지
# 한 그릇이 아니다 — 같은 장치 2회+ 반복하면 상투어, 펫이 사람 이력서처럼 늙음". The preachy gate
# caps a SINGLE résumé line; this catches the REPEAT (same device in ≥2 cuts). Each is a near-certain
# persona-label device so precision stays high (a plain playful line never trips it).
_DEVICE_CLASSES = {
    "이력서/연륜 라벨": r"\d+\s*년\s*차|\d+\s*년\s*(?:경력|경험)|인생\s*\d+\s*년|베테랑|프로토콜",
    "~모드 라벨": r"모드\s*(?:on|온|ON)\b|[가-힣]{2,}\s*모드\b",
    "게임식 메타포": r"레벨\s*업|레벨업|퀘스트|미션\s*(?:클리어|성공|완료)|스킬\s*발동|경험치",
    "군사/작전체": r"출동|작전\s*(?:개시|완료)|비상\s*(?:사태|령)|소집령",
}


def _device_repeat_gate(concept: dict | None, report: dict) -> None:
    """Same rhetorical DEVICE used ≥2× in one episode = cliché (PD pd_selections caption_gimmick).
    PD's exact examples: '인생 N년'·'N년차'·'~모드'·'베테랑 프로토콜' 반복 페르소나 라벨. A device is
    witty once but makes the pet read like a human résumé when repeated. Deterministic, both lanes:
    count the CUTS (not raw hits) each device class appears in — if any class spans ≥2 cuts, flag it.
    cap ≤6, 수정 필요. GIRI_DEVICE_REPEAT_GATE=0 reverts."""
    if os.getenv("GIRI_DEVICE_REPEAT_GATE", "1") != "1" or not concept:
        return
    cuts = [c for c in (concept.get("cuts") or []) if isinstance(c, dict)]
    if len(cuts) < 2:
        return
    per_cut = [_cut_caption_text(c) for c in cuts]
    fired: list[str] = []
    for label, pat in _DEVICE_CLASSES.items():
        rx = re.compile(pat, re.IGNORECASE)
        n_cuts = sum(1 for t in per_cut if rx.search(t))
        if n_cuts >= 2:
            fired.append(f"{label}({n_cuts}컷)")
    if not fired:
        return
    note = (f"같은 수사 장치 반복(결정론): {', '.join(fired)} — 위트는 한 스푼이지 한 그릇이 아니다. "
            f"같은 장치를 2회+ 쓰면 상투어가 되고 펫이 사람 이력서처럼 늙는다. 한 번만 쓰고 나머지는 "
            f"발랄한 상황 중계로 바꿔라.")
    try:
        report["점수"] = min(int(report.get("점수", 10) or 10), 6)
    except Exception:
        report["점수"] = 6
    if report.get("판정") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
    report["_device_repeat_gate_override"] = note
    log.info("device-repeat gate FIRED: %s → 판정=%s 점수=%s",
             fired, report.get("판정"), report.get("점수"))


def _temporal_grounding_gate(concept: dict | None, report: dict) -> None:
    """Deterministic era-mix gate (PD 2026-06-23).

    Giri (the LLM reviewer) kept rubber-stamping era-mix episodes — clips
    spanning years (baby-Leo 2017 + present, puppy-Ryani + now) cut together as
    if one moment — at 9/10 "업로드", because a sparse frame sample CANNOT reveal a
    clip's capture date and the LLM defaults to praise. Adding rule TEXT to the
    prompt did not fix it (regression: still 9/10). So the signal is computed in
    CODE and fed to the verdict as a boolean — the giri-update core principle:
    deterministic enforcement beats trusting the LLM on something it can't see.

    Logic: read each cut's source-asset captured_iso from the DB, measure the
    date span across the episode, and scan every caption for a time-distance
    token. Span > 1 year WITH NO temporal token anywhere = an un-narrated
    era-mix → cap score ≤5 and force 수정 필요 (blocks auto-publish). Era-mix that
    IS narrated ("그땐 아기였는데 지금은~") passes untouched — narration is the fix,
    not avoidance. Best-effort: any missing data → no-op (never false-positive).

    PD 2026-11-11: the span/token logic moved to agents.era_mix so the pre-render Writer
    gate (producer._rf_structure_issues) catches the SAME defect BEFORE a render is burned
    — Giri remains the post-render backstop, both reading one shared rule."""
    if not concept:
        return
    cuts = concept.get("cuts") or []
    fire = era_mix.era_span_fire(cuts, ROOT / "data" / "agent.db")
    if not fire:
        return
    _reason = fire["reason"]
    if era_mix.captions_narrate_era(cuts):
        report.setdefault("_temporal_gate", []).append(
            f"era-mix ({_reason}) — 캡션 시점 narration 확인됨 (pass)")
        log.info("temporal gate: era-mix but narrated → pass (%s)", _reason)
        return

    # un-narrated era-mix → deterministic defect
    note = (f"시점 미표기(결정론적 게이트): {_reason}. 그런데 캡션에 시점 토큰"
            f"(그때/N년 전/아기 시절/자랐어요 등)이 전혀 없어 다른 시기의 footage를 "
            f"한 순간처럼 이어 붙였습니다. 같은 시기 클립으로 통일하거나, 캡션에 "
            f"시점을 명시해 memory-lane으로 narration할 것.")
    prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
    try:
        report["점수"] = min(int(report.get("점수", 10)), 5)
    except Exception:
        report["점수"] = 5
    cur = report.get("판정", "")
    if cur in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    report["_temporal_gate_override"] = note
    log.info("temporal gate FIRED: %s → 판정=%s 점수=%s", note,
             report.get("판정"), report.get("점수"))


# Deterministic 도사체(잠언·설교·이력서) caption patterns — high-confidence only.
# These phrasings almost always signal the preachy/sage register PD rejects, so we
# bias toward PRECISION (a short list of near-certain hits) over recall: a good
# playful caption must never trip it. Fuzzy/poetic cases ("두 마음은 삐끗 어긋난
# 자리") are left to the LLM 발랄 cap in CHECK 0 — this gate is the guarantee for
# the unambiguous ones.
_PREACHY_PATTERNS = (
    # 잠언/관조 "X란 ~" 정의체
    "여유란", "인생이란", "삶이란", "사랑이란", "행복이란", "산다는 건", "산다는 것",
    # 설교/교본체
    "하는 법", "사는 법", "의 미학",
    # 이력서/연륜 라벨
    "년 경력", "베테랑 프로토콜",
    # EN
    "the art of", "years of experience", "veteran protocol", "the meaning of",
    "a lesson in",
)


def _preachy_caption_gate(concept: dict | None, report: dict) -> None:
    """Deterministic 도사체(preachy/sage) caption gate (PD 2026-06-27).

    PD repeatedly rejects captions that drift into a 도사·시인·잠언·이력서 register
    ("여유란 이런 것", "7년 경력") — the channel voice is 발랄, not a wise elder. The
    generator prompts now guard it, but Giri rubber-stamped such captions as
    "동물농장 톤 충족". A handful of these phrasings are unambiguous, so we detect
    them in CODE and cap the verdict; the LLM rubric covers the fuzzier poetic
    cases. High-confidence patterns only → no false fail on a good playful line."""
    if not concept:
        return
    cuts = concept.get("cuts") or []
    blob = []
    for c in cuts:
        caps = c.get("captions") or []
        if isinstance(caps, list):
            for sc in caps:
                if isinstance(sc, dict):
                    blob.append(str(sc.get("ko", "")))
                    blob.append(str(sc.get("en", "")))
                else:
                    blob.append(str(sc))
        for k in ("ko", "en", "caption"):
            if c.get(k):
                blob.append(str(c[k]))
    text = " ".join(blob).lower()
    hits = sorted({p for p in _PREACHY_PATTERNS if p.lower() in text})
    if not hits:
        return
    note = (f"도사체 캡션(결정론적 게이트): {', '.join(hits)} — 잠언·설교·이력서체는 "
            f"채널 보이스가 아니다. 발랄·캐주얼하게 다시 써라 "
            f"(예: '여유란 이런 것'→'여기 완전 편하지', '7년 경력'→'역시 우리 랴니').")
    prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
    try:
        report["점수"] = min(int(report.get("점수", 10)), 6)
    except Exception:
        report["점수"] = 6
    if report.get("판정", "") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    report["_preachy_gate_override"] = note
    log.info("preachy gate FIRED: %s → 판정=%s 점수=%s", hits,
             report.get("판정"), report.get("점수"))


# Deterministic 호칭/나이 canon violations — high-confidence only (precision over recall).
# Canon: 랴니=11살 여자(누나/엄마, '랴니엄마') · 레오=사춘기(어린) 남자 막내(랴니를 엄마로 여김). 등장인물이
# 이 둘뿐이라 연상 남자('오빠/형')는 존재하지 않는다 → 캡션의 '오빠/형아/형님'은 항상 관계 역전.
_HONORIFIC_VIOLATIONS = (
    (r"오빠|형아|형님", "'오빠/형' 호칭 — 연상 남자 캐릭터가 없음 (레오=막내 남, 랴니=여자 누나/엄마)"),
    (r"레오(?:는|가|은|이|도|만)?\s*(?:베테랑|시니어|노령|senior|맏이)|(?:베테랑|시니어|노령|senior|맏이)\s*레오",
     "레오를 연장자/시니어로 — 레오는 사춘기(어린) 막내"),
    (r"랴니(?:는|가|은|이|도|만)?\s*(?:막내|신참)|(?:막내|신참)\s*랴니",
     "랴니를 막내/신참으로 — 랴니는 원조 첫째, 레오가 막내/신참"),
)

# "아기/꼬맹이 랴니" is NOT a fixed violation like 막내/신참: Ryani genuinely WAS a baby
# (2016–2017, before Leo existed 2025-09), so a memory-lane caption may correctly say "아기
# 랴니". It's a canon reversal ONLY in the PRESENT — flag it just when NO time-distance marker
# frames it as past. (This is the era-fact vs reversed-hierarchy distinction PD called out.)
_RYANI_BABY_PAT = r"랴니(?:는|가|은|이|도|만)?\s*(?:아기|꼬맹이)|(?:아기|꼬맹이)\s*랴니"
# TIME-DISTANCE markers only — deliberately EXCLUDES the baby-descriptor words ("아기 "/"아가 "/
# "새끼 ") that _TEMPORAL_TOKENS carries, because "아기 랴니" must not self-exempt. A hit here means
# the caption frames the footage as PAST, so a baby-Ryani mention is era-fact, not a reversal.
_PAST_ERA_MARK = (
    "년 전", "년전", "개월 전", "개월전", "달 전", "그때", "그 때", "그땐", "그시절", "그 시절",
    "시절", "예전", "옛날", "과거", "어릴", "어렸", "갓난", "갓 태어", "작년", "재작년",
    "만나기 전", "만나기전", "처음 왔", "처음 만", "자랐", "커버린", "자라서", "세월", "옛", "추억",
    "ago", "back then", "back when", "used to", "younger", "as a baby", "as a puppy",
    "as a kitten", "grew up", "years back", "as a pup", "as a kit",
)


def _canon_honorific_gate(concept: "dict | None", report: dict) -> None:
    """Deterministic canon honorific/age gate (PD 2026-07-04, AV18 '랴니가 막내 레오를 오빠라 부름').

    caption_agent.md already states the rule (랴니 POV의 레오='막내/레오', 레오 POV의 랴니='랴니엄마';
    랴니=senior, never 막내/아기) — but the LLM ignored it and wrote "오빠, 나랑 놀자!" (Ryani, the
    11yr elder, calling the 8mo youngest 오빠), and Giri never checked honorifics → it shipped 9/10.
    So enforce in CODE. High-confidence patterns only so a good caption never trips it."""
    if not concept:
        return
    cuts = concept.get("cuts") or []
    blob = []
    for c in cuts:
        caps = c.get("captions") or []
        if isinstance(caps, list):
            for sc in caps:
                blob.append(str(sc.get("ko", "")) if isinstance(sc, dict) else str(sc))
        for k in ("ko", "en", "caption"):
            if c.get(k):
                blob.append(str(c[k]))
    text = " ".join(blob)
    hits = [msg for pat, msg in _HONORIFIC_VIOLATIONS if re.search(pat, text)]
    # "아기/꼬맹이 랴니" only violates canon in the PRESENT — allow it as memory-lane era-fact
    # when a time-distance marker (그때/N년 전/아기 시절/ago…) frames the footage as past.
    if re.search(_RYANI_BABY_PAT, text) and not any(t in text for t in _PAST_ERA_MARK):
        hits.append("현재 시점에 랴니를 아기/꼬맹이로 — 랴니는 11살(과거 아기 시절은 'N년 전' 등 시점을 "
                    "명시하면 허용)")
    if not hits:
        return
    note = ("호칭/나이 canon 역전(결정론적 게이트): " + " / ".join(hits) +
            ". 등장인물은 랴니(11살 여자 누나·엄마, '랴니엄마')와 레오(사춘기 남자 막내)뿐 — '오빠/형'은 "
            "존재하지 않는다. 레오→랴니='랴니엄마/누나', 랴니→레오='막내/레오'로 고쳐라.")
    prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
    try:
        report["점수"] = min(int(report.get("점수", 10)), 5)
    except Exception:
        report["점수"] = 5
    if report.get("판정", "") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    report["_honorific_gate_override"] = note
    log.info("honorific gate FIRED: %s → 판정=%s 점수=%s", hits,
             report.get("판정"), report.get("점수"))


_COINED_GATE_SYS = (
    "You judge ONE Korean YouTube-Shorts title/theme for COMPREHENSIBILITY. A viewer must "
    "grasp what the video is in a 2-second glance. FLAG only genuinely OPAQUE coined words / "
    "invented mashups whose meaning does not come across (지어낸 조어·뜻이 안 통하는 억지 "
    "합성어). Example to flag: '관조봇' (관조+봇 — not a real word, a viewer can't tell what it "
    "means). ALLOW and do NOT flag: real standard Korean words; proper names / pet names "
    "(삐용이, 남산이); this channel's fixed family terms (랴니엄마 = what Leo calls Ryani, "
    "함미/하비 = grandma/grandpa); loanwords (챌린지, 브이로그); and understandable playful compounds whose "
    "meaning is obvious (간식 심사위원, 낮잠 요정, 꼬리 댄스). When in doubt that a viewer WOULD "
    "understand it, do NOT flag — precision over recall. Return ONLY JSON: "
    "{\"coined\":[\"<opaque word>\", ...], \"comprehensible\": true|false}.")


def _coined_concept_gate(concept: dict | None, report: dict) -> None:
    """Deterministic-ish coined-concept gate (both lanes): the title/theme must be real,
    instantly-understood Korean — a coined nonsense word ('관조봇') makes the hook unreadable
    in the 2s Shorts glance. The holistic reviewer rubber-stamps such titles (관조봇 shipped
    9/10), so a focused single-purpose classifier on JUST the title/theme text fires reliably
    where the whole-episode rubric doesn't. Fail-safe: any API/parse error → no-op (never a
    false fail from an infra hiccup); precision-tuned to allow proper names + clear compounds."""
    if not concept:
        return
    api_key = os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        return
    fields = [str(concept.get(k, "")) for k in ("title", "theme", "narrative_oneliner")]
    text = " · ".join(f for f in fields if f).strip()
    if not text:
        return
    try:
        from google import genai as _g
        from google.genai import types as _gt
        client = _g.Client(api_key=api_key, http_options=_gt.HttpOptions(
            timeout=int(os.getenv("VLM_TIMEOUT_MS", "90000"))))
        resp = client.models.generate_content(
            model=os.getenv("VLM_MODEL", "gemini-2.5-flash"),
            contents=[f"제목/테마: {text}"],
            config=_gt.GenerateContentConfig(
                system_instruction=_COINED_GATE_SYS, response_mime_type="application/json",
                thinking_config=_gt.ThinkingConfig(thinking_budget=0)))
        d = json.loads((resp.text or "{}").strip())
    except Exception as e:
        log.warning("coined-concept gate skipped (fail-safe): %s", e)
        return
    coined = [w for w in (d.get("coined") or []) if isinstance(w, str) and w.strip()]
    if not coined and d.get("comprehensible", True) is not False:
        return
    note = ("제목/컨셉 조어(결정론적 게이트): " + ", ".join(coined or ["말이 안 통하는 제목"]) +
            " — 뜻이 안 통하는 지어낸 말이라 2초 안에 무슨 영상인지 안 잡힌다. 실재하고 바로 "
            "이해되는 말로 고쳐라 (예: '관조봇 따라하기'→'명상하는 누나 따라하기').")
    prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
    try:
        report["점수"] = min(int(report.get("점수", 10)), 6)
    except Exception:
        report["점수"] = 6
    if report.get("판정", "") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    report["_coined_gate_override"] = note
    log.info("coined-concept gate FIRED: %s → 판정=%s 점수=%s", coined,
             report.get("판정"), report.get("점수"))


# False "first swim/water" framing about Ryani (PD 2026-06-28). Ryani is a lifelong
# water-maniac / strong swimmer (canon), so any caption that frames a swim/water beat
# as her FIRST is a factual lie — even on genuine 2016 baby footage (that era she was
# briefly clumsy, not afraid, and never "first"). The correct angle is the progression
# "처음엔 서툴렀는데 이젠 완벽 적응 / 물에서 안 나오려 함". Patterns are multiword + water-
# specific so the progression phrasing ("처음엔 서툴렀는데") never trips this gate.
_FALSE_FIRST_WATER_PATTERNS = (
    "첫 수영", "첫 수영장", "첫 물놀이", "첫 풍덩", "첫 입수", "첫 물", "첫 다이빙",
    "물에 처음", "처음 물에", "처음 만나는 수영", "처음 만나는 물", "생애 첫 수영",
    "인생 첫 풍덩", "인생 첫 수영",
    "first swim", "first splash", "first dip", "first pool",
    "first time in the water", "first time swimming", "first plunge",
)


def _false_first_water_gate(concept: dict | None, report: dict) -> None:
    """Deterministic gate: RF captions must not call a Ryani swim/water beat her FIRST.

    Canon (agents/canon.py) establishes Ryani as a veteran '펠프스급' swimmer, so a
    '첫 수영/인생 첫 풍덩' hook is a lie the Writer keeps inventing for old (2016) pool
    footage. The generator prompts + canon now forbid it, but Giri rubber-stamped it as
    a cute memory-lane hook, so we cap it in code. Scoped to real_footage (the lane PD
    flagged); high-precision multiword water phrases only, so the canon-correct
    progression wording ('처음엔 서툴렀는데 이젠 완벽') is never falsely failed."""
    if not concept:
        return
    if (concept.get("render_style") or "") != "real_footage":
        return
    cuts = concept.get("cuts") or []
    blob = []
    for c in cuts:
        caps = c.get("captions") or []
        if isinstance(caps, list):
            for sc in caps:
                if isinstance(sc, dict):
                    blob.append(str(sc.get("ko", "")))
                    blob.append(str(sc.get("en", "")))
                else:
                    blob.append(str(sc))
        for k in ("ko", "en", "caption"):
            if c.get(k):
                blob.append(str(c[k]))
    for k in ("title", "narrative_oneliner"):
        if concept.get(k):
            blob.append(str(concept[k]))
    text = " ".join(blob).lower()
    hits = sorted({p for p in _FALSE_FIRST_WATER_PATTERNS if p.lower() in text})
    if not hits:
        return
    note = (f"랴니 '첫 수영/첫 물' 거짓 프레이밍(결정론적 게이트): {', '.join(hits)} — 랴니는 "
            f"평생 물 매니아·펠프스급 수영선수라 '첫 수영'은 사실이 아니다(옛 2016 클립도 마찬가지). "
            f"'처음엔 서툴렀는데 이젠 완벽 적응 / 물에서 안 나오려 함' 진행형으로 다시 써라.")
    prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
    try:
        report["점수"] = min(int(report.get("점수", 10)), 5)
    except Exception:
        report["점수"] = 5
    if report.get("판정", "") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    report["_false_first_water_override"] = note
    log.info("false-first-water gate FIRED: %s → 판정=%s 점수=%s", hits,
             report.get("판정"), report.get("점수"))


# Water FEAT/identity a caption can SELL (concrete in-water action or '물개/물사랑' persona). High
# precision — a cut claiming one of these must actually SHOW water. Excludes the mere location word
# "물가" alone? No: "물가라면 뭐든 내 거" IS selling water-territory ownership on the footage, so it
# counts — but "물가" as a bare place mention in a non-water caption is rare and low-harm. EN lower.
_WATER_FEAT_CLAIMS = (
    "수영", "헤엄", "풍덩", "물놀이", "물장구", "입수", "물개", "물 사랑", "물사랑", "물가라면",
    "물만 보면", "물속", "물에 뛰", "물에 풍덩", "다이빙", "첨벙", "워터밤",
    "swim", "splash", "dive", "paddl",
)


def _water_claim_coherence_gate(concept: dict | None, report: dict) -> None:
    """Deterministic WATER title/caption-coherence cap (PD 2026-12-07, generalizes the ocean gate).

    Root: mSxzNYavfGU shipped titled '강변에 풍덩! 물 사랑…🌊' but OPENED on a dry 2018-12 winter
    leaf-walk (cut1) and a sand/branch clip (cut3) — their scene_description plainly shows NO water,
    yet they were admitted to a water episode on LOCATION grounding (geo=강변/inland_water) and papered
    over with water captions ('물가라면 뭐든 랴니 거예요'). The ocean gate only caught the narrow
    바다-vs-inland lie; this is its water-general twin. Water-presence is decided by the FOOTAGE
    (concept_brainstorm.clip_water_signal: scene authority + geo(ocean-only)/activity majority vote —
    NEVER geo_water=inland_water asserting water). cut2's '강물…물에 잠겨' is clear-water, so a real
    water hook is never mis-flagged.

    Fires, for a WATER-THEMED episode only, on either (a) the HOOK (cut 1) showing no water — the
    title sells water but the opening delivers leaves (훅 묻힘) — or (b) a cut whose own caption SELLS
    a concrete water feat/persona over dry footage. Cap ≤5, 수정 필요. RF-scoped. GIRI_WATER_CLAIM_GATE=0
    reverts."""
    if not concept or (concept.get("render_style") or "") != "real_footage":
        return
    if os.getenv("GIRI_WATER_CLAIM_GATE", "1") == "0":
        return
    cuts = concept.get("cuts") or []
    if not cuts:
        return
    try:
        from agents.concept_brainstorm import clip_water_signal, theme_clusters
    except Exception:
        return

    def _cut_text(c: dict) -> str:
        blob = []
        caps = c.get("captions") or []
        if isinstance(caps, list):
            for sc in caps:
                if isinstance(sc, dict):
                    blob.append(str(sc.get("ko", "")))
                    blob.append(str(sc.get("en", "")))
                else:
                    blob.append(str(sc))
        for k in ("ko", "en", "caption"):
            if c.get(k):
                blob.append(str(c[k]))
        return " ".join(blob)

    try:
        con = sqlite3.connect(str(ROOT / "data" / "agent.db"))
    except Exception as e:
        log.warning("water-claim gate DB open failed: %s", e)
        return
    try:
        verdicts = []  # per-cut: "water"|"dry"
        for c in cuts:
            aid = c.get("asset_id") or c.get("secondary_asset_id")
            verdicts.append(clip_water_signal(con, aid).get("verdict") if aid else "dry")
    except Exception as e:
        log.warning("water-claim gate classify failed: %s", e)
        con.close()
        return
    finally:
        try:
            con.close()
        except Exception:
            pass

    # Does the TITLE sell water? That is the promise cut1 must keep. (footage-water alone does NOT
    # make it a "water episode" — a 산책 montage with 2 incidental water cuts shouldn't force a dry
    # hook to be a defect; only a water TITLE makes a dry opening a betrayed promise.)
    title_blob = " ".join(str(concept.get(k, "")) for k in ("title", "narrative_oneliner", "theme"))
    title_water = "water" in theme_clusters(title_blob)

    hits: list[str] = []
    bad_cuts: list[dict] = []

    # (a) HOOK shows no water while the TITLE sold water — the opening betrays the title's promise.
    if title_water and verdicts and verdicts[0] == "dry":
        c0 = cuts[0]
        label = c0.get("beat") or c0.get("tag") or "cut1"
        hits.append(f"훅({label}) 물 없음")
        bad_cuts.append({
            "cut_number": 1,
            "caption_text": _cut_text(c0).strip()[:120],
            "what_clip_actually_shows": "건조한 footage(scene_description상 물 없음) — 물 테마 훅인데 물이 안 나옴",
            "severity": "critical",
        })

    # (b) A cut whose caption SELLS a concrete water feat/persona over dry footage.
    for i, c in enumerate(cuts, 1):
        if verdicts[i - 1] != "dry":
            continue
        low = _cut_text(c).lower()
        claimed = sorted({t for t in _WATER_FEAT_CLAIMS if (t.lower() if t.isascii() else t) in low})
        if claimed:
            label = c.get("beat") or c.get("tag") or f"cut{i}"
            hits.append(f"{label}:{'/'.join(claimed)}(물 없는 컷)")
            if i != 1 or verdicts[0] != "dry":  # cut1 already logged by (a) if dry
                bad_cuts.append({
                    "cut_number": i,
                    "caption_text": _cut_text(c).strip()[:120],
                    "what_clip_actually_shows": "건조한 footage인데 캡션이 물 묘기/물 사랑 주장",
                    "severity": "critical",
                })

    if not hits:
        return

    note = (f"물 테마 불일치 — 제목/캡션은 물(수영·풍덩·물사랑)을 파는데 해당 컷 footage엔 물이 없다"
            f"(결정론 게이트): {', '.join(hits)}. 물이 실제로 보이는 컷으로 훅을 열거나, 물 없는 컷은 "
            f"물 캡션을 빼고 그 순간(산책·탐색)을 정직하게 써라. (geo 강변≠화면에 물)")
    prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
    try:
        report["점수"] = min(int(report.get("점수", 10)), 5)
    except Exception:
        report["점수"] = 5
    if report.get("판정", "") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    report["_water_claim_override"] = note
    if bad_cuts:
        ms = report.get("caption_vs_clip_mismatches")
        if not isinstance(ms, list):
            ms = []
        ms.extend(bad_cuts)
        report["caption_vs_clip_mismatches"] = ms
    log.info("water-claim coherence gate FIRED: %s → 판정=%s 점수=%s", hits,
             report.get("판정"), report.get("점수"))


# Ocean-claim tokens (high precision). EN matched against a lowercased blob.
_GEO_OCEAN_TOKENS = (
    "바닷가", "바닷물", "바다", "해변", "해안", "모래사장", "백사장", "파도",
    "beach", "ocean", "seaside", "seashore",
)


def _geo_ocean_claim_gate(concept: dict | None, report: dict) -> None:
    """Deterministic LOCATION-LIE cap: RF caption/title must not claim OCEAN on footage the
    GPS map says is NOT ocean (PD 2026-11-25).

    An RF short shipped titled '겁 없는 꼬마 랴니, 첫 바닷가 수영 도전' with '바다를 처음 만났습니다'
    over INLAND-STREAM clips (양양/용인 신갈천/문경) — the frame-VLM hallucinated '바닷가' from
    water pixels and Giri rubber-stamped it. We now have authoritative GPS grounding: assets.geo_water
    ∈ {'ocean','inland_water','none'} (NULL = no GPS), derived from Apple offline reverse-geocode;
    'ocean' is set ONLY near a real coastline. So a caption/title claiming ocean on a cut whose asset
    is positively mapped as 'none'/'inland_water' is a deterministic location lie → cap ≤5, 수정 필요.

    CRITICAL false-positive guard: NEVER fire on geo_water IS NULL (no GPS = UNKNOWN, not
    'not ocean'). Only POSITIVE map evidence (none/inland_water) fires. RF-scoped; high-precision
    ocean tokens only. GIRI_GEO_OCEAN_GATE=0 reverts."""
    if not concept:
        return
    if (concept.get("render_style") or "") != "real_footage":
        return
    if os.getenv("GIRI_GEO_OCEAN_GATE", "1") == "0":
        return
    cuts = concept.get("cuts") or []

    # Batched DB lookup: positive map evidence only (NULL stays unknown → never fires).
    aids = []
    for c in cuts:
        aid = c.get("asset_id") or c.get("secondary_asset_id")
        if aid:
            aids.append(aid)
    if not aids:
        return
    geo: dict[str, str | None] = {}
    try:
        con = sqlite3.connect(str(ROOT / "data" / "agent.db"))
        try:
            qs = ",".join("?" * len(aids))
            for aid, gw in con.execute(
                    f"SELECT asset_id, geo_water FROM assets WHERE asset_id IN ({qs})", aids):
                geo[aid] = gw
        finally:
            con.close()
    except sqlite3.OperationalError:
        # geo_water column missing on an old DB — can't ground, stay silent.
        return
    except Exception as e:
        log.warning("geo-ocean gate DB read failed: %s", e)
        return

    def _cut_text(c: dict) -> str:
        blob = []
        caps = c.get("captions") or []
        if isinstance(caps, list):
            for sc in caps:
                if isinstance(sc, dict):
                    blob.append(str(sc.get("ko", "")))
                    blob.append(str(sc.get("en", "")))
                else:
                    blob.append(str(sc))
        for k in ("ko", "en", "caption"):
            if c.get(k):
                blob.append(str(c[k]))
        return " ".join(blob)

    def _ocean_hits(text: str) -> list[str]:
        low = text.lower()
        return [t for t in _GEO_OCEAN_TOKENS if (t.lower() if t.isascii() else t) in low]

    hits: list[str] = []          # offending (label, token) summaries
    bad_cuts: list[dict] = []     # for caption_vs_clip_mismatches

    # PER-CUT: a cut whose OWN caption claims ocean but whose OWN asset is mapped none/inland_water.
    for i, c in enumerate(cuts, 1):
        aid = c.get("asset_id") or c.get("secondary_asset_id")
        gw = geo.get(aid) if aid else None
        if gw not in ("none", "inland_water"):
            continue  # ocean or NULL/unknown → not a positive lie on this cut
        toks = _ocean_hits(_cut_text(c))
        if toks:
            label = c.get("beat") or c.get("tag") or f"cut{i}"
            hits.append(f"{label}:{'/'.join(sorted(set(toks)))}(geo={gw})")
            bad_cuts.append({
                "cut_number": i,
                "caption_text": _cut_text(c).strip()[:120],
                "what_clip_actually_shows": f"GPS map says geo_water={gw} (NOT ocean) — "
                                            f"inland/stream, no coastline",
                "severity": "critical",
            })

    # TITLE / narrative_oneliner ocean claim: fire ONLY when we POSITIVELY know the used locations
    # (≥1 non-NULL geo_water) and NONE of them is ocean. NULL-only sets stay unknown → no fire.
    title_blob = " ".join(str(concept.get(k, "")) for k in ("title", "narrative_oneliner"))
    title_toks = _ocean_hits(title_blob)
    if title_toks:
        vals = [geo.get(a) for a in aids]
        any_ocean = any(v == "ocean" for v in vals)
        any_known = any(v is not None for v in vals)
        if any_known and not any_ocean:
            hits.append(f"title:{'/'.join(sorted(set(title_toks)))}(used geo={sorted({v for v in vals if v})})")

    if not hits:
        return

    geo_known = sorted({v for v in geo.values() if v})
    note = (f"장소 날조 — 맵은 바다 아님인데 캡션/제목이 바다·해변 주장(결정론 게이트): {', '.join(hits)} "
            f"— 실제 geo_water={geo_known}. 실지명(개울·개천·강·호수)·물가로 다시 써라.")
    prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
    try:
        report["점수"] = min(int(report.get("점수", 10)), 5)
    except Exception:
        report["점수"] = 5
    if report.get("판정", "") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    report["_geo_ocean_override"] = note
    if bad_cuts:
        ms = report.get("caption_vs_clip_mismatches")
        if not isinstance(ms, list):
            ms = []
        ms.extend(bad_cuts)
        report["caption_vs_clip_mismatches"] = ms
    log.info("geo-ocean-claim gate FIRED: %s → 판정=%s 점수=%s", hits,
             report.get("판정"), report.get("점수"))


def _milestone_first_gate(concept: dict | None, report: dict) -> None:
    """Deterministic '첫' (first-ever) verification cap (PD 2026-12-01). "첫/처음/최초 <경험>"
    is a fact claim we almost never can verify by eye, so it used to be an unverifiable
    superlative the prompt weakly discouraged (and it leaked — e.g. '레오 첫 낙엽 냄새'). We now
    GROUND it: agents/milestones keeps the earliest clip per (pet, experience) WE have on record
    (OUR record is the truth). A '첫 <exp>' claim is legitimate ONLY when a milestone exists for
    that pet+experience AND this episode uses that milestone clip; otherwise it's an over-claim →
    cap ≤6, 수정 필요 ('첫' 빼고 시기/행동으로). Weather '첫눈' and canon firsts (합류/입양 첫날)
    are exempt (verifiable independently). RF-scoped. GIRI_MILESTONE_FIRST_GATE=0 reverts."""
    if not concept or (concept.get("render_style") or "") != "real_footage":
        return
    if os.getenv("GIRI_MILESTONE_FIRST_GATE", "1") == "0":
        return
    cuts = concept.get("cuts") or []
    title = str(concept.get("title") or "")

    def _cut_text(c: dict) -> str:
        blob = [title]
        for sc in (c.get("captions") or []):
            if isinstance(sc, dict):
                blob.append(str(sc.get("ko", "")) + " " + str(sc.get("en", "")))
            else:
                blob.append(str(sc))
        for k in ("ko", "en", "caption"):
            if c.get(k):
                blob.append(str(c[k]))
        return " ".join(blob)

    full_blob = title + " " + " ".join(_cut_text(c) for c in cuts)
    try:
        from agents import milestones as _M
        claims = _M.first_claims(full_blob)
    except Exception:
        return
    if not claims:
        return
    aids = [c.get("asset_id") or c.get("secondary_asset_id") for c in cuts
            if (c.get("asset_id") or c.get("secondary_asset_id"))]
    # which pet(s) does the episode name? (fall back to subjects, then both)
    pets = []
    low = full_blob.lower()
    if "레오" in full_blob or "leo" in low:
        pets.append("leo")
    if "랴니" in full_blob or "ryani" in low or "라니" in full_blob:
        pets.append("ryani")
    if not pets:
        pets = [s for s in (concept.get("subjects") or []) if s in ("leo", "ryani")] or ["leo", "ryani"]
    try:
        con = sqlite3.connect(str(ROOT / "data" / "agent.db"))
        try:
            ungrounded = [exp for exp in claims
                          if not any(_M.claim_is_grounded(con, p, exp, aids) for p in pets)]
        finally:
            con.close()
    except Exception as e:
        log.warning("milestone-first gate DB read failed: %s", e)
        return
    if not ungrounded:
        return
    labels = "/".join(_M.TAXONOMY.get(e, {}).get("ko", e) for e in ungrounded)
    try:
        report["점수"] = min(int(report.get("점수", 10) or 10), 6)
    except Exception:
        report["점수"] = 6
    if report.get("판정", "") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    note = (f"검증 안 된 '첫' 주장(첫 {labels}) — 우리 기록상 최초가 아니거나 이 회차가 그 "
            f"마일스톤 클립을 안 쓴다. '첫' 빼고 시기/행동으로 바꿔라(모르면 처음이라 단정 금지).")
    _prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not _prev or "없" in _prev[:6]) else f"{note} / {_prev}"
    report["_milestone_first_override"] = note
    log.info("milestone-first gate FIRED: ungrounded 첫 %s → 판정=%s 점수=%s",
             labels, report.get("판정"), report.get("점수"))


def _pd_groundtruth_block(concept: dict | None) -> str:
    """PD per-clip ground-truth → Giri (PD 2026-06-23).

    PD repeatedly tells us what a clip ACTUALLY is — "the friend in this one is
    삐용이", "this is the day we changed Ryani's car seat", "Leo is throwing a
    tantrum to follow mom out". That context is the authoritative truth the
    captions must honor, but Giri only ever saw the VLM's guess + the storyboard,
    so it couldn't catch a caption that contradicts what PD said. This pulls each
    cut's asset `pd_notes` (the PD-authoritative override, the [PD]-prefixed
    ground truth) and hands it to the reviewer so caption-truthfulness is judged
    against PD's stated content, not just the VLM. Empty when no cut has a PD note."""
    if not concept:
        return ""
    cuts = concept.get("cuts") or []
    pairs = []  # (label, asset_id) in cut order
    for i, c in enumerate(cuts, 1):
        aid = c.get("asset_id") or c.get("secondary_asset_id")
        if aid:
            pairs.append((c.get("beat") or c.get("tag") or f"cut{i}", aid))
    if not pairs:
        return ""
    aids = [a for _, a in pairs]
    notes = {}
    try:
        con = sqlite3.connect(str(ROOT / "data" / "agent.db"))
        try:
            qs = ",".join("?" * len(aids))
            for aid, pdn in con.execute(
                    f"SELECT asset_id, pd_notes FROM assets WHERE asset_id IN ({qs})", aids):
                _clean = canon.clean_pd_notes(pdn)   # strip appended '[맥락]' Q&A noise
                if _clean:
                    notes[aid] = _clean
        finally:
            con.close()
    except Exception as e:
        log.warning("pd ground-truth read failed: %s", e)
        return ""
    if not notes:
        return ""
    lines = ["\n## PD ground-truth per clip (AUTHORITATIVE — PD told us what this clip "
             "actually is; it OVERRIDES the VLM tags and your own visual guess):"]
    for label, aid in pairs:
        if aid in notes:
            lines.append(f"  - {label}: {notes[aid]}")
    lines.append(
        "→ The captions MUST be consistent with these PD-stated facts (the named "
        "friend/person, the real event, what the pet is actually doing). A caption that "
        "contradicts, renames, or ignores PD's stated content for a clip is a CHECK 0 "
        "truthfulness failure — record it in 가장_큰_문제 and cap 점수 ≤5.")
    return "\n".join(lines)


# Off-brand GRANDIOSE / pompous caption register (PD 2026-07-05): the channel voice is
# 발랄·잔잔한 관찰, so epic/majestic diction ("웅장", "장엄", "서사시", "전설의") over everyday pet
# footage reads as pompous and out of place ("뭐가 웅장해? 그냥 자는 내용이잖아"). It's a REGISTER
# problem like the 도사체(preachy) gate — not about motion — so we catch the diction itself.
# Playful energy/locomotion ("우다다 출동", "탐험 시작") is fine and deliberately NOT here. RF-scoped
# (an AV fantasy concept may legitimately be grand). High-confidence words only. Cap ≤6, 수정 필요.
_GRANDIOSE_WORDS = (
    "웅장", "장엄", "웅대", "장대", "위대한", "대서사", "서사시", "대서사시", "전설의",
    "영웅적", "장중한", "숭고", "에픽", "epic", "장엄한", "웅장한",
)


def _caption_grandiose_gate(concept: "dict | None", report: dict) -> None:
    """RF-scoped deterministic register gate: grandiose/pompous caption diction ("웅장" 류) that
    clashes with the channel's casual 발랄 voice on everyday footage. Cap ≤6, verdict 수정 필요."""
    if not concept or (concept.get("render_style") or "") != "real_footage":
        return
    blob = []
    for c in concept.get("cuts") or []:
        caps = c.get("captions") or []
        if isinstance(caps, list):
            for sc in caps:
                blob.append(str(sc.get("ko", "")) if isinstance(sc, dict) else str(sc))
        for k in ("ko", "en", "caption"):
            if c.get(k):
                blob.append(str(c[k]))
    text = " ".join(blob)
    hits = sorted({w for w in _GRANDIOSE_WORDS if w in text})
    if not hits:
        return
    note = (f"과장·거들먹 어체(결정론): {', '.join(hits)} — 웅장·서사시 같은 register는 채널 보이스"
            f"(발랄·잔잔한 일상 관찰)에 안 맞고 화면(평범한 일상)과도 겉돈다. 담백·발랄하게 다시 써라 "
            f"(예: '웅장한 낮잠'→'세상 편한 낮잠').")
    prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
    try:
        report["점수"] = min(int(report.get("점수", 10)), 6)
    except Exception:
        report["점수"] = 6
    if report.get("판정", "") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    report["_grandiose_gate_override"] = note
    log.info("grandiose caption gate FIRED: %s → 판정=%s 점수=%s", hits,
             report.get("판정"), report.get("점수"))


def _clip_reuse_gate(concept: "dict | None", report: dict) -> None:
    """Deterministic freshness gate (PD 2026-07-07): this episode reuses a clip that is
    ALREADY LIVE in a recently-published episode (last 7d). The 7/7 root — a re-render
    grabbed a clip from that day's public video because the clip-cooldown was inert. The
    generator now seeds that cooldown, but Giri is the guarantee: same footage live in two
    concurrent episodes = viewers see the identical clip twice. Cap ≤5, verdict 수정 필요.
    The episode under review isn't published yet, so no self-match.

    REAL_FOOTAGE ONLY (PD 2026-07-09): the "same footage on screen twice" premise holds
    only when asset_id IS the on-screen clip. For ai_vtuber, asset_id is a POSE/GENERATION
    reference — the same good reference photo is legitimately reused across episodes and each
    render is a fresh Seedance still, so no viewer-facing duplication. Firing here was a
    category error that killed whole AV batches (giri_fail after Seedance spend). Mixed-media
    AV real-clip cuts are covered by the generator's clip-cooldown seed, not this gate."""
    if not concept:
        return
    if (concept.get("render_style") or "") != "real_footage":
        return
    mine = {c.get("asset_id") or c.get("secondary_asset_id") for c in (concept.get("cuts") or [])}
    mine = {a for a in mine if a}
    if not mine:
        return
    try:
        # Shared kill-set: the SELECTION stage hard-excludes this exact set as a non-relaxable
        # floor (producer._live_published_rf_assets), so the two can't drift — the drift (soft
        # cooldown relaxing back in a clip this gate then kills) WAS the #1 RF reject cause.
        from agents.producer import _live_published_rf_assets
        con = sqlite3.connect(str(ROOT / "data" / "agent.db"))
        try:
            # (B) PD 2026-11-12: segment-aware — a clip reused at a NON-overlapping window is NOT a
            # dup. Flips on the SAME flag as the selection rescue so the two never drift (the drift
            # IS the #1 RF-reject bug). OFF → whole-clip asset_id match (unchanged).
            if os.getenv("RF_SEGMENT_RESCUE", "1") == "1":
                from agents.producer import _live_published_rf_segments
                # PD 2026-12-05 (lockstep with selection): reuse-exclusion is SEGMENT-ONLY within
                # RF_SEGMENT_COOLDOWN_DAYS (default 3) — "3일 동안 그 동영상 내 사용된 트림만". Flag
                # ONLY a cut whose trim OVERLAPS (≥1s) a window the SAME clip used in a still-live
                # episode inside that window. No whole-clip/recent whole-block, no outing. SAME
                # window + source as the selection floor so the two can't drift (the drift IS the bug).
                _seg_days = int(os.getenv("RF_SEGMENT_COOLDOWN_DAYS",
                                          os.getenv("RF_SEGMENT_RESCUE_MIN_AGE_DAYS", "3")))
                _live_seg = _live_published_rf_segments(con, days=_seg_days)
                dup = []
                for _c in ((concept or {}).get("cuts") or []):
                    _aid = _c.get("asset_id")
                    _wins = _live_seg.get(_aid)
                    if not _aid or not _wins:
                        continue
                    try:
                        _st = float(_c.get("trim_start") or 0)
                        _d = float(_c.get("duration_seconds") or _c.get("trim_dur") or 0)
                    except (TypeError, ValueError):
                        continue
                    if _d > 0 and any(min(_st + _d, _e) - max(_st, _s) >= 1.0 for (_s, _e) in _wins):
                        dup.append(_aid)
                dup = sorted(set(dup))
            else:
                live = _live_published_rf_assets(con)
                dup = sorted(mine & live)
        finally:
            con.close()
    except Exception as e:
        log.warning("clip-reuse gate skipped: %s", e)
        return
    if not dup:
        return
    note = (f"클립 재사용(결정론): 이 편이 최근 7일 내 공개된 다른 에피소드가 이미 쓴 클립을 다시 썼다 "
            f"({', '.join(d[:28] for d in dup[:3])}) — 같은 footage가 동시에 여러 편에 살아 있으면 "
            f"시청자가 같은 영상을 두 번 본다. 아직 안 쓴 다른 클립으로 교체하라.")
    prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
    try:
        report["점수"] = min(int(report.get("점수", 10)), 5)
    except Exception:
        report["점수"] = 5
    if report.get("판정", "") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    report["_clip_reuse_gate_override"] = note
    log.info("clip-reuse gate FIRED: %s → 판정=%s 점수=%s", dup[:3],
             report.get("판정"), report.get("점수"))


def _outing_reuse_gate(concept: "dict | None", report: dict) -> None:
    """DETERMINISTIC (PD 2026-11-12, giri-update). _clip_reuse_gate matches EXACT asset_ids, so it
    MISSED the 2026-11-13 duplicate-nap: two neighboring episodes drew DIFFERENT files
    (med_2026_11_10_101154 vs _101431) from the SAME 11-10 nap session — a viewer sees the same
    event twice. Lockstep with the producer's now outing-aware dedup (69793c1/34878b0): flag when
    this episode reuses a capture-DAY (outing) that a NEIGHBORING scheduled/recent RF episode also
    uses via a DIFFERENT clip. The LLM can't see outings from frames → compute it and cap. RF-only,
    cap ≤5 (=수정 필요).

    PD 2026-12-05: DEFAULT OFF, lockstep with the selection-side outing dedup (RF_OUTING_DEDUP now
    off). The reuse policy is "3일 동안 그 동영상 내 사용된 트림만 제외" — a DIFFERENT clip of the same
    outing is no longer a reuse violation. Set GIRI_OUTING_GATE=1 to restore (re-flags same-event
    different-clip across adjacent episodes, e.g. the 11-13 duplicate-nap)."""
    import os as _os
    import re as _re
    import json as _json
    if _os.getenv("GIRI_OUTING_GATE", "0") != "1" or not concept:
        return
    if (concept.get("render_style") or concept.get("style") or "real_footage") != "real_footage":
        return
    _dayre = _re.compile(r"^med_(\d{4}_\d{2}_\d{2})_")

    def _days(cuts):
        d = {}
        for c in (cuts or []):
            aid = c.get("asset_id") if isinstance(c, dict) else None
            m = _dayre.match(aid or "")
            if aid and m:
                d.setdefault(m.group(1), set()).add(aid)
        return d

    mine = _days(concept.get("cuts"))
    if not mine:
        return
    my_vid = concept.get("youtube_video_id")
    neighbor: dict = {}
    try:
        con = sqlite3.connect(str(ROOT / "data" / "agent.db"))
        try:
            # neighboring RF episodes a viewer sees close together: scheduled/published within ±4
            # days of now (adjacent slots). Memory-lane far apart is fine; adjacent is the dup.
            rows = con.execute(
                "SELECT youtube_video_id, payload_json FROM cards WHERE render_style='real_footage' "
                "AND youtube_video_id IS NOT NULL AND state!='archived' "
                "AND youtube_publish_at >= strftime('%Y-%m-%dT%H:%M:%SZ','now','-4 days') "
                "AND youtube_publish_at <= strftime('%Y-%m-%dT%H:%M:%SZ','now','+4 days')").fetchall()
        finally:
            con.close()
        for vid, pj in rows:
            if my_vid and vid == my_vid:
                continue
            for day, aids in _days((_json.loads(pj or "{}").get("cuts") or [])).items():
                neighbor.setdefault(day, set()).update(aids)
    except Exception as e:  # noqa: BLE001
        log.warning("outing-reuse gate skipped: %s", e)
        return
    # a DIFFERENT clip of a shared outing (same clip would already be caught by _clip_reuse_gate)
    dup_days = sorted(d for d, my_aids in mine.items()
                      if neighbor.get(d) and (my_aids - neighbor[d]))
    if not dup_days:
        return
    note = (f"나들이 재사용(결정론): 이 편이 이웃 예약편과 같은 나들이(촬영일 {', '.join(dup_days[:2])})의 "
            f"다른 클립을 썼다 — 같은 사건을 시청자가 연달아 두 번 본다. 겹치지 않는 다른 날 소재로 교체하라.")
    prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
    try:
        report["점수"] = min(int(report.get("점수", 10)), 5)
    except Exception:
        report["점수"] = 5
    if report.get("판정", "") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    report["_outing_reuse_gate_override"] = note
    log.info("outing-reuse gate FIRED: days=%s → 판정=%s 점수=%s", dup_days[:2],
             report.get("판정"), report.get("점수"))


def _caption_scene_sets(concept: "dict | None") -> list:
    """(label, scenes) for each RF cut — ground truth is the captions.json actually BURNED
    (workdir), not the card payload, which can be stale/overwritten (e.g. a concurrent
    recaption). Falls back to concept.cuts[].captions. Handles both {scenes:[...]} and a
    flat scene list."""
    out = []
    caps = None
    try:
        from agents.caption_salvage import _find_work_dir
        cid = (concept or {}).get("card_id") or ""
        wd = _find_work_dir(cid) if cid else None
        if wd and (wd / "captions.json").exists():
            caps = json.loads((wd / "captions.json").read_text(encoding="utf-8"))
    except Exception as e:
        log.warning("caption-hold gate: workdir captions read failed: %s", e)
    if isinstance(caps, dict):
        for k, v in caps.items():
            if k.startswith("_"):
                continue
            sc = v.get("scenes") if isinstance(v, dict) else (v if isinstance(v, list) else None)
            if sc:
                out.append((k, sc))
    if not out:
        for i, c in enumerate((concept or {}).get("cuts") or []):
            cap = c.get("captions")
            sc = None
            if isinstance(cap, list):
                sc = cap
            elif isinstance(cap, dict):
                sc = cap.get("scenes") or (cap.get("ko") if isinstance(cap.get("ko"), list) else None)
            if sc:
                out.append((c.get("tag") or c.get("beat") or f"cut{i+1}", sc))
    return out


def _caption_hold_gate(concept: "dict | None", report: dict) -> None:
    """Deterministic '캡션이 안 바뀜' (PD 2026-07-10). RF captions carry the story, so a single
    line held for a long stretch reads as static. The 7/8 rule for this was FRAME-JUDGED (VLM
    prompt) and got rubber-stamped two days later — Giri praised a 20.9s nap under ONE caption.
    So compute it from the burned captions.json instead: any single scene held ≥
    RF_CAPTION_MAX_HOLD_S seconds → cap ≤6, 수정 필요. RF only. (The generator should beat-split
    the clip's action arc; a static clip that can't be split shouldn't be a full episode.)"""
    if not concept or (concept.get("render_style") or "") != "real_footage":
        return
    hold_max = float(os.getenv("RF_CAPTION_MAX_HOLD_S", "8.0"))
    worst, worst_label = 0.0, ""
    for label, sc in _caption_scene_sets(concept):
        for s in sc:
            try:
                d = float(s.get("end", 0)) - float(s.get("start", 0))
            except Exception:
                continue
            if d > worst:
                worst, worst_label = d, label
    if worst < hold_max:
        return
    note = (f"캡션이 안 바뀜(결정론): {worst_label} 컷에서 캡션 한 줄이 {worst:.0f}초 동안 그대로 유지된다 "
            f"(≥{hold_max:.0f}s). RF는 캡션이 이야기를 끌어가므로 클립의 동작 순간마다 바뀌어야 한다 — 한 줄로 "
            f"긴 클립을 버티면 정적으로 읽힌다. 동작 arc를 순간별 beat로 쪼개 캡션을 여러 번 바꿔라.")
    prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
    try:
        report["점수"] = min(int(report.get("점수", 10)), 6)
    except Exception:
        report["점수"] = 6
    if report.get("판정", "") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    report["_caption_hold_gate_override"] = note
    log.info("caption-hold gate FIRED: %s held %.1fs → 점수=%s", worst_label, worst,
             report.get("점수"))


def _subject_location_grounding_gate(concept: "dict | None", report: dict) -> None:
    """Deterministic subject-erasure + wrong-location cap (PD 2026-09-20). Two RF failures Giri
    rubber-stamped: (a) a two-pet outing whose title/captions name only ONE pet, erasing the
    other who is right there (m1AFJiWzGx0 story-grammar '레오가 나무를 짚었다' dropped Ryani); (b) an
    outdoor outing (cafe terrace / park / walk) captioned '집/실내'.

    Ground truth = the authoritative grounding the render-time gate attaches to the concept
    (_grounding_union + cuts[].grounding, from the pd_notes+gpt-4o-mini multi-frame grounder),
    with a fallback to the asset subjects_csv / location_type in the DB (pd_notes-corrected for
    slack clips by the re-tag). RF-scoped — this INCLUDES grammar episodes (render_style=
    real_footage), which was the exact lane that bypassed grounding. cap ≤6, 수정 필요.
    GIRI_SUBJECT_LOCATION_GATE=0 reverts."""
    if not concept or (concept.get("render_style") or "") != "real_footage":
        return
    if os.getenv("GIRI_SUBJECT_LOCATION_GATE", "1") != "1":
        return
    subj: set = set()
    any_outdoor = False
    gu = concept.get("_grounding_union") or {}
    if gu:
        subj |= {str(s).lower() for s in (gu.get("subjects") or [])}
        any_outdoor = bool(gu.get("any_outdoor"))
    for c in (concept.get("cuts") or []):
        g = c.get("grounding") or {}
        subj |= {str(s).lower() for s in (g.get("subjects") or [])}
        if g.get("indoor_outdoor") == "outdoor" or g.get("location_type") in ("outdoor", "cafe"):
            any_outdoor = True
    # Fallback to the DB (subjects_csv now pd_notes-corrected for slack clips) when the concept
    # carries no render-time grounding (e.g. a pin/older card).
    if not gu:
        aids = [c.get("asset_id") or c.get("secondary_asset_id") for c in (concept.get("cuts") or [])]
        aids = [a for a in aids if a]
        if aids:
            try:
                con = sqlite3.connect(str(ROOT / "data" / "agent.db"))
                try:
                    qs = ",".join("?" * len(aids))
                    for scsv, ltype in con.execute(
                            f"SELECT subjects_csv, location_type FROM assets WHERE asset_id IN ({qs})",
                            aids):
                        for p in (scsv or "").lower().split(","):
                            if p.strip() in ("ryani", "leo"):
                                subj.add(p.strip())
                        if (ltype or "").lower() in ("outdoor", "cafe"):
                            any_outdoor = True
                finally:
                    con.close()
            except Exception as e:
                log.warning("subject/location gate DB fallback failed: %s", e)
    if not subj:
        return
    texts = [str(concept.get(k, "")) for k in ("title", "theme", "narrative_oneliner")]
    for _label, sc in _caption_scene_sets(concept):
        for s in sc:
            if isinstance(s, dict):
                texts.append(str(s.get("ko") or ""))
                texts.append(str(s.get("en") or ""))
    blob = " ".join(texts).lower()
    if not blob.strip():
        return
    reasons = []
    # PD 2026-11-20 (clarification — DEFAULT OFF): both-pet is a PRIORITY, NOT a requirement.
    # A solo (one-pet) episode is perfectly acceptable; both pets in frame is merely preferred.
    # So Giri must NOT reject a solo just because the directive named both pets — that reject
    # turns "solo (fine)" into "empty slot (bad)", and "fill the slot" outranks "be both-pet".
    # The both-pet PRIORITY lives entirely upstream in the producer pool floor
    # (RF_FRESH_BOTHPET_FLOOR supplies fresh both-pet + RF_BOTHPET_FLOOR surfaces it so the Writer
    # is biased toward it); there is no checker-side hard cap. GIRI_BOTHPET_GATE=1 re-arms the cap
    # (only do so if PD reclassifies both-pet from priority to requirement). The subject-erasure
    # and location/cross-cut checks below are unaffected — they catch real mismatches, not solo-ness.
    if (os.getenv("GIRI_BOTHPET_GATE", "0") == "1"
            and concept.get("_directive_wants_both")
            and not ({"ryani", "leo"} <= subj)):
        reasons.append("디렉티브 위반 — 두 펫(레오+랴니) 대조를 지시했는데 한 마리만 나오는 "
                       "솔로로 만들었다 (과거 솔로 메모리레인 drift)")
    if {"ryani", "leo"} <= subj:
        has_leo = ("레오" in blob) or ("leo" in blob)
        has_ry = ("랴니" in blob) or ("ryani" in blob) or ("라니" in blob)
        if has_leo != has_ry:  # names exactly one pet while both are in the footage
            reasons.append("주체 소거 — 둘 다 나오는데 제목·캡션이 한 마리만 부른다(다른 하나 삭제)")
    # PD 2026-11-19 (B #3): a DELIBERATE multi-location cross-cut — the both-pet contrast
    # hook (Ryani outdoor vs Leo indoor), shown as a split or alternating beats — legitimately
    # has an outdoor cut AND an indoor ('거실') cut, each caption matching its OWN cut's place.
    # The gate assumes ONE location per episode, so it reads the '거실' caption as a mislabel of
    # the outdoor footage and fires a false positive (this was the 6/10 on iaFDwAUBuys). Exempt
    # the LOCATION check (NOT the subject-erasure check) when the concept reads as an intentional
    # contrast/split. A plain single-location outdoor outing mislabeled '집' has no such signal and
    # is still caught. GIRI_CROSSCUT_EXEMPT=0 reverts.
    _crosscut = False
    if os.getenv("GIRI_CROSSCUT_EXEMPT", "1") == "1":
        _has_split = any((c.get("edit_effect") or "").startswith("split")
                         for c in (concept.get("cuts") or []))
        _contrast_signal = any(k in blob for k in
                               ("동시", "각자", "다른 세계", "vs", "대비", "반면", "한쪽", "따로", "는데"))
        _crosscut = _has_split or ({"ryani", "leo"} <= subj and _contrast_signal)
    if any_outdoor and not _crosscut:
        says_home = any(w in blob for w in ("집에서", "우리 집", "우리집", "실내", "방 안", "거실"))
        says_out = any(w in blob for w in ("밖", "실외", "야외", "카페", "공원", "산책", "테라스",
                                           "마당", "놀이터", "운동장", "경기장", "축구장", "들판",
                                           "잔디", "필드", "outdoor", "outside", "cafe", "park",
                                           "walk", "field"))
        if says_home and not says_out:
            reasons.append("장소 오표기 — 실외 나들이인데 '집/실내'로 서술")
    if not reasons:
        return
    note = ("그라운딩 위반(결정론): " + " / ".join(reasons) +
            " — 화면의 피사체·장소와 제목/캡션이 어긋난다.")
    prev = report.get("가장_큰_문제", "") or ""
    report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
    try:
        report["점수"] = min(int(report.get("점수", 10) or 10), 6)
    except Exception:
        report["점수"] = 6
    if report.get("판정", "") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드", ""):
        report["판정"] = "수정 필요"
    report["최종_결정"] = report.get("판정", "수정 필요")
    report["_subject_location_override"] = note
    log.info("subject/location gate FIRED: %s → 판정=%s 점수=%s", reasons,
             report.get("판정"), report.get("점수"))


def review(video: Path, storyboard: list[dict] | None = None,
           concept: dict | None = None) -> dict:
    """Full review: extract frames + audio check + VLM review.

    PD 2026-06-03: migrated from `google.generativeai` (deprecated, DNS
    issues) to `google.genai`. The end-to-end concept-vs-video check that
    runs after each render is now actually reachable instead of silently
    timing out on every call."""
    from google import genai as _genai
    from google.genai import types as _types
    from PIL import Image

    client = _genai.Client(api_key=os.environ["GOOGLE_API_KEY"],
                           http_options=_types.HttpOptions(
                               timeout=int(os.getenv("VLM_TIMEOUT_MS", "90000"))))
    model_name = os.getenv("VLM_MODEL", "gemini-2.5-flash")

    # Extract frames — sample per ACTUAL cut count so no cut is missed.
    n_cuts = 0
    if storyboard:
        n_cuts = len(storyboard)
    elif concept and isinstance(concept.get("cuts"), list):
        n_cuts = len(concept["cuts"])
    log.info("Extracting review frames from %s (n_cuts=%s)", video.name, n_cuts or "?")
    frames = _extract_frames(video, n_cuts=n_cuts or 4)

    # Audio check
    audio = _check_audio(video)

    # Build context
    context = "## Storyboard:\n"
    if storyboard:
        for i, cut in enumerate(storyboard):
            desc = cut.get("description", cut.get("ko", ""))
            beat = cut.get("beat", f"cut{i+1}")
            context += f"  Cut {i+1} ({beat}): {desc}\n"
    if concept:
        context += f"\n## Concept:\n{json.dumps(concept, ensure_ascii=False, indent=2)[:1000]}\n"

    # PD per-clip ground-truth (PD 2026-06-23): captions must honor what PD said
    # each clip actually is (삐용이 friend / car-seat day / Leo's tantrum …).
    context += _pd_groundtruth_block(concept)

    # PD-mirror (PD 2026-11-13): Giri judges by PD's ACCUMULATED standards, not a generic rubric.
    # The pd_taste corpus (every PD veto/correction + reason) already feeds the GENERATORS; feed the
    # SAME ground truth to the CHECKER so a defect PD has flagged before is caught, not rubber-
    # stamped (the review-learning-syncs-generators-not-checker drift). Review framing = apply PD's
    # rejections as hard standards. OFF by default (GIRI_PD_TASTE) → build→smoke→flip.
    if os.getenv("GIRI_PD_TASTE", "0") == "1":
        try:
            from agents import pd_taste as _pt
            _lane = (concept or {}).get("render_style") or (concept or {}).get("lane")
            _pc = sqlite3.connect(ROOT / "data" / "agent.db")
            _td = _pt.taste_digest(_pc, lane=_lane, for_review=True,
                                   n=int(os.getenv("GIRI_PD_TASTE_N", "40")))
            _pc.close()
            if _td:
                context += "\n\n" + _td + "\n"
        except Exception as e:
            log.warning("Giri pd_taste digest injection failed: %s", e)

    # PD-mirror P2 — PD's reasoning METHOD (skeptical, footage-match-first, root-over-surface) so
    # Giri judges PD-style even on cases not in the corpus. OFF by default (GIRI_PD_LENS).
    if os.getenv("GIRI_PD_LENS", "0") == "1":
        context += "\n\n" + PD_LENS_BLOCK + "\n"

    # Recent-episode context for the cross-day concept-dedup check (PD 2026-08-02): give the
    # reviewer the themes of episodes published/scheduled in the last few days so it can flag
    # a near-rerun. An intentional 1탄/2탄 series is exempted in the rubric (not by this list).
    try:
        _rc = sqlite3.connect(ROOT / "data" / "agent.db")
        _this_id = str((concept or {}).get("card_id") or "")
        _recent = _rc.execute(
            "SELECT date, theme FROM cards WHERE youtube_video_id IS NOT NULL "
            "AND state != 'archived' AND date >= date('now','-3 day') "
            "AND card_id != ? ORDER BY date DESC LIMIT 12", (_this_id,)).fetchall()
        _rc.close()
        if _recent:
            context += "\n## 최근 공개/예약 회차 (컨셉 중복 체크용):\n"
            for _d, _th in _recent:
                context += f"  - [{_d}] {(_th or '')[:70]}\n"
    except Exception as e:
        log.warning("recent-episode context build failed: %s", e)

    # Phase E — prop fidelity: list expected canonical objects for this set
    if concept and concept.get("set_anchor"):
        try:
            con = sqlite3.connect(ROOT / "data" / "agent.db")
            con.row_factory = sqlite3.Row
            rows = con.execute(
                "SELECT name_ko, description, category, era FROM set_objects "
                "WHERE set_anchor=? AND frequency IN ('always','often')",
                (concept["set_anchor"],),
            ).fetchall()
            if rows:
                context += "\n## Canonical objects expected at this set (prop_fidelity check):\n"
                for r in rows:
                    era = f" (era: {r['era']})" if r["era"] else ""
                    context += f"  - {r['name_ko']} [{r['category']}]{era}: {r['description'][:120]}\n"
                context += (
                    "Score `prop_fidelity` 1-10 based on whether these specific objects "
                    "appear in the frames AND match the description. Fill "
                    "`prop_fidelity_detail` with present/missing/wrong_versions lists. "
                    "AI-invented generic versions of named objects = low score.\n"
                )
        except Exception as e:
            log.warning("prop_fidelity context build failed: %s", e)

    context += f"\n## Audio:\nBGM: {'있음' if audio['has_bgm'] else '없음'}"
    if audio["mean_db"] is not None:
        context += f" ({audio['mean_db']:.0f}dB)"
    if audio["issues"]:
        context += f"\n문제: {', '.join(audio['issues'])}"

    # Build VLM request
    parts = []
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except ImportError:
        pass

    for fp in frames:
        img = Image.open(fp)
        if img.mode != "RGB":
            img = img.convert("RGB")
        max_dim = 1024
        if max(img.size) > max_dim:
            ratio = max_dim / max(img.size)
            img = img.resize((int(img.width * ratio), int(img.height * ratio)))
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=85)
        parts.append(_types.Part.from_bytes(
            data=buf.getvalue(), mime_type="image/jpeg"
        ))

    parts.append(REVIEW_PROMPT + "\n\n" + context)

    # PD 2026-07-10: the Giri gate call had NO model fallback and NO retry — a single
    # transient Gemini 404 / 5xx (or a momentarily-unresolvable model name) failed the
    # whole review and stranded an ALREADY-RENDERED (paid ~$50) episode as giri_fail
    # with an empty slot (7/9 AV 08:00+18:00). The primary model itself is fine; this
    # only guards the intermittent case. Mirror the tag_assets fallback: retry transient
    # errors per-model, then fall through to the next model (gemini-flash-latest) on a
    # 404/non-transient. VLM_FALLBACK_MODELS / VLM_MAX_RETRIES tune it.
    _fallbacks = [m.strip() for m in os.getenv(
        "VLM_FALLBACK_MODELS", "gemini-flash-latest").split(",") if m.strip()]
    _models = [model_name] + [m for m in _fallbacks if m != model_name]
    _max_retries = int(os.getenv("VLM_MAX_RETRIES", "4"))
    _cfg = _types.GenerateContentConfig(response_mime_type="application/json")
    response = None
    _last_err = None
    for _mn in _models:
        for _attempt in range(_max_retries):
            try:
                response = client.models.generate_content(
                    model=_mn, contents=parts, config=_cfg)
                break  # got a response
            except Exception as e:  # noqa: BLE001
                _last_err = e
                response = None
                _transient = any(s in str(e) for s in (
                    "429", "RESOURCE_EXHAUSTED", "503", "UNAVAILABLE", "500",
                    "INTERNAL", "deadline", "timeout", "Timeout"))
                if _transient and _attempt < _max_retries - 1:
                    time.sleep(min(2 ** _attempt + 0.5, 20))
                    continue
                break  # non-transient (e.g. 404) or exhausted → try next model
        if response is not None:
            if _mn != model_name:
                log.warning("Giri VLM fell back to %s (primary %s failed: %s)",
                            _mn, model_name, _last_err)
            break
    if response is None:
        raise _last_err or RuntimeError("Giri VLM failed on all models")
    text = (response.text or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    report = json.loads(text)

    # Merge audio into report
    report["audio"] = audio

    # Character similarity check — compare generated frames vs real Ryani/Leo photos
    # PD 2026-07-05: a real_footage episode with NO Seedance/AI cut is real clips of the
    # REAL Ryani — her markings are correct BY DEFINITION, and the pixel heuristic only
    # false-flags on real angles/lighting. Don't just skip the CAP (below) — skip the whole
    # check so it never runs, never prints "이마줄 ❌", and never sways the LLM review. Only
    # when RF actually uses Seedance (photo_i2v / interp / ref) can markings drift → check.
    _rs0 = (concept or {}).get("render_style", "")
    _has_ai_cut = any(
        (c.get("source_hint") or "").strip().lower() == "photo_i2v"
        or (c.get("seedance_mode") or "").strip().lower() in ("i2v", "interp", "ref")
        for c in (concept or {}).get("cuts", []))
    _pure_rf = _rs0 == "real_footage" and not _has_ai_cut
    try:
        char_sim = {"checks": {}} if _pure_rf else _check_character_similarity(frames, concept)
        report["character_similarity"] = char_sim
        if _pure_rf:
            report.setdefault("_marking_overrides", []).append(
                "real_footage(Seedance 미사용) — 마킹 픽셀검사 생략(실제 랴니)")

        # HARD OVERRIDE: marking checks trump VLM subjective scores
        checks = char_sim.get("checks", {})
        blaze_ok = checks.get("blaze_pass_rate", 0) > 0.5
        eyebrow_ok = checks.get("eyebrow_pass_rate", 0) > 0.5
        muzzle_ok = checks.get("muzzle_pass_rate", 0) > 0.5
        marking_pass = sum([blaze_ok, eyebrow_ok, muzzle_ok])

        # PD 2026-06-08: the marking pixel-check + hard cap is for AI-RENDERED cuts
        # (ai_vtuber, or real_footage photo_i2v where Seedance can drift Ryani's
        # blaze). On a PURE real-clip rf episode the dog IS the real Ryani — her
        # markings are correct and the heuristic just false-negatives on real
        # angles → skip the cap. BUT if the rf episode has a photo_i2v (AI) cut,
        # keep the cap so drifted markings ARE gated (PD: "퀄리티 좋을 때만 i2v 줌인").
        _rs = (concept or {}).get("render_style", "")
        _has_photo_i2v = any(
            (c.get("source_hint") or "").strip().lower() == "photo_i2v"
            for c in (concept or {}).get("cuts", []))
        is_rf = _rs == "real_footage" and not _has_photo_i2v
        dims = report.get("dimensions", {})
        if is_rf:
            report.setdefault("_marking_overrides", []).append(
                f"real_footage(순수 실제클립) — 마킹 하드캡 미적용. 픽셀신호 pass={marking_pass}/3")
        else:
            # PD 2026-06-09: the pixel marking heuristic (이마줄 밝기차 etc.) is
            # UNRELIABLE — it false-negatives on perfectly good AI renders too (it
            # measures brightness in a narrow region, can't see a thin blaze on a
            # greying senior dog / odd angle / lighting). It was forcing "수정 필요" +
            # needless re-work on EXCELLENT episodes (202307: holistic 9/10 + 즉시
            # 업로드 + a genuinely THIN correct blaze, yet capped to char=3 + reworked).
            # Markings are now enforced at RENDER time by the per-cut reference-image
            # blaze gate (_cut_character_ok); this reviewer's pixel check is therefore
            # ADVISORY ONLY — it records a note (so PD sees the signal) but does NOT
            # cap the score or force a verdict change. PD's per-episode veto + the
            # render gate are the real marking enforcement.
            llm_says_clear = bool(report.get("ryani_markings_clear", True))
            report.setdefault("_marking_overrides", []).append(
                f"마킹 픽셀신호 pass={marking_pass}/3 (blaze={'✓' if blaze_ok else '✗'} "
                f"눈썹={'✓' if eyebrow_ok else '✗'} 주둥이={'✓' if muzzle_ok else '✗'}) "
                f"— ADVISORY only (불신뢰 휴리스틱; 렌더 게이트+PD veto가 실제 게이트). "
                f"LLM markings_clear={llm_says_clear}. 점수/판정 영향 없음.")
    except Exception as e:
        log.warning("Character similarity check failed: %s", e)

    # Face-integrity gate (PD 2026-06-10): focused call catches AI face corruption
    # (melted face / mismatched eyes / floating orb) that the marking check AND the
    # holistic review both miss — markings can read 'correct' on a melted face. A
    # major defect FAILS the episode; a minor one caps the score + downgrades verdict.
    try:
        fi = _check_face_integrity(client, model_name, frames, _types)
        report["face_integrity"] = fi
        sev = (fi.get("severity") or "none").lower()
        detail = fi.get("detail", "") or ""
        # Two tiers of defect (PD 2026-07-12, after the face gate over-fired on a natural
        # belly-up sleeping pose — a soft muzzle read as "smeared" → hard-failed a clean,
        # real-home episode and wasted a $50 render):
        #  - STRUCTURAL collapse (melted/orb/blob/deformed/duplicated/mismatched-eyes) is
        #    unambiguous — it kills the episode ALONE, even if the holistic read is clean.
        #  - SOFT softness (smear/blend/distort/asymmetric/blur) is what the focused VLM
        #    over-calls on natural sleeping/belly-up poses. It kills ONLY when the MAIN
        #    holistic review did NOT independently call the episode upload-clean — i.e. two
        #    signals must agree before a borderline smear discards a paid render.
        _HARD_RE = (r"orb|blob|melt|deform|warp|fused|floating|duplicat|mismatch|"
                    r"extra[ -]?(eye|limb|leg|head|paw)")
        is_hard = bool(re.search(_HARD_RE, detail, re.IGNORECASE))
        is_soft = bool(re.search(
            r"smear|blend|distort|asymmetr|blurr|soft", detail, re.IGNORECASE))
        holistic_clean = str(report.get("판정", "")).strip() in ("업로드", "즉시 업로드")
        # A HARD defect fails the episode ALONE, overriding a clean holistic 9/10 — so it
        # must be REAL, not a flaky single-call VLM hallucination. This VLM face check is
        # non-deterministic: it intermittently reports a "floating orb/blob" (a light bokeh,
        # a lens highlight, a fantasy sparkle misread as an artifact) that FAILS a Giri-9 AV
        # and empties the slot, yet the SAME mp4 passes cleanly on re-review (the recurring
        # empty-AV-slot root). So CORROBORATE a hard defect with a second independent face
        # check before letting it alone-fail: a genuine structural collapse (melted face)
        # is persistent and both calls catch it; a flaky hallucination isn't confirmed and
        # is demoted (→ soft path, which still needs holistic disagreement to fail). This
        # preserves the "melted face can pass holistic" guard while killing the false fails.
        # AV_FACE_CORROBORATE=0 reverts to single-call alone-fail.
        if (is_hard and fi.get("face_defect")
                and os.getenv("AV_FACE_CORROBORATE", "1") == "1"):
            try:
                fi2 = _check_face_integrity(client, model_name, frames, _types)
                d2 = (fi2.get("detail") or "")
                hard2 = bool(fi2.get("face_defect") and re.search(_HARD_RE, d2, re.IGNORECASE))
                if not hard2:
                    log.info("face-integrity: hard defect NOT corroborated on 2nd check "
                             "(fi=%r fi2=%r) — demoting flaky hit", detail, d2)
                    is_hard = False
                    if not fi2.get("face_defect"):
                        fi["face_defect"] = False   # both-clean-ish → dismiss flaky orb
                        report["face_integrity"] = {**fi, "_corroboration": "cleared"}
            except Exception as _e:
                log.warning("face-integrity corroboration failed (keeping 1st): %s", _e)
        if fi.get("face_defect") and (sev in ("minor", "major") or is_hard or is_soft):
            fail = is_hard or (sev == "major" and not (is_soft and holistic_clean))
            note = (f"AI 얼굴 무결성 결함({'major' if fail else sev}): {detail}"
                    f" [frame {fi.get('worst_frame')}]")
            prev = report.get("가장_큰_문제", "") or ""
            report["가장_큰_문제"] = note if (not prev or "없" in prev[:6]) else f"{note} / {prev}"
            cap = 5 if fail else 7
            try:
                report["점수"] = min(int(report.get("점수", 10)), cap)
            except Exception:
                report["점수"] = cap
            cur = report.get("판정", "")
            if fail:
                report["판정"] = "수정 필요"   # NOT in GIRI_PASS → won't auto-publish
            elif cur in ("업로드", "즉시 업로드"):
                report["판정"] = "소폭 수정 후 업로드"
            report["최종_결정"] = report["판정"]
            report["_face_integrity_override"] = note
            log.info("face-integrity gate: %s → 판정=%s 점수=%s", note,
                     report["판정"], report["점수"])
    except Exception as e:
        log.warning("Face integrity gate failed: %s", e)

    # Ryani nape-white gate (PD 2026-08-02): her nape/spine/back are canon SOLID BLACK; a
    # white spot there is 삐용이's tuxedo bleeding over. The render gate samples few frames and
    # let a white-nape AV ship, and the holistic reviewer had no nape lens — it rubber-stamped
    # it. Focused ref-compare backstop, AV-scoped (real footage already has a black nape) →
    # cap ≤5, verdict 수정 필요 (canon violation, on the same tier as a blaze/marking drift).
    try:
        if (concept or {}).get("render_style", "") == "ai_vtuber":
            nz = _check_ryani_nape(client, model_name, frames, _types)
            report["nape_check"] = nz
            if nz.get("nape_white"):
                report["점수"] = min(int(report.get("점수", 10) or 10), 5)
                if report.get("판정") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드"):
                    report["판정"] = "수정 필요"
                report["최종_결정"] = report["판정"]
                _wf = nz.get("worst_frame")
                _note = ("랴니 목뒤 흰마킹(삐용이 마킹 번짐) — 목뒤/척추/등은 순검정이어야 함"
                         + (f" [frame {_wf}]" if _wf else ""))
                _prev = report.get("가장_큰_문제", "") or ""
                report["가장_큰_문제"] = _note if (not _prev or "없" in _prev[:6]) else f"{_note} / {_prev}"
                report["_nape_white_override"] = _note
                log.info("nape-white gate: → 판정=%s 점수=%s", report["판정"], report["점수"])
            # Ryani anatomy gate (PD 2026-09-20): she is a spayed FEMALE. Seedance hallucinates
            # male genitalia on a low-angle/airborne belly (the 물속 슈퍼히어로 랴니 cut4 defect that
            # shipped). The generator now guards it at both still + motion; this is the reviewer
            # backstop — reuses the same anatomy VLM call, AV-scoped (real footage is the real dog).
            # cap ≤5, 수정 필요 (a body-anatomy violation on the same tier as a marking defect).
            if nz.get("genitalia_visible"):
                report["점수"] = min(int(report.get("점수", 10) or 10), 5)
                if report.get("판정") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드"):
                    report["판정"] = "수정 필요"
                report["최종_결정"] = report["판정"]
                _wf = nz.get("worst_frame")
                _note = ("랴니 성기 환각 — 랴니는 암컷(중성화), 하복부는 매끈한 검정이어야 함"
                         + (f" [frame {_wf}]" if _wf else ""))
                _prev = report.get("가장_큰_문제", "") or ""
                report["가장_큰_문제"] = _note if (not _prev or "없" in _prev[:6]) else f"{_note} / {_prev}"
                report["_genitalia_override"] = _note
                log.info("anatomy gate: genitalia → 판정=%s 점수=%s", report["판정"], report["점수"])
    except Exception as e:
        log.warning("nape/anatomy gate failed: %s", e)

    # Deterministic no-story cap (PD 2026-07-12): the '무훅·무사건' rule existed but the
    # holistic reviewer kept rubber-stamping an eventless AV (a '거실이 커진다면' abstract mood
    # with disconnected observation captions shipped as content). Force the reviewer to answer
    # story_arc_present explicitly, then cap deterministically on its OWN answer — an ai_vtuber
    # episode the reviewer itself judged to have no setup→escalation→payoff arc cannot pass.
    try:
        _rs_av = (concept or {}).get("render_style", "") == "ai_vtuber"
        if _rs_av and report.get("story_arc_present") is False:
            report["점수"] = min(int(report.get("점수", 10) or 10), 5)
            if report.get("판정") in ("업로드", "즉시 업로드", "소폭 수정 후 업로드"):
                report["판정"] = "수정 필요"
            report["최종_결정"] = report["판정"]
            _why = str(report.get("story_arc_reason") or "").strip()
            _note = f"AV 무훅 — 스토리·payoff 없음(무사건 나열){': ' + _why[:80] if _why else ''}"
            _prev = report.get("가장_큰_문제", "") or ""
            report["가장_큰_문제"] = _note if (not _prev or "없" in _prev[:6]) else f"{_note} / {_prev}"
            log.info("no-story cap: AV story_arc_present=false → 판정=%s 점수=%s",
                     report["판정"], report["점수"])
    except Exception as e:
        log.warning("no-story cap failed: %s", e)

    # Deterministic era-mix gate (PD 2026-06-23): catches un-narrated time-jumps
    # the LLM can't see in a sparse frame sample. Runs LAST so its 수정 필요 verdict
    # is authoritative over a softer LLM/face verdict.
    try:
        _temporal_grounding_gate(concept, report)
    except Exception as e:
        log.warning("Temporal grounding gate failed: %s", e)

    # Deterministic 도사체 gate (PD 2026-06-27): catches unambiguous preachy/sage/
    # résumé captions ("여유란 이런 것", "7년 경력") the LLM rubber-stamps as on-brand.
    try:
        _preachy_caption_gate(concept, report)
    except Exception as e:
        log.warning("Preachy caption gate failed: %s", e)

    # Deterministic 호칭/나이 canon gate (PD 2026-07-04): catches age/relationship inversions
    # ("오빠, 나랑 놀자!" — 랴니가 막내 레오를 오빠라 부름) the LLM writes despite the caption prompt.
    try:
        _canon_honorific_gate(concept, report)
    except Exception as e:
        log.warning("Honorific canon gate failed: %s", e)

    # Coined-concept gate (both lanes): title/theme must be real, instantly-understood Korean
    # — a nonsense coinage ('관조봇') the holistic reviewer rubber-stamped as on-brand (9/10).
    try:
        _coined_concept_gate(concept, report)
    except Exception as e:
        log.warning("Coined-concept gate failed: %s", e)

    # False "first swim/water" framing about Ryani (PD 2026-06-28): she is a lifelong
    # swimmer, so a '첫 수영/인생 첫 풍덩' hook on old pool footage is a lie. RF-scoped.
    try:
        _false_first_water_gate(concept, report)
    except Exception as e:
        log.warning("False-first-water gate failed: %s", e)

    # GPS location grounding (PD 2026-11-25): the map (assets.geo_water) says NOT ocean but a
    # caption/title claims 바다/해변 — a deterministic location lie ('바닷가 수영' over inland-stream
    # footage the VLM hallucinated from water pixels). Positive map evidence only; NULL = unknown.
    try:
        _geo_ocean_claim_gate(concept, report)
    except Exception as e:
        log.warning("Geo-ocean-claim gate failed: %s", e)

    # Water title/caption coherence (PD 2026-12-07): generalizes the ocean gate to the whole water
    # theme. An episode that sells water (title 풍덩/물사랑/🌊 or ≥2 water cuts) must OPEN on water and
    # must not caption a water feat over a dry clip — the '물사랑 제목인데 첫컷 낙엽' defect (mSxzNYavfGU).
    # Water-presence is read from the footage (scene authority, geo=inland_water refute-only).
    try:
        _water_claim_coherence_gate(concept, report)
    except Exception as e:
        log.warning("Water-claim coherence gate failed: %s", e)

    # Milestone '첫' grounding (PD 2026-12-01): a "첫 <경험>" claim is verified ONLY when our
    # milestone ledger holds that pet+experience AND this episode uses that clip — else it's an
    # unverifiable over-claim (the recurring '첫 낙엽/첫 수영'). Weather 첫눈 / canon 첫날 exempt.
    try:
        _milestone_first_gate(concept, report)
    except Exception as e:
        log.warning("Milestone-first gate failed: %s", e)

    # Off-brand grandiose register (PD 2026-07-05): "웅장" 류 pompous diction over everyday
    # footage — Giri rubber-stamped it. Deterministic register gate (like 도사체), RF-scoped;
    # playful energy/locomotion ("우다다 출동") is fine and excluded.
    try:
        _caption_grandiose_gate(concept, report)
    except Exception as e:
        log.warning("Grandiose caption gate failed: %s", e)

    # Clip reused from a currently-live episode (PD 2026-07-07): the 7/7 re-render grabbed
    # a clip already public that day. Deterministic — Giri is the guarantee behind the
    # generator's clip-cooldown seed.
    try:
        _clip_reuse_gate(concept, report)
        _outing_reuse_gate(concept, report)
    except Exception as e:
        log.warning("Clip-reuse gate failed: %s", e)

    # RF caption held on one line for a long stretch = 캡션이 안 바뀜 (PD 2026-07-10). The
    # 7/8 frame-judged VLM rule rubber-stamped it; this reads the burned captions.json and
    # caps deterministically.
    try:
        _caption_hold_gate(concept, report)
    except Exception as e:
        log.warning("Caption-hold gate failed: %s", e)

    # Subject-erasure + wrong-location gate (PD 2026-09-20): RF caption/title must not erase a
    # present pet (둘 다인데 한 마리만) or mislabel an outdoor outing as '집'. Grounds on the
    # render-time authoritative grounding (or DB subjects_csv fallback). Includes grammar RF.
    try:
        _subject_location_grounding_gate(concept, report)
    except Exception as e:
        log.warning("Subject/location grounding gate failed: %s", e)

    # Deterministic title-orthography gate (비-한글 문자 혼입) — before the caption-mismatch gate so its
    # _override marker is visible to that gate's false-reject relief check.
    try:
        _title_script_gate(concept, report)
    except Exception as e:
        log.warning("Title-script gate failed: %s", e)

    # Giri self-audit gaps (PD pd_selections, 2026-12-29) — standards PD repeatedly rejected that
    # NO gate caught. All deterministic, kill-switched, and placed BEFORE the caption-mismatch gate
    # so their _override markers suppress its false-reject relief (a real defect must not be lifted).
    try:
        _rf_photo_first_gate(concept, report)        # RF video-first: photo only ≤0.5s flash, not edges
    except Exception as e:
        log.warning("Photo-first gate failed: %s", e)
    try:
        _concept_fidelity_gate(concept, report)      # designated activity must be in the clips
    except Exception as e:
        log.warning("Concept-fidelity gate failed: %s", e)
    try:
        _pd_veto_echo_gate(concept, report)          # near-dup of a PD-vetoed concept
    except Exception as e:
        log.warning("PD-veto echo gate failed: %s", e)
    try:
        _memory_lane_structure_gate(concept, report) # time anchors at the ends, action in the middle
    except Exception as e:
        log.warning("Memory-lane structure gate failed: %s", e)
    try:
        _device_repeat_gate(concept, report)         # same rhetorical device ≥2 cuts = cliché
    except Exception as e:
        log.warning("Device-repeat gate failed: %s", e)

    # Deterministic caption-mismatch handling — runs LAST so its false-reject relief can see whether
    # any OTHER deterministic gate already fired (scrub + real-mismatch cap are order-independent).
    try:
        _caption_mismatch_gate(concept, report)
    except Exception as e:
        log.warning("Caption-mismatch gate failed: %s", e)

    # Cleanup
    for f in frames:
        f.unlink(missing_ok=True)
        try:
            f.parent.rmdir()
        except OSError:
            pass

    # Giri saves its OWN judgment while it judges (PD 2026-11-13: "기리가 판단하면서 저장해야해") —
    # a distilled record (verdict, score, which standards fired, defect count), NOT a raw dump. This
    # gives the mirror an audit trail: joined with PD's vetoes it shows where Giri PASSED what PD then
    # vetoed (the concrete rubber-stamp instances the self-audit hunts). Best-effort, kill-switch.
    if os.getenv("GIRI_SAVE_JUDGMENT", "1") == "1":
        _save_giri_judgment(video, concept, report)

    return report


def _save_giri_judgment(video: "Path", concept: dict | None, report: dict) -> None:
    """Persist Giri's distilled judgment of one episode to the giri_reviews table (best-effort,
    never raises). Stores the verdict/score + the concrete standards Giri fired (the `_*_override`
    gate markers) + the defect count — Giri's judgment, not the raw review text."""
    try:
        gates = sorted(k[:-9] for k in report
                       if k.endswith("_override") and k.startswith("_"))
        rec = {
            "card_id": str((concept or {}).get("card_id") or ""),
            "video": getattr(video, "name", str(video)),
            "lane": str((concept or {}).get("render_style") or ""),
            "verdict": str(report.get("판정") or ""),
            "score": int(report.get("점수") or 0),
            "gates_fired": json.dumps(gates, ensure_ascii=False),
            "n_mismatches": len(report.get("caption_vs_clip_mismatches") or []),
        }
        con = sqlite3.connect(ROOT / "data" / "agent.db", timeout=30)
        con.execute(
            "CREATE TABLE IF NOT EXISTS giri_reviews ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, card_id TEXT, video TEXT, "
            "lane TEXT, verdict TEXT, score INTEGER, gates_fired TEXT, n_mismatches INTEGER)")
        con.execute(
            "INSERT INTO giri_reviews (created_at, card_id, video, lane, verdict, score, "
            "gates_fired, n_mismatches) VALUES (datetime('now'),?,?,?,?,?,?,?)",
            (rec["card_id"], rec["video"], rec["lane"], rec["verdict"], rec["score"],
             rec["gates_fired"], rec["n_mismatches"]))
        con.commit()
        con.close()
    except Exception as e:
        log.warning("_save_giri_judgment failed: %s", e)


def print_report(report: dict) -> None:
    """Pretty-print the review report."""
    score = report.get("점수", 0)
    verdict = report.get("판정", "?")

    verdict_emoji = {
        "업로드": "✅", "소폭 수정 후 업로드": "🔧",
        "수정 필요": "⚠️", "컨셉 재작업": "🔄", "폐기": "❌"
    }
    emoji = verdict_emoji.get(verdict, "❓")

    print(f"\n{'='*50}")
    print(f"{emoji} 판정: {verdict} ({score}/10)")
    print(f"{'='*50}\n")

    print(f"핵심: {report.get('핵심_판단', '')}\n")

    # Dimensions
    dims = report.get("dimensions", {})
    if dims:
        print("차원별 점수:")
        dim_names = {
            "opening_hook": "오프닝 훅",
            "character_clarity": "캐릭터 인식",
            "motion_quality": "모션 품질",
            "emotional_hook": "감정 전달",
            "visual_style": "비주얼 스타일",
            "pacing": "페이싱",
            "caption_quality": "캡션 품질",
            "photo_selection": "사진 선정",
            "bgm_fit": "BGM 적합성",
        }
        for key, label in dim_names.items():
            val = dims.get(key, "?")
            bar = "█" * int(val) + "░" * (10 - int(val)) if isinstance(val, (int, float)) else ""
            print(f"  {label:12} {bar} {val}/10")
        print()

    # Audio
    audio = report.get("audio", {})
    bgm_icon = "🎵" if audio.get("has_bgm") else "🔇"
    print(f"  BGM: {bgm_icon} {'있음' if audio.get('has_bgm') else '없음'}")

    # Per-cut
    for cut in report.get("per_cut", []):
        n = cut.get("cut", "?")
        match = cut.get("storyboard_match", 0)
        icon = "✓" if match >= 0.7 else "△" if match >= 0.4 else "✗"
        human = " 👤" if cut.get("has_unwanted_human") else ""
        overflow = " 📏" if cut.get("caption_overflow") else ""
        ryani = " (랴니 마킹 ✓)" if cut.get("ryani_markings_clear") else ""
        print(f"  Cut {n}: {icon} {match:.1f}{human}{overflow}{ryani}")
        if cut.get("issue"):
            print(f"    ⚠ {cut['issue']}")

    print(f"\n좋은 점:")
    for p in report.get("좋은_점", []):
        print(f"  + {p}")

    print(f"\n가장 큰 문제: {report.get('가장_큰_문제', '없음')}")
    print(f"최소 수정안: {report.get('최소_수정안', '없음')}")
    print(f"\n최종 결정: {report.get('최종_결정', '?')}")
    print()


def format_slack_report(report: dict) -> str:
    """Format review for Slack message."""
    score = report.get("점수", 0)
    verdict = report.get("판정", "?")
    emoji_map = {"업로드": ":white_check_mark:", "소폭 수정 후 업로드": ":wrench:",
                 "수정 필요": ":warning:", "컨셉 재작업": ":arrows_counterclockwise:", "폐기": ":x:"}
    emoji = emoji_map.get(verdict, ":question:")

    lines = [
        f"{emoji} *검수 결과: {verdict}* ({score}/10)",
        f"_{report.get('핵심_판단', '')}_",
        "",
    ]

    # Dimensions bar
    dims = report.get("dimensions", {})
    dim_short = {"opening_hook": "훅", "character_clarity": "캐릭터", "motion_quality": "모션",
                 "emotional_hook": "감정", "visual_style": "스타일", "caption_quality": "캡션",
                 "photo_selection": "사진선정", "bgm_fit": "BGM"}
    for key, label in dim_short.items():
        val = dims.get(key, 0)
        try:
            v = min(int(val), 10)
        except (ValueError, TypeError):
            v = 0
        lines.append(f"  {label}: {'█' * v}{'░' * (10 - v)} {val}")

    # Character marking checks
    char_sim = report.get("character_similarity", {})
    checks = char_sim.get("checks", {})
    if checks:
        blaze_r = checks.get("blaze_pass_rate", 0)
        brow_r = checks.get("eyebrow_pass_rate", 0)
        muzzle_r = checks.get("muzzle_pass_rate", 0)
        chest_r = checks.get("chest_pass_rate", 0)
        b_icon = ":white_check_mark:" if blaze_r > 0.5 else ":x:"
        e_icon = ":white_check_mark:" if brow_r > 0.5 else ":x:"
        m_icon = ":white_check_mark:" if muzzle_r > 0.5 else ":x:"
        c_icon = ":white_check_mark:" if chest_r > 0.5 else ":x:"
        lines.append(f"  랴니마킹: 이마줄{b_icon} 눈썹{e_icon} 회색주둥이{m_icon} 흰가슴{c_icon}")
        # Show raw blaze diff for debugging
        details = char_sim.get("details", [])
        if details:
            avg_blaze = sum(d.get("checks", {}).get("forehead_blaze", {}).get("diff", 0)
                           for d in details) / len(details)
            lines.append(f"    이마줄 밝기차: {avg_blaze:+.1f} (실제랴니: +14.9, 양수=줄 있음)")

    # Audio
    audio = report.get("audio", {})
    lines.append(f"  BGM: {'🎵' if audio.get('has_bgm') else '🔇 없음'}")

    if report.get("가장_큰_문제"):
        lines.append(f"\n*가장 큰 문제*: {report['가장_큰_문제']}")
    if report.get("최소_수정안"):
        lines.append(f"*최소 수정안*: {report['최소_수정안']}")
    lines.append(f"\n*최종 결정*: {report.get('최종_결정', '?')}")

    return "\n".join(lines)


# ──────────────────────────────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────────────────────────────
def main() -> int:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                        format="%(name)s %(levelname)s %(message)s")

    p = argparse.ArgumentParser(description="Review Agent (Giri v1)")
    p.add_argument("video", help="path to rendered .mp4")
    p.add_argument("--concept", default=None, help="concept JSON file")
    p.add_argument("--storyboard", default=None, help="inline: 'cut1: desc, cut2: desc'")
    p.add_argument("--json", action="store_true", help="raw JSON output")
    args = p.parse_args()

    video = Path(args.video)
    if not video.exists():
        print(f"Video not found: {video}", file=sys.stderr)
        return 2

    storyboard = None
    concept = None
    if args.concept:
        concept = json.loads(Path(args.concept).read_text(encoding="utf-8"))
        storyboard = concept.get("cuts", [])
    elif args.storyboard:
        storyboard = [{"description": s.strip()} for s in args.storyboard.split(",")]

    report = review(video, storyboard=storyboard, concept=concept)

    if args.json:
        # default=str: the report can carry numpy bools/scalars from the gates, which
        # the stock JSON encoder rejects — the production path consumes the dict directly,
        # only this debug CLI serializes it, so coerce non-native types to str.
        print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    else:
        print_report(report)

    return 0 if report.get("판정") in ("업로드", "소폭 수정 후 업로드") else 1


if __name__ == "__main__":
    sys.exit(main())
