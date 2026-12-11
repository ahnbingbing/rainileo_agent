# Session handoff — 2026-12-11 · 태풍이 MV 재구성 + i2v 철망 환각 근본 + Y2K 오버레이 착수

**한 줄:** MV 일관성 Phase 0(i2v 출력 VLM 게이트 등) 배선 후, PD 태풍이 MV 「철조망 사이, 코끝으로
인사해」를 스토리보드에서 **클린 재구성**. 세션 대부분은 **철망 컷의 i2v 환각을 PD 프레임 리뷰로 반복
교정**(타넘기→머리통과→밖으로나감→얼굴돌아감→메시깜빡임)하며 근본을 밝힌 것 = **저확률 컨셉(둘이 철망으로
영구 분리)이 모델 prior와 싸운다**. 다음 세션 = Y2K 도트 오버레이(레퍼+샘플) + 남은 MV 폴리시 + interp 배선.

## SHIPPED (main, 커밋)
- `d14f70f` Phase 0: Q1 i2v-출력 VLM 게이트 + M1 camera_fixed(static) + P1 LOCK 긍정화 · `7069d0c` 회고
  §4.11 C_checkereyes 확장 · `1fad859` camera_fixed FAST 미지원 fix · `89e9dae` P2 경계 motion-anchor.
- `6508348` **태풍이 재구성 드라이버 + 일반 엔진 fix**:
  - ★`mv_render` **solo-WS 락버그** — WS 컷에 subject 1마리인데 pair/default WS 락이 *다른 동물*(프렌치/
    고양이)을 **호명→둘째 펫 소환**(c01 "foreign animal" 정체). `LOCK_WS_TAE`/`LOCK_WS_RYA` 추가+라우팅.
    **실제 조합 프롬프트를 읽어** 찾음(PD "프롬프트 다시 확인해볼래?").
  - `mv_still` **photo_style** 오버라이드("cinematic DSLR"→candid 폰 스냅샷, "애니메이션 같아" 대응,
    기본 None=무변경) · **extra_refs**(의상/소품 실물 레퍼, backward-compatible).
  - `scripts/_mv_taepoong_rebuild.py` 드라이버(아래).

## 태풍이 MV 현재 상태
- **완성본:** `data/output/mv/taepoong_fence.mp4` (62.4s, 17컷 전부 AV, 곡 style1.mp3, 도트 철조망 타이틀).
  **PD 미확정** — 마지막 전달본에 4+1 수정 반영(c15 위치·귀 쫑긋·c06 흰빛 전환·c01 생동감·c15=c01 재사용).
  PD 다음 피드백 대기. (`data/tmp`·`data/output/mv`는 gitignore — GCS 아카이브는 미실행.)
- **드라이버 사용법:**
  `python3 scripts/_mv_taepoong_rebuild.py --stills|--qc-stills|--i2v|--qc-i2v|--assemble [--only tags] [--fast]`
  스틸(gpt-image)→Q1 QC+콘택트시트→i2v(Seedance FAST)→Q1 i2v QC→조립(make_mv: 곡+도트타이틀+karaoke캡션).
  Q1 게이트=`agents/mv_physics_gate`(cast-aware), cast는 `_mv_cast`로 이 MV 로스터(랴니+태풍이, **레오 없음**).
- **클로즈(드라이버 상수, 전부 PD 교정의 결정체):** SOLO_GUARD(1마리 핀)·FENCE_STAY(머리+몸 제쪽)·NOSE_PRESS
  (코끝만 메시로, 얼굴은 철망쪽)·FENCE_MESH(완전·조밀 메시=깜빡임 fix)·EARS_JINDO(쫑긋 고정)·GEO(강=좌/정원=우)·
  SCARF(랴니 겨울 목도리, text-only)·LEASH(현실 컷, 주인 프레임밖)·micro-acting(귀/눈/고개, smile-safe).
  REUSE 맵: c15→c01(계속 무너지면 클린 클립 재사용). c06 bloom 전환.
- **목도리 레퍼:** `assets/character_ref/ryani_scarf_snow.png`(gitignore) = GCS `med_2025_01_29_133535`에서
  재생성 가능(sips HEIC→PNG). 지금 목도리는 **text-only**라 이미지 레퍼 불필수(전체-개 레퍼는 랴니 복제 유발).

## ★★ 관통 교훈 (다음 세션·모든 MV에 일반화)
1. **i2v 환각 근본 = 저확률 컨셉이 모델 prior와 싸운다.** 환각이 **철망/현실 컷에만** 몰렸고 **상상 컷(둘이
   놀기=prior 일치)은 멀쩡**했다. 모델은 "개들이 함께/철망 타넘기/길에 서기"를 안다 → 우리의 "철망 뒤 갇힘"은
   반대라 틈만 나면 prior로 수렴. i2v는 매 프레임 "가장 그럴듯한 다음"을 샘플링해 이를 증폭. **통한 해법 =
   (a)모호성 제거(흙정원+건물+메시전경=딴데 설자리 없앰) (b)트리거 동작 삭제(paws-up→타넘기, craning neck→
   머리통과) (c)미세텍스처 완전성 명시(FENCE_MESH). *negation 쌓기는 역효과*(c05 "머리통과금지"→얼굴돌림).**
2. **interp(first+last 고정)가 철망류 하드컷의 구조적 레버** — 양 끝 못박으면 중간이 prior로 못 샌다
   (PD 제안·forcing 논문 수렴점). Seedance 최소 ~4-5s라 "0.02초"는 불가, 실용형=컷당 interp 또는 2-3 서브컷.
   **미배선 — 다음 MV부터 "저확률/철망류 컷 기본 interp" 배선 TODO**(animate_seedance `--mode interp` 존재).
3. **PD 시각 결함 지목시 실제 미디어·실제 프롬프트를 끝까지 분해**(whack-a-mole 금지). 같은 뿌리가 다른 증상
   으로 반복됐고(타넘기/머리/밖으로/깜빡임), 한 증상만 때리면 다음이 터졌다. solo-WS 락버그도 "프롬프트를
   읽어" 찾았다. 그리고 **스팟체크≠검수 — 전수 프레임QC**(특히 4·18·20·50초처럼 PD가 집은 순간).
4. **재렌더 그라인드 금지(돈)** — 계속 실패하는 컷(c15)은 **클린 클립 재사용**(REUSE 맵)이 답. [[no_paid_e2e_for_verification]]

## ▶ 다음 세션 (우선순위)
1. **PD 태풍이 MV 확정 피드백** 반영(남은 폴리시) → 확정시 GCS 아카이브 + YouTube.
2. **Y2K 도트 오버레이** (task #6) — PD "레퍼+학습 먼저". 접근안 확정(photoreal 영상 위 레이어, v2v 리스타일
   금지=펫 보존): ①실제 Y2K 레퍼 영상/이미지 프레임 분석 ②fal FLUX 샘플 스프라이트(그린스크린→투명)·품질확인
   ③1-2컷 시험 컴포짓(overlay_fx 확장)→PD→전체. 비트/카라오케 싱크·섹션 무드매칭·과하지 않게. **PD 레퍼 제공시
   그걸로 시작**.
3. **interp 배선** — 철망류/저확률 컷 기본값으로(위 교훈 2). `mv_render`에 interp 경로(끝프레임 gen + --mode interp).
4. **merge-retro** — 위 관통 교훈을 `notes/retrospective_2026-05_to_07.md`에 정식 엔트리로(C_priorfight·
   C_fencemesh·C_soloWSlock·C_promptread). 이번엔 핸드오프로 남김, 회고 정식화는 다음에.

## 메모리
[[cli_quality_drift_root]] [[model_prompting_guide]] [[mv_generator_prompt_footguns]] [[crossshot_consistency_canonical]]
[[char_taepung_fence]] [[mv_micro_acting_required]] [[no_paid_e2e_for_verification]] [[reference_analysis_must_be_actual_media]]
[[audience_sea_majority]] [[mv_human_in_the_loop]]
