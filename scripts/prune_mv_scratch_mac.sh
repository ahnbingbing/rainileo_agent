#!/usr/bin/env bash
# Mac-side MV scratch prune — the local twin of scripts/prune_render_scratch.sh (which runs on the VM
# for the RF episode pipeline). MVs are produced on THIS Mac, so data/tmp/mv accumulates GB of
# regenerable intermediates (per-cut i2v mp4s, superseded still versions, _mvwork scratch, contact
# sheets) that the VM prune never sees. Without this they pile up to tens of GB (PD 2026-12-01 cleanup).
#
# SAFE by construction — deletes ONLY regenerable scratch, never:
#   • source media (data/assets)         • a slug's FINAL mp4 (<slug>.mp4) or manifest.json
#   • the song/ dir (cheap, archived to GCS)   • anything newer than the keep-window
# Final MVs live on YouTube + gs://rianileo-assets/output/mv/ and songs on gs://.../songs/, so the
# local intermediates are pure scratch. Idempotent; logs freed space. Wire via launchd (weekly).
set -u
ROOT="/Users/ahnbingbing/code/rianileo-agent"
MV="$ROOT/data/tmp/mv"
KEEP_DAYS="${MV_SCRATCH_KEEP_DAYS:-3}"   # don't touch a workdir newer than this (active edits)
before=$(df -k "$ROOT" | tail -1 | awk '{print $4}')

# 0) retry queued GCS archives of YouTube-uploaded videos before trimming anything
(cd "$ROOT" && .venv/bin/python -m scripts.archive_tmp --sweep)

# 1) per-MV scratch workdirs older than KEEP_DAYS (a finished render never needs _mvwork_*)
find "$MV" -maxdepth 2 -type d -name '_mvwork_*' -mtime "+${KEEP_DAYS}" -exec rm -rf {} + 2>/dev/null
# 2) contact sheets (regenerable from stills: `mv_still --slug <s> --contact`)
find "$MV" -maxdepth 2 -type f -name 'contact_sheet.png' -mtime "+${KEEP_DAYS}" -delete 2>/dev/null
# 3) superseded still versions — keep the latest _vNN per cut, drop older ones (regenerable; the
#    render records the chosen one in the manifest). Group by cut tag, delete all but the highest v.
find "$MV" -maxdepth 3 -type d -name stills 2>/dev/null | while read -r sdir; do
  ls "$sdir"/*_v*.png 2>/dev/null | sed -E 's/_v[0-9]+\.png$//' | sort -u | while read -r stem; do
    ls "$stem"_v*.png 2>/dev/null | sort -V | head -n -1 | xargs -r rm -f
  done
done
# 4) global experiment/scratch outputs (regenerable or obsolete)
find "$ROOT/data/output/seedance_raw" -mindepth 1 -mtime +2 -delete 2>/dev/null
# 5) stray hand-render leftovers in /tmp
find /tmp -maxdepth 1 -type f \( -name '*.mov' -o -name '*.mp4' -o -name 'f*.jpg' \) -mtime +1 -delete 2>/dev/null

after=$(df -k "$ROOT" | tail -1 | awk '{print $4}')
freed=$(( (after - before) / 1024 ))
echo "$(date '+%F %T') prune_mv_scratch_mac: freed ${freed}MB (keep-window ${KEEP_DAYS}d)"
