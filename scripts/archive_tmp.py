"""Archive a finished video's data/tmp working folder to GCS after its YouTube upload.

`youtube.upload.upload_short` calls `on_uploaded()` once YouTube has accepted the video.
That queues a marker and starts this module detached, so the upload never waits on it and
never fails because of it. Failed archives stay queued; the next run retries them.

  MV        data/tmp/mv/<slug>/               → gs://<bucket>/tmp/mv/<slug>/, then the local
            copy is removed (manifest.json stays: the MV catalog reads it).
  episode   data/tmp/cameraman_<card>_<ts>/   → gs://<bucket>/tmp/cameraman_…/, copy only:
            caption salvage / re-caption reuse the local workdir, existing prunes trim it.

A local file is removed only if its MD5 equals the GCS object's at that moment.

  .venv/bin/python -m scripts.archive_tmp --sweep            # retry everything queued
  .venv/bin/python -m scripts.archive_tmp --slug mv01        # archive one uploaded MV now
  .venv/bin/python -m scripts.archive_tmp --restore mv01     # bring it back from GCS
Kill switch: TMP_ARCHIVE=0
"""
from __future__ import annotations

import argparse
import base64
import fcntl
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = ROOT / "data" / "tmp"
QUEUE = ROOT / "data" / "output" / "archive_queue"
LOG = ROOT / "data" / "logs" / "archive_tmp.log"
# The uploader's caller still touches the mp4 afterwards (thumbnail, DB row).
GRACE_S = 30 * 60
KEEP_LOCAL = {"manifest.json"}
log = logging.getLogger("archive_tmp")


def workdir_for(video_path: Path | str) -> Path | None:
    """The data/tmp folder that produced this video, or None if it can't be told."""
    p = Path(video_path).resolve()
    mv = (TMP / "mv").resolve()
    if mv in p.parents:
        rel = p.relative_to(mv)
        return mv / rel.parts[0] if len(rel.parts) > 1 else None
    if p.parent == (ROOT / "data" / "output" / "mv").resolve() and mv.is_dir():
        hits = [d for d in mv.iterdir() if d.is_dir() and (d / "manifest.json").exists()
                and (p.stem == d.name or p.stem.startswith(d.name + "_"))]
        return max(hits, key=lambda d: len(d.name), default=None)
    if m := re.search(r"(\d{8}_\d{6})", p.stem):
        hits = list(TMP.glob(f"cameraman_*_{m.group(1)}"))
        return hits[0].resolve() if len(hits) == 1 else None
    return None


def on_uploaded(video_path: Path | str, video_id: str) -> None:
    """Queue + start the archive in the background. Never raises."""
    try:
        if os.getenv("TMP_ARCHIVE", "1") != "1":
            return
        wd = workdir_for(video_path)
        if not wd:
            log.info("no tmp workdir for %s, nothing to archive", video_path)
            return
        enqueue(wd, video_id)
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a") as out:
            subprocess.Popen([sys.executable, "-m", "scripts.archive_tmp", "--sweep", "--wait"],
                             cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                             start_new_session=True)
    except Exception as e:
        log.warning("tmp archive not started for %s (non-fatal): %s", video_path, e)


def enqueue(wd: Path, video_id: str) -> None:
    QUEUE.mkdir(parents=True, exist_ok=True)
    (QUEUE / f"{wd.name}.json").write_text(json.dumps(
        {"dir": str(wd.relative_to(TMP.resolve())), "video_id": video_id, "ts": time.time()}))


def _md5(p: Path) -> str:
    h = hashlib.md5()
    with open(p, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return base64.b64encode(h.digest()).decode()


def _files(wd: Path) -> list[Path]:
    return [Path(d) / n for d, _, names in os.walk(wd) for n in names
            if n != ".DS_Store" and not (Path(d) / n).is_symlink()]


def _key(p: Path) -> str:
    return "tmp/" + p.relative_to(TMP.resolve()).as_posix()


def _remote(bucket, wd: Path) -> dict[str, str]:
    return {b.name: b.md5_hash for b in bucket.list_blobs(prefix=_key(wd) + "/")}


def upload_dir(wd: Path, bucket) -> None:
    from icloud import gcs
    have = _remote(bucket, wd)
    for p in _files(wd):
        if have.get(_key(p)) != _md5(p):
            gcs._upload_blob(bucket.blob(_key(p)), str(p))


def remove_verified(wd: Path, bucket) -> tuple[int, int]:
    """Delete local files whose MD5 matches GCS. Returns (removed, left unverified)."""
    have = _remote(bucket, wd)
    removed = left = 0
    for p in _files(wd):
        if p.parent == wd and p.name in KEEP_LOCAL:
            continue
        if have.get(_key(p)) == _md5(p):
            p.unlink()
            removed += 1
        else:
            left += 1
    for d, _, _ in os.walk(wd, topdown=False):
        try:
            os.rmdir(d)
        except OSError:
            pass  # not empty
    return removed, left


def sweep(bucket, wait: bool = False) -> int:
    """Process the queue. Returns how many entries are still pending."""
    QUEUE.mkdir(parents=True, exist_ok=True)
    with open(QUEUE / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for marker in sorted(QUEUE.glob("*.json")):
            try:
                job = json.loads(marker.read_text())
                wd = (TMP / job["dir"]).resolve()
                if TMP.resolve() not in wd.parents:
                    raise ValueError(f"outside data/tmp: {wd}")
                if wd.is_dir():
                    upload_dir(wd, bucket)
                    if wd.parent == (TMP / "mv").resolve():
                        remaining = job["ts"] + GRACE_S - time.time()
                        if remaining > 0:
                            if not wait:
                                continue
                            time.sleep(remaining)
                        removed, left = remove_verified(wd, bucket)
                        log.info("%s: %d removed, %d left", wd.name, removed, left)
                        if left:
                            continue  # changed since upload: retry next run
                    else:
                        log.info("%s: copied", wd.name)
                marker.unlink()
            except Exception as e:
                log.warning("%s failed, stays queued: %s", marker.stem, e)
        return len(list(QUEUE.glob("*.json")))


def restore(slug: str, bucket) -> int:
    n = 0
    for b in bucket.list_blobs(prefix=f"tmp/mv/{slug}/"):
        dest = TMP / b.name.removeprefix("tmp/")
        if dest.exists():
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        b.download_to_filename(str(part))
        os.replace(part, dest)
        n += 1
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--sweep", action="store_true")
    g.add_argument("--slug", help="MV already uploaded to YouTube")
    g.add_argument("--restore", metavar="SLUG")
    ap.add_argument("--wait", action="store_true", help="wait out the grace period")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    from icloud import gcs
    if not gcs.enabled():
        print("GCS disabled (GCS_ASSETS != 1)")
        return 1
    bucket = gcs._bucket()
    if a.restore:
        print(f"restored {restore(a.restore, bucket)} files")
        return 0
    if a.slug:
        wd = (TMP / "mv" / a.slug).resolve()
        if wd.parent != (TMP / "mv").resolve() or not wd.is_dir():
            ap.error(f"no such MV folder: {a.slug}")
        upload_dir(wd, bucket)
        removed, left = remove_verified(wd, bucket)
        print(f"{a.slug}: {removed} removed, {left} left")
        return 1 if left else 0
    pending = sweep(bucket, wait=a.wait)
    print(f"{pending} pending")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
