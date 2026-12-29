# AGENT_REGISTRY — what each agents/*.py module owns (AUTO-GENERATED, do not edit)

> Regenerate: `python3 scripts/gen_knowledge_index.py`. Find which module does X before writing new code. Purpose = module docstring's first line; entries = public top-level defs.

**67 modules.**

| module | purpose | key entry points |
|--------|---------|------------------|
| `agents/activity_lexicon.py` | Shared activity lexicon — one source of truth for the Giri concept-fidelity gate | `norm_activity()`, `designated_activities()` |
| `agents/api_ledger.py` | per-call AI-API cost ledger (PD 2026-06-25). | `log_call()`, `classify_video_cmd()` |
| `agents/arc.py` | Episode ARC: a unified, LLM-driven story spine across BOTH | `enabled()`, `ensure_tables()`, `set_concept_directive()`, `get_concept_directive()`, `list_concept_directives()`, `series_so_far()`, `record_episode()`, `get_or_refresh_plan()` |
| `agents/asset_dedup.py` | Collapse duplicate-FOOTAGE assets to one canonical row (PD 2026-12-11). | `ensure_column()`, `plan()`, `apply()`, `dedup_asset()`, `main()` |
| `agents/asset_embed.py` | embedding-similarity search over the real asset library. | `embed_texts()`, `build_index()`, `find_similar()` |
| `agents/bandit.py` | av-vs-rf launch A/B: collection + factorial Thompson. | `ensure_table()`, `collect()`, `analyze()`, `report()`, `daily_digest()`, `choose_lane()`, `choose_timeslot()`, `choose_packaging()` |
| `agents/board_progress.py` | stream a detached render's milestones back into the PD's board | `post_board_progress()` |
| `agents/cameraman.py` | Cameraman Agent (Phase 1). | `determine_render_style()`, `generate_manifests()`, `footage_reality_brief()`, `footage_existence_map()`, `run_real_footage_pipeline()`, `run_cartoon_sticker_pipeline()`, `run_ai_vtuber_pipeline()`, `render_card()` |
| `agents/cameraman_brain.py` | Cameraman Brain (Phase 1b). | `search_assets()`, `curate_assets()`, `shot_list_to_manifests()`, `plan_shots()` |
| `agents/canon.py` | Central character canon — the ONE source of truth for the drift-prone facts. | `pet_exists_on()`, `age_era_at()`, `present_stage_ko()`, `correct_canon_names_text()`, `correct_canon_age_text()`, `human_span_phrase()`, `human_elapsed_phrase()`, `scrub_decimal_years()` |
| `agents/caption_salvage.py` | Caption-salvage (PD 2026-06-11). | `is_caption_fixable()`, `salvage()` |
| `agents/channel_manager.py` | Channel Manager agent. | `stabilized_arm()`, `choose_packaging()`, `actual_captions_for_video()`, `actual_captions_for_card()`, `make_packaging()`, `recommend()`, `portfolio_signal()`, `recommend_text()` |
| `agents/character_knowledge_builder.py` | Phase F. | `gather_samples()`, `render_samples_block()`, `call_opus()`, `strip_fences()`, `build_one()`, `chars_with_new_photos_since()`, `main()` |
| `agents/circuit.py` | LLM provider circuit breaker (PD 2026-06-08, fixed 2026-06-12). | `is_down()`, `mark_down()`, `mark_up()`, `reset_all()` |
| `agents/clip_actions.py` | per-clip ACTION layer (Gemini native video) wired into production. | `enabled()`, `ensure_column()`, `extract()`, `store()`, `actions_for()`, `knowledge_enabled()`, `ensure_knowledge_column()`, `extract_knowledge()` |
| `agents/comment_agent.py` | Comment agent (PD 2026-11-12) — reply to the UN-REPLIED viewer comments on our own | `classify()`, `fetch_unreplied()`, `draft_reply()`, `run()`, `main()` |
| `agents/concept_brainstorm.py` | Concept brainstorm + audience-gate (PD 2026-06-14). | `has_active_trends()`, `brainstorm()`, `rank_by_audience()`, `theme_clusters()`, `footage_theme_clusters()`, `water_signal_from_fields()`, `clip_water_signal()`, `clip_shows_water()` |
| `agents/edit_grammar_writer.py` | B4 — grammar-copy Writer (Phase B). | `propose_grammar_copy()` |
| `agents/era_mix.py` | Shared deterministic era-mix detection — generator ↔ checker lockstep. | `captions_narrate_era()`, `era_span_fire()` |
| `agents/facecheck.py` | human-face detection for the no-face HARD RULE (PD 2026-06-08). | `video_has_face()`, `face_box()` |
| `agents/footage_diversity.py` | Footage-diversity gate for the senior director's within-batch A/B/C sources. | `overlap_ratio()`, `violations()`, `used_asset_ids()` |
| `agents/geo.py` | GPS / location grounding for assets (PD 2026-11-25). | `classify_water()`, `geo_from_photoinfo()`, `altitude_from_file()`, `ensure_geo_cols()`, `scene_water_class()`, `geo_label()` |
| `agents/giri_audit.py` | Giri self-audit — surface GAPS between PD's accumulated standards and what Giri enforces. | `enumerate_gates()`, `rubber_stamp_instances()`, `corpus_brief()`, `find_gaps()`, `run()`, `main()` |
| `agents/grammar_slot.py` | B2/B3 — edit_grammar production wiring (Phase B). | `edit_grammar_for_slot()`, `produce_grammar_episode()`, `produce_grammar_episodes_shared()`, `ensure_rolling_window()` |
| `agents/knowledge.py` | learned character/world facts (PD 2026-06-07). | `ensure_table()`, `has_question()`, `add_pending()`, `add_answer()`, `pending_questions()`, `remember_fact()`, `facts_block()`, `is_launch_week()` |
| `agents/launch.py` | First-month launch scheduler (PD 2026-06-07). | `record_launch_thread()`, `video_id_for_thread()`, `record_batch_video()`, `batch_videos_for_thread()`, `video_id_for_fname()`, `resolve_batch_veto()`, `day_assignments()`, `effective_assignments()` |
| `agents/launch_selfheal.py` | Launch batch self-heal (PD 2026-06-10). | `classify_failure()`, `diagnose_failure()`, `run_with_selfheal()`, `main()` |
| `agents/launch_v2.py` | Launch v2 — senior-director batch model (PD 2026-09-21). FLAG-GATED, off by default. | `enabled()`, `active_for()`, `is_produce_day()`, `day_plan()`, `plan_sources_to_grammar()`, `day1_winners()`, `run_v2_batch()` |
| `agents/llm_cascade.py` | Shared LLM cascade (PD 2026-06-02): OpenAI gpt-4.1 → Gemini 2.5 Pro → | `call_text_cascade()`, `call_user_only()`, `call_text_cached()` |
| `agents/milestones.py` | Pet "첫 경험" milestone grounding (PD 2026-12-01). | `ensure_table()`, `detect_experiences()`, `backfill()`, `list_milestones()`, `milestones_block()`, `first_claims()`, `claim_is_grounded()` |
| `agents/models.py` | Central LLM / model canon (PD 2026-06-11). | — |
| `agents/mv_director.py` | Stage 4 — MV Director (per-cut cue-sheet). | `direct_cuts()` |
| `agents/mv_discovery.py` | Stage 0 — MV concept DISCOVERY. | `propose_mv_concepts()` |
| `agents/mv_entities.py` | MV cast single-source (roster-aware entity resolution). | `normalize_roster()`, `resolve()`, `is_default_roster()`, `roster_from_subjects()`, `canonical_subject()`, `locks()`, `refs_and_identity()`, `cast_and_checks()` |
| `agents/mv_physics_gate.py` | VLM still inspector for the MV lane — the pixel-level eyes the deterministic Giri lacks. | `inspect_still()`, `check_still()`, `cast_and_checks_for()`, `inspect_i2v()`, `gate_i2v()`, `gate_stills()` |
| `agents/mv_principles.py` | the ONE source of MV quality principles. | `check_rf_clip_diversity()`, `check_rf_setting_grounding()`, `check_caption_sync()`, `check_solo_cut_foreign_pet()`, `check_anthropomorphic_smile()`, `check_pacing()`, `check_scene_variety()`, `check_concept_freshness()` |
| `agents/mv_producer.py` | MV pipeline orchestrator — the `producer` analogue for original music videos. | `mv_dir()`, `manifest_path()`, `new_manifest()`, `load_manifest()`, `save_manifest()`, `file_hash()`, `stamp_wardrobe()`, `cut_needs_render()` |
| `agents/mv_ref_director.py` | Reference-directing analysis — the real thing behind stage_reference (was a stub). | `analyze_reference()`, `analyze_reference_frames()`, `label_shot_sizes()`, `build_edit_template()`, `load_edit_template()`, `edit_template_grammar_block()`, `fetch_reference()`, `build_homage_doc()` |
| `agents/mv_reviewer.py` | the MV lane's Giri: a skeptical gate that catches the recurring | `review()`, `passed()`, `summary()` |
| `agents/mv_rf_matcher.py` | Stage 4.5 — RF clip matcher (the backbone of an rf_heavy MV). | `set_cut_durations()`, `match_cut()`, `match_manifest()` |
| `agents/mv_songwriter.py` | Stage 1a — MV songwriter (lyrics + Suno style variants). | `write_lyrics()` |
| `agents/notify.py` | quality/ops WARNINGS to a dedicated Slack channel. | `warn()`, `post()` |
| `agents/openai_vision.py` | pd_notes-authoritative multi-frame grounding VLM. | `frames_from_video()`, `ground_frames()`, `ground_video()`, `ground_asset()`, `read_action()` |
| `agents/pd_reviewer.py` | PD daily reviewer (PD 2026-08-17: '매일 내가 손 검수하듯이 검수하는 에이전트'). | `review_batch()`, `main()` |
| `agents/pd_taste.py` | PD-taste selection memory (PD 2026-06-15). | `append_pd_corpus()`, `distill_and_append()`, `ensure_table()`, `log_selection()`, `recent_selections()`, `taste_digest()`, `backfill_initial()` |
| `agents/pet_profile.py` | Layer ① of character knowledge (PD 2026-06-07). | `build_profiles()`, `profile_block()`, `main()` |
| `agents/photo_selector.py` | VLM-based Photo Selector. | `search_candidates()`, `vlm_select()`, `fast_select()`, `search_mixed_assets()`, `select_photos()` |
| `agents/producer.py` | Producer Agent (Phase 2). | `propose_concepts()`, `format_proposal_message()`, `post_revised_proposal()`, `post_proposal()`, `wait_for_pd()`, `finalize_concepts()`, `produce_and_render()`, `send_photo_reminder()` |
| `agents/progress_log.py` | Shared board ↔ CLI progress log (PD 2026-06-27). | `log_progress()`, `recent_progress()` |
| `agents/prompt_loader.py` | Prompt-set loader — lets a DIET'd v2 prompt set be A/B-tested against v1 without | `active_set()`, `prompt_path()`, `load()` |
| `agents/reconcile.py` | Reconcile YouTube's live scheduled state against the pipeline DB. | `list_scheduled_videos()`, `find_orphans()`, `relink_orphans()`, `find_unscheduled()`, `reschedule_stuck()`, `orphan_report()`, `main()` |
| `agents/render_control.py` | Cooperative render STOP flag (PD 2026-09-04). | `request_stop()`, `clear_stop()`, `stop_requested()`, `stop_reason()` |
| `agents/retry_loop.py` | Giri feedback-driven auto-retry loop. | `parse_giri_feedback()`, `apply_fixes()`, `inject_giri_feedback()`, `check_recurring_patterns()`, `save_retry_script()`, `upload_video_to_slack()`, `render_with_retry()` |
| `agents/reviewer.py` | Review Agent (Giri v1). | `review()`, `print_report()`, `format_slack_report()`, `main()` |
| `agents/reviewer_macro.py` | Macro Reviewer agent (PD 2026-06-13). | `motif_overlap()`, `theme_cluster_cooldown()`, `signature_repeat()`, `distinctive_theme_cooldown()`, `sync_published_cache()`, `fetch_macro_context()`, `macro_context_text()`, `is_empty()` |
| `agents/room_extractor.py` | Phase I: VLM-driven 3D room layout extraction. | `gather_photos()`, `gather_video_keyframes()`, `call_gemini()`, `layout_to_blender_constants()`, `main()` |
| `agents/selfheal_feedback.py` | Self-heal feedback-learning loop (PD 2026-12-02). | `signature()`, `record()`, `avoidance_note()`, `escalations()` |
| `agents/senior_director.py` | Senior Director — batch showrunner. | `propose_sources()` |
| `agents/set_knowledge_builder.py` | Phase A. | `gather_samples()`, `render_samples_block()`, `call_opus()`, `strip_fences()`, `build_one()`, `sets_with_new_photos_since()`, `main()` |
| `agents/slot_topup.py` | daily 09:00 KST safety net for empty slots. | `slot_occupancy()`, `find_gaps()`, `run()`, `main()` |
| `agents/stage_timing.py` | lightweight per-stage wall-clock timing. | `reset()`, `record()`, `stage()`, `dump()` |
| `agents/still_select.py` | Giri picks the best still from a best-of-N batch. | `pick_best_still()`, `contact_sheet()` |
| `agents/title_writer.py` | 랴니레오 오리지널 MV/영상의 YouTube 제목 생성 에이전트. | `write_titles()`, `main()` |
| `agents/verifiers.py` | per-stage hard validators with auto-fix retry. | `verify_captions()`, `auto_fix_captions()`, `verify_director_cuts()`, `verify_seedance_cut()` |
| `agents/visual_hash.py` | Perceptual visual hashing for assets (PD 2026-06-13). | `compute_asset_vhash()`, `hamming()`, `ensure_column()`, `backfill()`, `main()` |
| `agents/writer.py` | Writer Agent runner (v1.1). | `kst_today()`, `find_milestones()`, `recent_tone()`, `recent_backgrounds()`, `asset_pool()`, `youth_archive_pool()`, `active_trends()`, `call_llm()` |
| `agents/writer_director.py` | Story-focused Writer + cinematography Director. | `run_writer()`, `run_conte()`, `run_director()`, `run_rf_director_lead()`, `run_rf_director()`, `apply_rf_visual_grammar()`, `propose_concepts_v2()`, `run_caption_agent()` |
