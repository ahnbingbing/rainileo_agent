"""agents/mv_principles.py — the ONE source of MV quality principles.

Why this file exists (PD 2026-11-24): MV corrections kept being applied case-by-case —
a fix went into one generator's inline prompt, the checker never learned it, and the same
defect drifted back next MV. The daily lane solved this long ago: a shared standard that the
GENERATORS follow and a skeptical GATE (Giri) that ENFORCES, updated in lockstep. The MV lane
never got that. This module is it.

Two faces of the same principles:
  • MV_PRINCIPLES  — a prose block every MV generator (discovery / songwriter / director /
    still) injects into its system prompt, so it AVOIDS the defect at generation time.
  • the check_* functions — deterministic manifest checks agents/mv_reviewer.py runs so a defect
    that slips past generation is CAUGHT before PD ever sees it (score-cap pattern, like
    agents/reviewer.py's gates). Generator-fix + checker-fix stay in one place → no drift.

Each principle below traces to a real, repeated PD correction. Add a new one by stating the
PRINCIPLE (intent) + WHY, then — if it can be computed — a matching check_* gate. Prefer a
deterministic check over trusting the LLM; the whole point is that PD stops being the gate.
"""
from __future__ import annotations

import re

# ── the shared prose principles (injected into every MV generator) ────────────────────
MV_PRINCIPLES = """\
★MV 품질 원칙(생성 시 반드시 지켜라 — 어기면 리뷰 게이트가 반려한다):

1. 재료-진실 그라운딩: 없는 걸 있는 척 만들지 마라. real_story(rf_heavy)는 그 가사줄의 **구체적
   장소·동작의 실제 footage가 실제로 있을 때만** RF로 돌려라 — 피사체(랴니/레오)만 맞고 장소/계절이
   다르면(예: 여름 실내 클립을 '첫눈 창밖'에) RF가 아니라 AV다. 실내 라운징을 눈/창밖 가사에 붙이지
   말고, 못 채우는 beat는 AV로 라우팅하라. (근본: 흰 담요를 눈이라고 쓰면 안 된다.)

2. 다양성은 품질 바다: 같은 것을 반복하지 마라. 한 MV 안에서 같은 실 클립을 두 컷 이상에 쓰지 말고,
   컨셉·훅·제목 포맷·수사 장치도 과거 MV와 겹치지 마라. 몽타주가 같은 클립을 여러 가사줄에 붙이면
   '편집이 안 된' 걸로 읽힌다.

3. 피사체 스코프: 솔로 컷(subject=leo 또는 ryani)의 still_prompt·의상/아트디렉션은 **그 펫만** 지칭하라.
   "강아지와 고양이 둘 다" 같은 공용 문구를 솔로 컷에 쓰면 생성기가 없는 딴 펫을 불러들인다(래브라도 난입).

4. 캐릭터 락: 랴니=검은 무꼬리 프렌치불독(암컷)·**슬렌더 fine-boned 얼굴**(가는 볼·가는 주둥이, 스탠다드
   프불의 두꺼운 볼/주걱턱 아님)·가는 흰 블레이즈+작은 턱/가슴 흰 마킹. 레오=오렌지 태비, 랴니보다 약간 작음.
   종 혼동·꼬리·물공포(랴니는 물매니아)는 치명적 결함.

5. 싱크: 캡션은 곡의 실제 보컬 타임에 싱크되고, **각 컷의 화면도 그 가사줄이 불릴 때 떠야 한다**. 곡 인트로
   (보컬 전 구간)는 첫 컷이 흡수한다 — 컷 시퀀스가 캡션보다 앞서거나 뒤처지면 안 된다.

6. 지정값 존중: 컨셉이 명시한 값(music_genre·killpoint 등)을 자유롭게 바꾸지 말고 살려라. 후렴은 그 곡에서
   가장 기억에 남는 따라부르기 쉬운 훅이어야 한다.

7. 디자인은 1급 요소: 타이틀은 곡 무드에 맞춰 설계하고(겨울=눈 아트), 펫 얼굴을 가리지 마라. 나중에 붙이는
   자막 취급 금지.

8. 감정은 눈연기로, 미소 금지: 펫의 감정(특히 킬포·온기 컷)은 **눈연기**로 그려라 — 만족=부드럽게 가늘게
   뜬 눈/고양이 slow-blink, 편안한 소프트 스퀸트. 실제 동물은 '미소'를 짓지 않는다 → still/motion 프롬프트에
   "smile/웃음/미소"를 쓰면 생성기가 그걸 의인화된 만화체 얼굴로 렌더해 포토리얼이 깨진다(왜: c07 킬포가
   'faint smile'로 혼자 CGI처럼 떴다). 예: "share a smile" ✗ → "warm content slow-blink squint, real candid
   pet faces, not smiling" ✓.

9. 그루브엔 비트 바운스: 댄스/시티팝 등 업템포 곡은 펫이 **비트에 맞춰 바운스**하는 시그니처 모션을 넣어라
   (둠칙둠칙 — head-bob/shoulder-bounce/앞발 탭). 그루브 컷의 motion_prompt에 'bob/bounce to the beat'를
   명시하고, 어셈블은 비트싱크로 그 바운스를 화면에 느끼게 한다. 정적인 '응시만' 컷으로 업템포를 채우면 곡이
   죽는다. (솔로/디테일 컷까지 전부 바운스일 필요는 없다 — 그루브가 필요한 구간에.)

10. 숏츠 페이싱: 한 컷을 6초 넘게 끌지 마라 — 길면 느리고 반복돼 보여 시청자가 바로 다음 숏츠로 넘어간다.
    길게 불리는 가사줄은 **2~3컷으로 쪼개**(같은 lyric, 다른 순간·앵글·액션). 오프닝은 느린 와이드 글라이드 말고
    즉시 훅(타이트 CU·빠른 모션). 컷당 2~4초가 기본, 디테일/인서트로 리듬을 끊어라. 지루한/밋밋한 장면(가만히
    운전·응시)을 앞에 몰지 말고 그루브/시그니처 무브를 전곡에 분산하라. (왜: c01이 12.5초 단일 글라이드라 '다들
    다음 숏츠로 넘어가겠다'. 되는 컷 = c02 같은 타이트 CU+명확한 단일 액션.)

11. 훅 무브는 반복해서 각인시켜라(meme처럼): 지루한 장면은 반복하면 안 되지만 **재미있는 시그니처 훅 무브**
    (그루브/댄스/특징 동작)는 **여러 번 반복하거나 조금 길게** 보여 머리에 박아라 — 실제 MV 훅 안무가 그렇다.
    ★**반복되는 가사/탑라인(1절·2절)은 같은 컷을 재사용해도 좋다**(효율 + 각인, 새로 렌더 말 것). 훅을 더 세게
    박으려면 여러 재미 컷을 **분할 화면(파티 MV 랴니리안나식 몽타주)**으로 모아 한 프레임에 터뜨려라(기존 렌더 재사용).
"""


# The family_memory brief (profile='family_memory'): a bespoke MV of REAL human photos — the parents'
# old travel photos, now with Ryani/Leo. Everything above is the PET lane; this REPLACES it for this
# profile (generators inject THIS, not MV_PRINCIPLES). The axis flips: pets are AI characters we hold
# to a canon; parents are real people we must NOT redraw. So the whole brief is organized around one
# imperative — preserve the real person — and the pet gates do not apply.
MV_PRINCIPLES_FAMILY = """\
★가족 메모리 MV 원칙 (실제 사람 사진 — 부모님의 옛 여행, 지금은 랴니·레오와. 펫 원칙 대신 이걸 지켜라):

1. 얼굴은 늘 "진짜 그분들" — 미화된 가상 인물로 바꾸지 마라.
   왜: 피사체가 실존하는 부모님이고, 이 MV의 심장은 "저게 진짜 엄마 아빠야"의 인식이다. 얼굴을 닮은
   가상 인물로 regen하면(더 잘생기게·곱게) 그 인식이 깨져 소중함이 사라진다.
   엔진: **Fal Kling i2v**로 애니메이션한다 — Kling은 실인물 사진을 받아 얼굴·시대감을 보존하며 모션을
   준다(Seedance는 실인물을 정책 거부해 못 쓴다). 얼굴 크롭(face_refs)은 생성 ref가 아니라 VLM 정체성
   **검증**용이다.
   어떻게: 컷의 still은 둘 중 하나다 — ① **실제 사진 그대로**(still_strategy='real_photo', 그 사진을 그대로
   Kling에 넣어 바람·숨결·손짓만 더함) ② 사진이 없는 **상상의 기억**(still_strategy='synth_memory': 기차+계란
   같은 장면을 gen_still_multiref로 **부모님 얼굴을 레퍼로 고정**해 합성 → Kling). 얼굴 교체 regen
   (av_ref_lock 등)은 금지.

2. 세대별 얼굴은 섞지 마라.
   왜: 젊은 날과 지금은 같은 사람이라도 얼굴이 다르다. 한 시대의 얼굴로 다른 시대를 덮으면 시대가 뭉개진다.
   어떻게: 각 컷은 그 시대의 소스(실사진) 또는 그 시대 얼굴을 레퍼로 합성한다. 젊은 날 컷엔 젊은 얼굴,
   지금 컷엔 지금 얼굴.

3. 메모리레인은 도착으로 닫아라.
   왜: "그땐 그랬는데… 벌써"는 상승(과거)→도착(현재)의 약속이다. 과거만 늘어놓고 끝나거나 과거로 후퇴하며
   끝나면 '갑자기 끝난' 미완결이 된다(라이브 7H8PVXzIuEg 교훈).
   어떻게: 컷마다 era('past'|'present'). 과거 컷이 있으면 시퀀스는 **현재(지금의 두 분, 랴니·레오와)로 도착**해
   닫는다. 삼남매·손녀·함미하비는 화면 컷이 아니라 **가사로** 세월을 압축한다.

4. 시대는 있는 그대로 — 지어내지 마라.
   왜: 재료-진실. 기차·계란·겨울 동해의 질감은 그 시절 그대로일 때 울림이 있다. 없던 소품/장면을 더하면 가짜다.
   어떻게: 사진에 있는 것만 움직인다. 시대 보정(현대화·과장) 금지. 연도/장소 라벨은 사실만(예: "1983, 동해").

5. 캡션은 한국어, 관조적 내레이터.
   왜: 가족 소장용. 1인칭 펫-보이스나 설명조가 아니라, 담담히 지켜보는 회상이 감정을 전한다.
   어떻게: 짧은 한국어 한 줄, "그땐 그랬는데… 벌써." 톤. 곡의 보컬 타임에 싱크(원칙 공통).

6. 곡은 7080 포크 / 대학가요제 질감 — 실제로 듣고 그라운딩.
   왜: '대학가요제'를 지레짐작하면 뽕짝·색소폰으로 샌다(아모르파티 실패). 따뜻한 통기타+담백한 보컬이 핵심.
   어떻게: 레퍼 음원을 실제로 분석해 BPM·악기·분위기를 잡고 생성한다. 최종 take는 PD 승인(human-in-the-loop).
"""


# ── VLM still-inspector checks (the PIXEL-level mirror of principles 3/4/8) ────────────
# The deterministic check_* gates read PROMPT TEXT; they catch a prompt that NAMES a defect
# (both pets in a solo cut, "smile"). They are blind to a model that DREW the defect despite a
# clean prompt — a grown tail, a too-thick blaze, a chunky non-slender face, a CGI cartoon look,
# a foreign dog. Those live in the pixels, so only a VLM can see them. These lists are that
# inspector's eyes, kept HERE so the principle and its enforcement stay one source (lockstep).
#
# Two rules the phrasing obeys:
#   • SCENE-AGNOSTIC — never name a specific set (no "the car", "steering wheel LEFT"); a shared
#     constant that assumes one MV's world leaks that world into every other MV (§4.15추가,
#     C_sharedconstleak). Per-MV geometry is the canonical IMAGE's job, not this text's.
#   • INTENT-AWARE — flag only UNINTENDED breakage; the inspector is given the cut's intended scene
#     so deliberate surrealism (a flying prop, light trails, a stylised road) is never a defect.
VLM_PHYSICS_CHECKS = [
    "DUPLICATED or GHOSTED parts — a doubled head, an extra limb, a second faint body, an afterimage smear",
    "wrong relative SCALE — a pet shrunken, ballooned, or warped (the dog is only slightly bigger than "
    "the cat); a baby/miniature pet where a normal one belongs",
    "a body part (tail, ear, paw, head) MERGED into or clipping THROUGH a prop, panel, wall, or the background",
    "a body or object FLOATS or fuses unnaturally in a way the intended scene did NOT call for",
]
VLM_FIDELITY_CHECKS = [
    # Asymmetric on purpose (geo-grounding lesson: a pixel model may REFUTE but must not ASSERT from "
    # absence): only a tail plainly visible ON THE DOG counts — never assume one when her rear is hidden.
    "the black tailless French bulldog has a CLEARLY VISIBLE tail growing from HER OWN rump — she must "
    "be tailless. Flag ONLY a tail you can plainly see on the DOG; do NOT flag when her rear is turned "
    "away, out of frame, cropped, or ambiguous, and NEVER mistake the orange CAT's tail (the cat "
    "correctly HAS a tail) for the dog's",
    # Her real chest marking is a GENEROUS white bib — do NOT flag a normal/full chest patch as 'too
    # thick' (that over-correction shrank it to a thin sliver, PD 2026-12-03). Flag only white that
    # DRIFTS onto the solid-black nape/shoulders/back, or a marking that plainly contradicts the reference.
    "the black dog's white markings DRIFT onto areas that must stay solid black (the nape, shoulders, "
    "or back), or clearly contradict the reference photo's markings",
    "the black dog is clearly STOCKY/BROAD and over-muscled — heavier than a normal compact French "
    "bulldog (a normal compact frenchie with natural full cheeks is correct; do NOT flag that as a defect)",
    "a pet wears a human-like SMILE / grin / anthropomorphic cartoon face instead of a real candid animal "
    "expression (pet emotion is eye-acting only, never a smile)",
    "the image reads as CGI / 3D-render / illustration instead of a PHOTOREAL photograph of real animals",
    "an animal OTHER than the one black tailless frenchie and the one orange tabby cat appears (a foreign "
    "dog or animal), OR a cut meant to show a single pet shows more than that one pet",
]
# Guest-character (Taepoong = Ryani's yellow Jindo friend) pixel-level checks. NOT part of the default
# set — the inspector includes these only when Taepoong is in the cut's cast (via inspect_still extra_checks),
# so they never wrongly fire on a Ryani+Leo MV. Mirror of his mv_still identity guards (nose/ears/tail/build).
VLM_FIDELITY_TAEPOONG = [
    "the yellow Jindo (Taepoong) has a YELLOW, TAN or PINK nose instead of a BLACK nose — his nose and lips must be black",
    "the yellow Jindo's ears are FLOPPY or folded down instead of erect pricked triangular ears, OR his tail is "
    "NOT curled up over his back",
    "the yellow Jindo is rendered FAT / round-puffy (a chubby Shiba look) or skinny, instead of an athletic "
    "firm-muscular (다부진) working Jindo",
    "the yellow Jindo has drifted into a different breed (a Shiba Inu, Golden Retriever, Akita, or a generic "
    "dog) rather than a lean muscular Korean Jindo",
]


# ── setting vocabulary (for the RF setting-grounding check) ───────────────────────────
# A beat's lyric/action asserts a SETTING; the matched clip's scene must not contradict it.
_OUTDOOR = ("눈", "눈밭", "눈길", "설경", "첫눈", "산책", "골목", "거리", "공원", "들판", "야외", "밖",
            "창밖", "호수", "물가", "바다", "계곡", "마당", "길", "snow", "outdoor", "park", "street")
_INDOOR = ("실내", "집 안", "거실", "침대", "침실", "소파", "쿠션", "방석", "담요", "바닥", "마루",
           "주방", "식탁", "창가", "창틀", "방 안", "indoor", "bed", "couch", "sofa", "blanket", "cushion",
           "floor", "kitchen")


def _tokens(*vals: str) -> str:
    return " ".join(v for v in vals if v).lower()


def _setting_of(text: str) -> set[str]:
    """Which coarse settings a text asserts (outdoor/indoor/snow). Snow is tracked separately
    because 'snow outside a window' is outdoor-content seen from indoors — only a clip with NO
    snow/outdoor signal at all contradicts a snow beat."""
    t = _tokens(text)
    out: set[str] = set()
    if any(k in t for k in ("눈", "snow", "설경", "첫눈")):
        out.add("snow")
    if any(k in t for k in _OUTDOOR):
        out.add("outdoor")
    if any(k in t for k in _INDOOR):
        out.add("indoor")
    return out


# ── deterministic checks (each mutates `report`, score-cap + verdict, like Giri gates) ──
_PASS = ("업로드", "즉시 업로드", "소폭 수정 후 업로드")


def _cap(report: dict, score: int, note: str) -> None:
    report["점수"] = min(int(report.get("점수", 10) or 10), score)
    if report.get("판정") in _PASS or not report.get("판정"):
        report["판정"] = "수정 필요"
    report.setdefault("issues", []).append(note)


def check_rf_clip_diversity(m: dict, report: dict) -> None:
    """Principle 2. No real clip may back more than one cut (montage repetition reads as 'unedited')."""
    seen: dict[str, list[str]] = {}
    for c in m.get("cuts", []):
        if c.get("cut_type") != "rf":
            continue
        aid = c.get("rf_asset_id")
        if aid:
            seen.setdefault(aid, []).append(c.get("tag", "?"))
    dupes = {a: tags for a, tags in seen.items() if len(tags) > 1}
    if dupes:
        worst = max(dupes.values(), key=len)
        _cap(report, 5, f"RF 클립 재탕 — 한 클립이 {len(worst)}컷에 재사용({', '.join(worst)})")


def check_rf_setting_grounding(m: dict, report: dict) -> None:
    """Principle 1. An RF cut whose lyric asserts an OUTDOOR/snow setting but whose matched clip's
    scene is purely INDOOR (no snow/outdoor signal) is the 'indoor-as-snow' lie → that beat should
    have been AV. Only flag a hard contradiction (beat=outdoor/snow, clip=indoor-only)."""
    for c in m.get("cuts", []):
        if c.get("cut_type") != "rf":
            continue
        beat = _setting_of(_tokens(c.get("lyric"), c.get("action"), c.get("setting")))
        scene = ""
        cands = c.get("rf_candidates") or []
        if cands:
            scene = cands[0].get("scene", "")
        clip = _setting_of(scene)
        wants_outdoor = ("outdoor" in beat) or ("snow" in beat)
        clip_indoor_only = ("indoor" in clip) and not ({"outdoor", "snow"} & clip)
        if wants_outdoor and clip_indoor_only:
            _cap(report, 5, f"RF 설정 불일치 — {c.get('tag')}: 가사는 눈/실외인데 클립은 실내({scene[:40]})")


def check_caption_sync(m: dict, report: dict, tol: float = 1.2) -> None:
    """Principle 5. Coverage invariant: while caption line i is being SUNG, cut i must be the one
    ON SCREEN — i.e. cut i's video span [vstart, vend] must cover line i's [start, end] (±tol).
    (A cut legitimately STARTS before its caption — cut 0 absorbs the song's instrumental intro —
    so this checks coverage of the sung window, NOT start==start. The real desync is a cut that
    ENDS before its caption finishes → the next cut's picture plays under this line's caption.)"""
    kl = m.get("karaoke_lines") or []
    cuts = m.get("cuts", [])
    if not kl:
        return
    # Cumulative video span of each cut (body is concatenated from video-0).
    spans = []  # (vstart, vend, beat_line)
    vstart = 0.0
    for c in cuts:
        dur = float(c.get("duration") or 0.0)
        spans.append((vstart, vstart + dur, c.get("beat_line")))
        vstart += dur
    # A karaoke line may be served by a GROUP of cuts (the Director splits a long line into
    # several cuts for Shorts pacing). Coverage is checked per LINE: the union of the line's
    # cuts' video spans must cover its sung window [start,end]. beat_line is set by
    # set_cut_durations; if absent (pre-timing) fall back to the 1:1 cut↔line index.
    has_bl = any(bl is not None for (_, _, bl) in spans)
    worst = None
    for L, line in enumerate(kl):
        kstart = float(line.get("start") or 0.0)
        kend = float(line.get("end") or kstart)
        if has_bl:
            grp = [(vs, ve) for (vs, ve, bl) in spans if bl == L]
        else:
            grp = [(spans[L][0], spans[L][1])] if L < len(spans) else []
        if not grp:
            continue
        cov_start = min(vs for vs, ve in grp)
        cov_end = max(ve for vs, ve in grp)
        # uncovered sung time: starting LATE (after the line begins) or ending EARLY both hurt;
        # starting before the line is fine (already on screen, absorbing the intro).
        gap = max(0.0, cov_start - kstart - tol) + max(0.0, kend - cov_end - tol)
        if gap > tol and (worst is None or gap > worst[1]):
            worst = (f"line{L + 1}", gap, cov_start, cov_end, kstart, kend)
    if worst:
        _cap(report, 6, f"캡션↔영상 싱크 — {worst[0]} 영상[{worst[2]:.1f}~{worst[3]:.1f}]가 "
                        f"가사[{worst[4]:.1f}~{worst[5]:.1f}]를 {worst[1]:.1f}s 못 덮음")


def check_solo_cut_foreign_pet(m: dict, report: dict) -> None:
    """Principle 3. A solo cut (subject leo|ryani) whose OWN prompt text names BOTH a dog and a cat
    will hallucinate the absent pet. Deterministic prompt-text check (the generation-time root cause).

    NB: the shared art_direction (setting lock) legitimately names BOTH pets when the concept keeps
    them together in-frame (e.g. both ride the same car, one driving / one passenger) — that is the
    world, not a foreign-pet leak, so it is NOT folded into this check. Only the cut's own
    still_prompt/action is scanned."""
    dog = ("dog", "bulldog", "강아지", "불독", "frenchie")
    cat = ("cat", "tabby", "고양이", "레오")
    for c in m.get("cuts", []):
        subj = (c.get("subject") or "").lower()
        if subj not in ("leo", "ryani"):
            continue
        txt = _tokens(c.get("still_prompt"), c.get("action"))
        names_dog = any(k in txt for k in dog)
        names_cat = any(k in txt for k in cat)
        if names_dog and names_cat:
            _cap(report, 5, f"솔로 컷에 딴 펫 호출 — {c.get('tag')}(subject={subj})인데 프롬프트가 개+고양이 둘 다 지칭")


def check_anthropomorphic_smile(m: dict, report: dict) -> None:
    """Principle 8. A still/motion prompt that tells a pet to 'smile/웃/미소' makes gpt-image render
    an anthropomorphic cartoon face → breaks photoreal (c07 killpoint drifted to CGI this way).
    Deterministic prompt-text check: emotion should be written as eye-acting, never a smile."""
    _smile = ("smile", "smiling", "grin", "웃음", "웃는", "미소")
    # strip NEGATED smile phrases first ("not a smile", "no smiling", "미소 금지", "웃지 않") so an
    # eye-acting prompt that explicitly forbids smiling doesn't trip the check — only POSITIVE
    # smile instructions remain.
    _neg = re.compile(r"(not\s+(a\s+)?smil\w*|no\s+smil\w*|without\s+smil\w*|미소\s*금지|웃지\s*않\w*)")
    hits = []
    for c in m.get("cuts", []):
        if c.get("cut_type") == "rf":
            continue
        txt = _neg.sub(" ", _tokens(c.get("still_prompt"), c.get("motion_prompt"), c.get("action")))
        if any(s in txt for s in _smile):
            hits.append(c.get("tag", "?"))
    if hits:
        _cap(report, 5, f"의인화 미소 — {', '.join(hits)} 프롬프트가 펫에게 '미소/smile' 지시(눈연기로 바꿔라)")


def check_pacing(m: dict, report: dict, max_cut_s: float = 6.0) -> None:
    """Principle 10. A cut held longer than ~max_cut_s reads slow/repetitive → viewers swipe.
    Flags the longest offender (the Director should split that long sung line into 2-3 cuts).
    Only meaningful after set_cut_durations has timed the cuts."""
    timed = [(c.get("tag", "?"), float(c.get("duration") or 0.0)) for c in m.get("cuts", [])
             if c.get("duration")]
    longs = [(t, d) for t, d in timed if d > max_cut_s]
    if longs:
        tag, d = max(longs, key=lambda x: x[1])
        _cap(report, 6, f"페이싱 — {tag} 컷이 {d:.1f}s로 너무 길다(≤{max_cut_s:.0f}s 권장, "
                        f"긴 가사줄은 2~3컷으로 쪼개라 — 안 그러면 스와이프)")


def check_scene_variety(m: dict, report: dict) -> None:
    """Principle 2/10 (energy). Similar scenes clustered — esp. several 'driving' shots in a row at
    the front — read repetitive → swipe; and the groove/beat energy must not be back-loaded (nobody
    waits a minute for the fun part). Flags a run of ≥3 drive-only cuts, or no groove cut in the first
    third."""
    cuts = m.get("cuts", [])
    if len(cuts) < 6:
        return
    drive = ("driv", "wheel", "cruis", "운전", "주행", "도로", "road", "질주", "속도")
    groove = ("bounce", "bob", "groove", "beat", "dance", "tap", "바운스", "비트", "춤", "흔들", "위글", "탭")

    def _act(c):
        return _tokens(c.get("action"), c.get("still_prompt"), c.get("motion_prompt"))
    run = 0
    for c in cuts:
        a = _act(c)
        if any(k in a for k in drive) and not any(k in a for k in groove):
            run += 1
            if run >= 3:
                _cap(report, 6, "장면 반복 — 운전/드라이브 샷이 3컷+ 연속(장면 다양성·그루브를 분산하라)")
                break
        else:
            run = 0
    third = max(1, len(cuts) // 3)
    any_groove = any(any(k in _act(c) for k in groove) for c in cuts)
    front_groove = any(any(k in _act(c) for k in groove) for c in cuts[:third])
    if any_groove and not front_groove:
        _cap(report, 6, "에너지 분산 — 그루브/비트 컷이 초반 1/3에 없다(앞쪽에 에너지를 배치하라)")


def check_concept_freshness(m: dict, past_themes: list[str] | None, report: dict) -> None:
    """Principle 2 (concept level). The chosen theme must not heavily overlap a past MV's theme."""
    chosen = ((m.get("concept") or {}).get("chosen") or {}).get("theme") or ""
    if not chosen or not past_themes:
        return
    ct = set(re.findall(r"[가-힣a-z]+", chosen.lower()))
    for pt in past_themes:
        pset = set(re.findall(r"[가-힣a-z]+", pt.lower()))
        if not pset:
            continue
        overlap = len(ct & pset) / max(1, len(ct | pset))
        if overlap >= 0.5:
            _cap(report, 6, f"컨셉 신선도 — 과거 MV와 모티프 과다중첩({overlap:.0%}): '{pt[:30]}'")
            return


# ══════════════════════════════════════════════════════════════════════════════════════
# family_memory profile — a NON-pet MV lane for real family photos (PD 2026-12-16)
# ══════════════════════════════════════════════════════════════════════════════════════
# A bespoke MV of REAL human photographs (the parents' old travel photos → now with Ryani/Leo).
# The pet lane's whole value — AI characters held to a canonical appearance — INVERTS here: the
# subjects are real people whose faces must NOT be regenerated. So the pet gates (foreign-pet,
# anthropomorphic-smile, pet marking fidelity, RF setting-grounding) are OFF for this profile
# (mv_reviewer skips them when m['profile']=='family_memory') and these human-memory gates run
# instead. The guarantee PD asked for ("얼굴 따서 기준으로, 흔들리지 않게") is DETERMINISTIC:
# every animated photo must carry an identity anchor and ref/interp i2v, enforced in code — the
# VLM face layer only VERIFIES the result (giri-update: deterministic beats trusting the LLM).


def is_family_memory(m: dict) -> bool:
    """True when the manifest is a real-human family MV (pet gates off, human gates on)."""
    return (m.get("profile") or "").lower() == "family_memory"


# VLM face-identity checks (the PIXEL mirror of the deterministic face-anchor lock) — fed to
# mv_physics_gate.inspect_still/inspect_i2v with classes=() so NO pet check runs. These see what the
# deterministic gate cannot: whether the RENDERED pixels kept the real person, or the model redrew
# them. Phrased like the pet fidelity list — concrete, UNINTENDED-only, identity-anchored to the
# source photo (never asserting from absence).
HUMAN_FACE_CHECKS = [
    "a person's FACE has drifted to a DIFFERENT PERSON than the source photo — changed face shape, "
    "features, apparent age, or identity. The face must stay the SAME real person shown in the source "
    "photo. Flag only a clear identity change, not lighting/angle/expression differences",
    "a human face is WARPED, melted, smeared, doubled, or has added/missing/duplicated features "
    "(an extra eye, a distorted mouth, a collapsed nose) — AI distortion of a real face",
    "the image reads as an AI-generated PAINTING / cartoon / 3D REDRAW of the people instead of their "
    "REAL photograph gently brought to life (the real photo's grain/era/skin must be preserved)",
    "a person who was NOT in the source photo has been added, or one of the real people has vanished / "
    "been replaced",
]


_FAMILY_STILL_OK = ("real_photo", "synth_memory")


def check_face_anchor_lock(m: dict, report: dict) -> None:
    """THE family-lane guarantee (PD 2026-12-16): the parents' faces must stay the REAL people — never
    replaced by an idealised AI character (the regen→Seedance 'A-path' PD rejected: a prettier stranger).
    Every animated cut's still must be one of:
      • 'real_photo'    — the actual source photograph, animated as-is (faithful; the authentic default).
      • 'synth_memory'  — an IMAGINED scene with no source photo (the train+eggs), generated with the
                          parents' real faces LOCKED as identity references (gen_still_multiref). Allowed
                          because identity is anchored to them, not invented; the VLM face layer verifies it.
    Anything else (e.g. 'av_ref_lock', a from-scratch character regen) REPLACES the real faces → capped.

    Engine note: the family lane renders with Kling i2v (Fal), which ACCEPTS real-person photos and holds
    identity natively on a short clip — unlike Seedance, which 400s on real people. So this no longer
    demands a Seedance ref/interp mode; the face crops (face_refs.py) feed the VLM identity CHECK, not a
    generation ref. Real-video cuts (cut_type=='rf', the Ryani/Leo clips) carry no regen risk and are skipped."""
    replaced: list[str] = []
    for c in m.get("cuts", []):
        if c.get("cut_type") == "rf" or c.get("still_strategy") == "real_footage":
            continue
        if (c.get("still_strategy") or "") not in _FAMILY_STILL_OK:
            replaced.append(c.get("tag", "?"))
    if replaced:
        _cap(report, 3, f"얼굴 재생성/교체 위험 — {', '.join(replaced)}: 실사진('real_photo') 또는 얼굴 고정 "
                        f"합성('synth_memory')만 허용. 부모님을 닮은 가상 인물로 바꾸면(av_ref_lock 등) 안 된다")


def check_memory_lane_completeness(m: dict, report: dict) -> None:
    """Memory-lane MVs PROMISE arrival (rf_memory_lane_completeness — the 7H8PVXzIuEg '갑자기 끝남' /
    past→retreat failure). If the cuts span the past, the sequence must ARRIVE in the present, not end
    on an older-era beat. Each cut carries era in ('past','present'); a manifest that plants a past and
    then ends 'past' reads as a dangling, uncompleted memory. Deterministic: the LAST non-rf-less cut's
    era must be 'present' when any 'past' cut exists. (A purely-present or purely-past montage with no
    rise is exempt — the cap fires only on an un-closed rise.)"""
    eras = [(c.get("tag", "?"), (c.get("era") or "").lower()) for c in m.get("cuts", [])]
    known = [(t, e) for t, e in eras if e in ("past", "present")]
    if not known:
        return
    has_past = any(e == "past" for _, e in known)
    has_present = any(e == "present" for _, e in known)
    if has_past and has_present and known[-1][1] != "present":
        _cap(report, 6, f"메모리레인 미완결 — 과거→현재 상승인데 마지막 컷({known[-1][0]})이 과거로 끝남. "
                        f"현재(지금의 두 분/랴니·레오)로 도착해 닫아라")
