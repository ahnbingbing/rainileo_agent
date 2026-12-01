# Session handoff — 2026-11-08 (미스코리아 공개 + 감꼭지 MV 반복 + 타이틀 에이전트 + 웹툰(fal) + 보컬 분석 규율)

**스파인:** PD의 "오리지널 MV" 트랙에서 ① **미스코리아(랴니 리안나) MV를 완성·공개**하고 ② **감꼭지 MV**를
여러 라운드 반복(아직 미완) 하면서, 반복 피드백의 근본을 **프로세스/에이전트화**로 전환했다 — 타이틀 생성
에이전트 신설, 보컬 레퍼런스 실분석 규율, 곡 중복 카탈로그, fal.ai 웹툰 효과. **다음 세션에서 감꼭지 MV를
아래 열린 이슈까지 고쳐 완성**하고, 궁극적으로 이 교훈들을 **MV 제작 에이전트**에 녹인다.

---

## ✅ SHIPPED (이번 세션)
- **미스코리아 MV 공개** — `XCFDI9c6oQg` (public). 이효리 미스코리아 MV를 **고대로 오마주**(흑백 필름룩+엔딩
  컬러는 PD가 빼라 해서 **전체 흑백**; 애니메이션 split-screen 그리드/스트립 "킬포", 리안나 올-화이트 스트릿룩
  오마주 컷, 큰 턱시도 고양이 밴드, 속눈썹 눈빛 클로즈업, 밴드+랴니 360도 카메라 오비트, 폭죽 일관). 곡=**랴니 리안나**
  80s(펑키 디스코, 가사에 "미스코리아" 단어 금지). 설명=랴니=리안나 닮아서 + 이효리 오마주 명시.
- **타이틀 생성 에이전트** `agents/title_writer.py` — PD "매번 같은 템플릿으로 찍지 마라". 곡(스토리·훅·가사·바이브)에
  맞춰 **포맷을 매번 바꿔**(질문형/반전형/의성어형/선언형/대사형) 5안+추천 생성. `call_text_cascade` 사용.
  CLI: `python -m agents.title_writer --title ... --concept ... --lyrics-file ...`.
- **곡 카탈로그** `notes/songs_catalog.md` + 메모리 `songs_catalog_check` — 새 곡 전 grep해 중복 주제 회피
  (놀자놀자·우다다·내소파야 재발명 사고 근본). 미사용 주제 풀(함미하비 pd_notes 기반) 포함.
- **펫 보컬 규율** 메모리 `pet_voice_youthful` — 보아/청하/이찬혁을 **실제 다운+Gemini 분석**(짐작 금지).
  레오 기본 = **이찬혁 초기(2014, 10대) 톤**(더 앳되고 가벼움). **느끼한 성인 크루너 금지**, 과교정 아기목소리도 금지.
  ★Suno는 **아티스트명 거부**(SENSITIVE_WORD_ERROR) → 특성 묘사만. 분석 JSON: `data/tmp/mv/ref/misskorea/voices/`.
- **fal.ai 웹툰 효과** `scripts/_fal_webtoon.py` — 할로윈 때 쓴 Kling O3 v2v 그대로. 컷을 웹툰/만화 스타일 restyle +
  느낌표/임팩트선(질투 코믹 효과). 펫 정체성·모션 유지.
- **검수용 unlisted 드래프트 7개 삭제**(우다다 v4/우다다/Friday v5~v8/Friday, 전부 "(검토용)"). ★교훈: 검수
  드래프트는 **unlisted**지 private 아님(PD는 둘 다 "비공개"라 부름). private 185개=성과낮아 숨긴 일상에피소드라 미삭제.

## 🔄 IN-FLIGHT — 감꼭지 MV (song 확정, MV 미완)
- **곡 확정** = `data/tmp/mv/ref/gamkkokji/song_gamkkokji_final.mp3` (= `song_gamkkokji_early.mp3`, 71s, 이찬혁 초기톤,
  Suno task `502d1a37…` clip0). 가사 = `lyrics_gamkkokji_80s.txt`. 작곡 라레수·작사 함미하비.
- **컨셉**(PD 확정): 3막 — ①레오가 **곶감(말린 감)** 공중 묘기로 가족 박수받는 스타(여러 묘기+사방 박수) →
  ②랴니(암컷·무꼬리)가 **배고픔 아니라 질투**에 떨어진 곶감을 꿀꺽 스틸(레오 스포트라이트 뺏기) → ③라이벌→한 팀.
  코러스 = **엔믹스식 meme 댄스**(던져↕꿀꺽↕질투클로; 실제 NMIXX DICE 안무 Gemini 분석 반영, `data/tmp/mv/ref/nmixx/`).
- **캡션** = Gemini **받아쓰기**로 정확 재정렬(Suno 타임스탬프 드리프트). 실제 구조 판명: **레오 묘기 벌스가 먼저**
  (8~19s "함미가 감꼭지 톡 던지면/슝/묘기 대장"), 코러스 24~39, 랴니 벌스 39~53, 코러스 54~69.
  정렬본: `transcript.json` / `aligned_final.json`.
- **빌드**: `data/tmp/mv/gamkkokji_build.py` (스틸=`gamkkokji_gen_stills.py`, Seedance=`gamkkokji_animate.py`,
  웹툰=`g07_webtoon.mp4`). v3까지 빌드됨(`gamkkokji_mv.mp4`).

## ☐ 감꼭지 MV — 열린 이슈 (PD 2026-11-08, 다음 세션에서 해결)
1. **감(곶감) 크기가 컷마다 달라짐** — 소품 크기 불일치.
2. **곶감이 공중에 멈춘 장면 과다** — Seedance가 catch 모션에서 prop을 얼림(정지). catch샷 과용이 근본.
3. **중간 웹툰(2D) 컷이 겉돈다** — 포토리얼 본편에 단발 2D 삽입이 갑툭튀. (프로토타입은 좋았으나 문맥에서 jarring)
   → 스타일 전환은 **의도적 설계** 필요(전체 톤/전환 장치), 혹은 웹툰 대신 **포토리얼 위 느낌표/효과선 오버레이**로.
4. **재사용 vs 재생성 구분 실패** — 이미 좋은 **댄스 컷(g07/g08)은 그대로 재사용**해야 하는데 워크플로가 뭘 바꾸고
   뭘 유지할지 추적 못 해 불필요 재생성/혼동. → **asset reuse ledger** 필요.
5. **★랴니 캐릭터 드리프트** — 얼굴·발·흰 마킹이 컷마다·실제와 다르고 **얼굴이 과하게 통통**함.
   근본 = **MV 스틸 생성이 `agents/prompts/character_sheets.md`의 상세 랴니 시트를 안 쓰고 짧은 설명만 썼다**
   ("small black Frenchie, no tail, white chin/chest/paws"). character_sheets엔 이미 정답이 있다:
   **슬림 골격·슬림 앞다리·barrel 금지·얼굴 통통 아님·흰 블레이즈(가는 펜슬선)·은회색 주둥이·흰턱→가슴·발끝 흰색·
   목뒤 순검정·무꼬리**. → MV 파이프라인은 **character_sheets 전문을 주입**해야 한다.

## ▶ 다음 세션 NEXT
- 감꼭지 MV를 위 5이슈 고쳐 완성: (a) 곶감 소품 크기 고정+catch샷 줄이고 쥔/바닥 위주, (b) 2D 웹툰은 재설계
  (오버레이형 효과 or 의도적 전환), (c) **character_sheets 전문 주입**으로 랴니 일관성, (d) 변경분만 재생성(ledger).
- 타이틀 확정(에이전트 추천 "감꼭지는 레오 건데… 랴니가 낚아챔?! 🍊🐶") → 공개.
- 중기: 이 교훈들을 **MV 제작 에이전트**로 (설계노트 = `notes/mv_agent_feedback_log.md` 갱신분, 아래 참조).

## 참조
- 회고 `notes/retrospective_2026-05_to_07.md` §MV 반복 교훈(이번 세션 추가분).
- MV 에이전트 설계: `notes/mv_agent_feedback_log.md`(이번 세션 추가분).
- 메모리: `pet_voice_youthful`, `songs_catalog_check`, MEMORY.md.
- 감꼭지 자산: `data/tmp/mv/gamkkokji_*`, `data/tmp/mv/ref/gamkkokji/`. 미스코리아: `data/tmp/mv/ref/misskorea/`.
