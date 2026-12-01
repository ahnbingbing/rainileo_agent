# Session handoff — 2026-11-12 (RF 렌더 스테이지 타이밍 계측 + 측정 1회)

**스파인:** 핸드오프의 "렌더 9분" 미착수 과제 → RF 파이프라인에 **per-stage 벽시계 계측**을
넣고 **측정 렌더 1회** 돌려 주범을 데이터로 확정. 결과: **4K ffmpeg 재인코드(~41%)와
직렬 VLM 그라운딩(~43%)이 공동 주범**. Giri 리트라이는 이 전체를 ×N 곱하는 승수(이번 측정엔
미포함 — render_card 직접 1회라 Giri 루프 안 탐).

HEAD `8519c76` (작업 미커밋 — PD 커밋 승인 대기).

---

## ✅ 넣은 것 (미커밋, 전부 STAGE_TIMING=1 게이트라 기본 no-op)

| 파일 | 내용 |
|---|---|
| `agents/stage_timing.py` (신규) | 경량 스테이지 타이머. `stage(name)` 컨텍스트매니저 + `record()` + `dump()`. **thread-local 누적**(동시 렌더 GRAMMAR_RENDER_CONCURRENCY 안 섞임). `STAGE_TIMING=1`일 때만 동작(기본 no-op). dump=느린순 정렬+%+총합. |
| `agents/cameraman.py` `_run()` | 모든 서브프로세스(ffmpeg trim/burn/assembly/bumper) 자동 계측 — step 접두(`:emoji: [1c/3]`) 벗겨 `run:<이름>`으로 ledger 기록. (★`re.sub` 백슬래시 과이스케이프 버그 한 번 냈다 고침 — raw string엔 `\s` 단일백슬래시) |
| `agents/cameraman.py` `run_real_footage_pipeline()` | 진입에 `_st.reset()`, 각 스테이지 `with _st.stage(...)` 래핑(prerender/editor/trim/face-gate/tail-trim/coherence/grounded-truth/action-grounded/reconcile/grounding-gate/punchup/fade), return 직전 `_st.dump("RF pipeline")`. |
| `agents/producer.py` `_render_realfootage_direct()` | render_card vs Giri 분리 타이머 → `STAGE_TIMING=1`이면 `attempt split: render_card Xs · giri-review Ys` 로그. |

측정 러너(임시): `/tmp/measure_rf.py <card_id>` — `STAGE_TIMING=1 PYTHONPATH=<repo> .venv/bin/python
/tmp/measure_rf.py <card>` (★주의: 스크립트가 /tmp에 있으면 PYTHONPATH 꼭 줘야 `agents` import됨).
로그: `/tmp/rf_timing.log`.

---

## 📊 측정 결과 (card `7caa60ec` 재렌더, 4컷 RF, 총 727.9s 계측 / 646.7s 벽시계)

```
110.0s 15.1%  1:trim-clips(ffmpeg)            ← 4K 디코드/재인코드
105.7s 14.5%  run:Final assembly              ← 4K 재인코드 (xfade+BGM+범퍼 concat)
 90.0s 12.4%  1b:caption-grounding-gate(VLM)  ← gemini AFC 직렬 per-frame
 80.1s 11.0%  1b:action-grounded-captions     ← video VLM 직렬 (이미 RF_CAPTION_CONCURRENCY 병렬화됐는데도 80s)
 72.5s 10.0%  1a:subject-tail-trim(VLM)       ← gemini 직렬 ~20콜, 게이트 발화율 낮음(ROI 나쁨)
 68.4s  9.4%  run:Burning captions(ffmpeg)    ← 4K 재인코드
 45.4s  6.2%  1b:grounded-truth(gpt-4o-mini)
 37.9s/29.2s/23.2s/12.3s  run:Trim cutN        ← 위 trim 110s의 내역
 27.9s  3.8%  1a:face-gate(VLM)
 14.7s  2.0%  1c:fade-out-ending(ffmpeg)
 6.6s editor-LLM · 3.5s punchup · 0.6s coherence · 0 prerender/reconcile(OFF)
```

**카테고리 합산:**
- **ffmpeg 4K (trim+burn+assembly+fade) ≈ 299s (41%)**
- **직렬 VLM 그라운딩 (grounding-gate+action+tail-trim+grounded-truth+face-gate) ≈ 315s (43%)**
- LLM(editor+punchup) ≈ 10s

→ **세 가설 중 "Giri 리트라이"는 이 측정엔 없지만**(승수), **"4K 디코드"와 "직렬 그라운딩"
둘 다 참이고 거의 동률.** 단일 최대 스테이지=trim 110s·assembly 106s(둘 다 ffmpeg 4K).
카테고리 최대=VLM 그라운딩 패밀리.

---

## 🎯 다음(타깃 수정) — ROI 순

1. **★ffmpeg 프록시-다운스케일 선처리 (최대 레버, 안전).** 출력은 어차피 720×1280 9:16인데
   trim·burn·assembly가 전부 **근4K 프레임을 재인코드**(110+68+106=284s). trim 단계에서 한 번
   720×1280로 내리면(이미 전처리 컨벤션 존재) 이후 burn/assembly가 작은 프레임만 만짐 → 수백초
   절감 예상. 품질=쇼츠 9:16이라 손실 거의 없음. 리스크=색/HDR 태그(CLAUDE.md HLG bt709 주의).
2. **직렬 VLM 그라운딩 중복/병렬.** face-gate·tail-trim·grounded-truth·action·grounding-gate가
   **각자 독립적으로 gemini에 프레임/영상 샘플**(AFC max 10 콜 로그 수십 개 직렬). (a) 컷 간 병렬화를
   나머지 스테이지에도 확대(action은 이미 RF_CAPTION_CONCURRENCY), (b) **subject-tail-trim 72s는
   발화율 낮은 게이트라 ROI 최악 — 샘플 수 축소 or 조건부 스킵 1순위**, (c) 한 번의 VLM 패스로
   여러 게이트 공유 검토.
3. **Giri 리트라이 승수**(이번 미측정): `_render_realfootage_with_retry`가 실패 시 이 727s 전체를
   재실행. producer의 `attempt split` 로그로 실제 배치에서 몇 회 도는지 확인 필요 — 리트라이 1회가
   곧 +12분. 캡션 경로 통일(de7a046) 이후 Giri 통과율 올랐으면 승수 자연 감소.

## 재현 메모
- 측정: `STAGE_TIMING=1 PYTHONPATH=<repo> .venv/bin/python /tmp/measure_rf.py 7caa60ec`
- 이 카드는 로컬 DB에 cuts 있고 클립(920개 로컬) 존재 → 로컬 렌더 OK. "0 assets"는 use_brain=False
  concept 미전달이라 뜨지만 cuts로 정상 렌더됨.
- 프로덕션은 VM. 계측은 기본 OFF(STAGE_TIMING 미설정)라 배포해도 무해.
