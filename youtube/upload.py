"""
youtube/upload.py — upload a rendered Short to YouTube.

Phase 0: this is the integration boundary the Cameraman calls when a card is `approved`.
Default privacy = private (set via .env YOUTUBE_DEFAULT_PRIVACY) so nothing accidentally goes live
during the launch-day shakedown.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from .oauth import get_youtube

log = logging.getLogger("youtube.upload")
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PRIVACY = os.getenv("YOUTUBE_DEFAULT_PRIVACY", "private")


def upload_short(
    video_path: Path | str,
    title: str,
    description: str,
    tags: list[str] | None = None,
    privacy: str | None = None,
    publish_at_iso: str | None = None,   # e.g. "2026-05-10T12:00:00Z" for scheduled-public
) -> dict:
    yt = get_youtube()
    # Deterministic canon last-line: a Writer-invented age-gap / birth-year ("나 2024년생
    # 고양이인데~") must not reach a viewer via the TITLE either — the caption burn already
    # corrects it, this covers the same fabrication in the title/description. (agents.canon
    # is the single source; see correct_canon_age_text.)
    try:
        from agents.canon import correct_canon_age_text
        title = correct_canon_age_text(title)
        description = correct_canon_age_text(description)
    except Exception:
        pass
    body: dict = {
        "snippet": {
            "title": title[:100],                 # YouTube hard cap
            "description": description[:5000],
            "tags": (tags or [])[:30],
            "categoryId": "15",                   # Pets & Animals
        },
        "status": {
            "privacyStatus": (privacy or DEFAULT_PRIVACY),
            "selfDeclaredMadeForKids": False,
        },
    }
    if publish_at_iso:
        body["status"]["privacyStatus"] = "private"
        body["status"]["publishAt"] = publish_at_iso

    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True, mimetype="video/mp4")
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        try:
            status, response = req.next_chunk()
            if status:
                log.info("upload %.0f%%", status.progress() * 100)
        except HttpError as e:
            raise RuntimeError(f"upload failed: {e}") from e

    log.info("upload ok: video_id=%s", response["id"])
    # PD 2026-11-15: a SCHEDULED upload must verify publishAt actually stuck. YouTube is
    # eventually-consistent and occasionally accepts the insert but silently drops
    # publishAt — the video then sits `private` FOREVER while our DB records it as
    # "scheduled/published" (the 11/17 18:00 slot that vanished: DB uploaded=1 +
    # publish_at set, but YT publishAt=None → the slot never aired and nothing caught it).
    # The veto path already verifies publishAt got CLEARED; this is its mirror — verify it
    # got SET. On failure we raise, so the caller treats the slot as unscheduled (loud) in-
    # stead of trusting a silent half-state. Kill switch: YT_VERIFY_PUBLISHAT=0.
    if publish_at_iso and os.getenv("YT_VERIFY_PUBLISHAT", "1") != "0":
        if not ensure_scheduled(response["id"], publish_at_iso, yt=yt):
            raise RuntimeError(
                f"upload {response['id']} 예약 실패: publishAt이 YouTube에 박히지 않음 "
                f"(요청 {publish_at_iso}). 슬롯이 조용히 비지 않도록 중단.")
    # Uploaded: move this video's data/tmp workdir to GCS in the background (never raises).
    from scripts.archive_tmp import on_uploaded
    on_uploaded(video_path, response["id"])
    return response


def ensure_scheduled(video_id: str, publish_at_iso: str, yt=None,
                     attempts: int = 3) -> bool:
    """Guarantee `video_id` is private + carries a publishAt on YouTube, (re)asserting the
    schedule until it sticks. Returns True once confirmed, False if publishAt would not
    persist after `attempts` (caller must treat the slot as NOT safely scheduled). Used
    both inline after a scheduled upload and by the reconciler that repairs DB-says-
    scheduled / YouTube-has-no-publishAt drift."""
    yt = yt or get_youtube()
    for attempt in range(attempts):
        try:
            items = yt.videos().list(part="status", id=video_id).execute().get("items", [])
            st = items[0]["status"] if items else {}
        except Exception as e:  # noqa: BLE001
            log.warning("ensure_scheduled: status read failed for %s: %s", video_id, e)
            st = {}
        if st.get("publishAt") and st.get("privacyStatus") == "private":
            if attempt:
                log.info("ensure_scheduled: %s confirmed publishAt=%s", video_id, st.get("publishAt"))
            return True
        try:
            yt.videos().update(part="status", body={
                "id": video_id,
                "status": {"privacyStatus": "private", "publishAt": publish_at_iso,
                           "selfDeclaredMadeForKids": False}}).execute()
        except Exception as e:  # noqa: BLE001
            log.warning("ensure_scheduled: re-apply failed for %s: %s", video_id, e)
        log.warning("ensure_scheduled: %s publishAt not yet set (attempt %d/%d)",
                    video_id, attempt + 1, attempts)
    log.error("ensure_scheduled: %s publishAt WOULD NOT STICK — slot at risk of silent no-publish",
              video_id)
    return False


def set_thumbnail(video_id: str, image_path: Path | str) -> None:
    """Set a custom channel thumbnail on a video (PD 2026-06-24). Needs the
    'youtube' OAuth scope (present in token.json). jpg/png, <2MB, ≥640px wide."""
    yt = get_youtube()
    media = MediaFileUpload(str(image_path), mimetype="image/jpeg")
    yt.thumbnails().set(videoId=video_id, media_body=media).execute()
    log.info("thumbnail set: %s ← %s", video_id, image_path)


def veto_video(video_id: str, delete: bool = False) -> str:
    """Take down an auto-published launch episode (PD /veto). Default = flip to
    private (reversible — the scheduled publishAt is cleared so it won't go
    public). delete=True removes it entirely. Returns the action taken."""
    yt = get_youtube()
    if delete:
        yt.videos().delete(id=video_id).execute()
        log.info("veto: deleted %s", video_id)
        return "deleted"
    # set private + clear any pending publishAt so it never auto-goes-public.
    # Sending status WITHOUT publishAt clears the schedule, but the API is
    # eventually-consistent — one observed video kept its publishAt after the
    # first update, which would let it auto-publish anyway. So VERIFY publishAt
    # is gone and retry once; a private video that still carries publishAt is the
    # dangerous half-state we must not return silently.
    body = {"id": video_id,
            "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False}}
    for attempt in range(2):
        yt.videos().update(part="status", body=body).execute()
        st = yt.videos().list(part="status", id=video_id).execute()["items"][0]["status"]
        if not st.get("publishAt"):
            log.info("veto: set private %s (publishAt cleared)", video_id)
            return "private"
        log.warning("veto: %s still has publishAt after attempt %d — retrying",
                    video_id, attempt + 1)
    log.error("veto: %s publishAt persisted after retry — STILL SCHEDULED", video_id)
    return "private(publishAt 잔존 — 확인 필요)"


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    up = sub.add_parser("upload")
    up.add_argument("video", help="path to .mp4")
    up.add_argument("--title", required=True)
    up.add_argument("--description", default="")
    up.add_argument("--privacy", default=None)
    vt = sub.add_parser("veto")
    vt.add_argument("video_id")
    vt.add_argument("--delete", action="store_true")
    args = ap.parse_args()
    if args.cmd == "veto":
        print(veto_video(args.video_id, delete=args.delete))
    else:  # default/upload (backward compatible)
        out = upload_short(args.video, args.title, args.description, privacy=args.privacy)
        print(out["id"])
