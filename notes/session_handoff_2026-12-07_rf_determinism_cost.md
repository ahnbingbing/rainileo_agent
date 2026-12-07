# Session handoff — 2026-12-07 · RF 결정론-상류 리팩터 + 비용 조사 결판

**한 줄:** "밤샘 Anthropic 많이 썼다"에서 출발 → RF 재제안 **grind**가 근본(singlepass 안 9개 결정론
검증기가 각각 Opus 통째 재호출)임을 밝히고, **"결정론 제약은 코드로 상류 집행, 반려 게이트는 verify-only,
LLM은 창작만"** 원칙을 3+1축에 적용 → 비용 **$73→$9/일**. 이후 "자동충전 또 떴다"를 **봇 아티팩트(실제 모델)**로
결판: RF는 Sonnet 확정·$9 추정 정확·숨은 Opus 없음 → 남은 자동충전은 *줄어든 비용의 정상 top-up*.

## 관통 원칙 (이 세션)
1. **결정론 제약(재사용·테마·펫존재·구조)은 LLM 재실행으로 집행하지 말고 코드로 상류(풀/컨텍스트)에서.** 짝
   게이트는 verify-only(Opus 재호출 금지). 근본=한 propose 콜 안 9개 검증기가 실패마다 `return
   _propose_realfootage_singlepass(...)` = grind. [[rf_selfheal_propose_cost]]
2. **창작-얽힌 제약은 "출력 사후수정"이 아니라 "입력(풀) 안전화".** 테마는 제목=창작과 얽혀 cap/swap이
   제목↔footage 불일치 → 대신 LLM에 건네는 풀을 쿨다운-안전하게(쿨다운 클립 ≤min_hits-1).
3. **verify-only 전환 전제 = "결정론 폴백이 있고 그게 결함을 안 낳는가".** 재제안이라고 무조건 제거 아님
   (재료검증=빈슬롯 낳음·사건없음/재탕=창작이라 유지).
4. **추정 말고 1차 증거.** 비용·모델·근본을 추측/가설로 단정 말고 "실제로 무엇이 일어났나"를 집어라 —
   geo_water(실DB 시뮬)·model(봇 아티팩트 `model=`)·배치결과(cron 로그). ledger $는 "추정", 실청구는 Console이
   authoritative. 직감도 증거로 검증(PD "아닌 것 같은데" → Opus 가설 → 증거 234 Sonnet이 반증). [[no_paid_e2e_for_verification]]
5. **배치 순서/활성경로 확인.** 풀 cap은 모든 풀변형(위치캡·both-pet floor 재admit) *뒤 최종*에 둬야 되살림 안
   당함(change-impact로 포착). 프롬프트 수정은 *활성* 파일부터(RF=realfootage_concept.md, Sonnet).

## SHIPPED (main, 전부 kill-switch·무료검증·실배포)
| 커밋 | 내용 |
|---|---|
| `8c870fc` | "고양이 고양이" 중복 접기 백스톱(canon) + 라이브 2편 제목 metadata 교정 |
| `9799d8b` | **S1** `[구간중복]` 재호출→verify-only (상류 RF_AUTO_TRIM_SHIFT+렌더shift+Giri net이 처리) |
| `c831da9` | **S2** per-clip `valid_pets` 상류 스탬프+프롬프트 재앵커 → Writer가 pre-Leo컷에 레오 못씀(고양이고양이 근본) |
| `d42c0e1` | **S3a** 테마쿨다운 by 풀-construction (쿨다운 클립 ≤1 surface, floor≥6·3일·쿨다운only 가드) |
| `76970a7` | geo_water=inland_water water-오탐 제거(sc+swimming만) — cap+기존 체커 동시 de-noise |
| `24305d1` | **S4** 구조검증 재호출→verify-only(순수구조만; era/both/재료/사건/재탕은 유지) |
| `c4fcd12` | cached Anthropic 비용 **모델-인지**(`_cache_rate_for`) — Opus 오버라이드 시 리포트 안 속게 |
| retro/progress | §4.21 계열(C_detgateverifyonly·C_costestimatetrap) |

## 비용 결판 (추정 아님, ledger 리포트 + 봇 아티팩트)
- anthropic/propose: 12-03 **$72.92**(108콜) → 12-05 $42.33(72) → **12-06 $9.61(16) · 12-07 $8.93(17)**.
- RF 모델 = **claude-sonnet-4-6 확정**(data/output/artifacts `model=` 234개 전부 Sonnet·Opus 0). $9 추정 정확.
- "자동충전 또 1회" = 스파이크 아님, **줄어든 비용(~$14/일 총)의 정상 선불-잔액 top-up**.
- 비용 더 깎는 안전 레버 **소진**(캐싱 이미 on·모델 이미 Sonnet). 남은 선택지: ①Console auto-reload 임계 올리기
  (코드X, 현실적) ②프롬프트 크기(80-180k톡/콜) 축소(품질 트레이드오프).

## 미해결 / 다음
- **PD 결정 대기:** 자동충전 알림 → 임계 조정 vs 프롬프트 축소 vs 현상 수용. (내 권고=임계 조정; $14/일은 쌈.)
- **실청구 실시간 확인 수단 없음:** ledger DB·prod env sudo/권한 막힘. Anthropic **admin 키** 주면 OpenAI처럼
  Cost API를 api_cost_report에 배선 → 매일 실청구 자동(추정 끝). 지금은 일반키뿐.
- **측정 잡 버그:** `com.rianileo.measure-rf-*` launchd가 PATH에 gcloud 없어 06:00 실패(ssh 못 참). 다시 쓸 거면
  gcloud 절대경로로. (수동 VM probe는 정상 — baseline 412319 이후 grep.)
- **S4 잔여(선택):** 재료/사건/재탕은 의도적 유지. era auto-label 실패 케이스 견고화는 별도.

## 운영 메모
- 배포 = `git push origin main`(VM deploy.timer 2분). 오늘 전 커밋 반영 → **다음 03:00 배치가 S1~S4+geo+모델요율 첫 풀 라이브.**
- VM 읽기: 봇 아티팩트(model=·truncated)·cron.launch.log는 권한 없이 OK; DB(0600)·env는 sudo(막힘).
- ControlMaster SSH 정상(`cm-%r@%h:%p`). [[vm_ssh_controlmaster]]
