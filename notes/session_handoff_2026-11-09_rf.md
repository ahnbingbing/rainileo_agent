# Session handoff — 2026-11-09 PM (RF 예약 품질수정 + Giri 제목CAP + RF수정 정식방법 확립)

**스파인:** PD "MV 그만, RF 손봐라" → 예약된 프로덕션 RF 쇼츠 6건의 품질 결함을 PD가 지적.
18:00(가장 급·심각)을 **세 번의 삽질 끝에 완성**하면서 ① **RF 수정 정식 방법**을 확립하고 ②
**Giri를 제목↔내용 프레임 검수로 업그레이드·배포**했다. 나머지 5건 + Writer/Director 일관성 + 근본은 다음.

---

## ★ 확립된 RF 수정 정식 방법 (메모리 `rf_fix_production_reproduction`에도 기록)
**수동 재렌더(ssh에서 그냥 python)는 금지** — 프로덕션 env(video_actions Gemini 키)를 못 써서
`_rf_action_grounded_captions`(cameraman.py:2849)의 영상 기반 캡션이 실패 → 캡션이 pd_notes(텍스트) fallback으로 **날조**된다.
- **VM 접속**: `gcloud compute ssh rianileo@rianileo-brain --zone=asia-northeast3-a --project=rianileo-veo --tunnel-through-iap`
  (★유저=`rianileo`; 내 계정은 DB `-rw-------` 못 읽음). 복잡 쿼리/스크립트는 **base64로 전달**(따옴표·pkill 자기매칭 회피).
- **★핵심: 수동 재렌더도 `deploy/run_job.sh <script.py>`로 감싸면 env(video_actions 키 + PATH의 `~/.local/bin` static ffmpeg=text_align) 로드**돼 캡션이 영상 기반이 된다. run_job.sh는 `python "$@"` 형태(python 빼고 스크립트만 넘길 것).
- **render 우회**: `render_card`는 approved 카드만 → published 카드는 `generate_manifests`+`run_real_footage_pipeline` 직접 호출(워크디렉토리를 `cameraman_<cid8>_<ts>`로 — reupload가 render_meta title 매칭).
- **캡션 검증은 반드시 프레임(영상 스샷)으로.** captions.json 텍스트만 믿다 PD에게 "뭔 개소리야" 들었다.
- **교체**: `scripts/reupload_episode.py --card <old_vid> --video <mp4>` (veto old→upload new→같은 publish_at 재예약→DB update).
- **veto**: `youtube.upload.veto_video(vid, delete=False)`. ⚠️ pkill -f에 'launch_selfheal' 쓰면 ssh 명령줄 자기매칭으로 연결 끊김(255). IAP 터널 누수 시 로컬 `pkill -f start-iap-tunnel`.

## ★ Giri 업그레이드 (배포됨, commit 000ee65 push+VM pull 확인)
`agents/reviewer.py` CHECK 0에 **제목↔내용(특히 첫 컷) 일관성 CAP** 추가: 제목이 선언한 펫/주제를
컷(특히 cut1=훅)이 배신하면(다른 펫 SOLO·무관 장소/사건) → `caption_vs_clip_mismatches` + 수정필요 + **cap ≤5**.
worked example = 이번 실패(제목 "딸옷 레오"인데 cut1 카페/랴니). false-positive 가드 포함(함께 있는 펫/다른 각도 OK).
ship gate(`GIRI_PASS_VERDICTS`)는 "수정필요" auto-ship 안 함 — OK.

## ✅ 11/09 18:00 완성 (bPidPo4wT9Q, 라이브 예약 확인)
"집에 오자마자 딸 옷에 꽂힌 레오 👕 — 소매가 머리에 쏙" / 레오 딸옷 냄새 2컷(cut2 med_11_08_232715 + cut3 med_11_08_232709) /
video_actions 캡션(킁킁출동·미어캣모드·탐색왕스캔) / 제목-내용 일관 / 프레임검증 통과.
- 삽질 경로(교훈): ①AI영상 혼입(med_05_11 한복벚꽃뽀뽀 icloud→RF풀)→수동재렌더(교체)→**캡션 날조**(video_actions 키 없어서)→veto ②정식재생산(launch_selfheal)→cut1 카페/랴니 제목불일치→veto ③검증 레오클립 수동지정+run_job.sh→완성.
- AI영상 med_2026_05_11_080147_icloud_3d87f548 = RF풀 제외(quality_score=0+`[AI_GENERATED_EXCLUDE]`, PD승인).
- ★자동재생산(launch_selfheal+GiriCAP)은 **리롤 수렴 실패**(Writer가 제목-내용 일관 컷 못 골라 매번 cap→리롤, 워크디렉토리 5개 난립). Giri(checker)만으론 부족.

## ☐ 다음 세션 NEXT (우선순위)
1. **★Writer/Director 제목-내용 일관성** (review-learning, giri-update와 lockstep) — Giri CAP만으론 리롤 수렴 안 함. Writer가 애초에 제목↔모든 컷 일관되게 생산해야. (PD "작가 디렉터도 다들 놀아?")
2. **나머지 RF 예약 4건** (위 정식 방법으로, 각 컷 프레임 검증 필수):
   - 11/09 21:00 `qPnx94zrrTU` — 제목 한자 "好奇심"+"회전묘기"(날조), cut0(차안)+cut2(med_09_30_053811 카페) 혼합 → 차안 통일. ★제목 DB≠YT(DB="주말 나들이 차 안" 깔끔, YT=한자/날조) 경로 조사.
   - 11/10 21:00 `K-ccBl0MdyU` — cut1(med_10_23_002051 나무기둥)+cut2(med_09_14_235141 나무올라 과사용) 둘다 나무 → 하나 교체.
   - 11/11 18:00 `2N1fg3u0vSg` — 야외 과노출(밝기) 색보정.
   - 11/11 21:00 `gNXYzdr9T2c` — cut0기찻길+cut1바위+cut2창가 혼합 → 기찻길 통일(랴니 클립 추가) or "문경여행" 컨셉.
3. **근본**: AI생성물 RF풀 혼입 필터(인입/선택 단계; scene_desc에 한복/CG/벚꽃장식 등) + 제목 DB≠YT 경로.

## 참조
- Task #2~6 (RF 4건+근본). 진행 로그 recent. 메모리: `rf_fix_production_reproduction`, `mv_still_confirm_gate`.
- 6건 소스 진단 전체 = 이 세션 진행 로그 + Task 설명.
