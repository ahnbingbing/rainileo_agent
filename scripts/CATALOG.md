# scripts/CATALOG — reusable pipeline scripts (AUTO-GENERATED, do not edit)

> Regenerate: `python3 scripts/gen_knowledge_index.py`. **Check here before writing a new script** — the thing you need may already exist (e.g. `build_bumpers.py`). Excludes 195 one-off `_*.py` diagnostics.

**118 reusable scripts.**

| script | purpose | usage |
|--------|---------|-------|
| `scripts/animate_hero.py` | 정지 사진 한 장을 OpenAI Sora API 로 보내서 "살짝 움직이는" mp4 로 받아오는 | python3 scripts/animate_hero.py         --image /Users/ligi/Photos/leo_window.jp |
| `scripts/animate_hero_veo3.py` | Google Veo 3 image-to-video wrapper (parallel to animate_hero.py for sora-2). | python3 scripts/animate_hero_veo3.py         --image data/output/decorated/cut5_ |
| `scripts/animate_hero_veo3_vertex.py` | Vertex AI variant of animate_hero_veo3.py. Same CLI surface but talks to | python3 scripts/animate_hero_veo3_vertex.py         --image data/tmp/episode_02_ |
| `scripts/animate_seedance_i2v.py` | Seedance 2.0 via BytePlus Ark API. Three generation modes. | python3 scripts/animate_seedance_i2v.py \ |
| `scripts/api_cost_report.py` | daily AI-API usage / cost digest (PD 2026-06-25). |  |
| `scripts/assemble_episode.py` | Stitch the 5 captioned cuts into a single episode mp4 + add background music | python3 scripts/assemble_episode.py |
| `scripts/av_concept_first_swim.py` | Author the AV (ai_vtuber) storyboard for '랴니의 첫 수영 도전기' via the pipeline |  |
| `scripts/av_concept_pestcontrol.py` | Generate the AV (ai_vtuber) storyboard for '레오 방역반장' via the pipeline |  |
| `scripts/backfill_actions.py` | populate assets.action_moments via the Gemini native-video | python scripts/backfill_actions.py --since 2026-09-01 --limit 50 |
| `scripts/backfill_durations.py` | Backfill NULL `assets.duration_sec` for video clips via ffprobe (PD 2026-09-04). |  |
| `scripts/backfill_geo.py` | Backfill GPS grounding (gps_lat/lon/alt, geo_place, geo_water) onto already-ingested |  |
| `scripts/backfill_geo_scene.py` | Scene-model water grounding for GPS-less clips (PD 2026-11-26, Option A + C). |  |
| `scripts/backfill_grandma_knowledge.py` | Backfill the knowledge layer from grandma/grandpa conversation history. |  |
| `scripts/backfill_knowledge.py` | populate assets.clip_knowledge via the Gemini native | python scripts/backfill_knowledge.py --limit 30            # sample backfill (B0 |
| `scripts/backfill_milestones.py` | Nightly refresh of pet "첫 경험" milestones (PD 2026-12-01). |  |
| `scripts/bootstrap_stickers.py` | Generate a starter set of decorative sticker PNGs (240x240, transparent | python3 scripts/bootstrap_stickers.py |
| `scripts/build_0617_rf_cards.py` | PD 2026-06-17 (트러스트 빌드): hand-craft TWO RF cards for 6/17 from PD-chosen |  |
| `scripts/build_bumpers.py` | Pre-render the reusable channel intro/outro bumper mp4s from the static | python3 scripts/build_bumpers.py |
| `scripts/build_burst_clips.py` | Convert iOS burst-photo sequences into short smooth video clips + register them as |  |
| `scripts/build_cut_prompts.py` | Regenerates all 5 per-cut prompt files for Episode 1, each with a distinct | python3 scripts/build_cut_prompts.py |
| `scripts/build_photo_sequences.py` | Turn same-session PHOTO bursts into flowing 9:16 video clips + register them as |  |
| `scripts/build_scene_refs.py` | Build the canonical scene reference image library: one empty-of-pets photo | python3 scripts/build_scene_refs.py |
| `scripts/burn_captions.py` | Burn bilingual (KO/EN) captions into the 5 animated mp4 cuts using ffmpeg's | python3 scripts/burn_captions.py |
| `scripts/cctv_finish.py` | Home-cam (CCTV) finishing pass for an ai_vtuber episode. |  |
| `scripts/check_canon.py` | Canon guard — fails if a stale/wrong character fact reappears anywhere. |  |
| `scripts/cluster_ungrounded_geo.py` | Image-cluster the GPS-less clips so PD grounds a whole place by answering a few |  |
| `scripts/composite_pets_poc.py` | POC: pets-only render + PD photo background. | python3 scripts/composite_pets_poc.py \ |
| `scripts/deco_anim.py` | Per-frame animated decoration for kawaii-pet-channel style shorts. |  |
| `scripts/decorate_cut.py` | 원본 사진 한 장 (또는 동영상의 대표 프레임 한 장) 을 OpenAI gpt-image-1 | python3 scripts/decorate_cut.py \ |
| `scripts/decorate_raw.py` | Thin wrapper around the OpenAI gpt-image-1 image.edit endpoint that takes | python3 scripts/decorate_raw.py       --image data/assets/photos/2026/<file>.jpe |
| `scripts/edit_style.py` | post-assembly "impact edit" style layer (Phase 0 demo). |  |
| `scripts/export_clips_for_capcut.py` | Export each Episode 1 cut as a standalone 1080x1920 H.264 MP4 with the | python3 scripts/export_clips_for_capcut.py |
| `scripts/extract_clips_ep04.py` | EP04 일상 pipeline — extract video clip windows, scale/pad to 1080×1920, | python3 scripts/extract_clips_ep04.py |
| `scripts/face_refs.py` | extract per-person FACE CROPS from a real source photo, to use as Seedance |  |
| `scripts/faceswap.py` | Face-swap REAL parent faces onto a generated scene (Fal fal-ai/face-swap) so a synth memory cut shows |  |
| `scripts/gcs_backfill.py` | Phase 3 of the GCS migration (PD 2026-06-21): backfill OFFLOADED originals. |  |
| `scripts/gcs_mirror.py` | Mirror local pet assets to the GCS bucket (Phase 1 of the GCS migration, PD |  |
| `scripts/gen_bgm_library.py` | seed a Suno-generated BGM library, tagged by the channel's | python scripts/gen_bgm_library.py --per-mood 2                 # seed every mood |
| `scripts/gen_cut_stills.py` | Per-cut still 시안 generator for the AV still→Seedance method. |  |
| `scripts/gen_music.py` | generate grammar BGM with Vertex AI Lyria (google/lyria-002). |  |
| `scripts/gen_song.py` | generate a FULL SONG WITH VOCALS from lyrics (Suno), for original MVs. | python3 scripts/gen_song.py --lyrics-file data/tmp/mv/lyrics.txt       --style " |
| `scripts/gen_still_fal.py` | Image-edit still generation via fal.ai FLUX.1 Kontext — preserves the subject in an input | python scripts/gen_still_fal.py --image <in.png> --prompt "<edit>" --out <out.pn |
| `scripts/gen_still_multiref.py` | Generate ONE composed still from a background + multiple character refs via | python3 scripts/gen_still_multiref.py      --bg assets/backgrounds/bg_83150ae6.j |
| `scripts/gen_still_t2i.py` | Text-to-image still via fal.ai FLUX.1 [pro] v1.1 — generates a whole SCENE from a prompt | python scripts/gen_still_t2i.py --prompt "<scene>" --out <out.png> [--aspect 9:1 |
| `scripts/generate_character_scene.py` | Character-based scene generation. | python3 scripts/generate_character_scene.py         --prompt "Leo sitting at a t |
| `scripts/generate_ref_sheets.py` | Auto-generate the per-character / per-pose reference sheets that the Director | python3 scripts/generate_ref_sheets.py |
| `scripts/generate_stickers_ai.py` | Generate transparent PNG stickers using OpenAI's gpt-image-1 model | python3 scripts/generate_stickers_ai.py --category hearts --count 8         --st |
| `scripts/geo_thumb.py` | One small representative frame per asset, written at INGEST time (PD 2026-11-26). |  |
| `scripts/grandmompapa_nudge.py` | proactive grandmompapa messages (PD 2026-06-24). | python scripts/grandmompapa_nudge.py morning |
| `scripts/hammi_sick_board.py` | AV cuts for the "함미가 아픈 날, 레오랑 랴니는" special episode. |  |
| `scripts/hammi_sick_prep.py` | EDL prep for "함미가 아픈 날, 레오랑 랴니는" (RF+AV mixed). | python scripts/assemble_episode.py --captions scripts/prompts/hammi_sick_caption |
| `scripts/hammi_sick_seedance.py` | Seedance FAST i2v for the "함미가 아픈 날" special episode. |  |
| `scripts/impact_edit.py` | REAL impact re-editor from raw clips (not a filter). |  |
| `scripts/index_bgm.py` | Index every mp3 under assets/bgm/ into bgm_tracks |  |
| `scripts/ingest_register.py` | Register Mac-synced iCloud assets into the VM DB (PD 2026-07-06). |  |
| `scripts/intake_report.py` | channel INTAKE recovery tracker. |  |
| `scripts/ken_burns.py` | Ken-Burns a STILL into a 9:16 clip (slow zoom/pan) — for SYNTH cuts whose AI faces DRIFT under i2v | python3 scripts/ken_burns.py --image still.png --out clip.mp4 [--dur 6] [--dir i |
| `scripts/kling_i2v.py` | Kling i2v (Fal.ai) — animate ONE still into a clip. The family_memory lane's engine: Kling ACCEPTS | python3 scripts/kling_i2v.py --image <still> --out <mp4> --prompt "<motion>" [-- |
| `scripts/knowledge_search.py` | find prior-art before reinventing (notes/knowledge_system_design.md P1). | python3 scripts/knowledge_search.py "render a channel bumper" |
| `scripts/make_banner_card.py` | Build a 1080x1920 vertical banner card for the Episode 1 intro/outro, |  |
| `scripts/make_mv.py` | reusable Ryani×Leo MUSIC-VIDEO pipeline (PD 2026-10-29). | python3 scripts/make_mv.py --config mv.json |
| `scripts/mark_pool_exclude.py` | Mark assets [EXCLUDE] so the RF/AV candidate pool never selects them again. |  |
| `scripts/measure_rf_batch_oneshot.py` | One-shot measurement of the 12-07 RF batch — first live run of the determinism refactor |  |
| `scripts/motion_b_vlm.py` | Method B: VLM (Gemini vision) check on first/last frames. | python3 scripts/motion_b_vlm.py path/to/clip.mp4 |
| `scripts/mv_align.py` | Stage 2 — karaoke line alignment for the MV pipeline. |  |
| `scripts/mv_brillion_board.py` | PERSISTED board driver for 「브릴리언 몸값 레오」 MV. | python scripts/mv_brillion_board.py --list |
| `scripts/mv_brillion_gpt.py` | gpt-image-2 (OpenAI) render of the 브릴리언 몸값 레오 board. |  |
| `scripts/mv_brillion_seedance.py` | PERSISTED Seedance FAST i2v render for 「브릴리언 몸값 레오」. |  |
| `scripts/mv_prompt_guards.py` | MV 스틸/i2v 생성 프롬프트 — 재사용 가드 모듈 (파이프라인 계약). |  |
| `scripts/mv_render.py` | Stage 6 — AV Seedance FAST i2v render (manifest-driven, generic). |  |
| `scripts/mv_still.py` | Stage 5 — MV still board (gpt-image-2, ref-lock) + contact sheet. |  |
| `scripts/mv_tango_C_assemble.py` | assemble Tango C (YDKMN) MV from the 13 Seedance cuts. |  |
| `scripts/mv_tango_C_board.py` | PERSISTED board driver for Tango C (You Don't | python scripts/mv_tango_C_board.py --list |
| `scripts/mv_tango_C_render.py` | PERSISTED Seedance render driver for Tango C (YDKMN). | python scripts/mv_tango_C_render.py --list |
| `scripts/mv_tango_v17_rebuild.py` | rebuild Tango A (noir) MV at v17 with the | python scripts/mv_tango_v17_rebuild.py --plan        # print the plan, render no |
| `scripts/mv_title_card.py` | MV 타이틀 카드 PNG 컴포저 + ★자동 무드 선택 (make_mv `title_image`용, 재사용). |  |
| `scripts/overlay_fx.py` | composite a themed graphic EFFECT onto a rendered AV cut, the right |  |
| `scripts/packaging_report.py` | packaging + bumper experiment dashboard. |  |
| `scripts/photo_sequence.py` | turn a time-clustered PHOTO BURST into a flowing | python3 scripts/photo_sequence.py --photos /tmp/seq.json --out out.mp4       --p |
| `scripts/pick_thumbnail.py` | choose the channel thumbnail for a rendered episode | python scripts/pick_thumbnail.py --video EP.mp4 --out thumb.jpg |
| `scripts/pin_episode.py` | PIN an already-rendered episode mp4 to a future | python scripts/pin_episode.py         --video data/output/episodes/episode_rf_20 |
| `scripts/populate_character_objects.py` | Phase G populator. | python3 scripts/populate_character_objects.py |
| `scripts/populate_set_objects.py` | Phase B populator. | python3 scripts/populate_set_objects.py |
| `scripts/preprocess_for_i2v.py` | Prepare source photos for Veo i2v (and the AI regen step that may sit between). | python3 scripts/preprocess_for_i2v.py         --in data/assets/photos/2026/med_2 |
| `scripts/preview_assets.py` | Open candidate assets in macOS Preview/QuickTime |  |
| `scripts/process_board_escalations.py` | Autonomous executor for rayleo_board escalations (PD 2026-06-22; exec upgrade 2026-06-25). |  |
| `scripts/process_card_stickers.py` | Read a Concept Card JSON file, extract its `sticker_additions` array, | python3 scripts/process_card_stickers.py data/concept_cards/2026-05-15.json |
| `scripts/prompt_negation_lint.py` | Negation lint for generator prompts (rule → executable check). | python3 scripts/prompt_negation_lint.py --model seedance --text "..." |
| `scripts/qa_review.py` | Automated QA review of rendered episodes. | python3 scripts/qa_review.py <video.mp4> --concept <concept.json> |
| `scripts/recaption_finish.py` | Re-caption an already-rendered episode WITHOUT re-rendering ($0): burn a new |  |
| `scripts/recaption_slot.py` | the CAPTION-PRESERVE re-render (roadmap A1/A2). |  |
| `scripts/regen_end_frame.py` | Generate an END frame for Veo 3.1's first+last frame interpolation mode. | python3 scripts/regen_end_frame.py |
| `scripts/regen_vtuber_style.py` | AI image regen (Gemini 2.5 Flash Image / nano-banana) for vtuber-style photo | python3 scripts/regen_vtuber_style.py --cut cut1_peony_greeting |
| `scripts/render_av_episode.py` | Generic AV (ai_vtuber) episode render from Giri-picked stills. |  |
| `scripts/render_av_one.py` | Produce + render ONE ai_vtuber episode for a target date from a prescriptive |  |
| `scripts/render_episode_1.py` | Episode 1 final render |  |
| `scripts/render_first_swim.py` | Render the AV episode '랴니의 첫 수영 도전기' from the Giri-picked stills. |  |
| `scripts/render_rf_grass_mukbang.py` | Render the PD-directed RF episode '레오 풀먹방' — montage of the 2026-05-05 cat-grass |  |
| `scripts/render_rf_one.py` | Produce + render ONE real_footage episode for a target date and print the mp4 path. |  |
| `scripts/retag_subjects.py` | One-shot backfill that re-tags every asset row |  |
| `scripts/reupload_episode.py` | take down a card's current YouTube upload and | python scripts/reupload_episode.py --card 47629c67 --video data/output/episodes/ |
| `scripts/review_bgm.py` | Listen-and-tag CLI for bgm_tracks. |  |
| `scripts/rf_two_review_0622.py` | Render TOMORROW's 2 RF slots (2026-06-22) in REVIEW mode — no upload, no Slack. |  |
| `scripts/schedule_0617_rf.py` | Upload + schedule the two hand-crafted 6/17 RF episodes (cafe @12:30, groom @21:00). |  |
| `scripts/session_context.py` | Session-start shared-loop context: recent progress log + open board escalations. |  |
| `scripts/slack_listener.py` | long-running Slack Socket Mode listener. |  |
| `scripts/slack_sync.py` | unified Slack channel → DB sync. | python3 scripts/slack_sync.py                  # sync all channels since last |
| `scripts/slot_ab_report.py` | settle the 6-slot vs 5-slot question with CHANNEL-level data. |  |
| `scripts/sticker_scatter.py` | Scatter decorative PNG stickers across a 1080x1920 transparent canvas |  |
| `scripts/stop_output_guard.py` | Stop hook — blocks a reply that breaks an observable CLAUDE.md / handoff rule, and logs adherence. |  |
| `scripts/swap_bgm.py` | replace the main BGM of an already-assembled episode | python scripts/swap_bgm.py swap --in EP.mp4 --bgm assets/bgm/NEW.mp3 --out OUT.m |
| `scripts/sync_bgm_claims.py` | pull live YouTube Content-ID claim signals into the | python scripts/sync_bgm_claims.py --videos QlgbeyqkpDI jfyqT-7SqAU |
| `scripts/tag_assets_vlm.py` | Bulk VLM analysis of all assets. | python3 scripts/tag_assets_vlm.py                    # all untagged |
| `scripts/trend_feed.py` | populate the `trends` table that the arc season-planner and | python scripts/trend_feed.py refresh            # calendar + live discovery |
| `scripts/tts_narration_poc.py` | POC: TTS narration on one cut. | python3 scripts/tts_narration_poc.py \ |
| `scripts/video_actions.py` | temporal ACTION/moment extraction from a clip via Gemini video. | python3 scripts/video_actions.py data/assets/clips/2026/med_..._icloud_x.mov |
| `scripts/vlm_captioner_poc.py` | POC: Gemini Vision reads rendered video, writes captions. | python3 scripts/vlm_captioner_poc.py \ |
| `scripts/y2k_overlay.py` | composite hand-built Y2K / 「990 사주아이」 PIXEL sprites onto a rendered MV cut. |  |
