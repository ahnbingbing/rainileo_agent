# Session handoff — 2026-11-04 PM (산책냥 MV + Gemini 액션레이어 프로덕션 배선)

**스파인:** PD의 "오리지널 MV" 트랙에서 **산책냥**(레오=남자 고양이 1인칭, 리드줄 산책) 곡·MV를 만들며,
반복된 캡션/선택 결함의 **근본 = 프레임샘플 VLM이 1~2초 동작에 구조적으로 눈이 먼다**는 걸 확인 →
PD "지금 넣어라" 지시로 **Gemini 네이티브 비디오 액션레이어를 프로덕션 RF 선택+캡션에 배선·배포**.

---

## ✅ SHIPPED (배포됨 — main)
- **`c0c7f82`** — Gemini 액션레이어를 프로덕션 RF 선택+캡션에 배선:
  - `agents/clip_actions.py`(신규): `ensure_column`/`store`/`actions_for`/`extract`/`format_actions`,
    킬스위치 **`USE_CLIP_ACTIONS` 기본 ON**, 전부 fail-silent.
  - **캡션** = `cameraman._rf_action_grounded_captions`에 그 컷의 **네이티브 액션 타임라인을 AUTHORITATIVE로 주입**
    (렌더타임 → 백필 불요, video_actions만 있으면 즉시 라이브).
  - **선택** = `asset_embed._asset_doc`에 액션 텍스트 합류(+`build_index` SELECT에 `action_moments` 추가)
    → 클립 검색이 실제 동작으로 매칭. **기존 자산은 백필 + 임베딩 재빌드 후 점등.**
  - `scripts/backfill_actions.py`(신규, idempotent·GCS·recent-first)·`db/migrations/0011_action_moments.sql`·
    `assets.action_moments` 컬럼.
  - AV 레인 무관(Caption Agent/regen) — 의도적 RF-스코프.
- **`f8640f0`** — ★`scripts/video_actions.py` 커밋(엔진이 **git untracked**였음). 이게 없으면 VM에서 액션레이어
  전체가 "No module named 'video_actions'"로 죽고 캡션도 fail-silent로 **프로덕션선 무동작**이었다.

## 🔄 IN-FLIGHT — VM 백필 (마지막에 돌리던 것)
- **목표**: 프로덕션 **선택** 점등을 위해 VM DB의 `action_moments`를 recent-first로 채우기.
- **상태**: `f8640f0` 배포 도착 폴링 후 `sudo -u rianileo`로 `scripts/backfill_actions.py` 재시작하는
  백그라운드 명령을 돌리던 중 (네트워크 끊김). **결과 미확인 — done>0 검증 필요.**
- **검증/재시작 (VM)**:
  ```
  gcloud compute ssh rianileo-brain --zone=asia-northeast3-a --project=rianileo-veo --tunnel-through-iap \
    --command='sudo -u rianileo tail -15 /home/rianileo/bf_actions.log'
  # 안 돌고 있으면 재시작:
  gcloud compute ssh ... --command='sudo -u rianileo bash -c "cd /home/rianileo/rianileo-agent && \
    nohup .venv/bin/python scripts/backfill_actions.py > /home/rianileo/bf_actions.log 2>&1 & echo pid \$!"'
  ```
  - ★**VM 함정 2개(이미 해결, 재현 주의)**: ①VM DB=`rianileo` 0600 → **반드시 `sudo -u rianileo`** 로 실행
    (ssh 유저로는 "unable to open database file"). ②`GOOGLE_API_KEY`는 repo `.env`(load_dotenv)로 들어옴 →
    deploy.env 불요(하드훅이 deploy.env 경로 명령 차단).
  - 백필 끝나면 **선택 점등 마지막 단계**: VM에서 `asset_embed` 임베딩 **재빌드**(`.venv/bin/python -m agents.asset_embed`
    rebuild — 기존 25k 벡터가 액션 텍스트 포함하도록; 증분 빌드는 신규만 함). 비용/시간 큼.

## ☐ 남은 일
- **VM 백필 완주 확인 + asset_embed 재빌드** → 프로덕션 선택이 실제 동작으로 매칭되는지 스팟체크
  (예: "문으로 나가는" 클립을 writer가 찾는지). 캡션 그라운딩은 `f8640f0` 배포됐으면 다음 RF 배치에서 라이브 →
  **다음 00:00 배치 스팟체크**(캡션이 실제 동작과 맞는지·한 마리 누락 사라졌는지).
- **신규 클립 자동화**: 지금은 백필을 수동/타이머로 돌려야 신규 클립이 선택에 반영됨 → launchd/VM timer로
  `backfill_actions` 주기 실행 배선(인입 훅 대신 선택). 미착수.
- **산책냥 MV 재빌드·전달** (PD 수정 3건 반영 남음):
  - cut2 = **집 밖으로 나가는** 클립 = `med_2026_10_21_082357`(스크린도어 나가는 구간 **ss≈11**, 11~15s가 exit).
    Gemini 영상스캔으로 찾음(082355 문나감·082400 창문점프·10_23 계단나감도 going-out). `data/tmp/mv/build_sanchaek.py`의
    cut2 src/ss만 교체.
  - **색보정 아예 제거**(PD "보정 하지 마"): 실사 대부분 HLG(arib-std-b67) → `build_sanchaek.py`의 `HLG_TONEMAP`
    오버라이드를 **중립 hable(eq 없음)** 로 — 지금 건 mobius+eq라 "다 밝다". AV컷(SDR)은 무관.
  - **AV 하네스 두 컷 통일**(완료): finale를 hook 프레임에서 **i2v**로 재생성 = `data/tmp/mv/sanchaek/av/finale2.mp4`
    (하네스 모양 동일). build_sanchaek.py의 finale src를 `finale2.mp4`로 교체하면 됨.
  - 곡 = `data/tmp/mv/song_sanchaek.mp3`(= `sanchaek_A_2`, 앳된 남매 듀엣, PD 확정, **트림 안 함**).
    카라오케 정렬 = `data/tmp/mv/sanchaek_aligned.json`.

## 곡 제작 교훈 (이번 세션, mv_agent_spec 반영됨)
- **레퍼런스는 평판으로 짐작 말고 실제로 받아 분석**(yt-dlp + `video_actions._upload_as` Gemini 오디오/비디오).
  AKMU 다이노소어를 "카니발 뽕짝"으로 넘겨짚어 틀림 → 실제=밝은 앳된 남매 듀엣. 댄스도 공식MV엔 안무 無(서사형)→
  커버안무(`LGrtDOWoHDU`) 분석=사이드스텝+팔펌프.
- **보컬 성별·톤은 화자 캐릭터로**(산책냥=레오 남자 → 앳된 남자 듀엣, "청아한 여성"은 전역 기본값 아님).
- **컨셉당 2곡 = Suno `--all-clips`** · **곡마다 장르·인트로 차별화**(보일러플레이트 복붙 금지, "앞 4음 똑같다"의 근본) ·
  **인트로는 프롬프트+후처리 트림 둘 다**(Gemini vocal_start 검출 → `-ss`+페이드).
- **글리터 금지 뉘앙스 교정**: "촌스러운 싸구려 떡칠"만 금지, 고퀄 녹아든 반짝임은 OK(할로윈엔 골드글리터만 크리스마스틱).

## 핵심 교훈 (회고 **C_actionlayer**, §4.4)
- **결정해 놓고 배선 안 한 개선은 수정이 아니다** — 액션레이어가 몇 달간 FUTURE TODO로만 존재(일회성 MV용).
  소비 스테이지(선택·캡션)에 꽂히기 전까지 갭은 그대로.
- **의존성 배선은 그 의존성이 레포에 커밋되기 전까진 안 끝남** — "로컬에서 됨"이 커밋 상태를 증명하지 않는다
  (video_actions.py untracked → VM 무동작). git-tracked 확인 + 배포 타깃(VM)에서 import까지 검증.
- **운영 진실 = VM DB** — 로컬 백필은 로컬만 채움.

## 참조
- 회고 `notes/retrospective_2026-05_to_07.md` §4.4 **C_actionlayer**(2차 배포함정 포함).
- 메모리 `mv_agent_spec`(액션레이어 SHIPPED + 곡 교훈), `MEMORY.md`.
- 산책냥 빌드 = `data/tmp/mv/build_sanchaek.py` · 레퍼런스 = `data/tmp/mv/ref/` · 곡 아카이브 = `assets/bgm/generated/`.
