# Session handoff — 2026-12-13 · 태풍이 MV Y2K 오버레이 발행 + 캐릭터 드리프트 코드화(A1/#2)

**한 줄:** 태풍이 MV에 Y2K/「990 사주아이」 픽셀 스티커 오버레이를 입혀 **전체공개 발행**(https://youtu.be/MSuB1J-GthE),
그다음 PD 지시로 **캐릭터 드리프트를 코드로 뽑는 작업** 착수 — i2v-단계 드리프트 레버(Seedance `ref`/`interp` 모드)를
mv_render에 배선(A1) + ref 컷 **러프 스틸** 비용레버(#2). 전부 커밋·main push, **기본 off라 리스크 0**.

## SHIPPED (main, 커밋)
- `10ea0e6`·`f16c541` **Y2K 오버레이** — `scripts/y2k_overlay.py`(소유 ~44 픽셀 스프라이트: 오브젝트/카오모지 텍스트얼굴/
  컬러심볼/텍스트라벨 + `scatter_ring`·`anchor_bubble`·`composite_many`) + 드라이버 `scripts/_mv_taepoong_y2k_overlay.py`
  (per-cut `REC`=대사말풍선×머리좌표×유니크데코). photoreal 위 레이어(**v2v 아님=펫 보존**). 회고 §4.22. 메모리 `y2k_pixel_sticker_overlay`.
- `4e5a8bc` **A1** — `mv_render.render_cut` i2v/interp/ref 모드 디스패치 + `_i2v_ref_images`(승인스틸 + 엔티티 캐노니컬
  leo_real/ryani_real2/taepoong_canonical) + `_is_drift_prone`/`_i2v_mode` + **`MV_I2V_REF_AUTO`** 정책. killsw `MV_I2V_REF_MODE`.
- `46edb04` **#2 러프 스틸** — `mv_still.gen_still(quality=…)` + 드라이버 `do_stills`가 ref 컷에 `quality=low`(env `MV_REF_STILL_QUALITY`).

## ★ A/B 판정 + 비용 정책 (회고 §4.23 C_i2vdriftmodes — 꼭 읽기)
- **스틸 드리프트는 이미 해결**(mv_still ref-lock star-shaped). 구멍은 **i2v 단계**: `--mode i2v`가 첫 프레임만 줘 클립 중간
  정체성 붕괴(철망 환각·엉뚱 동물). Seedance `ref`(Omni, 레퍼 0–9)·`interp`(양끝핀)가 이미 구현됐는데 mv_render가 안 썼음.
- **c04 유료 A/B 1차증거($1)**: 모션/구도는 **i2v가 명확히 우위**(ref는 first_frame 하드핀 못 해 구도상실→태풍이 머리 뭉개짐).
- **PD 비용 판정**: per-frame 품질 아닌 **총비용**으로 보면 ref 수용 — 정체성=캐노니컬이라 **스틸 perfection grind 스킵**(철망 15라운드의 정체).
- **결정(모드는 드리프트 종류로)**: 일반 드리프트→**i2v**(선명, 기본) · 저확률/철망류 구조→**interp**(스틸유지+끝핀, 구도보존) ·
  멀티펫+게스트(태풍이)→**ref**(정체성 조건화, 러프스틸로 저렴). `MV_I2V_REF_AUTO=1`일 때만 자동 ref(기본 0=무영향).
- **docs 메타**: "fast가 ref 지원하나 몰라 유료테스트 필요" = 틀림, **docs가 답한다**(fast=Omni 지원 확정). 돈 쓰기 전 문서부터.

## ▶ 다음 세션 (우선순위)
1. **gpt-image-2 `quality=low` 수용 1-스틸 실확인**(~$0.01, 표준 파라미터라 거의 확실) — #2 end-to-end 확정.
2. **A2 interp 완성** — `render_cut`에 interp 경로 스캐폴딩됨(`cut["last_frame_path"]` 필요), **끝-프레임 생성기**(승인 스틸을
   gpt-image로 재포즈, ref-lock)만 추가. 구도핀 필수 철망류 드문 컷용.
3. **B = 수동→코드 (큰 항목)**: ①드라이버 `_mv_cast` 수동 로스터 → 재사용 `mv_cast`+**엔티티뱅크**(캐릭터+소품+**장소**)로
   승격, Director·게이트·락문구가 한 소스 읽어 solo-WS 락버그 클래스 결정론 차단 ②**Y2K 오버레이 레시피 자동 emit**
   (Director가 Y2K-적합 컨셉에 스티커 스타일+대사 emit, 머리좌표는 Q1 VLM 프레임에서 자동검출 — 지금은 수동 `REC`).
4. **태풍이 ref+러프스틸 v2**(원하면): `MV_I2V_REF_AUTO=1` + 재렌더(유료, PD 승인) → 더 싸게 드리프트-held 버전. 살아있는 회귀테스트.

## 메모리
[[y2k_pixel_sticker_overlay]] [[crossshot_consistency_canonical]] [[reference_analysis_must_be_actual_media]]
[[no_paid_e2e_for_verification]] [[char_taepung_fence]] [[mv_human_in_the_loop]] [[cli_quality_drift_root]]
플랜: `notes/mv_consistency_plan.md`. 모델 모드 가이드: `notes/model_prompting_guides.md` §Seedance.
