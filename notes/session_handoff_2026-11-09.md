# Session handoff — 2026-11-09 (감꼭지 MV 반복 실패 → 중단 / 우다다 조사 / RF 파이프라인으로 전환)

**스파인:** 감꼭지 MV를 여러 라운드 고쳤지만 근본이 틀렸다 — **AV(nano-banana 스틸→Seedance i2v)로는
따뜻한 실사 가족 스토리를 만들 수 없다.** 잘 나온 우다다를 조사해 그 이유를 확정했다. **PD 결정:
감꼭지 MV(및 AV 기반 실사 스토리 MV) 만들기 멈추고, RF 파이프라인을 손본다.**

---

## ★ 우다다(성공) vs 감꼭지(실패) 조사 — AV의 적용 한계

둘 다 **전부 AV**다 (nano-banana 스틸 → Seedance i2v, 실사 클립 재사용 아님 — 2026-11-09 조사로 확정;
이전에 "우다다는 원본 both-pet 클립"이라 쓴 건 오독, 코드 주석 "original both-pet cuts"의 '기존 컷'은
이전에 **생성한 AV 컷** 재사용을 뜻함).

| | 우다다 (성공) | 감꼭지 (실패) |
|---|---|---|
| 컨셉 | 좀비/괴수 밈 **댄스** | 따뜻한 **실사 가족 스토리** |
| 톤 | 어둡다·빠르다·카오스 | 밝다·따뜻하다·클로즈업 |
| AV 왜곡의 효과 | **임팩트로 작동**(괴수 변신=왜곡이 컨셉), 어둠+빠른컷이 드리프트 가림 | **치명**: 흰개·성기환각·애니눈·레퍼PIP·환각동물·블레이즈 전부 선명히 드러남 |
| 컷 | 9컷·에너지 재사용 | 16컷·반복·디테일 |

**결론(PD): AV는 과장/밈/댄스/어두운 컨셉 전용. 캐릭터 선명·실사감이 생명인 따뜻한 스토리는 RF(실제 클립)로.
감꼭지는 애초에 AV가 틀린 선택이었다.**

## 감꼭지 반복에서 얻은 메타 교훈 (왜 이렇게 오래 헤맸나)
1. **i2v·빌드 출력을 검수 안 하고 스틸만 보고 직행** — 흰개/성기/환각이 다 통과. "기리 검수 어디갔어"(PD).
2. **비싼 Seedance 전에 스틸 컨펌을 안 받음** — 틀린 스틸로 i2v·빌드 통째 낭비. → `mv_still_confirm_gate` 메모리.
3. **하나 지적→과잉일반화** (공중멈춤→catch 다 바꿈 / 애니댄스→모든 댄스 바꾸려 함). PD "딱 지적한 것만".
4. **기존 AV 파이프라인 우회** — `_append_character_canon`(캐릭터 고정)·`_cut_character_ok`(마킹 게이트)·
   `reviewer.review`(Giri)를 안 쓰고 one-off 스크립트로 제멋대로. 뒤늦게 붙이니 흰개/댄스환각은 잡혔으나 근본은 AV 선택.
5. **조사할 때도 지어냄** — 우다다 "실사 재사용"이라 2번이나 오독. 코드/파일을 ground truth로 확인해야.

## 그래도 확보한 것(재사용 가능)
- 기존 AV 파이프라인 검수 함수 재사용법: `agents.cameraman._append_character_canon(prompt)`,
  `_cut_character_ok(mp4, who, strict_blaze=False)`, `agents.reviewer.review(video, storyboard, concept)`.
  (MV를 AV로 또 만들 일이 있으면 이걸 반드시 경유.)
- 감꼭지 자산: `data/tmp/mv/gamkkokji_*`, 곡 확정 `song_gamkkokji_final.mp3`, 가사 `lyrics_gamkkokji_80s.txt`.
  소품=**감꼭지(곶감 꼭지 calyx)** 레퍼 `ref/gamkkokji/gamkkokji_prop_ref.png`. 중단 상태(Giri 5/10 수정필요).

## ▶ 다음: RF 파이프라인 손보기 (MV 중단)
- **PD 지시: 감꼭지 MV 멈춤. 프로덕션 RF(real-footage) 파이프라인을 손본다.**
- 구체적으로 어디를 손볼지 = PD와 정렬 필요 (RF 선택/캡션 그라운딩/시즌필터 배선/품질 등 열린 축 다수).
- 참조: `notes/mv_agent_feedback_log.md`, 회고 `notes/retrospective_2026-05_to_07.md`, CLAUDE.md RF 섹션.
