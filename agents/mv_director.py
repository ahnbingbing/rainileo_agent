#!/usr/bin/env python3
"""Stage 4 — MV Director (per-cut cue-sheet).

Turns the chosen concept + lyrics into a tight cut list, mapping each lyric line /
onomatopoeia to a specific shot (feedback-log §4). Output drives the still board
(stage 5) and Seedance render (stage 6).

Contracts baked in (feedback-log):
  • Tight mapping — a cut per lyric beat, onomatopoeia → a VISIBLE move (§4; 쭉쭉→stretch,
    실룩실룩→hip wiggle, 뒹굴뒹굴→belly roll, 빙글→spin).
  • Subject matching — each cut's on-screen pet = that line's subject (§4, §8 검수).
  • Shot/colour variety — mix WS/MS/CU/ECU/insert, change colour cut-to-cut (§4 색 다양성).
  • Real four-legged animals, NO anthro (§8.13); NO humans in clean dance cuts (§8.14).
  • CHEST-UP / lower body out of frame where a pose would expose the groin (§6 anatomy).
  • dance_av meme → repeatable signature moves the viewer can copy (§4 "따라할 meme 댄스");
    stylised bright stage (AV justifies its lane by doing what RF can't).
Each cut carries BOTH a `still_prompt` (full scene for gpt-image-2) and a `motion_prompt`
(what moves, for Seedance i2v later).
"""
from __future__ import annotations

import json
import logging
import os
import re

from agents.llm_cascade import call_text_cascade
from agents.concept_brainstorm import _character_facts
from agents.mv_principles import MV_PRINCIPLES

log = logging.getLogger("agents.mv_director")

# ── per-cut canonical-anchor decision (§4.15 C_promptmirror) ──────────────────────────
# The per-MV canonical ref is a frontal/medium 2-shot. As a gpt-image edit anchor it LOCKS the
# recurring prop/set + pet identity — great where the prop is the subject (WS/MS) — but it FIGHTS
# an intimate face close-up: the still comes out medium/frontal instead of cheek-to-cheek (c16).
# So a tight-face intimacy CU drops the anchor. ECU (an eye/detail that fills the frame) does NOT
# fight it → keep. Rear views are dropped downstream in one place (mv_still.is_rear_view) — not
# duplicated here. Moving this call off PD's hands and into the Director is §4.11's spine ("the
# human stops being the only gate"); the Director may set drop_canonical itself, and this is the
# deterministic FLOOR so the decision is never left to the LLM alone (prefer deterministic).
# EXPLICIT face-intimacy phrasings only — two pets' faces drawn together in a non-frontal way.
# Deliberately narrow: a bare "side by side" describes any composition (paws on a wheel, dancers),
# so it is NOT here — only "faces side by side". Narrow-but-right beats broad-and-whack-a-mole (§4.14-②).
_INTIMACY = ("cheek", "nuzzl", "nose to nose", "nose-to-nose", "noses touch", "forehead",
             "face to face", "faces close", "faces together", "faces side by side",
             "kiss", "snuggl", "cuddl", "뺨", "얼굴 맞", "얼굴을 맞", "코 비비", "코비비", "부비", "입맞")


def _derive_drop_canonical(cut: dict) -> bool:
    """True for a tight-face intimacy CU — two pets' faces sharing a close frame in a non-frontal
    way (cheek-to-cheek, faces side by side) that the frontal/medium 2-shot canonical fights. A CU
    where the pets face/gaze at the CAMERA is frontal = the canonical pose, so the anchor HELPS →
    not dropped. ECU/WS/MS/insert → False (see module note). The Director may also set drop_canonical
    explicitly; this floor is the conservative net for the clearest cases, never the ceiling."""
    if (cut.get("shot_size") or "").upper() != "CU":
        return False
    t = f"{cut.get('still_prompt', '')} {cut.get('action', '')}".lower()
    if "camera" in t:
        return False  # pets to-camera = frontal; canonical aligns, don't drop
    return any(k in t for k in _INTIMACY)


def direct_cuts(concept: dict, lyrics_data: dict, rf_weight: str = "rf_heavy",
                *, music_genre: str = "dance", n_cuts: int = 24,
                homage: str | None = None, edit_template: dict | None = None):
    """Return (cuts, art_direction, scenes). Each cut is routed RF or AV per `rf_weight`:
      • RF cut  → cut_type='rf', with `clip_query` (search the real library for this moment).
      • AV cut  → cut_type='av', with `still_prompt`+`motion_prompt` (gpt-image-2 → Seedance).
    rf_heavy → most cuts RF (the real moments are the backbone), few AV for concept/stage/title.
    `edit_template` (mv_ref_director.build_edit_template) injects the main reference's editing
    grammar as a production constraint — shot-size mix, change rhythm, cadence (§block)."""
    from agents.mv_ref_director import edit_template_grammar_block
    facts = _character_facts()
    lines = lyrics_data.get("lyric_lines", [])
    lines_txt = "\n".join(
        f"  {i+1}. [{ln.get('subject','both')}] {ln.get('text','')}"
        + (f"  (의성어: {ln.get('onomatopoeia')})" if ln.get("onomatopoeia") else "")
        for i, ln in enumerate(lines))

    route_rule = (
        "★RF/AV 라우팅(rf_heavy): 이 MV는 **실제 있던 이야기**라 **실사(RF)가 뼈대**다. "
        "가사 비트 대부분은 **실제로 일어난 순간**(랴니 개구리자세·레오 뒹굴·배 까기·play-bow·둘이 같이 "
        "있는 투샷)이니 **cut_type='rf'**로 두고, 그 순간을 라이브러리에서 찾을 `clip_query`(영어, 구체 "
        "동작+주인공)를 써라. **AV(cut_type='av')는 실사로 못 찍는 컨셉/스테이지/타이틀 프레이밍 컷에만** "
        "소수(예: '챔피언스 무대', 트로피, 스포트라이트 인트로). 억지로 AV 늘리지 마라 — 실사가 있으면 RF."
        if rf_weight == "rf_heavy" else
        "★RF/AV 라우팅(av_heavy): 이 MV는 **지어낸 컨셉/스펙터클**이라 **AV가 뼈대**(cut_type='av', "
        "still_prompt+motion_prompt). 실사(cut_type='rf', clip_query)는 진짜 순간이 컷을 살릴 때만 양념으로."
        if rf_weight == "av_heavy" else
        "★RF/AV 라우팅(balanced): 실제 순간은 RF(clip_query), 지어낸 컨셉은 AV(still_prompt)로 반반 섞어라."
    )
    energy = ("업템포 댄스/밈 — 따라할 반복 시그니처 무브, 타이트 컷."
              if music_genre in ("dance", "hiphop", "pop") else "잔잔·따뜻한 정서.")

    # Reference-directing analysis (stage_reference → homage.doc): real reference MVs
    # analyzed into a directing standard. When present it is the TASTE FLOOR — the cue-sheet
    # must homage its palette / signature shots / mood, not invent a weaker look. Grounds the
    # shotlist in a proven aesthetic instead of generic "pretty" cuts.
    homage_block = (
        f"★레퍼런스 디렉팅 기준(이 기준을 homage하라 — 팔레트·시그니처 샷·무드를 이 아래로 떨어뜨리지 마라):\n"
        f"{homage.strip()}\n\n"
        if homage and homage.strip() else "")

    # Edit-grammar template (main-ref frame analysis → production constraint): shot-size mix,
    # change rhythm, cadence. This is what turns "per-cut independent" framing into a sequence with
    # a reference's editing rhythm instead of all-medium resets. Empty string when no template.
    grammar = edit_template_grammar_block(edit_template, n_cuts=n_cuts)
    grammar_block = (grammar + "\n\n") if grammar else ""

    system = (
        "너는 'Ryani & Leo' 오리지널 MV의 **감독(콘티)**이다. 컨셉과 가사를 받아 "
        f"컷별 큐시트 {n_cuts}개 내외를 짠다(가사 비트에 타이트 매핑).\n"
        f"캐릭터(고정): {facts}\n"
        "랴니=검정 프렌치불독·무꼬리·흰 블레이즈/턱/큰 흰 가슴/발끝·**정상 컴팩트 빌드(마르지도 넓지도 않음, "
        "whippet-thin 금지)**·여성스러운 얼굴·**매끈한 박쥐귀(귀에 털술/깃털 없음)**, 레오=오렌지 태비·샤르트뢰즈 "
        "눈·흰 턱. 종/무꼬리/마킹/귀털/체형 어기면 치명.\n\n"
        f"{route_rule}\n에너지: {energy}\n\n"
        + homage_block
        + grammar_block
        + MV_PRINCIPLES + "\n\n"
        "★콘티 규칙(어기면 다시):\n"
        "- **★AV-네이티브 상상 (리터럴 컷 금지 — 이게 재미의 근본)**: 이건 실사로 못 찍는 AV다. '펫이 차에 "
        "앉아 앞을 본다' 같은 **리터럴·정적 컷만 쌓으면 아무리 좋은 곡도 죽는다.** 가장 신나는 훅·비트마다 "
        "**AV만 가능한 즐거운 상상**을 하나씩 넣어라 — 단 반드시 **이 곡·이 컨셉의 무드에 맞게 네가 판단해서** 골라라"
        "(예시를 복붙하지 말고, 이 곡 톤에 어울리는 상상을 지어내라). 무드-핏 예: 쿨·드리미한 네온 신스웨이브 "
        "드라이브라면 → 펫 움직임·질주가 **네온 빛 궤적(light trail)**으로 남는다 / 도로가 **신스웨이브 그리드·"
        "레트로웨이브 지평선**으로 변하거나 거대한 네온 문·선셋으로 질주한다 / 별이 네온 선으로 흐르고 반사된 도시가 "
        "부드럽게 일렁인다 / 네온 간판·대시보드가 **비트에 맥동**한다. (반대로 카오스·밈·댄스 곡이면 증식·변신·급스냅 "
        "같은 거친 상상이 맞다.) **무드 안 맞는 아이디어는 금지**(쿨 크루즈에 증식 스웜은 틀림). 그리고 이 상상은 "
        "**씬 연속성 안에서**(같은 차·같은 밤·같은 여정 — 상상이 세계를 깨지 않게). 리터럴 드라이브 컷과 상상 컷을 "
        "번갈아 엮어 '펫이 차 타는 영상'이 아니라 '곡이 그려내는 꿈 같은 드라이브'로 만들어라.\n"
        "- **★숏츠 페이싱(가장 중요 — 어기면 시청자가 바로 다음 숏츠로 넘어간다)**: 컷은 짧고 타이트하게, "
        "대부분 2~4초 느낌. **한 가사줄을 한 컷으로 길게 늘이지 마라** — 길게 불리는 줄은 **2~3컷으로 쪼개라**: "
        "같은 가사줄(lyric 필드를 **똑같이 복사**)에 서로 다른 순간·샷사이즈·앵글·액션을 줘라(그래야 타이밍 엔진이 "
        "그 줄 시간을 여러 컷에 나눠 빠른 컷감을 만든다). **오프닝(첫 1~2컷)은 느린 와이드 글라이드 금지** — 즉시 훅: "
        "타이트 CU·빠른 시그니처 모션·강한 비트 히트로 0.5초 만에 붙잡아라. **지루한/밋밋한 액션**(가만히 운전·"
        "응시만)은 반복하지 마라 — but **시그니처 그루브 무브**(비트 타는 춤·head-bob·앞발 탭)는 **훅처럼 반복해도 "
        "좋다**(오히려 각인된다, 반복할 거면 그루브를 반복하라). CU/인서트/디테일(발·눈·핸들·네온 반사)을 자주 끼워 "
        "리듬을 끊어라.\n"
        "- **★모션이 카메라를 대신하지 않는다**: 모든 컷에서 **펫이 실제로 뭔가를 한다**(고개 돌림/까딱, 눈 깜빡/슬로블링크, "
        "귀 쫑긋, 엉덩이 위글, 앞발 탭, 바람에 털·수염 흩날림). 카메라 무브(push-in/트래킹)만 있고 펫은 얼어있는 컷 금지 — "
        "'움직임 없이 앵글만'은 죽은 컷이다. motion_prompt에 펫의 동작을 반드시 명시.\n"
        "- **★카메라 = 드라이브는 트래킹이 지배(한 쪽 무브로 쏠리지 마라)**: 드라이브/이동 씬의 연속감은 "
        "**카메라가 차와 함께 흐르는 측면 트래킹**에서 나온다 — 그래서 측면 트래킹을 **드라이브 씬 카메라의 "
        "과반(지배 무브)**으로 둬라. 거기에 orbit·tilt·crane·push-in·static hold를 **악센트로 소수** 섞어라. "
        "두 실패를 **둘 다** 피하라: ①매 컷 똑같은 push-in(프레임 리셋+확대)= '줌 톱니'(연속성 깨짐) — push-in은 "
        "강조 컷에만 소수. ②그 반대로 **static hold를 남발**(절반이 고정샷)= 순항감이 죽어 드라이브가 멈춰 보인다 "
        "— static hold는 '카메라 고정, 차가 프레임을 가로지름' 류 소수 컷에만(대략 ≤1/4). 즉 어느 한 무브로도 "
        "쏠리지 말고 트래킹을 뼈대로, 나머지를 악센트로. 히어로/와이드/댄스 킬 컷은 **길게 홀드**.\n"
        "- **★장면 다양성 + 에너지 분산(반복 몰아주기 금지)**: 비슷한 장면(특히 운전/드라이브 샷)을 **앞에 "
        "연속으로 몰지 마라** — '운전→운전→운전'처럼 군집되면 반복으로 읽혀 바로 스와이프다. 인접 컷은 서로 다른 "
        "종류의 샷·액션이어야 한다. **그루브/시그니처 무브**(비트 타는 춤·head-bob·shoulder-bounce·앞발 탭)를 "
        "**오프닝~초반부터** 넣어 즉시 에너지를 주고, 에너지·훅 컷을 뒤로 미루지 말고 전곡에 고루 분산하라(가장 신나는 "
        "구간을 1분 뒤에만 두면 거기까지 안 본다).\n"
        "- **★노래 훅/킬 구간 = 카메라 룩+립싱크 모멘트**: 곡에서 가장 강한 훅(후렴/킬 라인) 컷 1~2개는 펫이 **정면 카메라를 "
        "바라보며 입을 벙긋(노래 부르듯)** — 비주얼이 노래에 딱 꽂히는 구간을 만들어라(지금 이게 부족하면 밋밋하다). is_killpoint "
        "컷 또는 후렴 컷에 'looks straight at camera, mouth moving as if singing the hook'를 motion_prompt에 넣어라.\n"
        "- **물리 그럴듯하게**: 중력·관성 지켜라(공중부양·녹아내림·팔다리 개수 오류 금지). 초현실 연출도 물리적으로 읽히게.\n"
        "- **의성어 → 보이는 동작**: 쭉쭉=기지개 스트레치, 실룩실룩=엉덩이 흔들, 뒹굴뒹굴=배 보이며 구르기, "
        "빙글=제자리 회전, 톡=앞발 톡. 가사 그 순간에 그 동작 컷.\n"
        "- **주인공 매칭**: 컷의 화면 펫 = 그 가사 줄 subject(ryani/leo/both). 랴니 줄엔 랴니, 레오 줄엔 레오.\n"
        "- **가사 그대로 그려라(문자적 그라운딩)**: still_prompt/clip_query는 그 가사 줄이 말하는 구체물을 "
        "그대로 담아라 — 장소·사물·누가 어디에 있는지. 더 안전한 근사치로 바꾸지 마라(그러면 화면이 가사를 "
        "배신한다). 예: '레오는 식탁 위에서' → 레오가 **식탁 상판 위에** 올라가 있는 컷(옆 의자 위가 아님). "
        "'고구마' → 진짜 군고구마가 보이게(다른 간식 대체 금지).\n"
        "- **★연속성 = 씬(장소/시간) 코히런스**: 연속성은 카메라가 매끄럽게 이어지는 게 아니라 **같은 장소·"
        "같은 시간대가 그 씬 내내 유지**되는 것이다(드라이브 = 대개 한 씬: 같은 거리·같은 밤·같은 차·한 여정). "
        "먼저 컷들을 **씬으로 묶어라** — 각 컷에 `scene_id`를 주고, 한 씬 = 같은 장소 + 연속 시간. "
        "**씬 안에서는 앵글/샷사이즈를 과감히 다양하게** 써라(완전 다른 각도·하드컷 환영 — 오히려 변주). "
        "**씬 브레이크 = 진짜 장소/시간 변경**(드라이브→도착지 등)일 때만 새 scene_id. 최종본이 '연결성 "
        "없다'로 읽힌 근본은 컷들이 한 드라이브(같은 곳·같은 밤)로 안 묶이고 전부 같은 미디엄이었기 때문이다.\n"
        "- **★그 씬의 물리 세계 LOCK(드리프트 방지)**: 전역 공유 월드를 `art_direction`에, 씬별 장소/시간은 "
        "`scenes[].setting`에 못박아라 — 반복 등장 소품/탈것은 **단 하나의 같은 개체**(같은 차종·색·핸들 "
        "LEFT-HAND DRIVE, 오픈카면 전 컷 오픈·클로즈면 전 컷 클로즈), **좌석 고정**(랴니=운전석 LEFT, "
        "레오=조수석 RIGHT), **시간대·팔레트 고정**(네온 밤이면 그 씬 전 컷 네온 밤 — 노을/낮/골드 금지). "
        "각 컷 still_prompt는 이 lock·그 컷의 scene과 모순되면 안 된다(핸들 좌→우, 오픈→클로즈, 밤→노을 금지). "
        "샷·색 **다양성은 이 lock 안에서**(앵글·구도·네온 색조는 바꾸되 씬의 세계는 동일).\n"
        "- **샷 다양성**: WS/MS/CU/ECU/인서트 섞되, 위 연속성 lock을 깨지 않는다.\n"
        "- **해부 안전**: 뒷다리/배를 세워 보이는 포즈는 **가슴 위(chest-up) 타이트 프레이밍**으로 하반신 프레임 밖.\n"
        "- **실제 네발 동물**(사람처럼 서서 물건 들기 금지), 깨끗한 댄스 컷엔 **사람 없음**.\n"
        "- 의상 = 자연 털 기본(이 컨셉은 코스튬 아님). 무대/배경만 스타일링.\n"
        "- 킬포인트(감정 정점) 컷 1개를 is_killpoint=true로 표시하고 더 공들인 샷으로.\n\n"
        "출력 = JSON 오브젝트 {\"art_direction\": \"...\", \"scenes\": [ ... ], \"cuts\": [ ... ]}.\n"
        '"art_direction" = 전 컷 공유 연속성 LOCK을 영어 한 단락으로: 그 하나의 탈것/소품(차종·색·'
        'LEFT-HAND DRIVE 핸들·오픈/클로즈)·좌석 배치(누가 LEFT, 누가 RIGHT)·시간대/팔레트를 명시('
        'gpt-image가 매 컷 동일하게 유지하도록). 예: "The SAME single retro 1980s open-top convertible '
        'in every shot — deep navy blue, chrome trim, LEFT-HAND DRIVE (steering wheel on the LEFT). '
        'Ryani always in the driver seat (LEFT), Leo always in the passenger seat (RIGHT). Always deep '
        'neon night — blue/violet/cyan city glow, never sunset/day/gold horizon."\n'
        '"scenes" = 씬 배열(장소/시간 블록). 각 씬 = {"scene_id": "s1_citydrive", '
        '"setting": "영어로 그 씬의 장소+시간대+조명(그 씬 모든 컷이 공유 — gpt-image에 그대로 주입됨). '
        '예: a wide neon-lit downtown avenue at deep night, cyan/magenta signage glow"}. '
        '한 여정/장소면 씬 하나여도 좋다(억지 분할 금지) — 진짜 장소/시간이 바뀔 때만 새 씬.\n'
        '"cuts" = 큐시트 배열. 각 컷 = {\n'
        '  "tag": "c01_...", "lyric": "이 컷이 받는 가사 줄(또는 비트)",\n'
        '  "scene_id": "s1_citydrive",   // 이 컷이 속한 scenes[].scene_id (같은 씬=같은 장소/시간)\n'
        '  "subject": "ryani|leo|both",\n'
        '  "cut_type": "rf|av",   // RF=실제 클립, AV=gpt-image-2→Seedance (위 라우팅 규칙대로)\n'
        '  "shot_size": "WS|MS|CU|ECU|insert", "camera_move": "lateral tracking|orbit|tilt-up|static hold|push-in(강조만)|...",\n'
        '  "action": "화면에서 일어나는 동작(의성어→동작)",\n'
        '  "setting": "배경/무대/색",\n'
        '  "clip_query": "[cut_type=rf일 때만] 라이브러리에서 이 순간을 찾을 영어 검색어(구체 동작+주인공, 예: \\"black French bulldog lying with legs splayed in a frog stretch\\")",\n'
        '  "still_prompt": "[cut_type=av일 때만] gpt-image-2용 장면 묘사(영어, ONE concise sentence — 포즈·구도·색·배경)",\n'
        '  "motion_prompt": "[cut_type=av일 때만] Seedance i2v용 — 무엇이 어떻게 움직이는지(영어, ONE short phrase)",\n'
        '  "drop_canonical": false,   // 친밀 얼굴 CU(두 펫 뺨/코 맞댐 같은 intimacy 클로즈업)에만 true. '
        "정면·미디엄 캐노니컬 2샷 레퍼가 그 친밀 구도를 이겨 medium/정면으로 나오기 때문(§4.15). "
        "ECU(눈 디테일)·WS/MS(차/세트가 주역)는 false로 두어 캐노니컬 유지.\n"
        '  "is_killpoint": false\n'
        "}.\n"
        "간결하게. 위 {art_direction, scenes, cuts} JSON 오브젝트만 출력.")
    genre_lane = concept.get("genre_lane") or ("ballad_rf" if rf_weight == "rf_heavy" else "dance_av")
    user = (f"곡 제목: {lyrics_data.get('title')}\n컨셉: {concept.get('title')} — {concept.get('logline')}\n"
            f"레인: {genre_lane}\n킬포인트: {concept.get('killpoint')}\n\n가사(줄별 주인공·의성어):\n{lines_txt}\n\n"
            f"큐시트 {n_cuts}개 내외 + scenes(장소/시간 블록) + art_direction 연속성 lock을 JSON 오브젝트로.")

    txt = call_text_cascade(system, user, max_tokens=8000).strip()
    txt = re.sub(r"^```(?:json)?\s*", "", txt)
    txt = re.sub(r"\s*```$", "", txt).strip()
    try:
        data = json.loads(txt)
    except json.JSONDecodeError:
        # object first ({art_direction, scenes, cuts}), fall back to a bare array
        a, b = txt.find("{"), txt.rfind("}")
        try:
            data = json.loads(txt[a:b + 1]) if a != -1 and b != -1 else []
        except json.JSONDecodeError:
            a, b = txt.find("["), txt.rfind("]")
            data = json.loads(txt[a:b + 1]) if a != -1 and b != -1 else []
    if isinstance(data, dict):
        art_direction = (data.get("art_direction") or "").strip()
        raw_scenes = data.get("scenes") or []
        raw_cuts = data.get("cuts") or []
    else:  # legacy bare array
        art_direction, raw_scenes, raw_cuts = "", [], data
    scenes = [s for s in raw_scenes if isinstance(s, dict) and s.get("scene_id")]
    scene_ids = {s["scene_id"] for s in scenes}
    cuts = []
    for i, c in enumerate(raw_cuts):
        if not isinstance(c, dict):
            continue
        c.setdefault("tag", f"c{i+1:02d}")
        # Fall back any unknown/missing scene_id to the first scene so scene-coherence still applies
        # (a cut with no valid scene would otherwise lose its location/time token in the still).
        if scenes and c.get("scene_id") not in scene_ids:
            c["scene_id"] = scenes[0]["scene_id"]
        # Canonical-anchor decision: honor the Director's explicit drop, OR floor it deterministically
        # for a tight-face intimacy CU (so a forgotten flag still drops the anchor — §4.15). The floor
        # is kill-switchable (MV_DROP_CANONICAL_FLOOR=0 → Director/manual only).
        floor = _derive_drop_canonical(c) if os.getenv("MV_DROP_CANONICAL_FLOOR", "1") != "0" else False
        c["drop_canonical"] = bool(c.get("drop_canonical")) or floor
        cuts.append(c)
    n_drop = sum(1 for c in cuts if c.get("drop_canonical"))
    log.info("mv_director: %d cuts / %d scenes, art_direction=%s, drop_canonical=%d",
             len(cuts), len(scenes), bool(art_direction), n_drop)
    return cuts, art_direction, scenes


if __name__ == "__main__":
    import argparse
    from agents.mv_producer import load_manifest
    from agents.mv_ref_director import load_edit_template
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", required=True)
    ap.add_argument("-n", type=int, default=14)
    args = ap.parse_args()
    m = load_manifest(args.slug)
    concept = m["concept"]["chosen"]
    ld = m["song"]["lyrics_data"]
    cuts, art_direction, scenes = direct_cuts(
        concept, ld, m.get("rf_weight", "rf_heavy"),
        music_genre=m.get("music_genre", "dance"), n_cuts=args.n,
        homage=(m.get("homage") or {}).get("doc"),
        edit_template=m.get("edit_template") or load_edit_template(args.slug))
    print(f"[art_direction] {art_direction}\n")
    for s in scenes:
        print(f"[scene {s.get('scene_id')}] {s.get('setting')}")
    for c in cuts:
        kp = " ★KILLPOINT" if c.get("is_killpoint") else ""
        print(f"\n[{c['tag']}] {c.get('cut_type','av').upper()} / {c.get('shot_size')} / "
              f"{c.get('camera_move')} / {c.get('subject')} / scene={c.get('scene_id')}{kp}")
        print(f"    lyric : {c.get('lyric')}")
        print(f"    action: {c.get('action')}")
        if c.get("cut_type") == "rf":
            print(f"    clip? : {c.get('clip_query')}")
        else:
            print(f"    still : {c.get('still_prompt')}")
