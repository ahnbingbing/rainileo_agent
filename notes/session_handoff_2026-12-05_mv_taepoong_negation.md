# Session handoff — 2026-12-05 · MV 「철조망 사이, 코끝으로 인사해」(태풍이) E2E + ★negation footgun 반복실패

**한 줄:** 태풍이(랴니 친구, 철조망 너머 황구) MV를 컨셉→곡→스토리보드→스틸→i2v→조립까지 풀 E2E로 돌리며
파이프라인에 태풍이 1급 지원·P1 VLM 게이트·도트 타이틀 등 durable 개선을 많이 넣었으나 — **최종 MV에 레오(고양이)
난입·철망 뜯김·태풍이가 철망 뚫고 나옴** 결함. PD 격노하며 세션 종료. ★근본 = **negation footgun**(프롬프트에
"no cat"처럼 금지어를 쓰면 gpt-image/Seedance가 "cat"을 보고 **그려버림**). PD: "no cat이 아니라 **cat을 아예 안 넣으면**
되잖아. optimized prompt 쓰라니까."

## ★★관통 실패 (다음 세션 절대 반복 금지)
1. **NEGATION FOOTGUN (이번 세션의 피).** gpt-image/Seedance/nano/FLUX는 **부정-averse**(메모리 [[model_prompting_guide]]
   "부정이 모델 두 진영 가름 — 이 모델들은 긍정전용", [[mv_generator_prompt_footguns]]). 프롬프트에 **"NO cat / no other
   animal / 철망 안 뜯김"**을 쓰면 모델이 그 명사("cat","fence broken")를 **그린다.** 레오가 계속 나온 근본 = 내가 "NO cat"을
   반복해 써서 고양이를 소환한 것. **해법 = 금지할 대상의 단어를 프롬프트에 아예 쓰지 마라.** 있는 것만 긍정으로 묘사
   (예: 빈 길 stray 방지 = "no cat"이 아니라 아예 **빈 길을 안 보이게 타이트 프레이밍**하거나 cat을 언급 안 함).
2. **스팟체크 ≠ 검수.** 17컷 중 2~3 프레임만 보고 "완성" → 레오·철망뜯김 놓쳐 PD께 결함 전달. **전달 전 전 컷 프레임QC**
   (PD 반복 지적). i2v는 특히 **모션 드리프트**(스틸 깨끗해도 Seedance가 동물 추가·철망 부숨)라 **i2v 출력 전수 QC 필수.**
3. **optimized build_prompt 써라, /tmp 손프롬프트 금지.** gen_still(build_prompt)을 쓰되 **still_prompt 텍스트에 부정 섞지
   마라.** 공식 gpt-image 가이드 = 계층·긍정·load-bearing만. ([[cli_quality_drift_root]] 또 재발.)
4. **i2v는 승인 스틸을 바꾼다 → 돈.** PD "이미지를 지난번 잡았던 걸로 해야지 왜 맘대로 바꿔, 돈드는데." i2v 전 **한 컷
   테스트→PD 검수** 후 배치. 전수 배치 지르고 사후 스팟체크 금지.
5. **태풍이가 철망을 뚫고/타넘고 나오면 안 됨** (컨셉 붕괴 — 못 만나서 코끝으로만 만나는 게 핵심). 스틸 포즈=네 발 다
   땅, 모션=철망 안쪽 유지. "앞발 올림"은 i2v가 넘어감.

## 지금 상태
### 커밋됨 (main, push)
- **P1 VLM 스틸-인스펙션 게이트 + P2 Director drop_canonical** (0208083·42167da·a28c923·ee4142a·b9272ad). 회고 §4.11추가.
- **과거-MV 카탈로그 백필**(_past_mv_themes가 notes/songs_catalog.md union, 8248c65).
- 앵커 재생성(랴니 base-ref ryani_real2·생성빕·ryamor_canonical_v2 등 10a73bd·864aa53).

### ★미커밋 durable (다음 세션 커밋 + merge-retrospective 대상)
- **태풍이 1급 캐릭터 지원**: `mv_still`(TAE 아이덴티티+TAE_ANAT 해부가드+TAEP ref+subject taepoong/ryani_taepoong,
  _refs_and_identity) · `mv_render`(LOCK_TAEPOONG/RYA_TAE/WS_RT + _lock 디스패치 + motion_prompt **preserve 가드**) ·
  `mv_principles`(VLM_FIDELITY_TAEPOONG 4종) · `mv_physics_gate`(inspect_still **cast**+**extra_checks** 파라미터 +
  **foreign-animal 체크 cast-aware** — 기본이 "frenchie+orange tabby cat"을 기대값 하드코딩해 태풍이 컷 고양이를 놓치던 근본 fix).
- **PHYSICS cast-neutral**(mv_still: "the dog is only slightly bigger than the **cat**" → cast 중립, sharedconstleak 근본 —
  "cat" 단어가 태풍이 컷에 고양이 소환하던 2차 경로).
- **랴니 흰 발 톤다운**(mv_still RYA: "small white toe tips, NOT white socks").
- **도트 타이틀**: `mv_title_card`에 `make_fence_card`(철조망 엠블럼)·`make_pixel_card`(갈무리 픽셀폰트, Galmuri11.ttf 설치).
- 태풍이 캐노니컬 = `assets/character_ref/taepoong_canonical.png`(PD 승인 v03).
- ★단 이 중 **negation이 섞인 곳 점검 필요**(preserve 가드의 "no cat and no extra dog"도 footgun일 수 있음 — 긍정화 재작성).

### MV 작업물 (data/tmp/mv/mv_e2e_cat/, data/tmp는 gitignore)
- 스토리보드 = **`notes/mv_e2e_cat_storyboard.md`**(씬별 표, 밝은 로코: 애타는 태풍이↔도도 랴니→상상 역전→뒤돌아봄 여운,
  충주 천가 도심 개울가, 레퍼 YOASOBI+a-ha). ★여기까지는 PD 승인.
- 곡 = s1t1(`song/style1.mp3`, Suno task 41c5130382614fb8964769eae379e9b4 idx0, 경쾌한 락 셔플).
- 스틸 `stills_A2/`·i2v `i2v_A/`·조립 `mv_e2e_cat_FINAL.mp4` = **결함(레오·철망)** 폐기, negation-free로 재렌더 필요.
- Look C(전체 픽셀아트) = PD가 A·C 둘 다 원함(look_C3.png 승인), 아직 배치 안 함.

## ▶ 다음 세션 (우선순위)
1. **스틸 재렌더 — negation-free 긍정 프롬프트** (★핵심). "cat"/"no cat" 단어 **금지**. stray 방지 = 타이트 프레이밍
   (빈 길 안 보이게) + cat 미언급. optimized build_prompt 경로. 태풍이 철망컷 = 네 발 땅·철망 안쪽.
2. **전 컷(17) 프레임QC** 후에만 i2v. i2v도 **한 컷→PD검수→배치**, 출력 전수 QC.
3. **미커밋 durable 커밋 + merge-retrospective**(태풍이 지원·VLM cast·PHYSICS fix·도트 타이틀). negation 섞인 가드 긍정화 먼저.
4. Look C(픽셀) 배치는 Look A 완성 후.

## 메모리
[[model_prompting_guide]] [[mv_generator_prompt_footguns]] [[cli_quality_drift_root]] [[mv_human_in_the_loop]]
[[char_taepung_fence]] [[mv_title_design_discipline]] [[crossshot_consistency_canonical]]
