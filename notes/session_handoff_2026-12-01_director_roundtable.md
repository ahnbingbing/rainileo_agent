# Session handoff — 2026-12-01 · Director-led roundtable (RF) 구현 (Phase 1 전부 + #2/#5)

**한 줄:** 설계만 있던 Director-리드 라운드테이블(notes/director_led_roundtable_design.md)을 RF 레인에
실제 구현했다. PD가 세션 중 두 번 방향을 틀었고(선형 room 폐기→앞단 공유 존재맵; "첫" 금지→마일스톤
그라운딩) 그 교정이 결과를 더 좋게 만들었다. 8개 단위 전부 커밋(main, **미푸시**), kill-switch, 무료
검증. 풀 렌더 유료 E2E는 step 1·3에서 1회씩 돌려 증명했고, step 2 리더십은 propose-only로 확인(렌더 생략).

## 관통 원칙 (이 세션이 세운 것)
**"무엇이 실존하나(존재맵)를 앞단 공유 소스로 세우고 Writer·Director가 같은 걸 참조한다. 소프트룰은
프롬프트에 더 넣지 말고 결정론 코드로, Giri가 백스톱."** 게이트 떡칠(판단을 삼킴)과 다-쓰기(쓰레기
발행) 사이의 답은 "사실을 더 일찍 말하고 Giri가 최종 판단."

## SHIPPED (커밋, main, 미푸시 — kill-switch 전부 기본 ON)
| 커밋 | 단위 | kill-switch |
|---|---|---|
| 87ff3cf→(앞선)~0036ef0 | **step 1** Cameraman 발언권(footage_reality_brief 통합 voice) | RF_CAMERAMAN_VOICE |
| (step3, 0036ef0) | **step 3** coherence 게이트 **demote**(렌더타임 drop→발언·유지, Giri 백스톱) | RF_COHERENCE_GATE_DEMOTE |
| 87ff3cf | **step 2a** 앞단 공유 **EXISTENCE MAP**(footage_existence_map, per-clip VLM 비트). pool JSON 앞 prepend+중복 비트 slim→순토큰 −11k | RF_EXISTENCE_MAP |
| bac33af | **step 2b** 상호작용-존재 바인딩(_interaction_verdict: both=공존≠허가증, 비트 관측시만) | (map 내) |
| 72a009c | 로컬 3슬롯 검증 노트 + 결함 #1~5 도출 | — |
| 07d0dcb | **#5 마일스톤 그라운딩**(agents/milestones.py 신규): "첫"을 금지 대신 **관측·영속·검증**. generator 주입 + Giri `_milestone_first_gate` cap≤6 | RF_MILESTONES / GIRI_MILESTONE_FIRST_GATE |
| a1816d0 | **#2 결정론 이름-교정**(_rf_pet_name_presence_fix: SOLO컷 없는펫 이름 스왑, 권위 멀티프레임 subjects, in-place) | RF_PET_NAME_FIX |
| 94ba15d·d19ec61 | **step 2 리더십** Director-on-map framing(run_rf_director_lead + director_realfootage_lead.md) | RF_DIRECTOR_LEAD |

## 결정적 교훈 (반복 금지)
1. **사후 검증 턴은 선형이다.** 내 step2 원안(Director→Writer→Cameraman이 뒤에서 검증→Director)을
   PD가 끊었다("지금도 흐르는 플로우잖아"). Cameraman이 OWNS하는 건 **존재**이고 앞단에 서야 한다
   (Writer가 같은 소스 참조). → 뒤에서 드롭·검증할 게 없어진다.
2. **공유 소스는 비용 증가가 아니라 중복 제거 기회.** 존재맵이 비트의 authoritative 표현이 되니
   available_videos에서 중복 비트 필드 제거 → 순토큰 NEGATIVE.
3. **존재는 per-clip에서 멈추지 말고 상호작용·펫-호명·"첫"까지 밀어라.** step2a E2E가 dr러낸 갭:
   맵이 clip내부 날조는 막아도 cross-cut 상호작용("냥냥펀치")·없는펫 호명·검증불가 "첫"은 샜다 →
   2b(상호작용 관측시만)·#2(이름 결정론)·#5(마일스톤)로 각각 그라운딩.
4. **"첫"은 금지가 아니라 그라운딩**(PD): VLM/기존태그로 pet×experience별 최이른 클립을 마일스톤으로
   영속→그 클립 쓸 때만 "첫". ★우리 기록이 진실(군더더기 없이 "첫"). canon 가드 2종=랴니 평생원조
   제외 + pet_exists_on()으로 pre-join 오태깅(2017 "레오") 제외. 실풀=레오4개(전부 post-join)·랴니0.
5. **소프트룰은 샌다→결정론 + Giri cap**(review-learning↔giri-update lockstep). #2·#5 둘 다 이 패턴.

## 검증 상태
- **무료**: 전 단위 유닛 + 실풀 구조테스트 + compile. #5 Giri 게이트 회귀 4종, #2 스왑 유닛, 마일스톤
  백필 실풀(canon/존재 가드 작동).
- **유료 1회씩**: step3 풀 E2E(cross-outing 컷 유지·풀길이 렌더·Giri backstop) / 로컬 3슬롯(슬1 9/10
  ship로 **상호작용 바인딩 검증=실제 냥냥펀치**, 슬3 skip=junk0).
- **step2 리더십 = propose-only 2슬롯**(렌더 생략, 빠름): 감독 리드가 **#1(cut1=액션훅, 회고오프닝
  금지)·#3(정직 제목, feat 과약속 금지)·#4(era 단일화)**를 전부 컨셉레이어서 해결 확인.

## 다음 (우선순위)
1. **풀 렌더 E2E 1회** — Director-lead 포함 끝까지 "안 깨짐" 최종 확인(형식상, 이미 하류 검증됨).
   no-paid 교훈: 1회만. scripts/_e2e_roundtable_phase1.py(풀) / _e2e_director_lead.py(propose-only).
2. **게이트2 = inert push** — 새 스위치 defaults OFF로 바꿔 push하면 라이브 VM **동작 동일**(새 코드
   잠듦)→배포위험0. VM에서 하루 bake 확인 후 flip ON. **별도 sandbox 서버 불필요** — private-first
   업로드(YOUTUBE_DEFAULT_PRIVACY=private)+spot-check 창이 이미 베타. (deploy.env는 하드훅 차단이라
   flip은 코드 defaults로.)
3. **마일스톤 nightly refresh**(geo 패턴 — 지금은 비면 lazy 백필; 신규 클립 수거용 nightly 추가).
4. (후순위) 로컬검증서 both-pet 디렉티브 쏠림 관찰 — 컨셉이 '각자 리듬→공존' 무드로 수렴 경향.

## 레일/파일 맵
- `agents/milestones.py`(신규) · `agents/cameraman.py`(footage_reality_brief/footage_existence_map/
  _interaction_verdict/_rf_pet_name_presence_fix/_rf_cross_cut_coherence_gate demote) ·
  `agents/producer.py`(RF singlepass 앞단 주입: 존재맵 prepend+slim·마일스톤·감독리드) ·
  `agents/writer_director.py`(run_rf_director_lead) · `agents/reviewer.py`(_milestone_first_gate) ·
  prompts: `director_realfootage_lead.md`(신규)·`realfootage_singlepass.md`(존재맵·상호작용·감독리드 바인딩).
- 회고 §4.16(C_gatesmother + step2/상호작용). 설계 notes/director_led_roundtable_design.md.
