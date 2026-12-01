# Session handoff — 2026-11-20 · MV 파이프라인 완주 + mv01 공개

**한 줄:** 다중 에이전트 MV 파이프라인을 **discovery→…→render→assemble→qc 전 스테이지 빌드·배선**까지 완주하고,
첫 실전 1편 `mv01` 「몸풀기 챔피언스: 랴니 vs 레오」를 **PD 피드백 전수 반영 → 유튜브 공개 업로드**까지 끝냄
(`GibUpr27j_U`, public). **전부 로컬·미커밋.** 이전 핸드오프 = `notes/session_handoff_2026-11-19_mv_pipeline.md`(이 문서가 최신).

---

## 지금 상태 — mv01 = 「몸풀기 챔피언스」 ✅ 공개 완료

- **공개**: https://youtube.com/shorts/GibUpr27j_U (privacy=public, PD 즉시공개 지시)
  - 제목: `개구리 스트레칭 vs 배 까기? 몸풀기 대결 결과는! 🏆` · 크레딧: 작곡 라레수 · 작사 함미하비
  - ★수동 업로드라 **VM DB card 없는 orphan**(airs OK, 측정/반딧 비추적). 성과는 analytics 직접조회로만.
- `data/tmp/mv/mv01/manifest.json`가 진실. stage=qc, youtube_video_id 기록됨.
- 완성본: `data/tmp/mv/mv01/mv01.mp4` (61.8s, 15컷 전부 AV, 1080x1920/30fps/bt709).

---

## ★ 이번 세션에 빌드한 파이프라인 (전부 로컬·미커밋)

9스테이지 자동 디스패치(`agents/mv_producer.py` `run_mv` + 게이트/resume). STAGE_ORDER:
`discovery → song → align → reference → director → rf_match → board → render → assemble → qc`

**신규 파일:**
- `agents/mv_rf_matcher.py` — **RF 클립 매처(핸드오프의 "미빌드 핵심")**. `find_similar(query,kind=video,subject)`
  → `cameraman._ensure_local`(GCS 페치) → `video_actions.actions`(Gemini 액션 그라운딩) → 비트동기 트림창.
  `set_cut_durations`(karaoke 비트에서 컷 길이 뽑아 바디가 곡에 타일). `rf_clip_hint` 검증클립 오버라이드.
  rf_match 스테이지로 배선(`stage_rf_match`).
- `scripts/mv_render.py` — **Phase B AV 렌더(manifest-driven, brillion 패턴 재사용)**. 각 AV 스틸 → Seedance
  FAST i2v. 모션프롬프트 composer = director motion + 카메라 pacing + **긍정형 char-lock**(무꼬리/고양이꼬리)
  + 풋건 새니타이저(`arms→front/back legs`, confetti/glitter strip). `stage_render`가 호출.
- `scripts/mv_title_card.py`(M) — **`make_midcentury_card`** 신설: 둥근 주아체(BMJUA) + 체커보드 트림 +
  머스터드/틸/크림 + 선버스트. `auto_card`가 mid-century/mod/retro 스타일에 라우팅.
- `agents/mv_producer.py` — stage_rf_match/stage_render 추가, RF컷=실클립 no-op(make_mv 인라인 트림),
  assemble fill 로직 수정(슬롯>4.8s만 time-scale, 짧은컷 speed-warp 방지), title/youtube_video_id 필드.
- `agents/mv_director.py` — RF/AV 라우팅(rf_weight) + `genre_lane` NameError 수정.
- `scripts/mv_still.py`(M) — `build_prompt(style=)` 아트디렉션 주입, `rf_thumb`/`build_board_sheet`(하이브리드
  컨택트시트), RF컷 스틸 스킵, **사이즈=랴니 French bulldog 약간 큼**(기존 comparable 교정, PD 11/19).
- 기존 신규(11/19): `agents/mv_discovery.py`·`mv_songwriter.py`·`scripts/mv_align.py`·`notes/mv_pd_decisions.jsonl`.

---

## 이번 세션 확립된 PD 원칙/교훈 (어기지 말 것)

- **RF/AV = 콘텐츠 출처가 START에 결정**(real_story→RF위주/concept_shot→AV위주). ★단, **그라운딩으로 검증하라**:
  mv01은 real_story/rf_heavy로 라벨됐지만 **11 RF컷 그라운딩하니 7/11이 want≠got 대체물**(개구리스트레치=하품,
  꼬리잡기=없음, both싱크=단일펫). 근본 = ①**로컬 임베딩 인덱스 stale**(최근 never-used footage에 blind;
  VM이 ground truth) ②지어낸 댄스배틀 컨셉이 실footage로 안 받쳐짐. → **PD 결정: av_heavy 플립**(지어낸 컨셉=AV).
  매처는 의도대로 작동(그라운딩이 대체를 잡아낸 게 핵심 가치).
- **AV 스틸 self-QC는 전수로**: 초기에 c02/c06/c12만 스팟체크→c01 이족 face-off 놓침. **컨택트시트 저해상도로
  판단 금지, 각 컷 full-res로**. 이족 의인화는 NG(펫=실제 네발 기본; 치어댄스처럼 PD가 명시 요청한 컷만 예외).
- **Seedance 모더레이션 false-flag**(`OutputVideoSensitiveContentDetected`): 4분할 그리드 + 뒤태 포즈가 트리거.
  → 단일 깨끗한 샷으로 재생성하면 통과.
- **타이틀**(PD 반복 지적, 메모리 영속): ①무드 맞는 **디자인**(경양식을 펑키댄스에 쓰면 거부 → 미드센츄리 모드 신설)
  ②**위치 상단, 펫 가리지 마라**(펫은 보통 중앙·하단; `make_midcentury_card` vpos=0.20 기본). 전달 전 **cut1 위에
  합성해 안 가리는지 셀프QC**(ffmpeg overlay 1프레임).
- **치어리더 킬포 수렴**(6라운드): 매칭스커트=어색 → 랴니 치어원피스+레오 져지 → **랴니 앉은자세**(이족 서기=어정쩡)
  → 레오 발 **옷 밖**(민소매) → **랴니>레오 사알짝 큼** → **얇은 블레이즈**. PD 레퍼런스(share.google→소스이미지)로
  의상 미감 캘리브레이션. **자잘한 수정은 그 컷 스틸만 재생성→그 컷만 재애니→같은 매니페스트 재assemble**(싸고 빠름).
- **배치 save race 주의**: 백그라운드 배치가 끝에 `save_manifest`로 중간 수동편집(title·c01)을 클로버함.
  배치 후 재설정 필요. (더 깔끔한 수정 = 스테이지 함수가 수동편집과 안 싸우게.)

---

## 다음 세션 할 일 (PD 지시)

1. **E2E 한 편 더 돌려라**(PD: "3번[커밋/배포]은 한번 더 e2e 돌리고 생각"). 새 slug로 `run_mv` 전 스테이지
   파이프라인 검증 — 특히 rf_match 그라운딩, Seedance 렌더, 타이틀 상단배치, fill 로직이 **손 안 대고** 도는지.
   ```
   .venv/bin/python -m agents.mv_producer --slug mv02 --theme "<주제>"   # 게이트에서 PAUSE→pick/pass로 진행
   ```
2. **그 뒤 #3 커밋/배포 결정**(PD 보류 중). 커밋 시 `pipeline-change-impact` + `merge-retrospective` 스킬 돌리고,
   배포=`git push origin main`(VM deploy.timer). 미커밋 신규 파일 목록 = 위 "빌드한 파이프라인" 섹션.
3. **(옵션) mv01 다른 both-컷 사이즈 통일** — c08만 "랴니 사알짝 크게", 나머지 투샷(c01/c06/c07/c09/c12/c13/c14/c15)은
   comparable로 렌더됨. 엄격 일관성 원하면 재롤(차이 미세, PD가 보류).
4. **RF 매처 품질 = VM 인덱스 의존** — 로컬 인덱스가 최근 never-used에 blind라 RF-heavy MV면 좋은 실클립 못 찾음.
   VM(ground truth) 인덱스로 돌리거나 로컬 인덱스 재빌드 후에야 RF 백본이 제대로 산다. (mv01은 그래서 all-AV로 감.)

---

## 운영 주의 (변동 없음)
- 키는 로컬 `.env`, **`load_dotenv(ROOT/".env")` 명시경로** 로드 필수(mv_producer 배선됨).
- 실행 = `.venv/bin/python`. 스크립트는 `python -m scripts.mv_render` 식 모듈로.
- 공개 업로드 = 아웃바운드/되돌리기 어려움 → PD 명시 승인 있을 때만(mv01은 "바로 지금 공개" 명시).
- 살아있는 메모리 = `mv_pipeline_build`, `mv_character_consistency_lock`(타이틀 위치/사이즈 교정 포함),
  `cli_quality_drift_root`. 피드백 원장 = `notes/mv_agent_feedback_log.md`, PD 판단 코퍼스 = `notes/mv_pd_decisions.jsonl`.
