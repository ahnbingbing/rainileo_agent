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
