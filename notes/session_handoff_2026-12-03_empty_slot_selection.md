# Session handoff — 2026-12-03 · 빈 슬롯 근본연쇄 (선택 과격 ≠ 공급 부족) + lockstep 드리프트

**한 줄:** "12/4=1·12/5=2 슬롯밖에 없다"에서 출발 → 빈 슬롯은 **공급(신선 재료)이 아니라 선택/쿨다운이 과격한 것**
이라는 PD 다회 교정을 (또) 재확인하며, 필터 근본 5겹을 배포하고 카나리 재렌더로 **진짜 blocker(재사용 게이트
lockstep 드리프트)**를 특정해 고쳤다. "신선 부족"은 **금지어**로 못박음.

## 관통 원칙 (이 세션)
1. **"신선/재료 부족"은 금지어 (PD "몇 세션째·절대 말하지 말기").** 풀엔 never-used 수천 상존. 슬롯이 안 차면
   선택/쿨다운이 과격한 것. 추측 금지 → 선택 로직 + Giri **반려 사유**(점수 아닌 텍스트)를 로그로 읽어라.
   [[never_say_fresh_material_shortage]] [[empty_slot_fresh_exhaustion_neverused]]
2. **"빈 슬롯"은 두 모드 (둘 다 선택).** ①선택이 신선 과잉배제→렌더 전 빔 ②선택이 길이 맞추려 재사용/과격배제→
   Giri 결정론 게이트 cap→렌더됐는데 반려. 섞어 보면 하나 고치고 "다 됐다" 착각.
3. **Giri 점수 아닌 *사유*를 읽어라.** 카나리는 훅9·캐릭10·모션9·감정9·캡션9·사진9인데 **재사용 1건**으로 5/10.
   "5/10=나쁜 콘텐츠"가 아니라 "9/10 콘텐츠 + 결정론 게이트 1건"일 수 있다.
4. **"유지"≠"쓰게 함."** rescue/floor가 클립을 keep해도, 검수기 통과 *방식으로* 쓰이는 것까지 결정론 보장해야
   (Writer 소프트 선택에 위임 금지). "DB 등록"≠"자산 존재"(미디어가 GCS에 durable해야 자산).
5. **plausible 진단 ≠ 실제 에러.** "0 tagged"를 서브에이전트가 "파일 없음"이라 했으나 실제=truncated JPEG +
   영상 GCS 미러 안 됨. 증상집계 말고 **실제 예외 1건을 직접 surface**해 배포 전 검증.

## SHIPPED (main, 전부 kill-switch)
| 커밋 | 내용 |
|---|---|
| `bf8d13a` | A1 장면모티프 never-used 제외(`RF_SCENE_MOTIF_EXEMPT_NEVERUSED`, ever-used=카드cuts∪ledger; ledger단독 41개뿐 신뢰X) · A2 테마쿨다운 고갈-demote 생성기+reviewer_macro lockstep(`RF_THEME_COOLDOWN_EXHAUST_WAIVE`) · C 슬롯 렌더순서 로테이션(`RF_SLOT_ROTATE`) · D self-heal 결정론 진단(`SELFHEAL_DETERMINISTIC_DIAG`) |
| `d31621b` | 태깅 truncated JPEG 허용(`TAG_ALLOW_TRUNCATED`) — "0 tagged"의 사진 절반 실제 원인 |
| `8f94d3c` | vis_phash GCS-fetch 프로세스당 상한(`VIS_PHASH_GCS_FETCH_MAX=40`) — 배치시간 폭증 방지 |
| `77519cc` | **#1 핵심**: cameraman 결정론 segment-shift — rescue 클립이 free window를 *실제로* 쓰게 trim_start 이동+persist(렌더·Giri 게이트 lockstep). 카나리 Giri-5의 유일 blocker 해결 |
| `146412f` | **#5**: slack 클립 GCS 미러 at-ingest(`SLACK_GCS_MIRROR`) — orphan(DB행+바이트無) 방지 |
| `6e18f6b` | 오늘밤 launch 배치 STAGE_TIMING=1(crontab.vm) — 아침 분석용 per-stage 타이밍 |
| 회고 §4.19 ①~⑥ · 메모리 2건(금지어 신설 + empty_slot 갱신) |

## 라이브 검증
- A1 **프로덕션 확인**: 카나리에서 `장면-모티프 113 차단 / 신선 351 보존`(이전 462 전차단).
- segment-shift 무료검증: overlap(ts=0)→free start 8.65→게이트 미발동. lockstep 객체체인 확인(concept_cuts≡concept["cuts"]→_giri_review_realfootage).
- **오늘밤 배치 배포 보장**: HEAD=origin=0f81ad4 확인(crontab에 STAGE_TIMING 라인 설치됨) → 배치가 전 fix+STAGE_TIMING으로 돎. (세션 중 6e18f6b는 내가 수동 배포했으나, 타이머가 정상이라 불필요했다 — 위 #14 철회 참조.)

## 다음 세션 (TODO — progress_log에도 있음)
- **#2 (내일 아침)**: 12/6 배치 결과 확인 — A1/#1이 배치-레벨에서 빈 슬롯·grind·Giri 반려를 줄였나(STAGE_TIMING 로그 + Giri 사유 읽기). **"신선 부족"으로 오진 금지.**
- **#4 (측정 후 결정)**: 재제안 grind(카나리 13회 propose/슬롯 ~50분)는 propose 게이트 반복반려 = Writer 소프트룰 누수. 제대로면 **결정론 컨셉-어셈블러**(큰 범위). A1이 이미 완화했을 수 있으니 #2 측정 먼저.
- ~~#14 deploy.timer 불안정~~ **철회 — 내 오진이었다.** 저널 감사(3h/84회 실행, 실패 0): 타이머가 146412f(21:08)·0f81ad4(21:14)를 **스스로** 배포(smoke PASS). "멈춤"은 내가 푸시 직후 2분 주기 전에 확인→수동 pull_deploy로 앞지른 것(수동 배포는 서비스 저널에 안 남아 "타이머가 안 했다"로 오독). **타이머는 정상 — 고치지 마라(churn).** 교훈 = HEAD 지연을 보면 타이머 탓하기 전 **다음 주기(≤2분) 기다리고 저널 echo("new commit/DEPLOYED/BLOCKED")를 읽어라**(또 하나의 "추측 말고 증거" 사례, 신선부족·Giri품질과 한 과).
- ~~#13 IAP SSH ControlMaster~~ **해결·검증 완료(이 세션).** `--dry-run`으로 확인: gcloud는 인스턴스명이 아니라 **`compute.<numeric-id>`** 호스트로 접속 → 처음 쓴 `Host rianileo-brain.*` 블록은 매칭0=멀티플렉싱 전무(255의 진짜 이유). 이 Mac `~/.ssh/config`에 **`Host compute.*` ControlMaster(ControlPersist 600) 영구 설정** → 소켓 재사용 확인(호출1 4.0s→호출2 1.7s, 새 터널0). 비-레포(로컬 dev). 정확한 패턴은 [[vm_ssh_controlmaster]]에 기록.
- P2 이월: 마일스톤 nightly 활성 확인 · "말없이 통하는" 라이브 before/after · BGM/VLM⇄Writer 합의 플립 · 슬랙 orphan 백필(로컬 남은 클립 GCS 미러).
- 지난 빈 슬롯(12/4·12/5·12/3 23:00)은 수동 grind 비효율(50분·Giri5) → **#1 적용된 forward 배치가 깨끗이 채우는지 보고** 결정.
