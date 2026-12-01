# 디스크/공간 관리 — 런북

> 로컬은 캐시, GCS가 진실. 재생성 가능한 것과 GCS에 미러된 것만 지운다. 소스 미디어 삭제는
> verify-then-delete(파일별 GCS 확인)로만. 재누적은 launchd prune이 막는다.

## 1. 공간 모델 (왜 지워도 안전한가)

- **`gs://rianileo-assets` = 진짜 소스.** clips/photos/output/songs/db_sync. 로컬보다 수퍼셋
  (예: GCS clips 3890 vs Mac 로컬 1479). 버킷 위치 ASIA-NORTHEAST3.
- **로컬 `data/assets`는 부분 캐시.** `agents/cameraman.py:_ensure_local`이 **GCS-first**로
  없으면 자동 재다운로드(PD 2026-06-21, "efficient model"의 의도된 동작) + Mac은 osxphotos
  iCloud 폴백. 즉 로컬 소스 미디어는 지워도 렌더 시 자동 복구된다.
- **MV/에피소드 산출물**은 완성본만 영구 가치: 완성본 mp4 + 곡은 GCS/YouTube에, 나머지(스틸·
  i2v 컷·`_mvwork_*`·contact_sheet)는 재생성 가능한 스크래치.

## 2. 어디가 무겁나 (측정부터, 추측 금지)

```
du -sh data/* | sort -rh            # Mac: data/assets(캐시)·data/tmp/mv(MV작업)·data/output
du -sh data/tmp/mv/* | sort -rh     # MV 슬러그별 (대부분 죽은 실험)
gcloud storage du -s gs://rianileo-assets           # GCS 총량(저장 비용)
gcloud storage du -s gs://rianileo-assets/clips     # prefix별
```
VM(rianileo-brain)은 prune_render_scratch.sh가 상시 트림 → 보통 여유 충분(2026-12-01 기준 48%).

## 3. 안전 정리 레시피

**A. 재생성 스크래치 (즉시, 손실 0)** — `_mvwork_*`, contact_sheet, 구 스틸 버전, seedance_raw,
phaseb_samples/style_demo, agent.db.bak, 30일+ 로그, 죽은 실험 MV 슬러그 전체(곡만 먼저 아카이브).

**B. 완성본·곡은 GCS 아카이브 후 트림** — 곡 전부 → `gs://…/songs/<slug>/`, 완성본 mp4 →
`gs://…/output/mv/`. **업로드 개수/크기 일치 검증 후** 로컬 삭제.

**C. 소스 미디어(data/assets)는 verify-then-delete만** — 블랭킷 rm 금지. 파일별로
`icloud.gcs.blob_name()` → `list_blob_names()` 셋 멤버십 확인, **GCS에 있는 것만** 삭제, 미러
안 된 신선분은 보존. (스크립트 패턴: §5.)

**D. 잔챙이** — `git gc --prune=now`, `sqlite3 data/agent.db "VACUUM;"`.

> ⚠️ **프로덕션 GCS 버킷 파일 삭제 / VM sudo 조회**는 자동 가드가 막는다(정당) — PD 명시 승인
> 받고 실행. 소스 미디어 삭제도 "ㄱ" 같은 짧은 확인이 아니라 명시 승인 후.

## 4. 재누적 방지 (자동)

- **Mac**: `scripts/prune_mv_scratch_mac.sh` + launchd `com.rianileo.prunemv`(매주 일 04:00 KST).
  재생성 가능한 MV 스크래치만 트림(완성본·manifest·곡 보존). VM `prune_render_scratch.sh`의 로컬 쌍.
- **VM**: `scripts/prune_render_scratch.sh`(crontab.vm, 일일) — cameraman 워크딜·seedance_raw·
  GCS미러된 에피소드(>4d). "디스크 풀 → render_error → 빈 슬롯" 사고(2026-08-21) 방지용.

## 5. verify-then-delete 패턴 (소스 미디어)

```python
from icloud import gcs
gset = gcs.list_blob_names("clips/") | gcs.list_blob_names("photos/")   # 한 번에 목록
for lp in local_asset_files:
    if (k := gcs.blob_name(lp)) and k in gset:
        os.remove(lp)          # GCS에 있으니 안전
    # else: 보존 (미러 안 됨)
```

## 6. 2026-12-01 대청소 결과 (레퍼런스)

레포 64G → 14G, 여유 6.2G → 55G (**~51G 확보**).
- 죽은 실험 MV 슬러그 54개·출시작 중간물·전역 스크래치 17.3G + 로그 104M.
- `data/assets` 29G → 225M (verify-then-delete, 미러된 3578개만; 미러 안 된 176=메타파일만 보존).
- `data/output/mv/_mvwork_*` 4.8G.
- 아카이브: 곡 161개 → songs/, 완성본 6개 → output/mv/ (검증 일치).

## 7. 남은 선택 레버 (급하지 않음)

- **GCS 수명주기**: 옛 연도 clips/photos → Coldline/Archive 자동전환. 월 ~$1-2 절감(소액).
  ★주의: 로컬 프루닝 후 clips를 렌더마다 GCS fetch하니 **콜드티어는 자주 안 쓰는 옛 연도에만**
  (retrieval 비용). 수명주기 by-age가 정답.
- GCS output junk(episode_1·retry_*.sh), Mac episodes 1.9G(미러 안 됨) — 소량.
