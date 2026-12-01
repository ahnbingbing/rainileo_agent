# Session handoff — 2026-11-23 · MV 파이프라인 E2E 2회차(mv02 공개) + 피드백 영속화

**한 줄:** MV 파이프라인 **E2E 2편째(mv02 「따끈바닥 드림」, 겨울 온돌 컨셉)**를 완주해 **11/21 13:00 KST 공개**(`3haEnr4jsy4`)까지 끝냈고,
그 과정에서 **E2E가 버그 3건을 잡아 고쳤으며**, PD 실시청 피드백 2건(랴니 슬렌더 드리프트·가사 문자 그라운딩)을 **파이프라인에 영속 반영**했다.
**아직 전부 로컬·미커밋.** PD가 **커밋/배포는 보류**("아직은 안돼, 한번 더 해봐야해") → **mv03 E2E 1편 더** 돌리는 중(discovery까지 완료, concept_pick 게이트 대기).
이전 핸드오프 = `notes/session_handoff_2026-11-20_mv_pipeline.md`(이 문서가 최신).

---

## 지금 상태

### mv02 「따끈바닥 드림」 ✅ 공개 완료
- **공개**: `3haEnr4jsy4` (예약 publishAt `2026-11-21T04:00:00Z` = 11/21 13:00 KST, 검증 통과 — 이미 라이브).
  - YouTube 제목: `겨울엔 뜨뜻한 바닥에 다 모여요 🍠 (랴니는 고구마 러버)` · 크레딧: 작곡 라레수 · 작사 함미하비.
  - 수동 업로드라 **VM DB card 없는 orphan**(측정/반딧 비추적). 성과는 analytics 직접조회로만.
- 컨셉(PD 직접 지시): 겨울 보일러 틀면 각자 자리(레오 식탁의자/랴니 소파)에서 거실 바닥으로 모여 몸 지짐 — 랴니는 고구마 러버(레오는 무관심).
- 곡: s1t2 A안 어쿠스틱 포크(53.6s), 가사 함미하비 톤. **하이브리드**(RF 2컷 c08·c12 + AV 12컷, 겨울-코지 온돌 룩).
- 킬포(PD 지시): **c09 = 바닥에 누워 기타 치고 노래, 오버헤드(top-down) 앵글**(AV 히어로컷).
- `data/tmp/mv/mv02/manifest.json` = 진실, stage=qc, youtube_video_id 기록됨. 완성본 `mv02.mp4`(55.3s).

### mv03 E2E (진행 중 — 다음 세션 재개 지점)
- `.venv/bin/python -m agents.mv_producer --slug mv03` → **discovery 완료, concept_pick 게이트 PAUSE**.
- 후보 4개(전부 real_story/rf_heavy): [0]선풍기 뒹굴 [1]취향별 간식 [2]레오 매복/배까기 [3]물가(물마니아 랴니 vs 구경꾼 레오).
- **PD가 고르거나(--pick-concept N) 새 컨셉을 theme으로 줄 수 있음**(mv02는 PD가 겨울 컨셉 직접 줘서 `--no-resume --theme`로 재생성 후 [0] pick).
- ★이번 E2E의 목적 = 이번 세션 수정들이 **손 안 대고** 도는지 검증(아래 "고친 것" 전부).

---

## ★ 이번 세션 E2E가 잡아 고친 버그 3건 (전부 로컬·미커밋)

1. **`agents/mv_rf_matcher.py:set_cut_durations` IndexError 크래시** — 컷>가사줄일 때(Director가 인트로여백/애드리브/엔딩 컷을 정당히 추가) `ptr`이 karaoke 끝을 넘어 `kl[best_i]` 터짐. → tail 컷들을 마지막 매칭 이후 남은 곡시간에 **균등 분배**하도록 수정. **컷>가사줄은 정상 케이스.**
2. **`scripts/make_mv.py` 곡이 범퍼까지 루프 → 끝에 첫소절 재생** — 라인 ~370 `-stream_loop -1`이 곡(53.6s)을 영상 총길이(55.3s=body+범퍼)에 맞춰 루프 → 범퍼 구간에 **첫 소절 "지글지글" 재생**(PD "마지막에 첫소절로 돌아간다"). 전사로 "지글" 확인 → **`apad` 무음 패딩**으로 교체(곡 1회 재생 후 무음, afade-out이 자연 taper). 캡션은 **곡-시간 절대 오버레이**라 컷 트림은 캡션 싱크를 깨뜨림 → 루프 제거가 정답. 전 MV 영속.
3. **`cut_type` 플립 시 `still_strategy` 미동기화** — RF→AV 플립했는데 still_strategy='real_footage'면 `mv_still --all`이 스틸 스킵·board 게이트가 오판. → 하이브리드 플립 시 **cut_type↔still_strategy 동기화**(av→av_ref_lock, rf→real_footage) 필수.

## ★ 타이틀 버그 (PD "'끈'의 ㅡ에 갈색 테두리 빠짐")
- `scripts/mv_title_card.py make_title_card` — PIL `stroke_fill`이 **얇은 가로획(ㅡ)의 외곽선을 인접 글자 채움에 뺏김**(나눔펜 손글씨). → `centered()`를 **8방향 수동 아웃라인**(링 스탬프)으로 교체해 모든 획에 균일 테두리 보장. warm/cream/soul/pop/mono 전 무드 적용(strictly better).

## ★ PD 실시청 피드백 2건 → 파이프라인 영속(review-learning, "이 영상은 그대로 두되 파이프라인에 녹여라")

1. **랴니 캐릭터 드리프트 = 슬렌더 fine-boned인데 스토키 standard 불독+두꺼운 마킹으로 드리프트**
   - ★정합성 감사가 **모순 발견**: `character_sheets.md` 상세 Body(가는 다리·좁은 늑골·refined)는 슬렌더로 쓰면서 line 63·78·197은 **"stockier/broader"**로 반대. 압축 identity(mv_still RYA)는 "SLIM" 한 단어뿐이라 gpt-image가 스토키로 드리프트.
   - 수정: 세 구절 전부 **supersede**(랴니=slender fine-boned, 단 lanky/whippet 아님) + `scripts/mv_still.py` RYA 블록에 슬렌더 디테일(가는 다리·좁은 늑골·refined feminine face, NOT stocky standard)+마킹 얇기(블레이즈 연필폭, 턱/가슴 small neat, never thick/wide) 강화. 모순 0 확인, 테스트 스틸로 개선 검증(mv02는 안 건드림).
2. **가사-문자-그라운딩 = "식탁 위"인데 레오가 의자 위**
   - `agents/mv_director.py` 콘티 규칙에 추가(주인공 매칭과 한 쌍): still_prompt/clip_query는 가사 줄의 구체물(장소·사물·누가 어디)을 **문자 그대로**, 더 안전한 근사치 대체 금지("식탁 위"=식탁 상판, "고구마"=진짜 군고구마).
- 둘 다 메모리 `mv_character_consistency_lock` + **PD corpus**(`notes/pd_corpus.jsonl`, Giri 체커도 학습) 기록 완료.

---

## 커밋/배포 — PD 보류 중, mv03 E2E 후 결정

PD: "아직은 안돼. 한번 더 해봐야해." → **mv03 E2E 완주 후** #3 커밋/배포 재논의.
커밋 시 `pipeline-change-impact` + `merge-retrospective` 스킬 돌리고 `git push origin main`(VM deploy.timer).

**이번 세션 미커밋 변경(blast 추적용):**
- 신규(미추적): `agents/mv_rf_matcher.py`, `scripts/mv_still.py`, `agents/mv_director.py`, `agents/mv_producer.py`(+이전 세션 신규 전부).
- 수정(M): `scripts/make_mv.py`(apad), `scripts/mv_title_card.py`(outline), `agents/prompts/character_sheets.md`(슬렌더 supersede), `notes/pd_corpus.jsonl`(2건).

---

## 교훈 (이번 세션)
- **E2E는 "손 안 대고 도는지"가 목적** — PD가 이걸 반복 요구하는 이유 = E2E가 실제로 버그 3건을 드러냄(크래시·곡루프·스킵). 통계·dry-run으로는 안 보임, 끝까지 돌려야 보인다.
- **RF-heavy 컨셉은 로컬 인덱스가 blind** → rf_match 그라운딩이 want≠got 대량 플래그(mv02는 겨울/고구마/보일러 실footage 없음+여름클립 역행). 핸드오프 디폴트 = **하이브리드/AV 플립**(강한 실매칭만 RF 유지). RF 백본 제대로 살리려면 VM 인덱스 필요.
- **캡션은 컷 경계가 아니라 곡-시간에 절대 오버레이** — 그래서 "body 트림해서 길이 맞춰"는 캡션을 desync시킨다. 길이/루프 문제는 오디오 레이어에서 풀어라.
- **정합성 감사 필수**(review-learning): 새 PD 노트가 기존 프롬프트와 충돌하면 전수 grep→supersede. character_sheets의 "stockier"는 3곳에 흩어져 있었다(63·78·197) — 한 곳만 고치면 모순 잔존.

## 운영 주의 (변동 없음)
- 키는 로컬 `.env`, `load_dotenv(ROOT/".env")` 명시경로. 실행 = `.venv/bin/python`, 스크립트는 `python -m scripts.xxx`.
- 공개 업로드 = 되돌리기 어려움 → PD 명시 승인 있을 때만(mv02는 "내일 1시 예약" 명시).
- 살아있는 메모리 = `mv_pipeline_build`, `mv_character_consistency_lock`(슬렌더+가사그라운딩 추가됨), `cli_quality_drift_root`.
- 피드백 원장 = `notes/mv_agent_feedback_log.md`, PD 판단 코퍼스 = `notes/pd_corpus.jsonl`.

## 다음 세션 할 일
1. **mv03 E2E 재개** — concept_pick부터(PD pick 또는 새 theme). 전 스테이지 **손 안 대고** 도는지 검증(특히 set_cut_durations·make_mv·타이틀·랴니 슬렌더·가사 그라운딩).
   ```
   .venv/bin/python -m agents.mv_producer --slug mv03 --pick-concept N --reason "..."   # 또는 --no-resume --theme "..."
   ```
2. **그 뒤 #3 커밋/배포 결정**(PD). 커밋 시 두 스킬 + `git push`.
