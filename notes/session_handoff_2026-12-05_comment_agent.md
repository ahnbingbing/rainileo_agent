# Session handoff — 2026-12-05 · 댓글 에이전트 (자동 안 달림 → 3×/일 + 다국어 + 이모지 lane + 중복게시 fix)

**한 줄:** "댓글 왜 자동으로 안 달리는 기분인데?"에서 출발 → 봇은 사실 돌고 있었지만 (a) 하루 2번뿐
이라 랙, (b) SAFE 분류기가 KO/EN 전용이라 SEA(인니/베트남) 칭찬이 전부 승인큐로 샜던 게 근본. 빈도 ↑,
분류기 다국어화, 애매한 건 이모지 자동답글로 배선하고, 그 과정에서 드러난 **한 run 내 중복게시 버그**까지
고쳤다. 밀린 7건 백로그도 전부 처리(게시).

## 관통 원칙 (이 세션)
1. **"안 달린다"는 체감 = 측정으로 깨라.** VM `cron.comment.log`가 "게시 3·대기 2"를 보여줘서 "봇 고장"이
   아니라 "분류기 커버리지 + 빈도" 문제임이 바로 드러남. ssh 유저가 rianileo 크론을 못 읽어 `crontab -l`이
   빈 것은 **권한 아티팩트지 라인 없음이 아님** — 로그 mtime이 ground truth.
2. **운영 진실은 VM. run_job.sh는 rianileo로 돌려라.** `/etc/rianileo/env`를 소싱하므로 ssh 기본 유저로는
   env/OAuth 없이 돌아 "0 backlog" 같은 **거짓 결과**가 나온다. 반드시 `sudo -n -u rianileo ./deploy/run_job.sh …`.
3. **기본값을 "자동 행동"으로 바꾸면, 놓친 케이스가 그 행동으로 샌다.** 애매한 것의 기본을 approval(PD)에서
   emoji(자동)로 바꾸자, 민감어 regex가 놓친 한국어 활용형("아파"≠"아프")이 **이모지로 새어** PD에 안 감 →
   민감 게이트를 활용형까지 보강해야 했다. 자동화 기본값 변경 = 그 lane의 음성(false-negative) 비용이 커진다.
4. **멱등은 run 간만 보호한다 — run 내 중복은 별개.** 전체 backlog를 **게시 전에** 한 번에 fetch하므로,
   같은 comment_id가 backlog에 두 번 들어오면(time-order 페이지네이션 중 새 댓글 유입으로 윈도 shift)
   한 run에서 두 번 게시된다. handled_comments는 막지 못한다 → **소스(fetch)에서 comment_id dedup**이 정답.

## SHIPPED (main, 전부 배포됨 — kill-switch/가역)
| 커밋 | 내용 |
|---|---|
| `c79a210` | 빈도 2→3×/일: crontab.vm 08:30·15:30·22:30 KST(밤 슬롯=SEA 프라임 ~23:00). pull_deploy가 crontab.vm 변경 시 자동 재설치(ef03127)라 push만으로 배포. |
| `037de1c` | SAFE 분류기 다국어 확장: KO/EN → +인니/말레이·베트남·스페인·포르투갈·일본어 +고신뢰 태국/타갈로그/터키/아랍/러시아어. **안전 불변식**: 언어 추가 시 그 언어 부정/질문/민감도 짝으로 추가(먼저 short-circuit). |
| `372a5f6` | 3-lane: `safe`(짧은 명확 칭찬→LLM)·`ambiguous`(비위험 잔여→**이모지 자동답글**)·`approval`(PD만). PD "애매한건 그냥 이모지로 답해". emoji 기본화에 맞춰 `_SENSITIVE` 한국어 활용형 보강(아파/아픈/슬퍼/다쳤/수술). |
| `34b9823` | **중복게시 fix**: `fetch_unreplied`에 `seen_ids` dedup. order=time 페이지네이션이 같은 댓글을 두 페이지에 노출 → 한 run 2회 게시(@새벽기도가 🥰🥰 2개 받음)했던 근본. |

## 상태 (이 세션 끝)
- **백로그 0** (실인증 dry-run 확인). handled_comments: **posted 20 · queued 0 · 중복 comment_id 없음.**
- 밀린 7건 전부 게시: 2건 LLM(인니 칭찬) + 5건 이모지(산책냥 ㅋㅋ·부럽다·턱드름 약 추천·베트남 하트도배·긴
  인니 칭찬). queued 표시 삭제 후 라이브 1회 실행으로 처리.
- @새벽기도 중복 🥰🥰 1개 **삭제 완료**(tlc Ugyk-ckYtegi8PZU8k14AaABAg, 남은 답글 1개).
- 검증: 모두 **무료**(유닛테스트 + dry-run + YT read). 라이브 게시만 실제 쓰기. [[no_paid_e2e_for_verification]]

## 분류기 설계 요약 (agents/comment_agent.py:classify)
```
not t                                   → approval
_QUESTION | _SENSITIVE | _NEGATIVE      → approval   ★ 위험 게이트 먼저(이모지도 안 나감)
emoji/symbol-only                       → safe (emoji reply, draft_reply)
_AFFECTION AND len<=40                  → safe (LLM reply)
else                                    → ambiguous (emoji reply)
```
kill-switch: `COMMENT_AGENT_AUTOPOST_SAFE=1`(deploy.env) 없으면 전부 큐로.

## 다음 후보 (미착수)
- **다국어 어휘는 best-effort**: 한국어 민감 활용형은 보강했지만 다른 언어의 민감/부정 활용형은 얕다.
  emoji 기본화로 음성 비용이 커졌으니, SEA 언어(인니/베트남)의 민감·부정 커버리지 모니터링 권장
  (실제 run 로그에서 "approval이어야 했는데 ambiguous로 간" 케이스 샘플링).
- **내일 아침 08:30 KST 첫 3×/일 run** 관찰 — 이모지 lane이 실제로 다는지, 오탐 없는지 `cron.comment.log` 확인.
- 승인 digest(Slack)는 이제 진짜 위험 댓글만 간다 — 양이 줄었을 것.

[[audience_sea_majority]] [[cli_quality_drift_root]] [[no_paid_e2e_for_verification]]
