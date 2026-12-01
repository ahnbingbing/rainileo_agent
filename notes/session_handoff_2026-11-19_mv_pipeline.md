# Session handoff — 2026-11-19 · MV 자동생성 파이프라인 착수

**한 줄:** 다중 에이전트 MV 파이프라인을 **설계 승인 → Phase A 백본 → 진짜 E2E 한 편(slug `mv01`) 착수**까지.
discovery(컨셉 발굴)·song(Suno)·director까지 돌렸고, **PD 핵심 교정 = RF/AV는 콘텐츠 출처가 정하고 파이프라인
START에 결정**을 배선 중. **전부 로컬·미커밋.** 상세 설계 = `~/.claude/plans/wiggly-mixing-brook.md`,
살아있는 메모리 = `mv_pipeline_build`, 피드백 원장 = `notes/mv_agent_feedback_log.md`.

---

## 지금 상태 (slug `mv01` = 「몸풀기 챔피언스: 랴니 vs 레오」)

`data/tmp/mv/mv01/manifest.json`가 진실. 스테이지 진행:
- **0 discovery ✅** — 에이전트가 함미하비 pd_notes에서 컨셉 4개 발굴 → **PD 선정 [2] 몸풀기 챔피언스**
  (dance 밈, **origin=real_story → rf_weight=rf_heavy** 레트로핏됨).
- **1 song ✅** — 작사(의성어·줄별 subject)+Suno 4테이크. **PD 선정 = B안 s2t1 (task 6f827731, 펑키 힙합)**.
  곡: `data/tmp/mv/mv01/song/style2.mp3`. ★CLI는 A안(큐트댄스팝)으로 넘겨짚어 틀림(안 듣고 장르라벨 판단).
  PD 교정="댄스는 좋아, A가 너무 뽕삘". **과잉일반화 금지**(1포인트로 "항상 힙합" 룰 X).
- **2 align** — 미실행(karaoke_lines 비어있음). gen_song 후 `mv_align.align_lines`로.
- **3 reference** — 옵션 소프트스킵(현재).
- **4 director ✅(구버전)** — 15컷 AV 큐시트 저장돼 있으나 **stale**(`_av_board_stale=true`). RF/AV 라우팅으로 **재실행 필요**.
- **5 board** — AV 샘플 3컷만 생성(`data/tmp/mv/mv01/stills/c02,c04,c12_v01.png`). 자가QC=캐릭터 일관성 잠김
  (무꼬리·마킹·종·사이즈 OK), gpt-image-2가 특정포즈 약함(c02 개구리 안나옴).
- 6 render / 7 assemble / 8 qc — 미착수.

---

## ★ 지금 하던 일 (IN-PROGRESS, 여기서 멈춤)

**Director를 RF/AV 라우팅으로 바꾸는 중 — 코드는 일관 상태(안 깨짐), 하지만 mv01엔 아직 재적용 안 함.**
- `agents/mv_director.py` `direct_cuts(concept, lyrics_data, rf_weight, *, music_genre, n_cuts)` = 각 컷에
  `cut_type`('rf'|'av') + RF컷엔 `clip_query`(라이브러리 검색어) / AV컷엔 `still_prompt`+`motion_prompt` 출력.
  rf_heavy면 대부분 RF, 컨셉/무대/타이틀만 AV.
- `mv_producer.stage_director`도 rf_weight/music_genre 넘기고 `cut_type`→`still_strategy`(rf→real_footage) 매핑하게 수정됨.
- **아직 안 함:** mv01에 director 재실행(stale 15 AV컷 교체) + **RF 클립 매처 미빌드**.

---

## 다음 할 일 (순서대로)

1. **mv01 director 재실행(RF/AV 라우팅)** — `_av_board_stale` 때문에 cuts 비우고 재생성:
   ```
   .venv/bin/python - <<'PY'
   from agents import mv_producer as mp
   m=mp.load_manifest("mv01"); m["cuts"]=[]; m["stage"]="reference"; mp.save_manifest(m)
   m=mp.stage_director(m, print, dry_run=False); m["stage"]="director"; mp.save_manifest(m)
   PY
   ```
   → RF 컷(개구리/뒹굴/play)·AV 컷(챔피언 무대/타이틀) 분리 확인.
2. **★RF 클립 매처 빌드(핵심, 미빌드)** — RF 컷마다 `clip_query`로 실제 클립+순간 찾기. **기존 RF 인프라 재사용**:
   `asset_embed.find_similar(query, kind='video', subject=...)` → 후보 → `video_actions.actions(clip)` 또는
   `clip_actions`로 액션 타임스탬프 → 비트에 맞는 트림창(start/dur) → `cameraman._ensure_local(file_path, source_uuid)`로
   GCS fetch. 컷에 `{rf_clip, rf_trim_start, rf_trim_dur}` 저장. (확인된 소스: 개구리/누움=med_2026_08_06_094818,
   엎드림/뒹굴=med_2026_07_04_021636[72.8s], 레오 belly play=med_2026_05_22_190531, 랴니 playbow=med_2016_07_12,
   랴니 배까고네발=med_2017_02_18.)
3. **board 하이브리드** — RF컷=매처 결과(스틸 불필요), AV컷=`scripts/mv_still`(gpt-image-2 ref-lock). 컨택트시트 → **still_qc 게이트**(PD 확인).
4. **render** — RF컷=실클립 트림(CFR/색), AV컷=Seedance(Phase B ref-lock seam 추출 필요 — cameraman 600줄, AV 회귀렌더 게이트).
5. **타이틀** — 곡 무드→**비주얼 아트 레퍼런스 검색**→디자인 생산(PD 강조, 폰트토글 아님). `mv_title_card`+`title_writer` 재사용.
6. **assemble**(make_mv, 혼합클립 지원 검증됨) → **qc** → PD 최종.

---

## 이번 세션 확립된 PD 원칙 (어기지 말 것)

- **RF/AV = 콘텐츠 출처**(곡 장르 아님): real_story→RF위주, concept_shot→AV위주. **파이프라인 START(discovery)에서 결정**→propagate. (산책냥처럼 MV는 RF 섞는다.)
- **PD-판단 캡처 = collect now, rubric later**: `mv_producer.log_pd_decision`→`notes/mv_pd_decisions.jsonl`(깃추적)+`pd_selections`(lane='mv'). raw만 모으고 **조숙한 일반화·제너레이터 주입 금지**. 나중에 `pd_taste.taste_digest(lane='mv')`로 루브릭. (PD "한동안 저장→나중에 루브릭".)
- **가짜 데모 금지** — 무관한 friday 짜깁기를 "E2E"라 포장한 실수(PD 지적). 영상은 ref-lock 실캐릭터+실footage+디자인 타이틀로만 PD께.
- **전달 전 자가검수** — 매 산출물을 캐릭터 fidelity/포즈/해부로 내가 먼저 QC. 깨진 걸 알면서 내밀지 마라.
- **안 듣고/안 보고 짐작 금지** — 곡은 Gemini로 실제 분석, 레퍼는 실제 프레임(§8.6). CLI가 또 넘겨짚음(song A안).
- **기존 재사용, 새 빌더 금지** — pd_taste·find_similar·cameraman ref-lock·make_mv·mv_prompt_guards 등.

---

## 이번 세션 만든/고친 파일 (전부 미커밋)

- 신규: `agents/mv_producer.py`(오케스트레이터·manifest·원장·게이트·resume·log_pd_decision), `agents/mv_discovery.py`(Stage0+origin/rf_weight 축), `agents/mv_songwriter.py`(Stage1a), `agents/mv_director.py`(Stage4 RF/AV 라우팅), `scripts/mv_align.py`(Stage2), `scripts/mv_still.py`(Stage5 gpt-image-2 ref-lock), `notes/mv_pd_decisions.jsonl`(PD 판단 코퍼스).
- 데이터: `data/tmp/mv/mv01/`(manifest·song 4테이크·stills 3컷·rf_frames), `assets/bgm/generated/`(곡 아카이브 2개, +manifest.jsonl).
- ★미결정: MV 곡 아카이브 위치(현재 공용 `assets/bgm/generated/` — cameraman 에피소드 BGM 풀과 섞임). CLI 제안=MV곡은 별도 폴더로 빼기. PD 확인 대기.

## 운영/환경 주의
- **키는 전부 로컬 .env에 있음**(SUNO/GOOGLE/BYTEPLUS/FAL/OPENAI). 단 **`load_dotenv(ROOT/".env")` 명시경로**로 로드해야 보임 — bare `load_dotenv()`는 못 잡음(CLI가 "키 MISSING"으로 오판했던 버그, mv_producer에 배선 완료).
- 커밋/배포는 **PD 승인 후**. 배포=`git push origin main`(VM deploy.timer). 프로덕션 진실=VM, 로컬 DB stale.
- 실행 파이썬 = `.venv/bin/python`. 스크립트는 `python -m scripts.mv_still`(모듈로, agents import 위해).
