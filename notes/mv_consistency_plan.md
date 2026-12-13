# MV 일관성 강화 — 전체 실행 플랜 (다세션)

> 출발: Turing Post "15+ Forcing Methods for Video Generation" 독해 → 우리는 블랙박스 API 소비자라
> 학습/서빙 기법은 직접 못 쓰지만, 일관성 계열 기법의 **수렴 원칙**은 전이 가능.
> 관통 원칙 = **"앵커(정체성/장면)와 모션을 분리(disentangle)하고, 생성 뒤 반드시 검증한다"**
> (Disen/Context/Relax-Forcing + verify step). 태풍이 MV 참사(레오 소환·철망 부숨=i2v 모션 드리프트)의
> 근본 예방이 바로 이것. 관련: [[crossshot_consistency_canonical]] [[mv_generator_prompt_footguns]]

**E2E 증명 타깃:** 태풍이 MV를 전 항목 적용해 negation-free·드리프트-free 재렌더 → 전수 자동 QC 통과 →
PD 검수 → 공개. (살아있는 회귀 테스트)

**규율:** 각 동작 변경 후 `pipeline-change-impact`, 각 머지 후 `merge-retrospective`, 검증은 **무료 경로**
(유닛·모킹·ffmpeg 독립·VLM 몇 센트)로만 — 유료 풀렌더는 마지막 PD 승인 1회. 모든 신규 동작 `MV_*` 킬스위치.

---

## 레이어 지도 (pre / model-param / post)

| 레이어 | 항목 | realize하는 forcing 원칙 |
|---|---|---|
| PRE | P1 motion-only 프롬프트 · P2 경계 end-frame edit · P3 스틸 정규화 | Disen · Rolling/Relax overlap |
| MODEL | M1 camera_fixed(static) · M2 resolution 1080p · M3 seed 핀 | Disen(camera anchor) · 품질 · 안정앵커 |
| POST | Q1 i2v 출력 VLM QC · Q2 경계 보간 · Q3 컷간 컬러연속 · Q4 업스케일 | verify step · Rolling overlap · Context color slow-memory |

---

## Phase 0 — 앵커/모션 분리 + 검증 (무료, 실패-예방)
- **Q1 ★키스톤** — i2v **출력 프레임**에 VLM 게이트. 신규 `mv_physics_gate.inspect_i2v(video, intended,
  cast, extra_checks, canonical)`: `openai_vision.frames_from_video`로 샘플 → 각 프레임 `inspect_still` →
  HIGH 집계. `mv_reviewer`가 렌더 직후 호출. 킬스위치 `MV_PHYSICS_GATE_I2V`. 재사용: frames_from_video +
  inspect_still(둘 다 존재). 검증=태풍이 결함본에 돌려 레오/철망 HIGH 포착(known-bad) + 깨끗컷 pass.
- **M1** — static/hold 컷에 `camera_fixed=true`(+static의 "do not zoom" 부정 제거). moving 컷 제외.
  `scripts/mv_render.py` _cam_phrase 분기. 킬스위치 `MV_CAMERA_FIXED`. 검증=dry-run cmd 검사.
- **P1** — `motion_prompt` 정체성/장면 재서술 최소화(모션·카메라만). 검증=프롬프트 diff + negation lint.

## Phase 1 — 경계 연속성 (저비용)
- **A2 interp 끝프레임 (SHIPPED 2026-12-13)** — 드리프트-모드 툴킷의 마지막 칸(§4.23): 철망류 *구조* 드리프트 컷은
  ref가 first_frame 하드핀을 못 해 구도를 잃으므로, interp가 첫 스틸 유지 + 끝 상태 핀으로 메운다. `mv_still.gen_end_frame`/
  `build_end_prompt`가 승인 첫 스틸을 gpt-image **edit**로 끝 포즈 파생(identity+배경+뎁스 상속 → 2026-07-01 플랫-합성
  기각 근본 회피, 그 doc line 90–92 edit-파생 재사용; 폐기된 Veo용 `regen_end_frame.py`는 재사용 안 함). 컷 opt-in=
  `i2v_mode="interp"`+`end_still_prompt` → `do_stills` 끝프레임 생성 → `render_cut` interp 경로 first→last. killsw
  `MV_I2V_INTERP`. 무료검증 `scripts/_mv_interp_smoke.py`. ★미해결(유료 1컷만)=interp 모션이 i2v보다 뻣뻣한가(리스크 A,
  그땐 플랫 문제로 먼저 기각돼 모션 단독검증 전무) → 철망 1컷 ~$0.30 PD 검수가 GO/NO. producer 레인 끝프레임 생성 스테이지는 이연.
- **P2** — 연속성 컷쌍(같은 scene_id·인접)은 컷 N 스틸을 컷 N-1 i2v end-frame에서 gpt-image edit.
  `scripts/mv_still.py`. 킬스위치 `MV_BOUNDARY_ANCHOR`. (P2 우선 — 입력에서 해결)
- **Q2** — 잔여 홀드 불연속에만 컷 경계 optical-flow 보간(ffmpeg minterpolate→아티팩트 심하면 RIFE/FILM).
  `scripts/make_mv.py`. 킬스위치 `MV_BOUNDARY_INTERP`. head-skip 상호작용 주의.

## Phase 2 — 품질 (PD 비용 승인 후)
- **Q3** — 인접 컷 컬러/그레이드 연속성 매칭. `make_mv.py` _color_vf. 킬스위치 `MV_COLOR_CONTINUITY`. 무료.
- **M2** — `resolution` 1080p(MV 파이널). body 필드명 확인. 킬스위치 `MV_I2V_RES`. **비용 델타→PD 승인.**
- **M3** — 승인 컷 seed 핀(근사치). manifest 저장. 킬스위치 `MV_SEED_PIN`.
- **Q4** — M2 불가 시 720p→Real-ESRGAN 업스케일 대안. 킬스위치 `MV_UPSCALE`. (M2와 택일)
- **P3** — 입력 스틸 컬러/노출 정규화. `mv_render.py` pre. 킬스위치 `MV_STILL_NORM`. 낮은 우선순위.

## 최종
1. 태풍이 MV 전 항목 적용 negation-free 재렌더 → Q1 전수 QC → 프레임QC → PD 검수 → 공개(유료 1회, PD 승인).
2. 미커밋 durable(태풍이 1급 지원·VLM cast·PHYSICS fix·도트 타이틀) 함께 커밋 + merge-retro.
3. 신규 플래그/파라미터 ENV_FLAGS·model_prompting_guides 영속 + 핸드오프.

## 의존성·리스크
- 독립: Q1·M1·P1(병렬). 순서필수: P2는 1차 i2v 출력 뒤, Q2는 P2 뒤.
- 리스크: Q2 minterpolate 아티팩트(→P2 우선)·M2 비용(→측정 게이트).
- 롤백: 전부 `MV_*` 킬스위치 off.

## 비적용(검증해서 제외)
- gpt-image-2 input_fidelity=자동 high(생략 권장)·Seedance guidance/cfg 숫자노브 없음.

---

## Phase B — 수동→코드 (설계 확정, 2026-12-13)

> 관통 원칙: **per-cut 파생(lock·refs·gate·cast·overlay)은 흩어진 기본가정에서 매번 재유도하지 말고,
> MV당 한 번 선언한 단일 소스에서 읽어라.** 지금 드리프트 레버(A1 ref/interp)는 배선됐으나, 그
> 레버가 먹는 "이 MV엔 누가/무엇이 있나"(로스터·엔티티)가 **4곳에 암묵 중복**이라 solo/WS에서 딴
> 동물 호명 버그(12-11 `6508348` 땜질)가 구조적으로 재발 가능. B는 그 소스를 하나로 만든다.

### B① — MV 엔티티뱅크 (로스터 단일 소스)

**근본 진단.** subject 문자열→파생이 지금 4곳, 전부 "채널 기본 = Ryani+Leo" 암묵가정:
- `scripts/mv_render.py:_lock(subject,shot)` → LOCK_* 문구
- `scripts/mv_still.py:_refs_and_identity(subject)` → ref 이미지 + identity 텍스트
- `agents/mv_physics_gate.py:cast_and_checks_for(cut)` → VLM cast + extra_checks
- `scripts/_mv_taepoong_rebuild.py:_mv_cast(subject)` → 이 MV만 손으로 Leo 빼고 Taepoong 넣는 오버라이드

태풍이 MV가 지금 안 터지는 건 subject를 조심히 `ryani_taepoong`으로 썼기 때문일 뿐. `both`를 쓰거나
subject가 None이면 lock/refs가 **LOCK_BOTH / [LEOP,RYAP]**(=Leo)로 떨어진다. 드라이버는 **게이트만**
`_mv_cast`로 patch하고 lock·refs는 채널기본을 읽는 비대칭 = 재발면.

**설계.** 신규 `agents/mv_entities.py`:
```
ENTITY = { key: { ref_images:[...], identity:str, lock_cu:str, lock_ws:str,
                  vlm_cast_fragment:str, vlm_checks:list, drift_prone:bool } }
#  키: ryani · leo · taepoong  (이후 소품/장소 엔티티 확장 — props/places)
ROSTER 기본 = ["ryani","leo"]  (채널)                     # manifest m["roster"] 또는 드라이버 상수
#  ★로스터 = 힌트 아닌 HARD ALLOWLIST. subject 합집합의 상위집합(auto-derive: roster = ∪(컷 subject 캐릭터)+명시).
resolve(subject, roster) -> [entity_key...]:
#   • 모호(`both`/None)        → 로스터 쌍으로 전개 (★버그 킬: 태풍이 MV에서 Leo는 후보에 없어 소환 불가)
#   • 이름이 로스터 IN          → 그대로 honor
#   • 이름이 로스터 OUT:
#       – 로스터 *명시선언* → HARD ALLOWLIST: log.warning + DROP (조용한 소환 금지, 의도적 계약)
#       – 로스터 *미선언(기본)* → LENIENT: honor (roster-unaware 레거시와 바이트 동일, 미선언 게스트컷 안 드롭)
#         → 로스터를 선언하는 것이 곧 하드 allowlist 옵트인. 기본값이면 관대.
#   • 드롭 후 공집합이면          → 로스터로 폴백 (크래시 금지, 복원력)
#   정상 흐름(로스터⊇subject)에선 OUT 케이스 발생 불가 = 발생하면 진짜 데이터오류라 경고가 맞음
locks(subject, shot, roster) / refs_and_identity(subject, roster) / cast_and_checks(subject, roster)
```
**핵심 불변식:** 로스터=`["ryani","leo"]` + 기존 subject 문자열이면 **지금 상수와 바이트 동일** 산출.
(그래야 기존 MV 무영향.) 로스터가 다르면(태풍이=`["ryani","taepoong"]`) `both`/None/WS도 Leo를
못 끌어온다 — 결정론 차단.

**consumers 재배선(change-impact):**
1. `mv_render._lock` → `entities.locks`에 위임
2. `mv_still._refs_and_identity` → `entities.refs_and_identity`에 위임 (→ `_i2v_ref_images`는 자동 상속)
3. `mv_physics_gate.cast_and_checks_for` → `entities.cast_and_checks`에 위임
4. `_mv_taepoong_rebuild._mv_cast` → **삭제**, 드라이버 상단에 `ROSTER=["ryani","taepoong"]` 선언으로 교체
5. `mv_director` subject enum / `mv_producer` 매니페스트 → `m["roster"]` 추가(없으면 기본), Director는 로스터 밖 subject emit 금지

**로스터 범위(2026-12-13 결정 — 중요).** 로스터 = **"이 MV에 등장 *가능*한 캐릭터 키 목록"** 그뿐.
per-cut도 디테일도 아님 — 레지스트리에서 어떤 항목을 켤지 고르는 스위치. 캐릭터별 디테일(ref·
identity·lock·cast 조각)은 `mv_entities`에 **엔티티당 1회**만 산다(MV마다 재작성 X). 따라서 작성 부담:
보통 MV=**0줄**(기본 `["leo","ryani"]` 폴백), 게스트/오프-로스터 MV=**1줄**(`["ryani","taepoong"]`);
이 1줄도 concept/songwriter가 곡·컨셉에서 **자동 유도 가능**(손 타이핑 0 지향). **소품/장소는 로스터에
넣지 않는다** — 이미 `art_direction`+`canonical_ref`가 집이라, 끌어오면 MV마다 손 정의가 늘어 역효과.
풀비전(엔티티뱅크=캐릭터+소품+장소, [[crossshot_consistency_canonical]])의 소품/장소 통합은 **v2 이연**.

**킬스위치** `MV_ENTITY_BANK`(기본 on이되 기본 로스터 산출이 바이트 동일이라 무영향). **검증(무료)**
`scripts/_mv_entities_regress.py`: (a) 로스터 기본에서 전 (subject×shot) 조합이 기존 LOCK/refs/cast와
동일 — 회귀 pin, (b) 로스터=태풍이에서 solo/both/WS가 Leo/cat 절대 비포함(known-bad=`both`가 LOCK_BOTH 금지).

### B② — Y2K 오버레이 레시피 자동 emit

**근본 진단.** `_mv_taepoong_y2k_overlay.py:REC`는 손 dict = (말풍선텍스트, 머리xy, deco리스트). 두 부분:
1. **말풍선 텍스트 + deco 선택** = 창작 → Director가 emit해야
2. **머리 xy 좌표** = 기계적 → VLM 자동검출해야 (지금은 프레임 수동 실측)

**설계.**
- Director emit: 매니페스트 `overlay_style=="y2k"`인 MV에서 컷별 `overlay={bubble:"왔나..ㅠㅠ",
  emotion:"longing"}`. Director는 subject·beat·motion 이미 알므로 emotion/대사만 고르고, **emotion→deco
  팔레트**는 `y2k_overlay`에 두어 코드가 유니크·무반복 전개(PD: sparse+unique, 반복 역효과).
- 머리 xy 자동검출: 신규 헬퍼(`y2k_overlay.detect_head` or `mv_physics_gate`)가 대표 프레임에 vision
  호출 "말하는 펫 머리 bbox" → 정규화 center. `frames_from_video` 재사용, 결과 **매니페스트 캐시**($1회).
  폴백=subject-geography 휴리스틱(현실 Taepoong RIGHT/Ryani LEFT·상상 centre — 이미 주석에 인코딩됨).
- 드라이버 REC → 매니페스트 overlay 블록에서 읽기, 손 REC는 override/fallback로 유지.

**킬스위치** `MV_OVERLAY_AUTO` · 머리검출 `MV_OVERLAY_HEAD_VLM`(off=geo 휴리스틱). **검증(무료)**
emotion→deco 전개는 결정론 유닛(유니크·count·무반복). 머리검출은 기존 태풍이 프레임으로 손 REC
좌표와 근접 비교(수 센트, PD 승인 or dry-compare).

### 의존성·순서·권고
- **B①**: 순수 리팩터, 렌더 無의존, 독립. **B②**: head-detect는 렌더된 클립 프레임 필요(B 뒤 or 기존 클립 재사용).
- **권고 순서 = B① 먼저** — drift #1 문제에 정면·무료·회귀 pin으로 안전, 그다음 B②(국소). 단 PD 콜.
- 전부 `MV_*` 킬스위치 · 각 단위 후 `pipeline-change-impact` · 머지 후 `merge-retrospective`.
