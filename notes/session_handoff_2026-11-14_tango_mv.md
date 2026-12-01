# Session handoff — 2026-11-14 · 땅고 MV (A편 완성)

**한 줄:** 레오×랴니 **땅고 MV 4컨셉** 중 **A 느와르 완성** = `data/output/mv/tango_A_noir_FINAL.mp4`(87s).
B/C/D는 서사만 섰고 미제작(PD "일단 A만"). v1~v4 반복 끝에 **모든 블로커 해결**.

**★ 블로커 전부 해결 (핵심 성과):**
- **"횅한 무대"** → **강배경교체**(`gen_still_fal.py` Kontext, "캐릭터 동일 유지 + 배경을 꽉 찬 populated 카바레로
  COMPLETELY REPLACE") = **커플 일관(드리프트 0) + 리치 베뉴**(관객·램프·캔들·깊이). ★enrich("배경만 색바꿔")는
  실패했음 — REPLACE로 강하게 가야 관객/깊이가 들어감. 스틸=`refs/rich2/`.
- **"한 앵글"** → **대담 앵글**: 오버헤드 회전목마·로우·오빗 = **Seedance 카메라무빙 프롬프트**(실제 작동) +
  **t2i(fal flux-pro/v1.1) 풀베뉴 와이드 establishing**(`refs/rich/venue_*.png`, 커플 작아 identity 느슨→와이드 전용).
- **"조립 느낌"** → **레퍼런스 보드 서사**(Scent of a Woman + Assassin's Tango). **"밝음"** → 다크 스모키 그레이드.
  **킬포 레오 이상** → `A_killpoint_fix2`(역할반전+수트 유지). **캡션 안맞음** → 연속곡 받아쓰기 싱크.

**★ 도구 능력 지도 (이번 세션 최대 교훈 — 뭘로 뭘 하는지):**
- **fal Kontext**(`gen_still_fal.py`): 피사체 보존 편집 — 의상/소품/포즈/**배경 REPLACE**는 **됨**. **카메라 앵글 변경·
  "꽉 찬 베뉴 추가(색만 enrich)"는 약함**. 정체성 유지가 최강점.
- **Seedance i2v**: **카메라 무빙(회전목마/오빗/크레인/틸트업)을 프롬프트로 실행**(정적 앵글 아님). stochastic→검증.
- **fal t2i(flux-pro/v1.1)**: **장면을 통째 생성** → 꽉 찬 베뉴·극단 앵글 **됨**. but 특정 펫 identity는 약함(와이드/establishing용).
- 규칙: **일관 캐릭터 = Kontext/Seedance(우리 스틸 기반). 꽉 찬 씬/극단앵글 = t2i. 둘을 블렌드**(메인=일관, 와이드=t2i).

---

## 핵심 교훈 (이번 세션, 전부 영구 기록됨)
- **돈 쓰기 전 지식·자산·재사용 확인** → `operate-rianileo-pipeline` 스킬 **§0**(HARD RULE).
- **PD = 항상 퀄리티 최우선** (싼거vs퀄리티 묻지 마라) → feedback log **§8.10**.
- **모델 폴백**: 반복 NO면 모델 교체 → §8.8. **해부 함정=클로즈업 우회** §8.9. **스플라이스곡 캡션 환각=연속구간은 받아쓰기 정상** §8.5.
- **버전 절대 덮어쓰지 마라**(승인본 소실) §7 + 메모리 `model_fallback_and_version_mgmt`.
- ★**도구 한계 지도**: fal Kontext = 피사체 보존 편집(의상/소품/포즈/배경 **색**)엔 좋지만 **카메라 앵글 변경·배경에 베뉴(관객/밴드/깊이) 추가는 못 함**(구도 보존). **카메라 무빙(회전목마/오빗/크레인)은 Seedance가 프롬프트로 실행**(검증됨). **꽉 찬 베뉴는 t2i로 장면을 통째 생성**해야 함.

## 레퍼런스 디렉팅 브리프 (이번에 분석, A의 기준)
- **Scent of a Woman**(`F2zTd_YwTvo`) = 바→초대→플로어 이동→빌드 아크 + 카메라 문법(정적홀드=초대, 핸드헬드트랙=이동, 오빗=턴, push-in=교감, held dip=엔딩).
- **Mr&Mrs Smith "Assassin's Tango"**(`E-RO_Q3NkD8`) = 스모키 저채도 그레이드 + 밀착 정열 + 악센트 하드컷 + 딥에서 크레인다운.
- 규칙: 완급(바/초대=느린 정적 → 연결되며 push/오빗 → 음악 고조에 **오빗속도·컷빈도 동시 가속** → 클라이맥스 딥 하드컷+크레인 → 프리즈 롱홀드+페이드). 하드컷=악센트(마술 리빌·턴정점·헤드스냅·딥·프리즈). 롱홀드=카미나타·초대·엔딩.
- 파일: `/tmp/tango_scent.mp4`, `/tmp/tango_smith.mp4`, `/tmp/tango_brief.py`.

## A 스토리 (PD 확정 비전)
랴니 **바에 앉아있음** → 레오 등장(**성냥 입술에, 주윤발**) → **성냥→장미 마술 변환(킬포, 리빌에 하드컷)** →
춤 청함 → 무대로 → **격정 탱고**(카미나타→오초/턴 오빗→헤드스냅/간초 퀵컷→코르테 프리즈→딥 크레인) +
간주에 **반도네온/기타/캐스터네츠** 교차(전환 어색하면 사이에 댄스컷) → 딥 롱홀드 → 장미 던지며 페이드.
킬포 = **역할반전**(랴니가 레오를 딥+카메라 윙크) — **단 레오는 네이비 수트 캐릭터 유지**(평범 고양이 금지, `A_killpoint_fix2`).
★PD 지시: **주인공이 가끔 카메라 응시/연기**, **랴니 치마 흩날림 솔로**, **소품은 의도 모션**(장미 던지기).

## 자산 인벤토리 (`data/tmp/mv/tango/`)
- **곡**: A pick = `pick_A_mv2.mp3`(원곡 A_noir_2의 [20.5-108] **연속**트림, 87.5s, 이음새0·간주 56.5~87.5s 보컬없음).
  보컬 0~56.5s. 캡션 타임스탬프 확정(아래 코드에 있음). B/C/D 곡도 생성됨(`pick_B/C/D_mv.mp3`).
- **캐릭터 LOCK** (`refs/LOCKED/`): `A_noir_LOCKED.png`(=B_v5: 고양이 네이비 핀스트라이프 수트+장미, 강아지 레드/블랙
  플라멩코 프릴 드레스·무꼬리). B_cute_LOCKED(v10 얼빵이)·C_retro_LOCKED·D_blend_LOCKED(지금은 A만 씀).
- **스토리 스틸** (`refs/story/`): A_bar, A_arrive, A_match_close, A_rose_close(마술 after), A_serenade, A_skirtflare,
  A_killpoint_fix2(수트유지 역할반전), A_rosethrow, A_low/high/dutch(약함·미사용).
- **간주 스틸**(`refs/interlude/`): A_bandoneon_fal02/A_guitar_fal03/A_castanets_fal01(앞발 수정본, 클로즈업).
- **배경 enrich 시도**(`refs/rich/`): hero_rich 등 12개 — ★**실패(색만 진해짐)**. `venue_test.png`=t2i 와이드 베뉴(QC 필요).
- **렌더 컷**(`cuts/A/`): A_01~A_16(기존 댄스/간주), story_*, ref_bar/arrive/match/rose, cam_carousel/low/orbit(빈배경).
  `cuts/A_rich/` = 리치 재렌더(중단, embrace 1개만).
- **편집 스크립트**: `/tmp/edit_A.py`(v2), `/tmp/edit_A2.py`(v3 레퍼런스보드), `/tmp/edit_A3.py`(v4 리치·준비됨).
  **그레이드 필터**(스모키 앰버+블루 노와르)는 edit_A2/A3 안에 있음. 속도업+짧은비트컷으로 격정 페이싱.
- **설정/출력**: `mv_A2.json`/`mv_A3.json`; `data/output/mv/tango_A_noir_v2.mp4`·`_v3.mp4`.

## 캡션 타임스탬프 (pick_A_mv2 기준, 확정 — 재사용)
```
3.5-6.3 성냥 하나 입에 물고 / 7.7-10.1 빗속을 헤매는 밤 / 12.0-18.0 불이 꺼지면 내 발끝에 불이 붙어
20.8-24.0 눈을 떼면 지는 거야 / 25.9-27.9 또각또각 다가와 / 28.7-31.7 오늘 밤 탱고 / 33.0-35.0 멈추지 마
37.5-43.0 뒤돌아본 그 눈빛에 걸려 / 45.5-53.0 밀고 당겨 너와 나, 숨소리가 박자 / 53.0-55.5 탱고, 오늘 밤
```
(간주 56.5~87.5s 무자막. ★연속곡은 Gemini 받아쓰기 정상, 스플라이스는 환각 — §8.5.)

## 툴 치트시트
- `scripts/gen_still_fal.py --image <in> --prompt <edit> --out <o> --model max` = fal FLUX Kontext(피사체보존 편집).
- fal t2i = `fal-ai/flux-pro/v1.1`(인라인 호출; `load_dotenv("<repo>/.env")` 명시경로 필수, safety_tolerance "5"/"6").
- `scripts/animate_seedance_i2v.py --mode i2v --fast --seconds 5 --ratio 9:16 --image <still> --prompt <motion> --output <o>`
  (카메라무빙 프롬프트로 가능; `--camera-fixed`는 fast i2v 미지원). 모션프롬프트 규칙=양쪽펫 묘사·em-dash금지·강조누적금지·고양이꼬리/무꼬리 명시.
- `scripts/check_motion.sh <mp4>` = 모션점수(>1.5 ok).
- `scripts/make_mv.py --config <json>` = 조립(clips[{src,dur}]+song+lines[{text,start,end}]+title+credit기본 작곡 라레수·작사 함미하비 + 범퍼). caption_style "lyric".

## A 최종 파이프라인 (B/C/D 복제용 레시피)
1. 곡 = 연속구간 트림(이음새0) → 받아쓰기로 캡션 타임.
2. 캐릭터 LOCK → **강배경교체**(`/tmp/bgreplace.sh` 프롬프트)로 `refs/rich2/` 생성(일관커플+리치베뉴).
3. Seedance i2v로 리치2 스틸 재렌더(카메라무빙 프롬프트=회전목마/로우/오빗 포함) → `cuts/A_rich2/`.
4. t2i(flux-pro) 풀베뉴 와이드 2~3컷 establishing → `cuts/A/venue_*`.
5. 편집(`/tmp/edit_A5.py`): 레퍼런스 보드 순서 + 완급(느린도입→가속) + 그레이드(identity컷=다크노와르 G_ID,
   t2i와이드=라이트 G_VEN) + 속도업 짧은비트컷. 길이=곡에 맞춰 패딩(~87s).
6. `make_mv --config`(캡션·타이틀·크레딧·범퍼). **QC는 반드시 재생**(프레임컨택트+`check_motion.sh`)·정지프레임만 보지 마라.
   산출: `data/output/mv/tango_A_noir_FINAL.mp4`. 편집스크립트=`/tmp/edit_A.py`~`edit_A5.py`, 설정=`mv_A*.json`.

## 다음 단계 (팔로우업)
1. **PD의 A 최종 피드백** 반영(아쉬운 컷만 교체).
2. **B/C/D 제작** = 위 레시피 복제. B/C/D 캐릭터는 **랴니 블레이즈 더 엷게 + AV 파이프라인 char 방식 차용**
   (`mv_tango_4concepts.md` 서사 참조). 각 컨셉 레퍼런스 따로 분석(§3).
3. 비용: §0대로 생성 전 지식·자산·재사용 확인. 버전 보존(덮어쓰기 금지).

## 미해결/리스크
- 배경 리치화가 핵심 블로커 — t2i 베뉴 방식이 안 되면 대안(스톡 베뉴 합성/그린스크린 키잉) 모색.
- 카메라 무빙은 Seedance stochastic — `check_motion`·프레임으로 실제 적용 검증 필요.
- 비용 누적 큼 — §0대로 생성 전 재사용·지식 확인, 승인본 버전 보존.
