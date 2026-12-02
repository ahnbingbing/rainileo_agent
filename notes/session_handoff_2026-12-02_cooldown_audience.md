# Session handoff — 2026-12-02 · 수영 재탕 쿨다운 → footage 그라운딩 → SEA audience → 볼륨/콘텐츠 방향

**한 줄:** "수영 재탕 결정론 fix" 하나로 시작했는데 PD의 연속 캐묻기가 매번 더 깊은 근본으로 데려갔다 —
재탕 쿨다운(생성기+체커 lockstep)→키워드 취약→**footage 그라운딩**, self-heal **피드백-학습 루프**,
"생산 너무 적다"의 진짜 근본(**슬롯 캡**)과 **시청자가 한국인이 아니라 동남아 과반**이라는 발견, 그리고
**2→3 슬롯(SEA 프라임)** + **"말 없이 통하는" 콘텐츠 방향**. 전부 배포·reversible·무료검증.

## 관통 원칙 (이 세션이 세운/재확인한 것)
1. **소프트룰은 샌다 → 결정론.** 제목 소프트룰("물놀이 피하라")도, self-heal의 소프트 회피 메모리도
   그 자체가 소프트룰이라 새면 결정론으로 올려라(3회 에스컬레이션).
2. **named 메커니즘은 실행 로그가 특정한다.** PD가 "X가 Y 못 잡아"라 *기존* 메커니즘을 지목하면 코드
   grep 말고 E2E 로그로 그 메커니즘을 찾아 읽어라 — 블라인드 평행 게이트 금지.
3. **텍스트/제목 분류가 모호어에 걸리면 산출물이 *무엇을 보여주나*에 그라운딩하라**(제목 "풀코스"→축구
   vs 수영을 footage가 가름). geo 그라운딩과 한 과.
4. **진단 먼저, 추측 금지.** "생산 적다"=footage 부족이 아니라 슬롯 캡(VM: 하루 10-26 생산/2 예약).
   "왜 보나"=가설이지 데이터 아님 → 실제 댓글/Analytics로 확인.
5. **PD가 캐물으면 거의 항상 더 깊은 근본이 있다.** "정말 해결됐나 흠"이 same-batch·키워드 갭을,
   "이렇게까지?"가 footage 그라운딩을, "자막 이상하잖아"가 "자막은 flavor지 병목 아님"을 드러냈다.

## SHIPPED (커밋, main, 푸시·배포 완료 — 전부 kill-switch)
| 커밋 | 내용 | killsw |
|---|---|---|
| `59bd37e` | 테마-클러스터 쿨다운(생성기 producer + 체커 reviewer_macro lockstep) + self-heal 피드백-학습 루프(`agents/selfheal_feedback.py` 신규) | RF_THEME_COOLDOWN / THEME_CLUSTER_COOLDOWN / SELFHEAL_FEEDBACK |
| `02aa633` | 쿨다운 갭 닫기: same-batch siblings(batch_sibling_concepts) + 키워드 맹점(바닷/물매니아/🌊🏊🏖, 물질 제거) | (위와 동일) |
| `12383a7` | **footage 그라운딩**: `concept_brainstorm.footage_theme_clusters`/`episode_theme_clusters`(VLM scene_description+geo/swimming, ≥2컷) — 생성기+체커 둘 다 | FOOTAGE_CLUSTER_MIN_HITS |
| `29d2cd7` | **+1 RF 슬롯** launch.py TIMESLOTS 2→3, **23:00 KST=21:00 WIB(SEA 프라임 피크)** | revert / LAUNCH_TIMESLOTS |
| `9eaf8d1` | **"말 없이 통하는" 콘텐츠 방향** — realfootage_concept.md 상위전제 + director_realfootage_lead.md §2 | (프롬프트, 게이트 무변경) |
| `5085d6e`·`ec4b0e9` | 회고 §4.18 C_themecluster(키워드 취약→footage 그라운딩 포함) | — |

## 핵심 설계 (다음 세션용)
### Part 1 — 재탕 쿨다운 (footage-grounded, 생성기+체커)
- **공유 primitive** `concept_brainstorm.theme_clusters`(물 첫 클러스터·확장맵) + `footage_theme_clusters`
  (con, asset_ids → scene_description+location에 theme_clusters, geo_water/swimming 보강) +
  `episode_theme_clusters`(제목 ∪ ≥2컷 그라운딩).
- **생성기**: `producer._recent_theme_clusters`(3일 날짜윈도우, footage-grounded) + RF/AV propose 게이트
  (RF 후보=episode_theme_clusters footage, AV 후보=title 기반—생성 포즈레퍼라) + batch_sibling_concepts(같은날).
- **체커**: `reviewer_macro.theme_cluster_cooldown` + ctx `theme_cluster_recent`(footage-grounded) +
  `_MOTIF_STOP`에 같은/다른/모든/어떤(기능어 헛발동 제거).
- **반감기**: 넓은 테마(물)=3일 간격(RF_THEME_COOLDOWN_DAYS/THEME_CLUSTER_COOLDOWN_DAYS), 희소 gag
  (삼계탕·곶감꼭지)=14일 ban(기존 distinctive 토큰 쿨다운 유지). 터미널 안전=max 재작성 후 ship(빈슬롯 0).
- 검증: 실물 물에피 5/5·오탐0·모호어 풀코스(축구 vs 수영) 해소. **미관측=라이브 자연발생**(다음 배치).

### Part 2 — self-heal 피드백-학습 루프 (`agents/selfheal_feedback.py`)
- 터미널 실패(lane+category+테마+근인)→JSONL(data/selfheal_feedback.jsonl, gitignored).
- 1~2회: 다음 배치 proposer에 카테고리별 **회피 노트 주입**(launch가 context.selfheal_avoidance, RF/AV
  프롬프트 prepend). 3회(SELFHEAL_ESCALATE_AT): **넛지 중단 + 즉시 에스컬레이션**(digest+progress_log).

### Part 3 — 볼륨/오디언스/콘텐츠 (전략)
- **시청자=동남아 과반**(인니 50%·한국 15% 정체·성장 전부 SEA/글로벌사우스). 성장엔진=**유료광고(MV 대상,
  트래픽 71% ADVERTISING)**. 메모리 [[audience_sea_majority]].
- **볼륨 천장=publish 슬롯수지 콘텐츠 아님**(생산≫예약, 빈슬롯0)→2→3 슬롯. 신슬롯=never-used 아카이브
  floor 소싱+dedup distinct.
- **자막 언어는 병목 아님**(실댓글 전수=감정·비언어·번역요청0, "일본인?"→귀여운 동아시아 펫 미감이 훅)→
  KO+EN 유지·인니자막 기각. 진짜 레버=**말 없이 통하는 시각/감정 귀여움**(9eaf8d1로 배선).

## 다음 단계 (미완)
1. **신규 23:00 슬롯 관찰(2-3주)**: ①실제로 채워지나(fill) ②추가 RF **유기 Shorts 리치** ③intake 추세.
   트립와이어=빈슬롯 반복 or 유기리치 급락 → `TIMESLOTS` 2슬롯 롤백. (`python -m scripts.intake_report`)
2. **라이브 before/after로 검증**: 재탕 쿨다운 자연발생 발동 + "말 없이 통하는" 콘텐츠 방향 실효(유료 E2E
   반복 금지—다음 정규 배치 산출물로).
3. **미커버**: launch_v2 grammar 경로(비활성)엔 테마-쿨다운 미적용. MV 레인에도 "말 없이" 원칙 적용 여지.
4. self-heal escalation이 실제 3회 쌓이면 그 클래스의 **결정론 보강**을 실제로 구현(에스컬레이션은 신호지
   자동수정 아님).

## 운영 메모 (VM 접근)
- 프로덕션 repo = `/home/rianileo/rianileo-agent`(유저 rianileo). sqlite3 CLI **없음** → `.venv/bin/python`.
  작은 스크립트는 `gcloud compute scp`로 올려 `sudo -u rianileo .venv/bin/python /tmp/x.py`(인라인 따옴표
  지옥 회피, [[vm_ssh_controlmaster]]). deploy.env 읽기는 하드훅이 차단(키 이름만 가능).
- cadence 레버 = **코드 기본값 `launch.py:TIMESLOTS`**(deploy.env 아님—훅 차단 우회, 10-22 확립).
- Analytics는 **로컬 token.json으로 조회 가능**(국가분포·intake). publish_at은 UTC(09:00Z=18:00KST).
