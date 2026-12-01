# Session handoff — 2026-11-18

**한 줄:** 「브릴리언 몸값 레오」 MV 스토리보드를 PD 실시간 리뷰로 15컷 완성(gpt-image-2 포토리얼로 통일,
Seedance 직전). 그 과정에서 드러난 ★**더 큰 숙제 = 모델별 프롬프트 최적화 감사**를 다음 세션으로 넘김.

---

## ★★ 다음 세션 메인 TODO — 모델별 프롬프트 최적화 감사 (audit)
**왜:** CLI가 "모델마다 최적 프롬프팅이 다른데 모델별로 확인 안 하고 범용 스타일로 질렀다"가 이번 MV
품질저하(카툰·결함)의 근본. PD 지적 — "스스로 prompt optimization을 못하면, 지금 LLM/모델 쓰는 **모든
곳**에 같은 구멍이 있을 수 있으니 전수 확인 필요." (나노바나나 3원칙도 PD가 알려줘서 안 거지 CLI가 모델
문서 확인해 뽑은 게 아님 — 그게 진짜 문제.)

**할 일 (3단계):**
1. **각 모델 공식 프롬프팅 베스트프랙티스를 실제 리서치**(평판·추측 금지, §3 하드룰과 동일) → 모델별
   레퍼런스 문서로 영속(`notes/model_prompting_guides.md` 신규 제안).
   - 이미지: nano-banana(gemini image) · **gpt-image-2(OpenAI)** · FLUX Kontext/t2i(fal)
   - 영상: Seedance(BytePlus) · Veo(Vertex/Gemini)
   - 텍스트 LLM: Claude(Writer/Director) · Gemini(video_actions) · gpt-4o-mini(캡션 그라운딩)
   - 기타: Suno 곡 스타일
2. **파이프라인의 프롬프트 사이트를 하나씩 그 기준으로 점검·최적화**(안티패턴 제거: 부정 남발·과장황·
   모델 부적합·한 샷에 다). 사이트 목록:
   - 이미지: `gen_still_multiref.py`(nano) · `regen_vtuber_style.py`(nano) · `agents/cameraman.py`
     (OPENAI_IMAGE_MODEL=gpt-image-2 + seedance) · `gen_still_fal.py`/`gen_still_t2i.py`(FLUX) ·
     `_gen_overlay_gemini.py`
   - 영상: `animate_seedance_i2v.py` · `animate_hero_veo3*.py`
   - 텍스트: `agents/writer_director.py` + `agents/prompts/*.md` · `agents/reviewer.py`(Giri) ·
     `video_actions.py`(Gemini) · 캡션 그라운딩(openai_vision) · arc/knowledge · Suno 스타일
3. 레퍼런스를 각 생성기에 **가드처럼 배선**(이번에 `scripts/mv_prompt_guards.py` docstring에 나노바나나
   3원칙 박은 것처럼). 여러 에이전트 병렬 리서치로 가면 빠름.

**효과:** MV뿐 아니라 프로덕션 RF/AV 품질 전반 상승.

### 이번에 이미 확립된 조각 (출발점)
- ★**나노바나나 프롬프팅 3원칙** (PD 2026-11-18, 영속: `scripts/mv_prompt_guards.py` docstring +
  메모리 `mv_generator_prompt_footguns`): ①짧게(주체+행동+배경+스타일) ②부정(NO/NOT) 대신 긍정 묘사
  (bare head/Leo alone) ③한 번에 다 X, 배경→메인→요소 단계적.
- ★**gpt-image-2(OpenAI)가 로컬에서 작동** + 나노바나나보다 압도적 포토리얼(긴 문장·부정에도 강인).
  `images.edit(model="gpt-image-2", image=open(real_ref), prompt=...)`. 메모리 "로컬 OpenAI 이미지 권한無"는
  더 이상 사실 아님. PD가 "애니메이션틱" 싫어하면 **실제 레퍼사진 edit**이 기본.

---

## MV 「브릴리언 몸값 레오」 현재 상태 (Seedance 직전)
- **곡 확정:** `data/tmp/mv/브릴리언_몸값_레오_80s_FINAL.mp3` (72.6s, Suno cover). 레인=힙합 밈 AV.
  훅 "브릴리언 몸값 레오/연봉 십억 줘도 안 아까워"·키아누 consequences·오오오 아웃트로.
- **스토리보드 = gpt-image-2로 통일 확정** (PD "확실히 좋다"). 15컷:
  `data/tmp/mv/brillion/board/*_gpt.png` (+ 09=`09_keanu_v16.png` 썩소 ECU, 10=`10_consequences_gpt2.png`
  존윅 양복+총, 03=`03_verse_glam_gpt2.png`, 15=`15_supercar_v12.png` 오픈카). 최종 시트
  `data/tmp/mv/brillion/STORYBOARD_FINAL_gpt.png`.
- **레시피 영속:** nano 보드 `scripts/mv_brillion_board.py`, gpt 보드 `scripts/mv_brillion_gpt.py`,
  샷리스트/호마주 `notes/mv_brillion_storyboard.md`. 레퍼MV 프레임 bg 템플릿 `data/tmp/mv/brillion/ref/`.
- **레퍼런스(실제 프레임 분석):** NSYNC "Bye Bye Bye"(블루 짐벌룸)·"Pop"(레드스테이지·코믹·사인)·
  John Wick 4(새벽 데드팬). 킬포 = 키아누 consequences(09·10).
- **다음 = Seedance FAST ref-mode 렌더**(돈 드는 렌더 = PD 컨펌 먼저). 컷별 카메라무빙 다양화 계획:
  01 탑다운 하강·04 로우 크레인업·06 360 오빗·09·10 극 슬로우푸시·12 짐벌 회전감·15 차밖→운전석 줌인+
  윙크 엔딩. 캐릭터락(LOCK_L/LOCK_R)·의성어 모션(캣워크/식빵/꾹꾹이/윙크) 주입.

## 이번 세션 교훈 (행동)
- ★**전달 전 자가검수**(PD "너는 검수를 안 하니?"): 매 스틸을 캐릭터 fidelity·해부/고스팅·소품/의상·
  구도요건·종 일관성 체크리스트로 **내가 먼저 리젝·수정한 뒤** 올린다. PD가 기본 결함 잡게 하지 마라.
- ★**PD 레퍼런스는 실제로 받아 봐라**(share.google→google redirect→소스). 썩소/바바야가 다 레퍼로.
- 펫=실제 네발 동물 기본(이족은 전화·바·탱고·존윅 양복 같은 컨셉컷만). 레퍼MV는 다운받아 프레임 분석(§3).

## (배경) 노래/라이선스 스레드 — 이미 메모리에 있음
sunoapi.org=비공식(공개 음원 부적합, 개인청취만), 80초 버전은 잘라붙이기 말고 cover로. 메모리
`song_licensing_sunoapi`·`mv_80s_version_via_cover` 참고. 개인청취 폴더 `~/Music/랴니레오 노래모음`.
