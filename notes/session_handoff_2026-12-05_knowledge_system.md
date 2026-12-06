# Session handoff — 2026-12-05 · knowledge 시스템 최소버전 빌드 + RF 편집 수정 2건 + 메타교정

**한 줄:** 어제 모니터링 공유로 시작 → RF 결함 2건(AKC 분할·Y1 몽타주) 고치다 PD가 내 작업
**패턴**(헛다리→혼자 단정→과교정, 기록·기존코드 안 쓰고 재발명=신생아 회귀)을 지적 → 그걸
**systemic하게 고치는 knowledge 시스템 최소버전**을 리서치 기반으로 빌드·검증·배포.

## ★★ 새 도구부터 써라 (이 세션의 결과물 — 신생아 회귀 금지)
**뭔가 만들기/고치기 전에 먼저 검색해라.** CLAUDE.md 상단 🧠 KNOWLEDGE-FIRST RULE 참고.
- `python3 scripts/knowledge_search.py "<작업 몇 단어>"` — memory+notes+CLAUDE.md+인덱스 BM25 검색.
- `notes/AGENT_REGISTRY.md`(어느 모듈이 X) · `notes/ENV_FLAGS.md`(508 플래그, 동작설명 포함 —
  노브가 이미 있을 수 있다) · `scripts/CATALOG.md`(110 재사용 스크립트 — 그 스크립트 이미 있을 수).
  이 셋은 **자동생성**(`scripts/gen_knowledge_index.py`), 손수정 금지, 코드 바뀌면 재생성.
- UserPromptSubmit 훅(`scripts/knowledge_first_hook.sh`)이 빌드의도 프롬프트에 이 규율을 넛지.
- 검증: `python3 scripts/_test_knowledge_recall.py` → 이번 세션 실패 5건 모두 올바른 선례 top-1. 5/5.
- 설계·근거: `notes/knowledge_system_design.md`(리서치 기반, living doc).

## SHIPPED (main, 전부 kill-switch/가역)
| 커밋 | 내용 |
|---|---|
| `970ec2f` | **AKC 분할 수정** — 결정론 `_autocompose_rf_split`이 수동 Director 계약(의미있을때만+split_caption) 우회→무관 솔로둘 합치고 윗패널 캡션만. 의미 게이트(`RF_SPLIT_MEANINGFUL_GATE`)+패널 캡션(`RF_SPLIT_PANEL_CAPTION`)+Giri RF cap. |
| `990c9a6` | **Y1 스틸 상한** `RF_PHOTO_MAX_SEC=3.5s`(사진컷 늘어짐). (같이 넣었던 `RF_XFADE_LEN_CAP` 디졸브 길이캡은 아래서 되돌림) |
| `d17a2b1` | **RF 전환 crossfade→hardcut 플립**(요상한 디졸브 고스팅 제거). ★**잠정**: PD "끄라는 꼭 답 아니다"→재협의 대상. |
| `ab14105` | **knowledge 시스템 최소버전**(gen_knowledge_index·knowledge_search·hook·_test·CLAUDE.md 규칙·ENV_FLAGS/REGISTRY/CATALOG). |
| 회고 | §4.4 C_splitbypass·C_xfadeghost, §6 #20(단정말고 협의)·#21(신생아 회귀). |

## ★ 관통 메타교훈 (PD가 이 세션 내내 교정 — 회고 §6 #20·#21, 메모리에 박음)
1. **시각/사실 결함은 추측 말고 실제 미디어로 메커니즘부터 못박아라.** Y1을 3번 헛짚음(범퍼→범퍼콜라주→실제 14초+ 몽타주 고스팅). 범퍼 간소화까지 굽다 되돌림(프로덕션 무영향).
2. **취향·연출 방향은 혼자 단정 말고 PD와 협의.** "끄는 게 답"도 단정이었음. "제거>튜닝" 같은 규칙 박는 것 자체가 또 단정.
3. **기록·기존코드 안 쓰고 재발명 금지(신생아 회귀).** → knowledge 시스템이 이걸 systemic 수정. 우리 강점=경험+기록.

## 열린 것 / 다음 (협의하며)
- **★ deep-research verify 버그 → 업스트림 리포트(approach #1, PD 확정)** — 다음 세션 작업. 전용 노트에 근본·증거·제안 수정까지 다 정리해둠: **`notes/TODO_deep_research_verify_bug.md`**. ★스코프 주의=우리 레포 아님, Claude Code **네이티브 바이너리 내장 스킬**(전역 영향)→바이너리 수정 금지, 업스트림 버그 리포트만 작성(approach #2 로컬 패치본은 PD 선택 안 함). 근본=verify 투표원이 WebSearch+강제스키마 조합에서 StructuredOutput 미호출→전부 abstain인데 summary가 "refuted/inconclusive"로 오표기(abstain≠refuted).
- **knowledge 시스템 반복** — PD "중간에 또 볼 것 같다". P1 업그레이드 후보: 하이브리드(dense 재사용 asset_embed + rerank), SessionStart에 통째로드→검색 전환, 인덱스 nightly 재생성. 지금은 BM25-only 최소.
- **RF hardcut 플립 잠정** — 메모리레인 전환 어떻게 갈지 PD와 확정(클린컷/미세디졸브/케이스별).
- **AKC·Y1 수정 라이브 검증** — 다음 RF 배치 렌더되면 스팟체크(유료 E2E 반복 금지).

## 운영 메모
배포=git push(VM deploy.timer 2분). 프로덕션 DB=VM rianileo 0600(내 ssh유저 못읽음, 라이브 YouTube가 fill ground truth). branding 범퍼는 git/GCS 자동배포 경로 밖(rianileo 수동배치)—간소화 드래프트는 `data/tmp/branding_draft/`에 보존(프로덕션 범퍼 무변경).
