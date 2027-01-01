#!/usr/bin/env python3
"""Verify a published matrix and refresh the combined engine/GUI state."""
import json
from pathlib import Path
from sf2_recovery import ROOT, sha256


WORKFLOW=frozenset(('tools/check-engine.py','tools/audit-engine-checkpoint.py'))

SAME={}
def same_artifact(digest,path):
    return digest==SAME['manifest']['artifacts'][path] or digest in SAME['equivalent'].get(path,())


def main():
    destination=ROOT/'docs/recovery';build=ROOT/'build/recovery'
    manifest=json.loads((destination/'engine-validation.json').read_text())
    state=json.loads((destination/'latest-state.json').read_text())
    checked={}
    # Older ELF/Makefile hashes of reports the incremental matrix reused through equal objects.
    equivalent={k:set(v) for k,v in manifest.get('equivalent_files',{}).items()}
    SAME.update(manifest=manifest,equivalent=equivalent)
    def verify(path,digest):
        if digest in equivalent.get(path,()):digest=sha256((ROOT/path).read_bytes())
        if sha256((ROOT/path).read_bytes())!=digest:raise RuntimeError(f'Hash mismatch: {path}')
        if path in checked and checked[path]!=digest:raise RuntimeError(f'Conflicting source maps: {path}')
        checked[path]=digest
    for name,digest in manifest['reports'].items():
        for directory in (destination,build):
            if sha256((directory/name).read_bytes())!=digest:raise RuntimeError(f'Report mismatch: {directory/name}')
        report=json.loads((destination/name).read_text())
        for key in ('implementation_sha256','source_hashes'):
            for path,h in report.get(key,{}).items():
                # Reports reused by an incremental matrix keep the workflow hashes of their own run.
                if path in WORKFLOW and 'incremental' in manifest:continue
                verify(path,h)
    verify('tools/check-engine.py',manifest['workflow_sha256'])
    for path,h in manifest['artifacts'].items():
        if sha256((ROOT/path).read_bytes())!=h:raise RuntimeError(f'Artifact mismatch: {path}')
    app=manifest['artifacts']['build/animation-lab/sf2-animation-lab.3dsx']
    if app!=state['app_sha256']:raise RuntimeError('GUI binary changed; do not inherit prior GUI PASS')
    for profile,h in state['current_gui_passes'].items():
        path=destination/('lab-current-'+profile+'.json')
        if sha256(path.read_bytes())!=h:raise RuntimeError(f'GUI report changed: {profile}')
        if json.loads(path.read_text())['binary_sha256']!=app:raise RuntimeError('GUI report binary mismatch')
    for name,h in state['current_gui_previews'].items():
        if sha256((destination/name).read_bytes())!=h:raise RuntimeError(f'GUI preview changed: {name}')
    for key in ('prepared_catalog','prepared_perks'):
        catalog=state[key]
        if sha256((ROOT/catalog['path']).read_bytes())!=catalog['sha256']:raise RuntimeError(f'Prepared data mismatch: {key}')
        if 'xml_path' in catalog and sha256((ROOT/catalog['xml_path']).read_bytes())!=catalog['xml_sha256']:
            raise RuntimeError('Prepared Perk XML mismatch')
    checkpoint=sha256((destination/'engine-validation.json').read_bytes())
    state.update(engine_checkpoint_sha256=checkpoint,engine_reports=len(manifest['reports']),
        engine_finished_utc=manifest['finished_utc'],engine_artifact_count=len(manifest['artifacts']),
        current_gui_revalidated_this_continuation=False,current_gui_binary_hash_rechecked=True)
    state['current_gui_status']='passed for identical binary SHA-256; prior Old/New x depth 0/100 reports verified, no new GUI run'
    state['perk_reports_in_engine']={name:h for name,h in manifest['reports'].items() if name.startswith('perk')}
    for key in ('action_reports_in_engine','model_and_item_reports_in_engine'):
        state[key]={name:manifest['reports'][name] for name in state[key]}
    report=json.loads((destination/'perk-string-validation.json').read_text())
    state['perk_string_results']={k:report[k] for k in ('source_attribute_sites','source_expressions',
        'string_fixtures','generated','real_query_cases','query_boundaries','formatter_cases')}
    state['perk_string_results'].update(fresh_ascii_string_interpreter=True,
        intermediate_query_decimal_rounding_in_c=True,all_actor_query_handlers=False,
        persistent_interpreter_state=False,combat_effects_activated=False)
    if 'perk-queries-validation.json' in manifest['reports']:
        queries=json.loads((destination/'perk-queries-validation.json').read_text())
        state['perk_query_results']={k:queries[k] for k in ('player_attribute_cases','variable_cases',
            'current_fight_cases','query_boundaries','real_variable_map_builds')}
        state['perk_query_results'].update(player_attribute=True,actor_variable=True,current_fight_is_raid=True,
            coord=False,hit=False,random=False,full_actor_runtime=False)
    if 'perk-context-validation.json' in manifest['reports']:
        context=json.loads((destination/'perk-context-validation.json').read_text())
        state['perk_context_results']={k:context[k] for k in ('hit_cases','round_parameter_cases','round_cases',
            'uniform_query_cases','membership_cases','query_boundaries','prng_primitive_cases','base_damage_bit_cases','round_bit_cases')}
        state['perk_context_results'].update(hit=True,round_parameter=True,round=True,uniform_float_random=True,
            string_in_array=True,random_aspect=False,coord=False,full_actor_runtime=False)
        state['perk_query_results'].update(hit=True,uniform_float_random=True,round_parameter=True,
            round=True,string_in_array=True,random_aspect=False)
    if 'perk-persistent-validation.json' in manifest['reports']:
        persistent=json.loads((destination/'perk-persistent-validation.json').read_text())
        state['perk_persistent_results']={k:persistent[k] for k in ('programs','evaluations','query_boundaries',
            'source_expressions','generated_programs')}
        state['perk_persistent_results'].update(persistent_ascii_tree=True,missing_variable_retains_last_value=True,
            caller_owned_storage=True,full_cpp_destructors=False,external_dollar_variable_provider=False)
        state['perk_string_results']['persistent_interpreter_state']=True
    if 'perk-handlers-validation.json' in manifest['reports']:
        handlers=json.loads((destination/'perk-handlers-validation.json').read_text())
        state['perk_handler_results']={k:handlers[k] for k in ('coord_cases','random_aspect_cases','abs_cases',
            'compare_cases','player_level_cases','style_cases','query_boundaries','random_integer_cases','utc_reseeds','object_insertions')}
        state['perk_handler_results'].update(coord_position_and_named_nodes=True,random_aspect_utc_reseed=True,
            abs=True,compare_and_aliases=True,player_level=True,player_parameter_style=True,
            full_actor_runtime=False,full_bound_distancepoint=False)
        state['perk_query_results'].update(coord=True,random=True,random_aspect=True)
        state['perk_string_results']['all_actor_query_handlers']=True
    if 'perk-provider-validation.json' in manifest['reports']:
        provider=json.loads((destination/'perk-provider-validation.json').read_text())
        state['perk_provider_results']={k:provider[k] for k in ('programs','evaluations','external_calls','query_boundaries')}
        state['perk_provider_results'].update(external_dollar_variable_routing=True,default_perk_noop_executed=True,
            borrowed_rebindable_contexts=True,full_cpp_destructors=False)
        state['perk_persistent_results']['external_dollar_variable_provider']=True
    if 'perk-trigger-validation.json' in manifest['reports']:
        trigger=json.loads((destination/'perk-trigger-validation.json').read_text())
        state['perk_trigger_results']={k:trigger[k] for k in ('source_event_records','source_condition_records',
            'lists','evaluations','predicate_calls','caller_cases','destructors','r2_boundaries')}
        state['perk_trigger_results'].update(partial_runtime_predicate_bodies=True,
            original_caller_executed=True,events_r2_raw_xor_one=True,conditions_r2_restored=True,
            raw_byte_inversion=True,all_predicate_types=False,full_cpp_destructors_in_c=False,
            combat_effects_activated=False)
    if 'perk-events-validation.json' in manifest['reports']:
        events=json.loads((destination/'perk-events-validation.json').read_text())
        state['perk_event_results']={k:events[k] for k in ('source_event_records','source_tags','lists',
            'evaluations','predicate_calls','destructors','namespace_insertions','r2_boundaries','directed_fixtures','mixed_lists')}
        state['perk_event_results'].update(all_source_event_types=True,every_frame_nonzero_step=True,
            namespace_lookup_and_insert=True,hit_nan_damage_passes=True,mod_expires_namespace_bypasses_code_and_player=True,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
    state['perk_numeric_results']['intermediate_query_decimal_rounding_in_c']=True
    if 'perk-conditions-validation.json' in manifest['reports']:
        conditions=json.loads((destination/'perk-conditions-validation.json').read_text())
        state['perk_condition_results']={k:conditions[k] for k in ('source_condition_records',
            'deferred_query_records','source_query_records','query_boundaries','utc_reseeds',
            'account_predicate_cases','account_reads','account_insertions','start_loader_cases',
            'start_loader_account_reads','start_loader_rehashes','start_loader_destructors',
            'source_tags','lists','evaluations','predicate_calls',
            'destructors','namespace_insertions','r2_boundaries','directed_fixtures','mixed_lists')}
        state['perk_condition_results'].update(all_factory_predicate_kinds=True,
            all_source_condition_expressions=conditions['all_source_condition_expressions'],expressions_use_perk_owner=True,
            namespaced_mod_falls_back_to_local=True,perk_start_raw_rtti_failure=True,
            perk_start_account_miss=conditions['perk_start_account_miss'],
            start_loader_cached_after_account_change=conditions['start_loader_cached_after_account_change'],
            full_cpp_destructors_in_c=False,
            combat_effects_activated=False)
    if 'perk-modifiers-validation.json' in manifest['reports']:
        modifiers=json.loads((destination/'perk-modifiers-validation.json').read_text())
        state['perk_modifier_results']={k:modifiers[k] for k in ('source_action_records','source_action_tags',
            'lists','phases','query_boundaries','destructors','attribute_undo_phases','ticks','fight_present_phases','integer_cases','transform_cases')}
        state['perk_modifier_results'].update(mod_attributes=True,mod_flag=True,clear_mods=True,
            frames_before_bodies=True,reevaluated_undo=True,fixed_end_timer_stale_tail=True,
            namespaces_retained_without_fight=True,fight_present_expiration=False,
            all_action_kinds=False,full_cpp_destructors_in_c=False,combat_effects_activated=False)
    if 'perk-expiration-validation.json' in manifest['reports']:
        expiration=json.loads((destination/'perk-expiration-validation.json').read_text())
        state['perk_expiration_results']={k:expiration[k] for k in ('cases','phases','deliveries',
            'query_boundaries','retired','destructors','source_action_records','source_event_records',
            'directed_cases','namespace_removals','queued_trigger_batches','manager_flushes')}
        state['perk_expiration_results'].update(fight_present_expiration=True,
            real_trigger_action_delivery=True,deferred_retirement=True,shared_parent_owner=True,
            indexed_registration_fixtures=True,empty_observer_list=True,full_manager_constructor=False,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['fight_present_expiration']=True
    if 'perk-setmodframes-validation.json' in manifest['reports']:
        frames=json.loads((destination/'perk-setmodframes-validation.json').read_text())
        state['perk_setmodframes_results']={k:frames[k] for k in ('source_action_records','directed_cases',
            'cases','phases','query_boundaries','ordered_writes','set_calls','start_calls',
            'deliveries','destructors','parser_only_cases')}
        state['perk_setmodframes_results'].update(set_mod_frames=True,independent_embedded_program=True,
            two_body_evaluations=True,local_before_namespace=True,exact_empty_name=True,
            resets_elapsed=True,start_decrement_and_usage=True,shared_owner_without_fight=True,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['set_mod_frames']=True
    if 'perk-modvariable-validation.json' in manifest['reports']:
        variable=json.loads((destination/'perk-modvariable-validation.json').read_text())
        state['perk_modvariable_results']={k:variable[k] for k in ('source_action_records','directed_cases',
            'cases','phases','query_boundaries','ordered_writes','body_calls','source_body_calls','start_calls','deliveries',
            'destructors','parser_only_cases','float_cases','no_fight_phases')}
        state['perk_modvariable_results'].update(mod_variable=True,assigns_target_map=True,
            live_variable_queries=True,float_prefix_then_rpn=True,shared_parent_owner=True,
            no_value_undo=True,frames_reevaluated_on_expiration=True,stable_spare_capacity_vectors=True,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['mod_variable']=True
    if 'perk-setvariable-validation.json' in manifest['reports']:
        variable=json.loads((destination/'perk-setvariable-validation.json').read_text())
        state['perk_setvariable_results']={k:variable[k] for k in ('source_action_records','directed_cases',
            'cases','phases','query_boundaries','ordered_writes','body_calls','source_body_calls','start_calls','deliveries',
            'destructors','parser_only_cases','float_cases','no_fight_phases','program_runs','nested_phases','peak_delivery_depth')}
        state['perk_setvariable_results'].update(set_variable=True,independent_embedded_programs=True,
            presence_enabled_bounds=True,value_min_max_order=True,ordered_float_clamp=True,
            nonretained_assignment=True,live_variable_queries=True,shared_parent_owner=True,
            no_value_undo=True,no_perk_start_consumption=True,real_nested_expiration=True,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['set_variable']=True
    if 'perk-setcooldown-validation.json' in manifest['reports']:
        cooldown=json.loads((destination/'perk-setcooldown-validation.json').read_text())
        state['perk_setcooldown_results']={k:cooldown[k] for k in ('source_action_records','directed_cases',
            'cases','phases','query_boundaries','program_runs','body_calls','source_body_calls','start_calls',
            'ordered_writes','notifications','listener_calls','deliveries','nested_phases','peak_delivery_depth',
            'no_fight_phases','parser_cases','direct_body_cases','destructors','result_sha256')}
        state['perk_setcooldown_results'].update(set_cooldown=True,separate_integer_frames=True,
            exact_movesmaps_buttons=True,persistent_button_misses=True,signed_minimum_one=True,
            reset_notification_install_order=True,real_fight_indicator_listener=True,
            nonretained=True,no_perk_start_consumption=True,real_nested_expiration=True,
            supported_action_kinds=7,remaining_action_kinds=14,full_cpp_destructors_in_c=False,
            combat_effects_activated=False)
        state['perk_modifier_results']['set_cooldown']=True
    if 'perk-changeimpulse-validation.json' in manifest['reports']:
        impulse=json.loads((destination/'perk-changeimpulse-validation.json').read_text())
        state['perk_changeimpulse_results']={k:impulse[k] for k in ('source_action_records','directed_cases',
            'cases','phases','parser_cases','parser_float_getters','ordered_writes','body_calls','source_body_calls',
            'start_calls','query_boundaries','program_runs','deliveries','nested_phases','peak_delivery_depth',
            'no_fight_phases','destructors','result_sha256','explicit_removal_cases','reset_writes','removal_query_boundaries')}
        state['perk_changeimpulse_results'].update(change_impulse=True,exact_multiplier_attributes=True,
            xml_float_prefix=True,original_nan_payload_parser=True,raw_xyz_target_assignment=True,
            nonretained=True,no_own_expiration=True,explicit_removal_resets_xyz=True,no_notification=True,no_perk_start_consumption=True,
            real_nested_expiration=True,supported_action_kinds=8,remaining_action_kinds=13,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['change_impulse']=True
    if 'perk-hiteffectscale-validation.json' in manifest['reports']:
        scale=json.loads((destination/'perk-hiteffectscale-validation.json').read_text())
        state['perk_hiteffectscale_results']={k:scale[k] for k in ('source_action_records','directed_cases',
            'cases','phases','parser_cases','parser_float_getters','ordered_writes','body_calls','source_body_calls',
            'primary_body_calls','start_calls','query_boundaries','program_runs','deliveries','nested_phases','peak_delivery_depth',
            'no_fight_phases','destructors','result_sha256','explicit_removal_cases','reset_writes','removal_query_boundaries')}
        state['perk_hiteffectscale_results'].update(change_hit_effect_scale=True,exact_scale_attribute=True,
            xml_float_prefix=True,original_nan_payload_parser=True,raw_target_assignment=True,
            nonretained=True,no_own_expiration=True,explicit_removal_resets_scale=True,no_notification=True,no_perk_start_consumption=True,
            real_nested_expiration=True,supported_action_kinds=9,remaining_action_kinds=12,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['change_hit_effect_scale']=True
    if 'perk-additionaldamage-validation.json' in manifest['reports']:
        damage=json.loads((destination/'perk-additionaldamage-validation.json').read_text())
        state['perk_additionaldamage_results']={k:damage[k] for k in ('source_action_records','directed_cases',
            'cases','phases','parser_cases','parser_float_getters','ordered_writes','body_calls','source_body_calls',
            'primary_body_calls','start_calls','query_boundaries','program_runs','deliveries','nested_phases','peak_delivery_depth',
            'no_fight_phases','destructors','result_sha256','statistics_cases','statistics_phases','statistics_writes',
            'timer_cases','timer_phases','timer_writes','timer_query_boundaries','timer_nested_phases')}
        state['perk_additionaldamage_results'].update(change_additional_damage_value=True,exact_value_attribute=True,
            xml_float_prefix=True,original_nan_payload_parser=True,raw_target_assignment=True,
            retained=True,current_owner_player_byte=True,unique_source_statistic_vector=True,
            expiration_resets_zero=True,statistics_survive_expiration=True,no_apply_notification=True,no_perk_start_consumption=True,
            real_nested_expiration=True,supported_action_kinds=10,remaining_action_kinds=11,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['change_additional_damage_value']=True
    if 'perk-disableinterval-validation.json' in manifest['reports']:
        intervals=json.loads((destination/'perk-disableinterval-validation.json').read_text())
        state['perk_disableinterval_results']={k:intervals[k] for k in ('source_action_records','directed_cases',
            'cases','phases','parser_cases','vector_cases','vector_erases','source_interval_blocks','source_intervals',
            'type_payload_calls','ordered_erases','body_calls','primary_body_calls','source_body_calls','source_primary_erases','start_calls',
            'query_boundaries','program_runs','deliveries','nested_phases','peak_delivery_depth','no_fight_phases',
            'destructors','result_sha256','setmodframes_calls','live_condition_calls','live_condition_passes','live_condition_failures','classification_only_cases')}
        state['perk_disableinterval_results'].update(disable_interval=True,exact_interval_strings=True,
            nonempty_type_priority=True,unknown_type_enum_zero=True,local_enum_pointer_abi=True,
            live_playback_vector=True,captured_end_and_separate_erase_index=True,live_current_interval_condition=True,
            nonretained=True,no_notification=True,no_perk_start_consumption=True,real_nested_expiration=True,
            supported_action_kinds=11,remaining_action_kinds=10,full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['disable_interval']=True
    if 'perk-sethit-validation.json' in manifest['reports']:
        sethit=json.loads((destination/'perk-sethit-validation.json').read_text())
        state['perk_sethit_results']={k:sethit[k] for k in ('source_action_records','directed_cases',
            'cases','phases','parser_cases','parser_only_unsafe_cases','parser_int_getters',
            'conversion_cases','double_rpn_cases','conversion_writes',
            'statistics_cases','statistics_phases','statistics_writes',
            'hit_delivery_cases','hit_delivery_phases','hit_delivery_writes','hit_delivery_nested_phases',
            'explicit_removal_cases','ordered_writes','body_calls','primary_body_calls','source_body_calls',
            'start_calls','setmodframes_calls','query_boundaries','program_runs','deliveries',
            'nested_phases','peak_delivery_depth','no_fight_phases','destructors','result_sha256')}
        state['perk_sethit_results'].update(set_hit=True,exact_integer_flags_default_minus_one=True,
            empty_flag_zero=True,optional_damage_interpreter=True,source_not_target=True,
            exact_write_order_and_double_conversion=True,owner_isplayer_and_critical_nonzero_statistics=True,
            live_hit_queries_and_namespace=True,real_4a40ed54_hit_delivery=True,
            nonretained=True,no_undo_on_explicit_removal=True,no_notification=True,no_perk_start_consumption=True,
            real_nested_expiration=True,supported_action_kinds=12,remaining_action_kinds=9,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['set_hit']=True
    if 'perk-addmagiccharge-validation.json' in manifest['reports']:
        magic=json.loads((destination/'perk-addmagiccharge-validation.json').read_text())
        state['perk_addmagiccharge_results']={k:magic[k] for k in ('source_action_records','directed_cases',
            'cases','phases','parser_cases','parser_only_unsafe_cases',
            'conversion_cases','rpn_fallback_cases','conversion_writes',
            'direct_body_cases','direct_writes','wrong_magic_diagnostics',
            'owner_cases','owner_writes',
            'live_condition_cases','live_condition_phases','live_charge_condition_calls','live_bullet_condition_calls',
            'explicit_removal_cases','ordered_writes','notifications','body_calls','primary_body_calls','source_body_calls',
            'start_calls','setmodframes_calls','query_boundaries','program_runs','deliveries',
            'nested_phases','peak_delivery_depth','no_fight_phases','destructors','result_sha256')}
        state['perk_addmagiccharge_results'].update(add_magic_charge=True,unconditional_value_interpreter=True,
            optional_base_frames=True,float_prefix_then_rpn=True,target_charge_add_clamp=True,
            parent_root_normalize_and_signed_clamp=True,root_isplayer_notification_12=True,
            real_fight_magic_indicator_97_100_clamp=True,live_magic_queries_and_conditions=True,
            nonretained=True,no_undo_on_explicit_removal=True,no_statistics_no_perk_start=True,
            real_nested_expiration=True,supported_action_kinds=13,remaining_action_kinds=8,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['add_magic_charge']=True
    if 'perk-addbullets-validation.json' in manifest['reports']:
        bullets=json.loads((destination/'perk-addbullets-validation.json').read_text())
        state['perk_addbullets_results']={k:bullets[k] for k in ('source_action_records','directed_cases',
            'cases','phases','parser_cases','parser_only_unsafe_cases',
            'conversion_cases','rpn_fallback_cases','conversion_writes',
            'direct_body_cases','direct_writes','wrong_magic_diagnostics','diag_4a496dd0','diag_4a496e1c',
            'owner_cases','owner_writes',
            'live_condition_cases','live_condition_phases','live_charge_condition_calls','live_bullet_condition_calls',
            'explicit_removal_cases','ordered_writes','notifications','body_calls','primary_body_calls','source_body_calls',
            'start_calls','setmodframes_calls','query_boundaries','program_runs','deliveries',
            'nested_phases','peak_delivery_depth','no_fight_phases','destructors','result_sha256')}
        state['perk_addbullets_results'].update(add_bullets=True,exact_bullet_type_attribute=True,
            unconditional_value_interpreter=True,optional_base_frames=True,
            atoi_prefix_then_rpn_before_type_filter=True,magic_bullet_only_no_raid_side_effects=True,
            target_spends_and_wrap_add=True,parent_root_normalize_and_signed_clamp=True,
            both_wrong_magic_count_diagnostics=True,root_isplayer_notification_12_no_event_18=True,
            real_fight_magic_indicator_97_100_clamp=True,live_magic_queries_and_conditions=True,
            nonretained=True,no_undo_on_explicit_removal=True,no_statistics_no_perk_start=True,
            real_nested_expiration=True,supported_action_kinds=14,remaining_action_kinds=7,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['add_bullets']=True
    if 'perk-modinvisibility-validation.json' in manifest['reports']:
        inv=json.loads((destination/'perk-modinvisibility-validation.json').read_text())
        state['perk_modinvisibility_results']={k:inv[k] for k in ('source_action_records','directed_cases',
            'cases','phases','parser_cases',
            'direct_body_cases','direct_writes','direct_setvisible_calls',
            'lifecycle_cases','lifecycle_phases','lifecycle_writes','lifecycle_setvisible_calls',
            'ordered_writes','setvisible_calls','body_calls','restore_calls',
            'primary_body_calls','source_body_calls','start_calls','setmodframes_calls',
            'query_boundaries','program_runs','deliveries','nested_phases','peak_delivery_depth',
            'no_fight_phases','destructors','result_sha256')}
        state['perk_modinvisibility_results'].update(mod_invisibility=True,retained=True,
            optional_base_frames=True,no_extra_attributes=True,
            fight_singleton_gated=True,first_match_skeleton_renderer_entry=True,
            null_target_safe_noop=True,real_ccsprite_setvisible_and_batch_dirty=True,
            exact_part_sprite_order_138_140_13c=True,expiration_restores_visible=True,
            no_statistics_no_perk_start=True,real_nested_expiration_and_reapply=True,
            supported_action_kinds=15,remaining_action_kinds=6,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['mod_invisibility']=True
    if 'perk-settactic-validation.json' in manifest['reports']:
        tac=json.loads((destination/'perk-settactic-validation.json').read_text())
        state['perk_settactic_results']={k:tac[k] for k in ('loaded_source_tactics','source_action_records',
            'directed_cases','cases','phases','parser_cases',
            'direct_body_cases','direct_writes','direct_lookups',
            'owner_cases','owner_phases','owner_writes','explicit_removal_cases',
            'ordered_writes','tactic_lookups','body_calls',
            'primary_body_calls','source_body_calls','start_calls','setmodframes_calls',
            'query_boundaries','program_runs','deliveries','nested_phases','peak_delivery_depth',
            'no_fight_phases','destructors','result_sha256')}
        state['perk_settactic_results'].update(set_tactic=True,nonretained=True,
            optional_base_frames=True,exact_name_both_1c_and_44=True,
            real_tacticsettings_xml_loader=True,linear_first_match_lookup=True,
            conditional_strne_write_on_nonzero=True,fight_independent=True,
            no_undo_on_explicit_removal=True,no_statistics_no_perk_start_no_notify=True,
            real_nested_expiration=True,supported_action_kinds=16,remaining_action_kinds=5,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['set_tactic']=True
    if 'perk-provoke-validation.json' in manifest['reports']:
        pr=json.loads((destination/'perk-provoke-validation.json').read_text())
        state['perk_provoke_results']={k:pr[k] for k in ('source_action_records',
            'directed_cases','cases','phases','parser_cases',
            'semantics_cases','semantics_phases','semantics_provoke_calls','semantics_provoke_execs',
            'semantics_cond_calls','semantics_dynamic_states','explicit_removal_cases',
            'provoke_calls','provoke_execs','provoke_cond_calls','dynamic_states',
            'primary_body_calls','source_body_calls','start_calls','setmodframes_calls',
            'query_boundaries','program_runs','deliveries','nested_phases','peak_delivery_depth',
            'no_fight_phases','destructors','result_sha256')}
        state['perk_provoke_results'].update(provoke=True,nonretained=True,
            optional_base_frames=True,exact_trigger_attribute=True,
            fight_singleton_gated=True,ignores_events_and_enabled_byte=True,
            preserves_parent_perk_owner=True,single_prescan_local_names_snapshot=True,
            all_conditions_before_provoked_actions=True,synchronous_4a700298_source_eq_target=True,
            dynamic_perkstate_creation_and_unregistered_skip=True,null_target_phase1_only=True,
            no_undo_on_explicit_removal=True,no_statistics_no_perk_start=True,
            real_nested_provoke_and_modexpires=True,supported_action_kinds=17,remaining_action_kinds=4,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['provoke']=True
    if 'perk-lifesteal-validation.json' in manifest['reports']:
        ls=json.loads((destination/'perk-lifesteal-validation.json').read_text())
        state['perk_lifesteal_results']={k:ls[k] for k in ('source_action_records',
            'directed_cases','cases','phases','parser_cases','parser_float_getters',
            'direct_body_cases','direct_writes','direct_addhealth_calls',
            'interaction_cases','interaction_writes','interaction_deliveries',
            'explicit_removal_cases','removal_query_boundaries',
            'lifesteal_calls','addhealth_calls','ordered_writes',
            'primary_body_calls','start_calls','setmodframes_calls',
            'query_boundaries','program_runs','deliveries','nested_phases','peak_delivery_depth',
            'no_fight_phases','destructors','result_sha256')}
        state['perk_lifesteal_results'].update(lifesteal=True,nonretained=True,
            optional_base_frames=True,exact_damage_part_xml_float=True,
            fight_singleton_gated=True,fight_type_zero_noop=True,
            obfuscated_float_health_read_and_write=True,
            exact_binary32_converter_ratio_order=True,
            health_clamp_zero_to_max_preserving_neg_zero_and_nan=True,
            ordered_le_zero_death_flag_write_nan_alive=True,
            live_sethit_and_4a40ed54_posthit_interaction=True,
            live_health_conditions_and_player_parameter=True,
            provoke_lifesteal_source_eq_target=True,
            no_undo_on_explicit_removal=True,no_statistics_no_perk_start_no_notify=True,
            real_nested_provoke_and_modexpires=True,supported_action_kinds=18,remaining_action_kinds=3,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['lifesteal']=True
    if 'perk-modhealthchange-validation.json' in manifest['reports']:
        mhc=json.loads((destination/'perk-modhealthchange-validation.json').read_text())
        state['perk_modhealthchange_results']={k:mhc[k] for k in ('source_action_records',
            'directed_cases','cases','phases','parser_cases','parser_float_getters',
            'lifecycle_cases','lifecycle_phases','lifecycle_tick_hits','lifecycle_writes','lifecycle_deliveries',
            'mhc_tick_hits','addhealth_calls','ordered_writes',
            'start_calls','setmodframes_calls','query_boundaries','program_runs',
            'deliveries','nested_phases','peak_delivery_depth','no_fight_phases','destructors','result_sha256')}
        state['perk_modhealthchange_results'].update(mod_health_change=True,retained=True,
            optional_base_frames=True,exact_per_frame_value_xml_float=True,
            no_health_change_on_apply=True,tick_4a7010d8_before_frames_and_expiration=True,
            permanent_frames_le_zero_ticks=True,stale_tail_double_tick=True,
            fight_singleton_gated=True,fight_type_zero_noop=True,
            obfuscated_float_health_add_clamp_and_death_flag=True,
            clearmods_removes_without_tick_or_undo=True,setmodframes_and_expire_reapply=True,
            live_health_conditions_and_player_parameter=True,
            no_statistics_no_perk_start_no_notify=True,
            real_nested_provoke_and_modexpires=True,supported_action_kinds=19,remaining_action_kinds=2,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['mod_health_change']=True
    if 'perk-applymodeffect-validation.json' in manifest['reports']:
        ame=json.loads((destination/'perk-applymodeffect-validation.json').read_text())
        state['perk_applymodeffect_results']={k:ame[k] for k in ('source_action_records',
            'directed_cases','cases','phases','parser_cases',
            'semantics_cases','semantics_phases','semantics_body_calls',
            'semantics_ns_lookups','semantics_apply_calls','semantics_writes','semantics_deliveries',
            'explicit_removal_cases','removal_query_boundaries',
            'effect_body_calls','effect_ns_lookups','effect_apply_calls','ordered_writes',
            'primary_body_calls','source_body_calls','start_calls','setmodframes_calls',
            'query_boundaries','program_runs','deliveries','nested_phases','peak_delivery_depth',
            'no_fight_phases','destructors','result_sha256')}
        state['perk_applymodeffect_results'].update(apply_mod_effect=True,nonretained=True,
            optional_base_frames=True,exact_name_and_pulse_type=True,
            empty_namespace_scans_all_local_matches=True,
            nonempty_namespace_inserts_missing_and_first_match_only=True,
            fight_singleton_gated_with_nofight_namespace_insert=True,
            routes_by_matched_target_is_player_byte=True,
            increments_all_matching_icons_in_panel_uint32_wrap=True,
            null_hud_panels_noop=True,same_batch_clearmods_before_sweep=True,
            no_undo_on_explicit_removal=True,no_statistics_no_perk_start_no_notify=True,
            real_nested_provoke_and_modexpires=True,supported_action_kinds=20,remaining_action_kinds=1,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['apply_mod_effect']=True
    if 'perk-modicon-validation.json' in manifest['reports']:
        mi=json.loads((destination/'perk-modicon-validation.json').read_text())
        state['perk_modicon_results']={k:mi[k] for k in ('source_action_records',
            'directed_cases','cases','phases','parser_cases',
            'parser_bool_getters','parser_int_getters',
            'semantics_cases','semantics_phases','semantics_apply_calls','semantics_remove_calls',
            'semantics_add_handoffs','semantics_remove_writes','semantics_deliveries',
            'modicon_apply_calls','modicon_remove_calls','add_handoffs','remove_writes',
            'pulse_writes','primary_body_calls','source_body_calls','start_calls','setmodframes_calls',
            'query_boundaries','program_runs','deliveries','nested_phases','peak_delivery_depth',
            'no_fight_phases','destructors','result_sha256')}
        state['perk_modicon_results'].update(mod_icon=True,retained=True,
            optional_base_frames=True,exact_image_stack_bool_int_parser=True,
            perk_start_and_consumable_usage_on_apply_only=True,
            icon_path_default_or_dir_plus_image_dot_png=True,
            fight_singleton_gated_and_raw_is_player_routing=True,
            explicit_cocos2d_add_boundary_4a3f7a20=True,
            real_4a3f6888_first_match_remove_active_zero_fading_one=True,
            null_hud_holders_and_panels_zero_interception=True,
            live_modicon_applymodeffect_setmodframes_clearmods_cycle=True,
            real_nested_provoke_and_modexpires=True,supported_action_kinds=21,remaining_action_kinds=0,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['perk_modifier_results']['mod_icon']=True
        state['perk_modifier_results']['all_action_kinds']=True
    if 'perk-manager-validation.json' in manifest['reports']:
        pm=json.loads((destination/'perk-manager-validation.json').read_text())
        state['perk_manager_results']={k:pm[k] for k in ('manager_ctor_buckets','boundaries_hit',
            'source_perks_indexed','source_triggers_indexed','source_events_scanned',
            'source_bucket_entries','source_index_batches','observer_and_forced_steps',
            'lifecycle_steps','description_queries','result_sha256')}
        state['perk_manager_results'].update(full_manager_constructor_193_buckets=True,
            manager_destructor=True,all_149_source_perks_13_bucket_indexed=True,
            add_remove_clear_reset_enable_actors=True,all_13_event_codes_and_use_namespace=True,
            forced_caller_skips_events_honors_enabled_updates_owner=True,
            real_subject_observer_attach_dedup_detach_notify=True,
            real_fight_modexpires_listener_4a407634_and_pool_reuse=True,
            manager_update_end_frame_disable_reset_all=True,
            active_and_retired_descriptions=True,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        if 'perk_expiration_results' in state:
            state['perk_expiration_results']['full_manager_constructor']=True
    if 'perk-rating-validation.json' in manifest['reports']:
        rating=json.loads((destination/'perk-rating-validation.json').read_text())
        rating_hard=json.loads((destination/'perk-rating-hardfp-validation.json').read_text()) if 'perk-rating-hardfp-validation.json' in manifest['reports'] else None
        state['perk_rating_results']={k:rating[k] for k in (
            'settings_loader_cases','strtof_cases','aspect_curve_cases','attr_diff_cases',
            'source_rating_perks','source_rating_entries','source_perk_eval_cases',
            'specialized_eval_cases','directed_eval_cases','missing_attr_diagnostics',
            'arm_boundaries_verified','max_arm_ulp','max_non_powf_arm_ulp','max_host_ulp','result_sha256')}
        if rating_hard is not None:
            state['perk_rating_results']['hardfp_max_arm_ulp']=rating_hard['max_arm_ulp']
            state['perk_rating_results']['hardfp_result_sha256']=rating_hard['result_sha256']
        state['perk_rating_results'].update(
            rating_settings_loader_4a6d8638=True,
            aspect_settings_and_curve_4a6da818=True,
            attr_diff_and_modified_align_4a6b6a5c_4a6b7258=True,
            model_clone_items_cancelling_deltas=True,
            perk_collection_account_set_and_disabled_tags=True,
            enemy_loop_reads_defender_clone_attr=True,
            magic_recharge_rate_scaling=True,
            all_23_source_rating_perks_41_entries=True,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        if 'perk_numeric_results' in state:
            state['perk_numeric_results']['rating_evaluation']=True
        if 'perk_parameter_and_lifetime_results' in state:
            state['perk_parameter_and_lifetime_results']['complete_numeric_expression_and_rating_evaluation']=True
    if 'fight-cooldown-validation.json' in manifest['reports']:
        fc=json.loads((destination/'fight-cooldown-validation.json').read_text())
        fh=json.loads((destination/'fight-cooldown-hardfp-validation.json').read_text())
        for r in (fc,fh):
            if (r['status']!='pass' or r['arm_boundaries_verified']!=9 or
                not all(r['arm_boundary_counts'].values()) or r['max_arm_ulp']!=0 or
                r['max_host_ulp']!=0 or not r['asan_ubsan']):
                raise RuntimeError('Incomplete Fight cooldown observer evidence')
        if fc['hard_float'] or not fh['hard_float'] or fc['result_sha256']!=fh['result_sha256']:
            raise RuntimeError('Fight cooldown ABI/digest mismatch')
        for r,elf in ((fc,'sf2-animation-armv6k.elf'),(fh,'sf2-engine-hardfp.elf')):
            if not same_artifact(r['arm_elf_sha256'],'build/recovery/armv6k/'+elf):
                raise RuntimeError('Fight cooldown report ARM ELF mismatch')
        state['fight_cooldown_results']={k:fc[k] for k in (
            'cases','subject_cases','direct_cases','unknown_button_cases','listener_calls',
            'ordered_writes','negative_duration_cases','zero_duration_cases','positive_duration_cases',
            'registration_steps','generated_cases','threshold_cases','arm_boundaries_verified',
            'max_arm_ulp','max_host_ulp','result_sha256','portable_arm32_layouts')}
        state['fight_cooldown_results'].update(complete_4a4076ac_listener=True,
            all_five_button_routes=True,all_signed_duration_branches=True,
            rate_before_target_clamp=True,real_subject_delivery_in_oracle=True,
            existing_setcooldown_and_magic_paths_use_shared_body=True,
            borrowed_c_registration_list=True,full_fight_constructor=False,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['fight_observer_reports_in_engine']={name:h for name,h in manifest['reports'].items()
            if name.startswith('fight-')}
    if 'fight-zoom-validation.json' in manifest['reports']:
        fz=json.loads((destination/'fight-zoom-validation.json').read_text())
        zh=json.loads((destination/'fight-zoom-hardfp-validation.json').read_text())
        for r in (fz,zh):
            if (r['status']!='pass' or r['arm_boundaries_verified']!=17 or
                not all(r['arm_boundary_counts'].values()) or r['max_arm_ulp']!=0 or
                r['max_host_ulp']!=0 or not r['asan_ubsan'] or
                not r['native_and_arm_ordered_bits_exact'] or r['source_action_records']!=1 or
                r['source_cases']!=8 or r['generated_cases']!=1536 or
                r['registration_steps']!=8 or r['mixed_nan_cases']!=32 or
                r['threshold_cases']!=18 or r['null_payload_cases']!=3 or
                r['portable_arm32_layouts']!=dict(point=8,info=4,settings=4,model=24,payload=20,state=32)):
                raise RuntimeError('Incomplete Fight ZoomEffect observer evidence')
        if fz['hard_float'] or not zh['hard_float'] or fz['result_sha256']!=zh['result_sha256']:
            raise RuntimeError('Fight ZoomEffect ABI/digest mismatch')
        for r,elf in ((fz,'sf2-animation-armv6k.elf'),(zh,'sf2-engine-hardfp.elf')):
            if not same_artifact(r['arm_elf_sha256'],'build/recovery/armv6k/'+elf):
                raise RuntimeError('Fight ZoomEffect report ARM ELF mismatch')
        state['fight_zoom_results']={k:fz[k] for k in (
            'cases','subject_cases','direct_cases','listener_calls','ordered_writes',
            'source_action_records','source_cases','generated_cases','registration_steps',
            'null_payload_cases','scale_clamp_writes','ratio_second_distance_calls',
            'threshold_cases','mixed_nan_cases','arm_boundaries_verified',
            'max_arm_ulp','max_host_ulp','result_sha256','portable_arm32_layouts')}
        state['fight_zoom_results'].update(complete_4a40775c_4a3f06c0_listener=True,
            real_model_scale_and_endpoint_distance_getters=True,
            nonfused_binary32_and_vfp_nan_priority=True,
            real_subject_delivery_in_oracle=True,borrowed_c_registration_list=True,
            full_fight_constructor=False,full_modelobject_constructor=False,
            camera_update_and_rendering=False,source_parser_in_c=False,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['fight_observer_reports_in_engine']={name:h for name,h in manifest['reports'].items()
            if name.startswith('fight-')}
    if 'fight-shake-validation.json' in manifest['reports']:
        fs=json.loads((destination/'fight-shake-validation.json').read_text())
        sh=json.loads((destination/'fight-shake-hardfp-validation.json').read_text())
        for r in (fs,sh):
            if (r['status']!='pass' or r['arm_boundaries_verified']!=13 or
                len(r['arm_boundary_counts'])!=13 or not all(r['arm_boundary_counts'].values()) or
                r['parser_boundaries_verified']!=7 or len(r['parser_boundary_counts'])!=7 or
                not all(r['parser_boundary_counts'].values()) or
                r['max_arm_ulp']!=0 or r['max_host_ulp']!=0 or not r['asan_ubsan'] or
                not r['native_and_arm_ordered_bits_exact'] or r['source_action_records']!=16 or
                r['source_cases']!=256 or r['generated_cases']!=1024 or
                r['registration_steps']!=24 or r['integer_boundary_cases']!=284 or
                r['null_payload_cases']!=4 or r['lifetime_checks']!=6 or
                r['cases']!=1659 or r['listener_calls']!=2625 or
                r['scene_notifications']!=2619 or r['pause_listener_calls']!=5190 or
                r['ordered_writes']!=29207 or r['aliased_bar_cases']!=698 or
                r['portable_arm32_layouts']!=dict(payload=24,bar=1,hud=8,target=8,state=32)):
                raise RuntimeError('Incomplete Fight ShakeScreen observer evidence')
        if fs['hard_float'] or not sh['hard_float'] or fs['result_sha256']!=sh['result_sha256']:
            raise RuntimeError('Fight ShakeScreen ABI/digest mismatch')
        for r,elf in ((fs,'sf2-animation-armv6k.elf'),(sh,'sf2-engine-hardfp.elf')):
            if not same_artifact(r['arm_elf_sha256'],'build/recovery/armv6k/'+elf):
                raise RuntimeError('Fight ShakeScreen report ARM ELF mismatch')
        state['fight_shake_results']={k:fs[k] for k in (
            'cases','subject_cases','direct_cases','listener_calls','pause_listener_calls',
            'scene_notifications','ordered_writes','source_action_records','source_cases',
            'generated_cases','registration_steps','integer_boundary_cases','aliased_bar_cases',
            'null_payload_cases','lifetime_checks','arm_boundaries_verified','parser_boundaries_verified',
            'max_arm_ulp','max_host_ulp','result_sha256','portable_arm32_layouts')}
        state['fight_shake_results'].update(complete_4a40773c_4a3f0660_listener=True,
            real_nested_scene_subject_and_fight_pause_listener=True,
            player_then_enemy_then_simulation_flag=True,retained_borrowed_payload_pointer=True,
            real_subject_delivery_in_oracle=True,borrowed_c_registration_lists=True,
            full_fight_constructor=False,full_modelobject_constructor=False,
            camera_update_and_rendering=False,source_parser_in_c=False,
            full_cpp_destructors_in_c=False,combat_effects_activated=False)
        state['fight_observer_reports_in_engine']={name:h for name,h in manifest['reports'].items()
            if name.startswith('fight-')}
    if 'fight-pause-end-validation.json' in manifest['reports']:
        pe=json.loads((destination/'fight-pause-end-validation.json').read_text())
        ph=json.loads((destination/'fight-pause-end-hardfp-validation.json').read_text())
        metrics=dict(cases=5649,subject_cases=2895,direct_cases=2754,
            end_listener_calls=7776,start_listener_calls=730,ordered_writes=22969,
            registration_steps=32,exhaustive_side_cases=2500,raw_byte_cases=512,
            start_end_cycles=512,generated_cases=1024,ignored_argument_cases=36,
            other_channel_cases=8,aliased_bar_cases=2344,shared_hud_cases=1756)
        for r in (pe,ph):
            if (r['status']!='pass' or r['arm_boundaries_verified']!=11 or
                len(r['arm_boundary_counts'])!=11 or not all(r['arm_boundary_counts'].values()) or
                not r['asan_ubsan'] or not r['native_and_arm_ordered_bits_exact'] or
                any(r[k]!=v for k,v in metrics.items()) or
                r['portable_arm32_layouts']!=dict(bar=1,hud=8,target=8)):
                raise RuntimeError('Incomplete Fight pause-end observer evidence')
        if pe['hard_float'] or not ph['hard_float'] or pe['result_sha256']!=ph['result_sha256']:
            raise RuntimeError('Fight pause-end ABI/digest mismatch')
        for r,elf in ((pe,'sf2-animation-armv6k.elf'),(ph,'sf2-engine-hardfp.elf')):
            if not same_artifact(r['arm_elf_sha256'],'build/recovery/armv6k/'+elf):
                raise RuntimeError('Fight pause-end report ARM ELF mismatch')
        state['fight_pause_end_results']={k:pe[k] for k in (
            *metrics,'arm_boundaries_verified','result_sha256','portable_arm32_layouts')}
        state['fight_pause_end_results'].update(complete_4a407684_listener=True,
            player_then_enemy_then_simulation_flag=True,unchanged_scene_effect_state=True,
            real_subject_delivery_in_oracle=True,borrowed_c_registration_lists=True,
            scene_timer_advance_and_end_producer=False,full_fight_constructor=False,
            full_modelobject_constructor=False,camera_update_and_rendering=False,
            generic_c_subject_registry=False,full_cpp_destructors_in_c=False,
            combat_effects_activated=False)
        state['fight_observer_reports_in_engine']={name:h for name,h in manifest['reports'].items()
            if name.startswith('fight-')}
    if 'scene-timers-validation.json' in manifest['reports']:
        st=json.loads((destination/'scene-timers-validation.json').read_text())
        sh=json.loads((destination/'scene-timers-hardfp-validation.json').read_text())
        metrics=dict(scenarios=5192,steps=12255,notifications=7820,
            pause_end_notifications=4048,effect_end_notifications=3772,
            pause_end_listener_calls=8084,ordered_records=70212,disabled_steps=84,
            registration_steps=16,generated_scenarios=1024,sequence_steps=12238)
        for r in (st,sh):
            if (r['status']!='pass' or r['arm_boundaries_verified']!=18 or
                len(r['arm_boundary_counts'])!=18 or not all(r['arm_boundary_counts'].values()) or
                not r['asan_ubsan'] or not r['native_and_arm_ordered_bits_exact'] or
                any(r[k]!=v for k,v in metrics.items()) or
                r['portable_arm32_layouts']!=dict(timers=20,events=12,shake=32,bar=1,hud=8,target=8) or
                r['full_4a3f0938_runtime_pass'] or not r['pending_visibility_and_blood_zero'] or
                not r['effect_end_registrations_empty'] or
                r['original_entry']!='0x4a3f0938' or
                r['original_terminal_camera_boundary']!='0x4a3f0a2c'):
                raise RuntimeError('Incomplete bounded scene timer phase evidence')
        if st['hard_float'] or not sh['hard_float'] or st['result_sha256']!=sh['result_sha256']:
            raise RuntimeError('Scene timer ABI/digest mismatch')
        for r,elf in ((st,'sf2-animation-armv6k.elf'),(sh,'sf2-engine-hardfp.elf')):
            if not same_artifact(r['arm_elf_sha256'],'build/recovery/armv6k/'+elf):
                raise RuntimeError('Scene timer report ARM ELF mismatch')
        state['scene_timer_results']={k:st[k] for k in (
            *metrics,'arm_boundaries_verified','result_sha256','portable_arm32_layouts',
            'original_entry','original_terminal_camera_boundary')}
        state['scene_timer_results'].update(bounded_timer_phase=True,
            pending_visibility_and_blood_zero=True,effect_end_registrations_empty=True,
            full_4a3f0938_runtime_pass=False,real_subject_delivery_in_oracle=True,
            typed_synchronous_pause_end_delivery_in_c=True,ordered_notification_journal=True,
            generic_c_subject_registry=False,camera_update_and_rendering=False,
            full_fight_constructor=False,combat_effects_activated=False)
        state['scene_timer_reports_in_engine']={name:h for name,h in manifest['reports'].items()
            if name.startswith('scene-timers')}
    if 'scene-visibility-validation.json' in manifest['reports']:
        sv=json.loads((destination/'scene-visibility-validation.json').read_text())
        vh=json.loads((destination/'scene-visibility-hardfp-validation.json').read_text())
        metrics=dict(scenarios=1676,steps=3357,frame_cases=2304,model_getter_calls=5010,
            ordered_writes=5627,pending_zero_steps=1357,ready_steps=1351,
            blocked_steps=649,generated_scenarios=1024)
        layouts=dict(pose=8,move=1,playback=12,model=8,sprite=8,view=8,scene=16)
        for r in (sv,vh):
            if (r['status']!='pass' or r['arm_boundaries_verified']!=12 or
                len(r['arm_boundary_counts'])!=12 or not all(r['arm_boundary_counts'].values()) or
                not r['asan_ubsan'] or not r['native_and_arm_ordered_bits_exact'] or
                any(r[k]!=v for k,v in metrics.items()) or r['portable_arm32_layouts']!=layouts or
                r['full_4a3f0938_runtime_pass'] or not r['arrow_recursive_children_zero'] or
                not r['real_model_getters_and_ccsprite_vtable'] or r['original_entry']!='0x4a3f0938' or
                r['original_terminal_boundaries']!=['0x4a3f099c','0x4a3f09c8']):
                raise RuntimeError('Incomplete bounded pending visibility evidence')
        if sv['hard_float'] or not vh['hard_float'] or sv['result_sha256']!=vh['result_sha256']:
            raise RuntimeError('Scene visibility ABI/digest mismatch')
        for r,elf in ((sv,'sf2-animation-armv6k.elf'),(vh,'sf2-engine-hardfp.elf')):
            if not same_artifact(r['arm_elf_sha256'],'build/recovery/armv6k/'+elf):
                raise RuntimeError('Scene visibility report ARM ELF mismatch')
        state['scene_visibility_results']={k:sv[k] for k in (
            *metrics,'arm_boundaries_verified','result_sha256','portable_arm32_layouts',
            'original_entry','original_terminal_boundaries','arrow_recursive_children_zero',
            'real_model_getters_and_ccsprite_vtable','full_4a3f0938_runtime_pass')}
        state['scene_visibility_results'].update(bounded_pending_visibility_phase=True,
            borrowed_live_fields=True,constructors=False,rendering=False,combat_effects_activated=False)
        state['scene_visibility_reports_in_engine']={n:h for n,h in manifest['reports'].items()
            if n.startswith('scene-visibility')}
    if 'sprite-dirty-validation.json' in manifest['reports']:
        sd=json.loads((destination/'sprite-dirty-validation.json').read_text())
        dh=json.loads((destination/'sprite-dirty-hardfp-validation.json').read_text())
        metrics=dict(scenarios=2323,steps=4636,direct_steps=2060,visibility_steps=2576,
            ordered_writes=28143,model_getter_calls=4388,recursive_calls=12583,
            rtti_calls=11708,rtti_matches=10099,rtti_misses=1609,generated_scenarios=1024)
        layouts=dict(pose=8,move=1,playback=12,model=8,sprite=8,view=8,scene=16,dirty_node=20)
        for r in (sd,dh):
            if (r['status']!='pass' or r['arm_boundaries_verified']!=15 or
                len(r['arm_boundary_counts'])!=15 or not all(r['arm_boundary_counts'].values()) or
                not r['asan_ubsan'] or not r['native_and_arm_ordered_bits_exact'] or
                any(r[k]!=v for k,v in metrics.items()) or r['portable_arm32_layouts']!=layouts or
                r['full_4a3f0938_runtime_pass'] or not r['real_rtti_and_virtual_methods'] or
                not r['stable_acyclic_children_fixture'] or r['closed_classes']!=['CCNode','CCSprite','Picture'] or
                r['original_vtables']!=[0x4a8a2370,0x4a8a8ab8,0x4a8b2af0] or
                r['original_entry']!='0x4a3f0938' or r['original_recursive_entry']!='0x4a103658' or
                r['original_terminal_boundaries']!=['0x4a3f099c','0x4a3f09c8']):
                raise RuntimeError('Incomplete recursive arrow children evidence')
        if sd['hard_float'] or not dh['hard_float'] or sd['result_sha256']!=dh['result_sha256']:
            raise RuntimeError('Sprite dirty ABI/digest mismatch')
        for r,elf in ((sd,'sf2-animation-armv6k.elf'),(dh,'sf2-engine-hardfp.elf')):
            if not same_artifact(r['arm_elf_sha256'],'build/recovery/armv6k/'+elf):
                raise RuntimeError('Sprite dirty report ARM ELF mismatch')
        prior=json.loads((destination/'history/scene-visibility-123/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=117:raise RuntimeError('Prior digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior result digest changed: {name}')
        state['sprite_dirty_results']={k:sd[k] for k in (
            *metrics,'arm_boundaries_verified','result_sha256','portable_arm32_layouts',
            'original_entry','original_recursive_entry','original_terminal_boundaries','original_vtables',
            'closed_classes','stable_acyclic_children_fixture','real_rtti_and_virtual_methods',
            'full_4a3f0938_runtime_pass')}
        state['sprite_dirty_results'].update(prior_result_digests_preserved=117,
            bounded_pending_visibility_phase=True,borrowed_live_fields=True,
            constructors=False,rendering=False,combat_effects_activated=False)
        state['sprite_dirty_reports_in_engine']={n:h for n,h in manifest['reports'].items()
            if n.startswith('sprite-dirty')}
    if 'camera-follow-validation.json' in manifest['reports']:
        cf=json.loads((destination/'camera-follow-validation.json').read_text())
        ch=json.loads((destination/'camera-follow-hardfp-validation.json').read_text())
        metrics=dict(scenarios=9813,steps=24991,direct_steps=14307,follow_steps=10684,
            disabled_steps=44,ordered_writes=181602,generated_scenarios=2048,
            sequence_steps=24991,threshold_scenarios=78)
        branches=dict(damping=23266,disabled=44,limit_200=5207,limit_50=3250)
        for r in (cf,ch):
            if (r['status']!='pass' or r['arm_boundaries_verified']!=17 or
                len(r['arm_boundary_counts'])!=17 or not all(r['arm_boundary_counts'].values()) or
                r['arm_branch_counts']!=branches or any(r[k]!=v for k,v in metrics.items()) or
                not r['asan_ubsan'] or not r['native_and_arm_ordered_bits_exact'] or
                r['portable_arm32_layouts']!=dict(motion=32,follow=12) or
                r['original_entry']!='0x4a3f0730' or r['original_integrator_entry']!='0x4a48c510' or
                not r['complete_follow_helper'] or not r['live_motion_fields'] or
                r['full_4a3f0938_runtime_pass'] or r['rendering'] or r['constructors'] or
                r['max_arm_ulp']!=0 or r['max_host_ulp']!=0):
                raise RuntimeError('Incomplete camera follow helper evidence')
        if cf['hard_float'] or not ch['hard_float'] or cf['result_sha256']!=ch['result_sha256']:
            raise RuntimeError('Camera follow ABI/digest mismatch')
        for r,elf in ((cf,'sf2-animation-armv6k.elf'),(ch,'sf2-engine-hardfp.elf')):
            if not same_artifact(r['arm_elf_sha256'],'build/recovery/armv6k/'+elf):
                raise RuntimeError('Camera follow report ARM ELF mismatch')
        prior=json.loads((destination/'history/sprite-dirty-125/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=119:raise RuntimeError('Prior digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior result digest changed: {name}')
        state['camera_follow_results']={k:cf[k] for k in (
            *metrics,'arm_boundaries_verified','arm_branch_counts','result_sha256',
            'portable_arm32_layouts','original_entry','original_integrator_entry',
            'complete_follow_helper','live_motion_fields','full_4a3f0938_runtime_pass')}
        state['camera_follow_results'].update(prior_result_digests_preserved=119,
            constructors=False,rendering=False,caller_camera_phase=False,
            borrowed_live_fields=True,combat_effects_activated=False)
        state['camera_follow_reports_in_engine']={n:h for n,h in manifest['reports'].items()
            if n.startswith('camera-follow')}
    if 'camera-caller-validation.json' in manifest['reports']:
        cc=json.loads((destination/'camera-caller-validation.json').read_text())
        ch=json.loads((destination/'camera-caller-hardfp-validation.json').read_text())
        metrics=dict(scenarios=6549,steps=18140,disabled_steps=50,midpoint_steps=10618,
            missing_model_steps=7472,shared_model_steps=3210,ordered_writes=248934,
            live_model_updates=6144,generated_scenarios=2048,raw_midpoint_scenarios=1323,
            threshold_scenarios=72)
        branches=dict(damping=17771,disabled=0,limit_200=7407,limit_50=5350)
        required_true=('asan_ubsan','native_and_arm_ordered_bits_exact','real_view_model_getters',
            'live_model_motion_fields','target_history_xyz','nonfused_midpoint_then_complete_follow',
            'pending_visibility_and_blood_zero','inactive_timer_fixture')
        required_false=('full_4a3f0938_runtime_pass','rendering','constructors',
            'camera_application','shake_zoom_progression')
        for r in (cc,ch):
            if (r['status']!='pass' or r['arm_boundaries_verified']!=30 or
                len(r['arm_boundary_counts'])!=30 or not all(r['arm_boundary_counts'].values()) or
                r['arm_branch_counts']!=branches or any(r[k]!=v for k,v in metrics.items()) or
                not all(r[k] for k in required_true) or any(r[k] for k in required_false) or
                r['portable_arm32_layouts']!=dict(motion=32,model=32,renderer=8,view=4,caller=16) or
                r['original_entry']!='0x4a3f0938' or r['original_camera_begin']!='0x4a3f0a2c' or
                r['original_terminal_boundary']!='0x4a3f0a8c' or
                r['max_arm_ulp']!=0 or r['max_host_ulp']!=0):
                raise RuntimeError('Incomplete bounded camera caller evidence')
        if cc['hard_float'] or not ch['hard_float'] or cc['result_sha256']!=ch['result_sha256']:
            raise RuntimeError('Camera caller ABI/digest mismatch')
        for r,elf in ((cc,'sf2-animation-armv6k.elf'),(ch,'sf2-engine-hardfp.elf')):
            if not same_artifact(r['arm_elf_sha256'],'build/recovery/armv6k/'+elf):
                raise RuntimeError('Camera caller report ARM ELF mismatch')
        prior=json.loads((destination/'history/camera-follow-127/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=121:raise RuntimeError('Prior digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior result digest changed: {name}')
        state['camera_caller_results']={k:cc[k] for k in (
            *metrics,'arm_boundaries_verified','arm_branch_counts','result_sha256',
            'portable_arm32_layouts','original_entry','original_camera_begin','original_terminal_boundary',
            *required_true,*required_false)}
        state['camera_caller_results'].update(prior_result_digests_preserved=121,
            borrowed_live_fields=True,combat_effects_activated=False)
        state['camera_caller_reports_in_engine']={n:h for n,h in manifest['reports'].items()
            if n.startswith('camera-caller')}
    if 'scene-zoom-validation.json' in manifest['reports']:
        sz=json.loads((destination/'scene-zoom-validation.json').read_text())
        zh=json.loads((destination/'scene-zoom-hardfp-validation.json').read_text())
        metrics=dict(scenarios=6508,steps=22541,inactive_steps=46,rising_steps=11727,
            falling_steps=10768,ordered_writes=44990,live_field_updates=21590,
            generated_scenarios=2048,raw_pair_scenarios=2646,mixed_nan_scenarios=432,
            integer_scenarios=323)
        branches=dict(lower_clamped=3952,lower_unclamped=6816,
            upper_clamped=4088,upper_unclamped=7639)
        required_true=('asan_ubsan','native_and_arm_ordered_bits_exact','standalone_tail',
            'sole_live_in_r4','unrelated_registers_poisoned','signed_fixed_point_conversion',
            'signed_half_time_branch','wrapping_elapsed_after_scale','live_borrowed_zoom_fields')
        required_false=('full_4a3f0938_runtime_pass','scene_entry_executed','timer_countdown',
            'camera_application','shake_progression','rendering','constructors')
        for r in (sz,zh):
            if (r['status']!='pass' or r['arm_boundaries_verified']!=13 or
                len(r['arm_boundary_counts'])!=13 or not all(r['arm_boundary_counts'].values()) or
                r['arm_branch_counts']!=branches or any(r[k]!=v for k,v in metrics.items()) or
                not all(r[k] for k in required_true) or any(r[k] for k in required_false) or
                r['portable_arm32_layouts']!=dict(zoom_state=32) or
                r['original_block_entry']!='0x4a3f0b88' or
                r['original_terminal_boundaries']!=['0x4a3f09a8','0x4a3f0be4'] or
                r['max_arm_ulp']!=0 or r['max_host_ulp']!=0):
                raise RuntimeError('Incomplete standalone zoom tail evidence')
        if sz['hard_float'] or not zh['hard_float'] or sz['result_sha256']!=zh['result_sha256']:
            raise RuntimeError('Scene zoom ABI/digest mismatch')
        for r,elf in ((sz,'sf2-animation-armv6k.elf'),(zh,'sf2-engine-hardfp.elf')):
            if not same_artifact(r['arm_elf_sha256'],'build/recovery/armv6k/'+elf):
                raise RuntimeError('Scene zoom report ARM ELF mismatch')
        prior=json.loads((destination/'history/camera-caller-129/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=123:raise RuntimeError('Prior digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior result digest changed: {name}')
        state['scene_zoom_results']={k:sz[k] for k in (
            *metrics,'arm_boundaries_verified','arm_branch_counts','result_sha256',
            'portable_arm32_layouts','original_block_entry','original_terminal_boundaries',
            *required_true,*required_false)}
        state['scene_zoom_results'].update(prior_result_digests_preserved=123,
            borrowed_live_fields=True,combat_effects_activated=False)
        state['scene_zoom_reports_in_engine']={n:h for n,h in manifest['reports'].items()
            if n.startswith('scene-zoom')}
    if 'model-scene-validation.json' in manifest['reports']:
        ms=json.loads((destination/'model-scene-validation.json').read_text())
        mh=json.loads((destination/'model-scene-hardfp-validation.json').read_text())
        mf=json.loads((destination/'fighter-preview-model-validation.json').read_text()) if 'fighter-preview-model-validation.json' in manifest['reports'] else None
        expected_stats=dict(configs=4,lifecycle_cycles=5,steps=55,node_checks=11446,
            capsule_checks=4190,triangle_checks=12417)
        expected_layouts=dict(capsule=32,triangle=20,capsule_visual=48,vertex2d=8,physics=32,runtime=88)
        for r in (ms,mh,*([mf] if mf else [])):
            if (r['status']!='pass' or r['arm_boundaries_verified']!=31 or
                len(r['arm_boundary_hits'])!=31 or not all(r['arm_boundary_hits'].values()) or
                any(r['stats'][k]!=v for k,v in expected_stats.items()) or
                r['stats']['max_arm_angle_ulp']!=0 or r['stats']['max_native_angle_ulp']>2 or
                r['portable_arm32_layouts']!=expected_layouts or
                r['native_sanitizers']!='ASan + UBSan passed' or not r['source_files_unchanged']):
                raise RuntimeError('Incomplete ModelScene verification evidence')
        if ms['hard_float'] or not mh['hard_float'] or ms['result_sha256']!=mh['result_sha256']:
            raise RuntimeError('ModelScene ABI/digest mismatch')
        if mf and (not mf['hard_float'] or mf['result_sha256']!=ms['result_sha256']):
            raise RuntimeError('Fighter preview ELF ModelScene digest mismatch')
        for r,art in ((ms,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                      (mh,'build/recovery/armv6k/sf2-engine-hardfp.elf'),
                      *([(mf,'build/fighter-preview/sf2-fighter-preview.elf')] if mf else [])):
            if not same_artifact(r['arm_elf_sha256'],art):
                raise RuntimeError('ModelScene report ARM ELF mismatch: '+art)
        prior=json.loads((destination/'history/scene-zoom-131/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=125:raise RuntimeError('Prior digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior result digest changed: {name}')
        state['model_scene_results']=dict(
            stats=ms['stats'],
            arm_boundaries_verified=ms['arm_boundaries_verified'],
            result_sha256=ms['result_sha256'],
            portable_arm32_layouts=ms['portable_arm32_layouts'],
            configs=ms['configs'],
            prior_result_digests_preserved=125,
            pixel_png_adapter_verified=True,
            fighter_preview_3dsx_sha256=manifest['artifacts'].get('build/fighter-preview/sf2-fighter-preview.3dsx'),
            fighter_preview_gui_validated=False,
            complete_model_object_and_fight=False,
        )
        state['model_scene_reports_in_engine']={n:h for n,h in manifest['reports'].items()
            if n.startswith(('model-scene','fighter-preview-model'))}
    if 'pose-loop-validation.json' in manifest['reports']:
        pl=json.loads((destination/'pose-loop-validation.json').read_text())
        ph=json.loads((destination/'pose-loop-hardfp-validation.json').read_text())
        pf=json.loads((destination/'fighter-preview-pose-loop-validation.json').read_text()) if 'fighter-preview-pose-loop-validation.json' in manifest['reports'] else None
        expected_events={'1':5,'2':21,'3':19,'4':14}
        expected_layouts=dict(player=120,wall=36,pose_loop=208)
        for r in (pl,ph,*([pf] if pf else [])):
            if (r['status']!='pass' or r['arm_boundaries_verified']!=14 or
                len(r['original_arm_hit_counts'])!=14 or not all(r['original_arm_hit_counts'].values()) or
                r['scenarios_compared']!=6 or r['pose_updates_compared']!=538 or
                r['physics_frame_updates_compared']!=24 or r['pose_node_records_compared']!=36046 or
                r['attacking_edge_bindings_compared']!=188 or r['events_compared']!=expected_events or
                r['portable_arm32_layouts']!=expected_layouts or
                r['original_update_functions_stubbed'] or
                r['native_sanitizers']!='ASan + UBSan passed' or not r['source_files_unchanged']):
                raise RuntimeError('Incomplete PoseLoop verification evidence')
        if pl['hard_float'] or not ph['hard_float'] or pl['result_sha256']!=ph['result_sha256']:
            raise RuntimeError('PoseLoop ABI/digest mismatch')
        if pf and (not pf['hard_float'] or pf['result_sha256']!=pl['result_sha256']):
            raise RuntimeError('Fighter preview ELF PoseLoop digest mismatch')
        for r,art in ((pl,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                      (ph,'build/recovery/armv6k/sf2-engine-hardfp.elf'),
                      *([(pf,'build/fighter-preview/sf2-fighter-preview.elf')] if pf else [])):
            if not same_artifact(r['arm_elf_sha256'],art):
                raise RuntimeError('PoseLoop report ARM ELF mismatch: '+art)
        prior=json.loads((destination/'history/model-scene-134/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=128:raise RuntimeError('Prior digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior result digest changed: {name}')
        state['pose_loop_results']=dict(
            scenarios_compared=pl['scenarios_compared'],
            pose_updates_compared=pl['pose_updates_compared'],
            physics_frame_updates_compared=pl['physics_frame_updates_compared'],
            pose_node_records_compared=pl['pose_node_records_compared'],
            attacking_edge_bindings_compared=pl['attacking_edge_bindings_compared'],
            events_compared=pl['events_compared'],
            arm_boundaries_verified=pl['arm_boundaries_verified'],
            result_sha256=pl['result_sha256'],
            portable_arm32_layouts=pl['portable_arm32_layouts'],
            prior_result_digests_preserved=128,
            two_fighter_arena_preview_built=True,
            fighter_preview_3dsx_sha256=manifest['artifacts'].get('build/fighter-preview/sf2-fighter-preview.3dsx'),
            fighter_preview_gui_validated=False,
            complete_model_object_and_fight=False,
        )
        state['pose_loop_reports_in_engine']={n:h for n,h in manifest['reports'].items()
            if n.startswith(('pose-loop','fighter-preview-pose-loop'))}
    if 'input-keys-validation.json' in manifest['reports']:
        ik=json.loads((destination/'input-keys-validation.json').read_text())
        ih=json.loads((destination/'input-keys-hardfp-validation.json').read_text())
        expected_layouts=dict(list=8,info=28,condition=60,context=12)
        for r,hard,art in ((ik,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (ih,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['arm_boundaries_verified']!=9 or
                len(r['original_arm_hit_counts'])!=9 or not all(r['original_arm_hit_counts'].values()) or
                r['source_keys']!=385 or r['source_children']!=688 or r['xml_fixtures']!=24 or
                r['predicate_cases']!=24299 or r['generated_conditions']!=256 or
                r['mirror_cases']!=512 or r['finalize_cases']!=512 or r['alias_cases']!=148 or
                r['portable_arm32_layouts']!=expected_layouts or r['original_functions_stubbed'] or
                r['native_sanitizers']!='ASan + UBSan passed' or not r['source_files_unchanged'] or
                not same_artifact(r['arm_elf_sha256'],art)):
                raise RuntimeError('Incomplete ConditionKeys verification evidence')
        if ik['result_sha256']!=ih['result_sha256']:
            raise RuntimeError('ConditionKeys ABI/digest mismatch')
        prior=json.loads((destination/'history/pose-loop-137/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=131:raise RuntimeError('Prior digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior result digest changed: {name}')
        state['input_keys_results']={key:ik[key] for key in (
            'source_keys','source_children','xml_fixtures','predicate_cases','generated_conditions',
            'mirror_cases','finalize_cases','alias_cases','arm_boundaries_verified',
            'portable_arm32_layouts','result_sha256')}
        state['input_keys_results'].update(prior_result_digests_preserved=131,
            full_move_selector=False,input_history_producer=False,combat_hit_pipeline=False,
            integrated_into_fighter_preview=False)
        state['input_keys_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('input-keys')}
    if 'input-history-validation.json' in manifest['reports']:
        ih=json.loads((destination/'input-history-validation.json').read_text())
        hh=json.loads((destination/'input-history-hardfp-validation.json').read_text())
        for r,hard,art in ((ih,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (hh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            expected=dict(scenarios=501,operations=23024,press_notifications=1468,release_notifications=312,
                source_keys=385,live_predicate_cases=5832,live_predicate_true=2182,live_predicate_false=3650,
                clock_scenarios=49,generated_scenarios=64)
            if (r['status']!='pass' or r['hard_float']!=hard or
                any(r[k]!=v for k,v in expected.items()) or r['arm_boundaries_verified']!=12 or
                len(r['original_arm_hit_counts'])!=12 or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!=dict(button=12,frame=1844,history=5512,notification=8) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art)):
                raise RuntimeError('Incomplete input producer -> ConditionKeys evidence')
        if ih['result_sha256']!=hh['result_sha256']:raise RuntimeError('Input history ABI/digest mismatch')
        prior=json.loads((destination/'history/input-keys-139/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=133:raise RuntimeError('Prior 139 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior input-keys-139 result digest changed: {name}')
        state['input_history_results']={k:ih[k] for k in (*expected,'arm_boundaries_verified','result_sha256','portable_arm32_layouts')}
        state['input_history_results'].update(prior_result_digests_preserved=133,
            source_keys_from_live_history=True,full_move_selector=False,physical_3ds_input=False,
            combat_hit_pipeline=False,integrated_into_fighter_preview=False)
        state['input_history_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('input-history')}
    if 'input-dispatch-validation.json' in manifest['reports']:
        dr=json.loads((destination/'input-dispatch-validation.json').read_text())
        dh=json.loads((destination/'input-dispatch-hardfp-validation.json').read_text())
        expected=dict(scenarios=456,operations=42558,fight_press=17052,fight_release=15791,
            object_filter_calls=5178,enable_calls=1262,controller_calls=3275,forwarded=11564,produced=12179,
            press_notifications=2418,release_notifications=1425,pending_writes=90,missing_object_faults=1027,
            swapped_keys=960,generated_scenarios=96,source_moves=3,layout_predicate_cases=576,
            layout_predicate_true=168,layout_predicate_false=408)
        for r,hard,art in ((dr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (dh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or any(r[k]!=v for k,v in expected.items()) or
                r['arm_boundaries_verified']!=20 or len(r['original_arm_hit_counts'])!=20 or
                not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!=dict(object=5564,fight=20,dispatch=24) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art)):
                raise RuntimeError('Incomplete Fight -> ModelObject input filter evidence')
        if dr['result_sha256']!=dh['result_sha256']:raise RuntimeError('Input dispatch ABI/digest mismatch')
        prior=json.loads((destination/'history/input-history-141/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=135:raise RuntimeError('Prior 141 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior input-history-141 result digest changed: {name}')
        state['input_dispatch_results']={k:dr[k] for k in (*expected,'arm_boundaries_verified','result_sha256','portable_arm32_layouts')}
        state['input_dispatch_results'].update(prior_result_digests_preserved=135,
            fight_key_dispatch=True,model_object_filters=True,project_3ds_action_layout=True,
            directions_mapped_to_3ds=False,full_move_selector=False,combat_hit_pipeline=False,
            integrated_into_fighter_preview=False)
        state['input_dispatch_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('input-dispatch')}
    if 'input-dispatch-absent-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/input-dispatch-143/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=137:raise RuntimeError('Prior 143 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior input-dispatch-143 result digest changed: {name}')
        ar=json.loads((destination/'input-dispatch-absent-validation.json').read_text())
        ah=json.loads((destination/'input-dispatch-absent-hardfp-validation.json').read_text())
        expected=dict(scenarios=534,operations=88110,zero_object_scenarios=336,null_array_scenarios=169,
            null_player_scenarios=489,null_roster_scenarios=349,fight_press=42349,fight_release=42324,
            object_ops=3437,ok_without_model=44866,missing_object_faults=37110,forwarded=779,produced=1202,
            notifications=252,pending_writes=153,generated_scenarios=64)
        for r,hard,art in ((ar,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (ah,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or any(r[k]!=v for k,v in expected.items()) or
                r['arm_boundaries_verified']!=20 or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!=dict(object=5564,fight=20,dispatch=24) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art)):
                raise RuntimeError('Incomplete absent-model input dispatch evidence')
        if ar['result_sha256']!=ah['result_sha256']:raise RuntimeError('Absent dispatch ABI/digest mismatch')
        state['input_dispatch_absent_results']={k:ar[k] for k in (*expected,'arm_boundaries_verified','result_sha256')}
        state['input_dispatch_absent_results'].update(prior_result_digests_preserved=137,
            null_player_and_roster_pointers=True,zero_objects=True,lazy_model_check_matches_original=True)
    if 'input-round-start-validation.json' in manifest['reports']:
        rr=json.loads((destination/'input-round-start-validation.json').read_text())
        rh=json.loads((destination/'input-round-start-hardfp-validation.json').read_text())
        expected=dict(scenarios=333,operations=9152,round_start_calls=1020,round_start_faults=13,enables=1482,
            replays=363,replay_produced=309,replay_notifications=227,replay_gated=54,duplicate_roster_slots=240,
            intro_recorded=106,intro_cancelled=27,fight_press=1458,fight_release=1342,other_calls=4646,
            missing_object_faults=14,generated_scenarios=64,source_moves=3,layout_predicate_cases=768,
            layout_predicate_true=240,layout_predicate_false=528)
        for r,hard,art in ((rr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (rh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or any(r[k]!=v for k,v in expected.items()) or
                r['arm_boundaries_verified']!=17 or not all(r['original_arm_hit_counts'].values()) or
                r['internal_block']['entry']!='0x4a40a028' or r['internal_block']['terminal']!='0x4a40a0b4' or
                r['portable_arm32_layouts']!=dict(object=5564,fight=20,dispatch=24,round_start=52) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art)):
                raise RuntimeError('Incomplete round-start pending-key evidence')
        if rr['result_sha256']!=rh['result_sha256'] or rr['internal_block']!=rh['internal_block']:
            raise RuntimeError('Round-start ABI/digest mismatch')
        state['input_round_start_results']={k:rr[k] for k in (*expected,'arm_boundaries_verified','result_sha256','internal_block','portable_arm32_layouts')}
        state['input_round_start_results'].update(pending_key_consumer=True,mode_switch_4a409e4c=False,
            round_start_tail_4a409b08=False,model_object_update_4a49b21c=False,full_move_selector=False,
            integrated_into_fighter_preview=False)
        state['input_round_start_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('input-round-start')}
    if 'model-frame-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/input-round-start-147/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=141:raise RuntimeError('Prior 147 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior input-round-start-147 result digest changed: {name}')
        mr=json.loads((destination/'model-frame-validation.json').read_text())
        mh=json.loads((destination/'model-frame-hardfp-validation.json').read_text())
        expected=dict(scenarios=24,blocks=3320,gate_closed_blocks=587,pose_updates=2733,controller_ticks=2230,
            accept_closed=503,playing_checks=2733,physics_checks=755,physics_frames=580,physics_closed=175,
            gate_flips=10,flips_seen_by_block=10,controller_press=1231,controller_release=860,
            controller_notifications=1041,frame_resets=63,recent_resets=10,pose_node_records=183111,
            attacking_edges=958,moves_finished=21,portable_rejections=7)
        for r,hard,art in ((mr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (mh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or any(r[k]!=v for k,v in expected.items()) or
                r['arm_boundaries_verified']!=22 or len(r['original_arm_hit_counts'])!=22 or
                not all(r['original_arm_hit_counts'].values()) or
                r['internal_block']['entry']!='0x4a49b2f8' or r['internal_block']['terminal']!='0x4a49b308' or
                r['portable_arm32_layouts']!=dict(gates=4,animation=44,pose_result=8,pose_loop=208,controller=5512) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art)):
                raise RuntimeError('Incomplete ModelObject pose-gated frame block evidence')
        if mr['result_sha256']!=mh['result_sha256'] or mr['internal_block']!=mh['internal_block']:
            raise RuntimeError('Model frame ABI/digest mismatch')
        state['model_frame_results']={k:mr[k] for k in (*expected,'arm_boundaries_verified','result_sha256','internal_block','portable_arm32_layouts','events_compared')}
        state['model_frame_results'].update(prior_result_digests_preserved=141,pose_gated_block=True,
            deferred_transition_4a4950d4_4a494c18=False,timer_65c_4a49aff0=False,decay_670=False,
            bounds_4a49567c=False,physics_visual_tail=False,full_model_object_update=False,full_move_selector=False,
            integrated_into_fighter_preview=False)
        state['model_frame_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('model-frame')}
    if 'model-frame-prelude-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/model-frame-149/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=143:raise RuntimeError('Prior 149 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior model-frame-149 result digest changed: {name}')
        pr=json.loads((destination/'model-frame-prelude-validation.json').read_text())
        ph=json.loads((destination/'model-frame-prelude-hardfp-validation.json').read_text())
        expected=dict(scenarios=24,frames=3279,idle_start_refusals=290,idle_counted=1489,idle_held_by_4dc=381,
            idle_negative=1409,fade_clamped=1296,fade_stored=1983,fade_nan=327,bounds_checked=3279,
            bounds_written=961,bounds_physics_skipped=2318,bound_min_extended=553,bound_max_extended=669,
            key_latch_cleared=3268,node_x_inputs=824515,limits_on_node_x=377,blocks=3279,gate_closed_blocks=553,
            pose_updates=2726,controller_ticks=2190,accept_closed=536,playing_checks=2726,physics_checks=739,
            physics_frames=552,physics_closed=187,gate_flips=10,flips_seen_by_block=10,controller_press=1124,
            controller_release=825,controller_notifications=989,frame_resets=64,recent_resets=19,
            pose_node_records=182642,attacking_edges=1086,moves_finished=21,portable_rejections=12)
        for r,hard,art in ((pr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (ph,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or any(r[k]!=v for k,v in expected.items()) or
                r['arm_boundaries_verified']!=29 or len(r['original_arm_hit_counts'])!=29 or
                not all(r['original_arm_hit_counts'].values()) or
                r['internal_range']['entry']!='0x4a49b284' or r['internal_range']['terminal']!='0x4a49b308' or
                r['internal_range']['refused_stop']!='0x4a49aff0' or
                r['portable_arm32_layouts']!=dict(prelude=28,prelude_result=8,gates=4,animation=44,pose_result=8,
                                                  pose_loop=208,controller=5512) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art)):
                raise RuntimeError('Incomplete ModelObject frame prelude evidence')
        if pr['result_sha256']!=ph['result_sha256'] or pr['internal_range']!=ph['internal_range']:
            raise RuntimeError('Model frame prelude ABI/digest mismatch')
        state['model_frame_prelude_results']={k:pr[k] for k in (*expected,'arm_boundaries_verified','result_sha256','internal_range','portable_arm32_layouts','events_compared')}
        state['model_frame_prelude_results'].update(prior_result_digests_preserved=143,key_latch_6f8=True,
            idle_countdown_65c=True,idle_start_4a49aff0=False,fade_670=True,bounds_4a49567c=True,
            pose_gated_block=True,deferred_transition_4a4950d4_4a494c18=False,play_4a4940bc_4a4511a4=False,
            physics_visual_tail=False,full_model_object_update=False,full_move_selector=False,
            integrated_into_fighter_preview=False)
        if 'model_frame_results' in state:
            state['model_frame_results'].update(decay_670=True,bounds_4a49567c=True,countdown_65c=True)
        state['model_frame_prelude_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('model-frame-prelude')}
        state['model_frame_reports_in_engine']={n:h for n,h in manifest['reports'].items()
                                                 if n.startswith('model-frame') and not n.startswith('model-frame-prelude')}
    if 'model-animation-play-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/model-frame-prelude-151/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=145:raise RuntimeError('Prior 151 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior model-frame-prelude-151 result digest changed: {name}')
        ar=json.loads((destination/'model-animation-play-validation.json').read_text())
        ah=json.loads((destination/'model-animation-play-hardfp-validation.json').read_text())
        expected=dict(scenarios_compared=13,play_calls_compared=13,play_calls_returning_1=11,
            chained_pose_updates_compared=108,working_points_compared=21976,model_node_records_compared=3113,
            native_refusals_checked=6,events_compared={'0':11,'1':0,'2':16,'3':5,'4':7},
            original_diagnostics_observed={'priority_conflict':4,'sign_value':1,'pivot_none':1,
                                           'mirror_nodes_not_found':1,'empty_animation':1})
        for r,hard,art in ((ar,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (ah,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or any(r[k]!=v for k,v in expected.items()) or
                r['arm_boundaries_verified']!=18 or len(r['original_arm_hit_counts'])!=18 or
                not all(r['original_arm_hit_counts'].values()) or
                r['original_arm_boundaries']['play']!='0x4a4511a4' or
                r['portable_arm32_layouts']!=dict(model_animation=264,pose_loop=208,move=80,scene=32,args=16,result=8) or
                r['original_play_function_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art)):
                raise RuntimeError('Incomplete ModelAnimation::play evidence')
        if ar['result_sha256']!=ah['result_sha256'] or ar['coverage']!=ah['coverage']:
            raise RuntimeError('ModelAnimation::play ABI/digest mismatch')
        state['model_animation_play_results']={k:ar[k] for k in (*expected,'arm_boundaries_verified','result_sha256','portable_arm32_layouts','coverage')}
        state['model_animation_play_results'].update(prior_result_digests_preserved=145,play_4a4511a4=True,
            chained_pose_loop_4a44f800=True,virtual_4a4940bc=False,transition_4a494c18=False,
            physics_clear_4a49f924=False,deferred_4a4950d4=False,idle_start_4a49aff0=False,
            full_model_object_update=False,full_move_selector=False,integrated_into_fighter_preview=False)
        state['model_animation_play_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('model-animation-play')}
    if 'model-update-play-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/model-animation-play-153/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=147:raise RuntimeError('Prior 153 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior model-animation-play-153 result digest changed: {name}')
        ur=json.loads((destination/'model-update-play-validation.json').read_text())
        uh=json.loads((destination/'model-update-play-hardfp-validation.json').read_text())
        expected_stats=dict(update_frames=112,pending_only_frames=2,plays=9,plays_returning_1=7,pending_cleared=7,
            pending_retained=6,physics_cleared=2,default_sign=2,gate_closed_with_pending=4,latch_checked=2,
            pose_updates=108,controller_ticks=106,stops={'transition':1,'latch':1,'idle':1},direct_virtual=3,
            native_refusals=10,events={'0':7,'1':1,'2':12,'3':7,'4':5})
        boundaries={'update_entry':'0x4a49b21c','pending_play':'0x4a494c18','model_play_virtual':'0x4a4940bc',
            'physics_clear':'0x4a49f924','sign_getter':'0x4a44efb0','member_clear':'0x4a48a3b0',
            'current_move_getter':'0x4a44efd8','animation_play':'0x4a4511a4','frame_prelude':'0x4a49b284'}
        for r,hard,art in ((ur,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (uh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['scenarios_compared']!=10 or
                any(r['statistics'][k]!=v for k,v in expected_stats.items()) or
                r['arm_boundaries_verified']!=9 or r['original_arm_boundaries']!=boundaries or
                not all(r['original_arm_hit_counts'].values()) or len(r['original_arm_hit_counts'])!=15 or
                r['portable_layouts']!=dict(pending_move=20,members=8,play_result=28,update_state=64,update_result=48,
                                            target_arm32=20,play_move_arm32=8,update_inputs_arm32=36) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art)):
                raise RuntimeError('Incomplete ModelObject pending-play evidence')
        if ur['result_sha256']!=uh['result_sha256'] or ur['coverage']!=uh['coverage']:
            raise RuntimeError('ModelObject pending-play ABI/digest mismatch')
        state['model_update_play_results']=dict(scenarios_compared=ur['scenarios_compared'],
            statistics=ur['statistics'],arm_boundaries_verified=ur['arm_boundaries_verified'],
            result_sha256=ur['result_sha256'],portable_layouts=ur['portable_layouts'],coverage=ur['coverage'],
            prior_result_digests_preserved=147,pending_play_4a494c18=True,virtual_play_4a4940bc=True,
            physics_clear_4a49f924=True,member_clear_4a48a3b0=True,update_head_4a49b21c_without_transition=True,
            setter_4a494ab8=False,deferred_4a4950d4=False,latch_physics_4a4a0bd0=False,idle_start_4a49aff0=False,
            frame_tail=False,full_model_object_update=False,full_move_selector=False,integrated_into_fighter_preview=False)
        state['model_update_play_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('model-update-play')}
    if 'model-pending-set-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/model-update-play-155/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=149:raise RuntimeError('Prior 155 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior model-update-play-155 result digest changed: {name}')
        sr=json.loads((destination/'model-pending-set-validation.json').read_text())
        sh=json.loads((destination/'model-pending-set-hardfp-validation.json').read_text())
        expected_stats=dict(setter_calls=12,shifts=10,no_shift=2,nodes_shifted=2834,nan_shift=1,overwrites=5,update_frames=94,plays=6,
            plays_returning_1=6,pending_cleared=6,pending_retained=3,physics_cleared=2,default_sign=1,
            gate_closed_with_pending=3,pose_updates=91,controller_ticks=89,native_refusals=12,latch_checked=1,
            events={'0':6,'1':1,'2':12,'3':6,'4':4})
        boundaries={'setter_entry':'0x4a494ab8','velocity_getter':'0x4a46c1fc','vec3_zero':'0x4a21ca5c',
            'node_shift':'0x4a44f3e0','node_previous':'0x4a48c488','vec3_add':'0x4a21cc6c','node_store':'0x4a48c478',
            'update_entry':'0x4a49b21c','pending_play':'0x4a494c18','model_play_virtual':'0x4a4940bc',
            'physics_clear':'0x4a49f924','sign_getter':'0x4a44efb0','member_clear':'0x4a48a3b0',
            'current_move_getter':'0x4a44efd8','animation_play':'0x4a4511a4','frame_prelude':'0x4a49b284'}
        for r,hard,art in ((sr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (sh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['scenarios_compared']!=6 or
                any(r['statistics'][k]!=v for k,v in expected_stats.items()) or
                r['arm_boundaries_verified']!=16 or r['original_arm_boundaries']!=boundaries or
                not all(r['original_arm_hit_counts'].values()) or len(r['original_arm_hit_counts'])!=17 or
                r['portable_layouts']!=dict(set_pending_result=20,pending_move=20,update_state=64,target_arm32=20,
                                            play_move_arm32=8) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art)):
                raise RuntimeError('Incomplete ModelObject pending-Move setter evidence')
        if sr['result_sha256']!=sh['result_sha256'] or sr['coverage']!=sh['coverage']:
            raise RuntimeError('ModelObject pending-Move setter ABI/digest mismatch')
        state['model_pending_set_results']=dict(scenarios_compared=sr['scenarios_compared'],
            statistics=sr['statistics'],arm_boundaries_verified=sr['arm_boundaries_verified'],
            result_sha256=sr['result_sha256'],portable_layouts=sr['portable_layouts'],coverage=sr['coverage'],
            prior_result_digests_preserved=149,setter_4a494ab8=True,velocity_4a46c1fc=True,node_shift_4a44f3e0=True,
            setter_then_update_4a49b21c=True,callers_4a483b00_4a4a1c0c=False,deferred_4a4950d4=False,
            latch_physics_4a4a0bd0=False,idle_start_4a49aff0=False,frame_tail=False,full_model_object_update=False,
            full_move_selector=False,integrated_into_fighter_preview=False)
        state['model_pending_set_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('model-pending-set')}
    if 'move-transition-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/model-pending-set-157/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=151:raise RuntimeError('Prior 157 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior model-pending-set-157 result digest changed: {name}')
        tr=json.loads((destination/'move-transition-validation.json').read_text())
        th=json.loads((destination/'move-transition-hardfp-validation.json').read_text())
        expected_stats=dict(source_transitions_elements=150,source_records=172,source_conditions=346,fixture_elements=7,
            fixture_records=12,condition_evaluations=4804,list_evaluations=2008,selections=628,matched=159,unmatched=469,
            shifts=377,nodes_shifted=2262,records_tested=704,predicate_calls=903,wrong_type_logs=238,refusals=628,
            parse_logs={'player_unknown':2})
        boundaries={'transitions_parser':'0x4a47a7e0','transition_ctor':'0x4a47fe68','conditions_parser':'0x4a47a3e4',
            'transition_conditions_copy':'0x4a47fea4','condition_factory':'0x4a465374','condition_enum':'0x4a474dd0',
            'operator_children':'0x4a465254','condition_base_parse':'0x4a458ab0','player_type':'0x4a704424',
            'animation_ctor':'0x4a45999c','interval_ctor':'0x4a45b4f4','operator_ctor':'0x4a45d088',
            'transition_select':'0x4a483b00','conditions_eval':'0x4a47ffe0','current_animation':'0x4a45973c',
            'current_interval':'0x4a45b390','operator':'0x4a45cfb4','setter':'0x4a494ab8',
            'velocity_getter':'0x4a46c1fc','node_shift':'0x4a44f3e0'}
        for r,hard,art in ((tr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (th,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or
                any(r['statistics'][k]!=v for k,v in expected_stats.items()) or
                r['condition_kinds']!={'8': 10, '9': 186, '10': 206} or
                r['arm_boundaries_verified']!=20 or r['original_arm_boundaries']!=boundaries or
                not all(r['original_arm_hit_counts'].values()) or len(r['original_arm_hit_counts'])!=20 or
                r['portable_arm32_layouts']!=dict(text=8,condition=64,live_interval=12,text_list=8,context=124,
                                                  transition=16,condition_result=12,transition_result=48) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art)):
                raise RuntimeError('Incomplete Move transition evidence')
        if tr['result_sha256']!=th['result_sha256'] or tr['coverage']!=th['coverage']:
            raise RuntimeError('Move transition ABI/digest mismatch')
        state['move_transition_results']=dict(statistics=tr['statistics'],condition_kinds=tr['condition_kinds'],
            arm_boundaries_verified=tr['arm_boundaries_verified'],result_sha256=tr['result_sha256'],
            portable_arm32_layouts=tr['portable_arm32_layouts'],coverage=tr['coverage'],
            prior_result_digests_preserved=151,transition_select_4a483b00=True,conditions_list_4a47ffe0=True,
            current_animation_4a45973c=True,current_interval_4a45b390=True,operator_4a45cfb4=True,
            transitions_parser_4a47a7e0_proven_by_converter=True,setter_4a494ab8_reached=True,
            other_move_condition_kinds=False,model_conditions_producer_4a495f80=False,selector_4a4872c0_4a487ac0=False,
            physics_setter_4a494b54=False,deferred_4a4950d4=False,full_move_selector=False,
            integrated_into_fighter_preview=False)
        state['move_transition_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-transition')}
    if 'move-select-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/move-transition-159/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=153:raise RuntimeError('Prior 159 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior move-transition-159 result digest changed: {name}')
        sr=json.loads((destination/'move-select-validation.json').read_text())
        sh=json.loads((destination/'move-select-hardfp-validation.json').read_text())
        expected_stats=dict(random_pairs=3528,random_rounding_to_one=468,random_at_or_above_n=396,scenarios=360,
            lists=532,empty_lists=87,transitions=305,physical=113,ties=252,matched=187,shifts=191,nodes_shifted=366,
            records_tested=315,predicate_calls=530,wrong_type_logs=0,out_of_range_stops=35,floor_stops=45,
            chained_stops=34,refusal_checks=83)
        boundaries={'outer_selector':'0x4a487ac0','random_scaled':'0x4a20ef80','random_lcg':'0x4a20f450',
            'random_scale':'0x4a20f480','transition_select':'0x4a483b00','conditions_eval':'0x4a47ffe0',
            'current_animation':'0x4a45973c','current_interval':'0x4a45b390','operator':'0x4a45cfb4',
            'setter':'0x4a494ab8','velocity_getter':'0x4a46c1fc','node_shift':'0x4a44f3e0',
            'physical_setter':'0x4a494b54','move_ref_a8':'0x4a46b32c','memmove':'0x4a7a9480',
            'push_candidate':'0x4a485f74','inner_selector':'0x4a4872c0','out_of_range':'0x4a76ea18'}
        for r,hard,art in ((sr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (sh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['arm_boundaries_verified']!=18 or r['original_arm_boundaries']!=boundaries or
                not all(r['original_arm_hit_counts'].values()) or len(r['original_arm_hit_counts'])!=18 or
                r['portable_arm32_layouts']!=dict(select_move=28,candidate=24,candidate_list=8,select_state=20,
                                                  select_model=12,select_result=64) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art)):
                raise RuntimeError('Incomplete Move selector evidence')
        if sr['result_sha256']!=sh['result_sha256'] or sr['coverage']!=sh['coverage']:
            raise RuntimeError('Move selector ABI/digest mismatch')
        state['move_select_results']=dict(statistics=sr['statistics'],
            arm_boundaries_verified=sr['arm_boundaries_verified'],result_sha256=sr['result_sha256'],
            portable_arm32_layouts=sr['portable_arm32_layouts'],coverage=sr['coverage'],
            prior_result_digests_preserved=153,outer_selector_4a487ac0=True,random_4a20ef80_4a20f450=True,
            physical_setter_4a494b54=True,transition_select_4a483b00_reached=True,inner_selector_4a4872c0=False,
            candidate_producer_4a489afc=False,manager_update_4a489fa0=False,model_conditions_producer_4a495f80=False,
            full_move_selector=False,integrated_into_fighter_preview=False)
        state['move_select_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-select')}
    if 'move-conditions-validation.json' in manifest['reports']:
        cr=json.loads((destination/'move-conditions-validation.json').read_text())
        ch=json.loads((destination/'move-conditions-hardfp-validation.json').read_text())
        expected_stats=dict(source_condition_lists=795,fixture_lists=4,top_level_conditions=3680,ported_top_level=3294,
            round_stage=422,mod_exists=248,keys=381,condition_evaluations=13452,list_evaluations=4440,
            unsupported_lists_refused=219,true_values=4715,predicate_calls=14713,wrong_type_logs=0)
        boundaries={'round_stage':'0x4a4634fc','mod_exists':'0x4a461cc0','mod_vector_copy':'0x4a45dba4',
            'mod_vector_append':'0x4a45f29c','round_stage_ctor':'0x4a463624','mod_exists_ctor':'0x4a45d630',
            'memcmp':'0x4a7a8dc0','keys':'0x4a45c438','keys_match':'0x4a44c658','keys_list_match':'0x4a44c4fc'}
        for r,hard,art in ((cr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (ch,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['condition_kinds']!={'1':422,'4':381,'8':1172,'9':1466,'10':2147,'20':248} or
                r['arm_boundaries_verified']!=10 or r['original_arm_boundaries']!=boundaries or
                not all(r['original_arm_hit_counts'].values()) or len(r['original_arm_hit_counts'])!=10 or
                r['portable_arm32_layouts']!=dict(condition=64,context=124,mod=16,mod_list=8) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art)):
                raise RuntimeError('Incomplete Move Conditions evidence')
        if cr['result_sha256']!=ch['result_sha256'] or cr['coverage']!=ch['coverage']:
            raise RuntimeError('Move Conditions ABI/digest mismatch')
        state['move_conditions_results']=dict(statistics=cr['statistics'],condition_kinds=cr['condition_kinds'],
            arm_boundaries_verified=cr['arm_boundaries_verified'],result_sha256=cr['result_sha256'],
            portable_arm32_layouts=cr['portable_arm32_layouts'],coverage=cr['coverage'],
            round_stage_4a4634fc=True,mod_exists_4a461cc0=True,keys_in_move_conditions_4a45c438=True,distance=False,
            event_condition_4a45aee0=False,other_move_condition_kinds=False,full_move_selector=False,
            integrated_into_fighter_preview=False)
        state['move_conditions_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-conditions') and not n.startswith(('move-conditions-name','move-conditions-round','move-conditions-numeric'))}
    if 'move-conditions-name-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/move-conditions-keys-163/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=157:raise RuntimeError('Prior 163 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior move-conditions-keys-163 result digest changed: {name}')
        nr=json.loads((destination/'move-conditions-name-validation.json').read_text())
        nh=json.loads((destination/'move-conditions-name-hardfp-validation.json').read_text())
        expected_stats=dict(source_condition_lists=795,fixture_lists=3,top_level_conditions=3668,ported_top_level=3512,
            name=170,player=78,condition_evaluations=4208,list_evaluations=3152,unsupported_lists_refused=29,
            true_values=881,predicate_calls=4395,wrong_type_logs=0)
        boundaries={'name':'0x4a462434','name_ctor':'0x4a4624d8','player':'0x4a463218','player_ctor':'0x4a463294'}
        for r,hard,art in ((nr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (nh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['condition_kinds']!={'1': 410, '4': 376, '6': 78, '8': 1177, '9': 1466, '10': 2152, '17': 170, '20': 235} or
                r['arm_boundaries_verified']!=4 or r['original_arm_boundaries']!=boundaries or
                not all(r['original_arm_hit_counts'].values()) or len(r['original_arm_hit_counts'])!=4 or
                r['portable_arm32_layouts']!=dict(condition=64,context=124) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art)):
                raise RuntimeError('Incomplete Move Conditions Name/Player evidence')
        if nr['result_sha256']!=nh['result_sha256'] or nr['coverage']!=nh['coverage']:
            raise RuntimeError('Move Conditions Name/Player ABI/digest mismatch')
        state['move_conditions_name_results']=dict(statistics=nr['statistics'],condition_kinds=nr['condition_kinds'],
            arm_boundaries_verified=nr['arm_boundaries_verified'],result_sha256=nr['result_sha256'],
            portable_arm32_layouts=nr['portable_arm32_layouts'],coverage=nr['coverage'],
            prior_result_digests_preserved=157,name_4a462434=True,player_4a463218=True,distance=False,
            event_condition_4a45aee0=False,round_result=False,bullets=False,full_move_selector=False,
            integrated_into_fighter_preview=False)
        state['move_conditions_name_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-conditions-name')}
    if 'move-conditions-round-validation.json' in manifest['reports']:
        rr=json.loads((destination/'move-conditions-round-validation.json').read_text())
        rh=json.loads((destination/'move-conditions-round-hardfp-validation.json').read_text())
        expected_stats={'source_condition_lists': 795, 'fixture_lists': 3, 'top_level_conditions': 3671, 'ported_top_level': 3588, 'round_result': 62, 'bullets': 33, 'condition_evaluations': 1616, 'list_evaluations': 1024, 'unsupported_lists_refused': 8, 'true_values': 796, 'predicate_calls': 1707, 'wrong_type_logs': 0}
        boundaries={'round_result':'0x4a463a78','round_result_ctor':'0x4a463b6c','bullets':'0x4a459248',
            'bullets_ctor':'0x4a459320','bullets_flag':'0x4a6ae0f0'}
        for r,hard,art in ((rr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (rh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['condition_kinds']!={'1': 409, '4': 376, '6': 70, '8': 1179, '9': 1466, '10': 2152, '12': 62, '14': 33, '17': 162, '20': 235} or
                r['arm_boundaries_verified']!=5 or r['original_arm_boundaries']!=boundaries or
                not all(r['original_arm_hit_counts'].values()) or len(r['original_arm_hit_counts'])!=5 or
                r['portable_arm32_layouts']!=dict(condition=64,context=124) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art)):
                raise RuntimeError('Incomplete Move Conditions RoundResult/Bullets evidence')
        if rr['result_sha256']!=rh['result_sha256'] or rr['coverage']!=rh['coverage']:
            raise RuntimeError('Move Conditions RoundResult/Bullets ABI/digest mismatch')
        state['move_conditions_round_results']=dict(statistics=rr['statistics'],condition_kinds=rr['condition_kinds'],
            arm_boundaries_verified=rr['arm_boundaries_verified'],result_sha256=rr['result_sha256'],
            portable_arm32_layouts=rr['portable_arm32_layouts'],coverage=rr['coverage'],
            round_result_4a463a78=True,bullets_4a459248=True,distance=False,event_condition_4a45aee0=False,
            full_move_selector=False,integrated_into_fighter_preview=False)
        state['move_conditions_round_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-conditions-round')}
    if 'move-conditions-numeric-validation.json' in manifest['reports']:
        qr=json.loads((destination/'move-conditions-numeric-validation.json').read_text())
        qh=json.loads((destination/'move-conditions-numeric-hardfp-validation.json').read_text())
        expected_stats={'source_condition_lists': 795, 'fixture_lists': 3, 'top_level_conditions': 3668, 'ported_top_level': 3588, 'health': 12, 'physics_frame': 8, 'condition_evaluations': 384, 'list_evaluations': 96, 'unsupported_lists_refused': 0, 'true_values': 183, 'predicate_calls': 456, 'wrong_type_logs': 0}
        boundaries={'health':'0x4a45b0a4','health_ctor':'0x4a45b150','physics_frame':'0x4a462f30',
            'physics_frame_ctor':'0x4a46300c','as_float':'0x4a2382dc'}
        for r,hard,art in ((qr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (qh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['condition_kinds']!={'1': 409, '4': 376, '6': 70, '7': 12, '8': 1179, '9': 1466, '10': 2152, '11': 8, '12': 50, '14': 26, '17': 161, '20': 235} or
                r['arm_boundaries_verified']!=5 or r['original_arm_boundaries']!=boundaries or
                not all(r['original_arm_hit_counts'].values()) or len(r['original_arm_hit_counts'])!=5 or
                r['portable_arm32_layouts']!=dict(condition=64,context=124) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art)):
                raise RuntimeError('Incomplete Move Conditions Health/PhysicsFrameNumber evidence')
        if qr['result_sha256']!=qh['result_sha256'] or qr['coverage']!=qh['coverage']:
            raise RuntimeError('Move Conditions Health/PhysicsFrameNumber ABI/digest mismatch')
        state['move_conditions_numeric_results']=dict(statistics=qr['statistics'],condition_kinds=qr['condition_kinds'],
            arm_boundaries_verified=qr['arm_boundaries_verified'],result_sha256=qr['result_sha256'],
            portable_arm32_layouts=qr['portable_arm32_layouts'],coverage=qr['coverage'],
            health_4a45b0a4=True,physics_frame_4a462f30=True,distance=False,event_condition_4a45aee0=False,
            direction=False,full_move_selector=False,integrated_into_fighter_preview=False)
        state['move_conditions_numeric_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-conditions-numeric')}
    if 'move-inner-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/move-conditions-numeric-169/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=163:raise RuntimeError('Prior 169 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior move-conditions-numeric-169 result digest changed: {name}')
        ir=json.loads((destination/'move-inner-validation.json').read_text())
        ih=json.loads((destination/'move-inner-hardfp-validation.json').read_text())
        expected_stats={'ai_stops': 176, 'candidates': 3606, 'exclusion_calls': 1200, 'exclusion_rejects': 164, 'exclusion_tests_in_runs': 22503, 'idle_applied_nothing': 437, 'inner_runs': 705, 'kept': 2103, 'keys_compare_true': 10612, 'keys_comparisons': 23298, 'keys_found': 353, 'keys_lookups': 800, 'refused_tactics': 134, 'rejected': 1503}
        boundaries={'inner_selector':'0x4a4872c0','vector_copy':'0x4a4852d0','exclusion':'0x4a46ccc4',
            'vector_resize':'0x4a487240','brain_pick':'0x4a485b80','brain_getter':'0x4a495f5c',
            'brain_decide':'0x4a442298','enemy_getter':'0x4a495b08','keys_find':'0x4a46b980',
            'dynamic_cast':'0x4a791850','keys_compare':'0x4a45c494','keys_match':'0x4a44c658',
            'parent_getter':'0x4a495f6c'}
        for r,hard,art in ((ir,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (ih,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['arm_boundaries_verified']!=13 or r['original_arm_boundaries']!=boundaries or
                not all(r['original_arm_hit_counts'].values()) or len(r['original_arm_hit_counts'])!=13 or
                r['portable_arm32_layouts']!=dict(exclusion_list=8,inner_info=24,inner_result=16) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                len(r['limitations'])!=5):
                raise RuntimeError('Incomplete inner Move selector evidence')
        if ir['result_sha256']!=ih['result_sha256'] or ir['coverage']!=ih['coverage']:
            raise RuntimeError('Inner Move selector ABI/digest mismatch')
        state['move_inner_results']=dict(statistics=ir['statistics'],
            arm_boundaries_verified=ir['arm_boundaries_verified'],result_sha256=ir['result_sha256'],
            portable_arm32_layouts=ir['portable_arm32_layouts'],coverage=ir['coverage'],
            exclusions_4a46ccc4=True,phase1_4a4872c0=True,idle_path_no_enemy=True,keys_find_4a46b980=True,
            keys_compare_4a45c494=True,ai_4a44218c_4a435a14=False,tactics_phase2=False,keys_filter_phase3=False,
            full_move_selector=False,integrated_into_fighter_preview=False)
        state['move_inner_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-inner')}
    if 'move-model-conditions-validation.json' in manifest['reports']:
        mr=json.loads((destination/'move-model-conditions-validation.json').read_text())
        mh=json.loads((destination/'move-model-conditions-hardfp-validation.json').read_text())
        expected_stats={'evaluated_lists': 735, 'evaluations': 8820, 'links': 4259, 'lists': 802, 'player_logs': 13, 'predicate_calls': 22268, 'true_values': 1161, 'unsupported_lists_refused': 67, 'wrong_type_logs': 0}
        boundaries={'model_conditions': '0x4a46a62c', 'player_get': '0x4a458b7c', 'player_restore': '0x4a458b84', 'player_model': '0x4a458b38', 'model_by_player': '0x4a496700', 'model_conditions_ctx': '0x4a495f80', 'player_set': '0x4a458a38', 'model_predicate': '0x4a458a88', 'operator_model': '0x4a45d404', 'operator_children': '0x4a45d328', 'dynamic_cast': '0x4a791850'}
        for r,hard,art in ((mr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (mh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['arm_boundaries_verified']!=11 or r['original_arm_boundaries']!=boundaries or
                not all(r['original_arm_hit_counts'].values()) or len(r['original_arm_hit_counts'])!=11 or
                r['portable_arm32_layouts']!=dict(model=20,result=24) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                len(r['limitations'])!=4):
                raise RuntimeError('Incomplete Move Conditions on a model evidence')
        if mr['result_sha256']!=mh['result_sha256'] or mr['coverage']!=mh['coverage']:
            raise RuntimeError('Move Conditions on a model ABI/digest mismatch')
        state['move_model_conditions_results']=dict(statistics=mr['statistics'],
            arm_boundaries_verified=mr['arm_boundaries_verified'],result_sha256=mr['result_sha256'],
            portable_arm32_layouts=mr['portable_arm32_layouts'],coverage=mr['coverage'],
            model_conditions_4a46a62c=True,player_model_4a496700=True,operator_caller_context_4a45d404=True,
            event_link_ctx7c=True,event_conditions_0x15=False,model_conditions_producer_4a495f80_fill=False,
            full_move_selector=False,integrated_into_fighter_preview=False)
        state['move_model_conditions_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-model-conditions')}
    if 'move-event-validation.json' in manifest['reports']:
        er=json.loads((destination/'move-event-validation.json').read_text())
        eh=json.loads((destination/'move-event-hardfp-validation.json').read_text())
        expected_stats={'event_lists': 904, 'interval_start_twin': 4776, 'matches': 39232, 'same_type': 8180, 'specs': 1891, 'stage_logs': 4, 'true_values': 3768, 'unported_refused': 708}
        boundaries={'events_parse': '0x4a47a2ac', 'event_factory': '0x4a4693f4', 'event_base_parse': '0x4a46608c', 'round_stage_post': '0x4a469afc', 'stage_by_name': '0x4a4c562c', 'event_matcher': '0x4a488368', 'stage_getter': '0x4a469bb4', 'interval_matcher': '0x4a4843ac', 'memcmp': '0x4a7a8dc0'}
        for r,hard,art in ((er,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (eh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['arm_boundaries_verified']!=9 or r['original_arm_boundaries']!=boundaries or
                not all(r['original_arm_hit_counts'].values()) or len(r['original_arm_hit_counts'])!=9 or
                r['portable_arm32_layouts']!=dict(event_spec=32,event=16) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                len(r['limitations'])!=5):
                raise RuntimeError('Incomplete Move event matcher evidence')
        if er['result_sha256']!=eh['result_sha256'] or er['coverage']!=eh['coverage']:
            raise RuntimeError('Move event matcher ABI/digest mismatch')
        state['move_event_results']=dict(statistics=er['statistics'],
            arm_boundaries_verified=er['arm_boundaries_verified'],result_sha256=er['result_sha256'],
            portable_arm32_layouts=er['portable_arm32_layouts'],coverage=er['coverage'],
            events_parse_4a47a2ac=True,event_matcher_4a488368=True,interval_matcher_4a4843ac=True,
            round_stage_4a4c562c=True,animation_matcher_4a487fcc=False,hit_matcher_4a48449c=False,
            mod_expires_4a484604=False,candidate_producer_4a4884f0=False,integrated_into_fighter_preview=False)
        state['move_event_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-event')}
    if 'move-event-animation-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/move-event-175/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=169:raise RuntimeError('Prior 175 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior move-event-175 result digest changed: {name}')
        ar=json.loads((destination/'move-event-animation-validation.json').read_text())
        ah=json.loads((destination/'move-event-animation-hardfp-validation.json').read_text())
        expected_stats={'matches': 10152, 'mismatch_zero': 564, 'specs': 564, 'true_values': 9711}
        boundaries={'event_matcher': '0x4a488368', 'animation_matcher': '0x4a487fcc', 'names_intersect': '0x4a484ab0', 'parent_getter': '0x4a495f64', 'names_copy': '0x4a410f08', 'string_copy': '0x4a004084', 'names_resize': '0x4a1ac7d8', 'memcmp': '0x4a7a8dc0'}
        for r,hard,art in ((ar,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (ah,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['arm_boundaries_verified']!=8 or r['original_arm_boundaries']!=boundaries or
                not all(r['original_arm_hit_counts'].values()) or len(r['original_arm_hit_counts'])!=8 or
                r['portable_arm32_layouts']!=dict(event_spec=32,event=16,context=124) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                len(r['limitations'])!=4):
                raise RuntimeError('Incomplete Move event animation matcher evidence')
        if ar['result_sha256']!=ah['result_sha256'] or ar['coverage']!=ah['coverage']:
            raise RuntimeError('Move event animation matcher ABI/digest mismatch')
        state['move_event_animation_results']=dict(statistics=ar['statistics'],
            arm_boundaries_verified=ar['arm_boundaries_verified'],result_sha256=ar['result_sha256'],
            portable_arm32_layouts=ar['portable_arm32_layouts'],coverage=ar['coverage'],
            animation_matcher_4a487fcc=True,names_intersect_4a484ab0=True,hit_matcher_4a48449c=False,
            mod_expires_4a484604=False,candidate_producer_4a4884f0=False,integrated_into_fighter_preview=False)
        state['move_event_animation_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-event-animation')}
    if 'move-event-hit-validation.json' in manifest['reports']:
        hr=json.loads((destination/'move-event-hit-validation.json').read_text())
        hh=json.loads((destination/'move-event-hit-hardfp-validation.json').read_text())
        expected_stats={'matches':6647,'mismatch_zero':284,'old_refused':284,'specs':284,
                        'static_guard_refused':169,'true_values':4516}
        boundaries={'event_matcher':'0x4a488368','hit_matcher':'0x4a48449c','dynamic_cast':'0x4a791850',
            'attack_ctor':'0x4a47042c','interval_ctor':'0x4a47005c','model_frame':'0x4a494bc0',
            'physics_active':'0x4a49f934','physics_frame':'0x4a49f91c','animation_move':'0x4a44efd8',
            'attack_part':'0x4a4708b0','memcmp':'0x4a7a8dc0'}
        for r,hard,art in ((hr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (hh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['arm_boundaries_verified']!=11 or r['original_arm_boundaries']!=boundaries or
                len(r['original_arm_hit_counts'])!=11 or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!=dict(event_spec=32,event=16,hit_part=16,hit_interval=12,hit_context=24) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                len(r['limitations'])!=4):
                raise RuntimeError('Incomplete Move Hit/Strike matcher evidence')
        if hr['result_sha256']!=hh['result_sha256'] or hr['coverage']!=hh['coverage']:
            raise RuntimeError('Move Hit/Strike matcher ABI/digest mismatch')
        state['move_event_hit_results']=dict(statistics=hr['statistics'],
            arm_boundaries_verified=hr['arm_boundaries_verified'],result_sha256=hr['result_sha256'],
            portable_arm32_layouts=hr['portable_arm32_layouts'],coverage=hr['coverage'],
            hit_matcher_4a48449c=True,frame_getter_4a494bc0=True,attack_part_4a4708b0=True,
            attack_part_static_fallback=False,candidate_producer_4a4884f0=False,integrated_into_fighter_preview=False)
        state['move_event_hit_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-event-hit')}
    if 'move-event-mod-expires-validation.json' in manifest['reports']:
        mr=json.loads((destination/'move-event-mod-expires-validation.json').read_text())
        mh=json.loads((destination/'move-event-mod-expires-hardfp-validation.json').read_text())
        expected_stats={'specs':11,'old_refused':11,'matches':121,'true_values':40,'mismatch_zero':121}
        boundaries={'event_matcher':'0x4a488368','mod_matcher':'0x4a484604','mod_post_parse':'0x4a468f7c',
                    'mod_name':'0x4a469260','string_copy':'0x4a004084','memcmp':'0x4a7a8dc0'}
        for r,hard,art in ((mr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (mh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['arm_boundaries_verified']!=6 or r['original_arm_boundaries']!=boundaries or
                len(r['original_arm_hit_counts'])!=6 or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!=dict(event_spec=32,event=16,text=8) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                len(r['limitations'])!=3):
                raise RuntimeError('Incomplete Move ModExpires matcher evidence')
        if mr['result_sha256']!=mh['result_sha256'] or mr['coverage']!=mh['coverage']:
            raise RuntimeError('Move ModExpires matcher ABI/digest mismatch')
        state['move_event_mod_expires_results']=dict(statistics=mr['statistics'],
            arm_boundaries_verified=mr['arm_boundaries_verified'],result_sha256=mr['result_sha256'],
            portable_arm32_layouts=mr['portable_arm32_layouts'],coverage=mr['coverage'],
            mod_expires_4a484604=True,mod_name_4a469260=True,
            candidate_producer_4a4884f0=False,integrated_into_fighter_preview=False)
        state['move_event_mod_expires_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-event-mod-expires')}
    if 'move-context-animation-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/move-event-181/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=175:raise RuntimeError('Prior 181 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior move-event-181 result digest changed: {name}')
        cr=json.loads((destination/'move-context-animation-validation.json').read_text())
        ch=json.loads((destination/'move-context-animation-hardfp-validation.json').read_text())
        expected_stats=dict(prepare_steps=903,metadata_stores=2322,matches=13946,true_values=9803,
                            specs=652,fixture_specs=108,invalid_selected_refused=2)
        boundaries={'prepare_names':'0x4a485020','model_physics':'0x4a495bbc','physics_active':'0x4a49f934',
            'physics_names':'0x4a495bc4','model_move':'0x4a495ba0','animation_move':'0x4a44efd8',
            'move_names':'0x4a46b32c','data_reference':'0x4a495ad8','word_260':'0x4a495f4c',
            'word_264':'0x4a495f54','names_copy':'0x4a410f08','event_matcher':'0x4a488368',
            'animation_matcher':'0x4a487fcc','names_intersect':'0x4a484ab0'}
        for r,hard,art in ((cr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (ch,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['arm_boundaries_verified']!=14 or r['original_arm_boundaries']!=boundaries or
                len(r['original_arm_hit_counts'])!=14 or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!=dict(model=28,data=20,text_list=8,context=124) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                len(r['limitations'])!=4 or len(r['coverage'])!=28):
                raise RuntimeError('Incomplete Move context animation preparation evidence')
        if (cr['result_sha256']!=ch['result_sha256'] or cr['coverage']!=ch['coverage'] or
            cr['result_sha256']!='f9d586f7739d1dee915b29da0a771a1d9b6e0d9aa47fc62a11ceb7c612e470f0'):
            raise RuntimeError('Move context animation ABI/digest mismatch')
        state['move_context_animation_results']=dict(statistics=cr['statistics'],
            arm_boundaries_verified=14,result_sha256=cr['result_sha256'],portable_arm32_layouts=cr['portable_arm32_layouts'],
            coverage=cr['coverage'],animation_names_4a485020=True,prepared_context_to_event_matcher=True,
            model_conditions_4a4853d0=False,candidate_producer_4a4884f0=False,integrated_into_fighter_preview=False)
        state['move_context_animation_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-context-animation')}
    if 'move-context-prepare-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/move-context-animation-183/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=177:raise RuntimeError('Prior 183 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior move-context-animation-183 result digest changed: {name}')
        pr=json.loads((destination/'move-context-prepare-validation.json').read_text())
        ph=json.loads((destination/'move-context-prepare-hardfp-validation.json').read_text())
        expected_stats={'fixture_specs': 36, 'matches': 2696, 'metadata_stores': 2832, 'parsed_specs': 580, 'preparations': 384, 'refusals': 960, 'true_values': 2374}
        boundaries={'prepare_names': '0x4a485020', 'model_physics': '0x4a495bbc', 'physics_active': '0x4a49f934', 'physics_names': '0x4a495bc4', 'model_move': '0x4a495ba0', 'animation_move': '0x4a44efd8', 'move_names': '0x4a46b32c', 'data_reference': '0x4a495ad8', 'word_260': '0x4a495f4c', 'word_264': '0x4a495f54', 'names_copy': '0x4a410f08', 'event_matcher': '0x4a488368', 'animation_matcher': '0x4a487fcc', 'names_intersect': '0x4a484ab0', 'prepare': '0x4a4853d0', 'fight': '0x4a40b268', 'enemy': '0x4a495b08', 'relations': '0x4a496700', 'sign': '0x4a44efb0', 'publish_model': '0x4a495bb0', 'publish': '0x4a48cda0', 'intervals_model': '0x4a495ba8', 'intervals': '0x4a44efd0', 'player': '0x4a495b88', 'base_virtual': '0x4a494070', 'physics_model': '0x4a495af0', 'physics_frame': '0x4a49f91c', 'health': '0x4a6d540c', 'decode': '0x4a27cd54', 'ranged': '0x4a497390', 'magic_count': '0x4a496e14', 'raid_count': '0x4a49704c', 'animation_model': '0x4a495ae8', 'frame': '0x4a44ed7c'}
        for r,hard,art in ((pr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (ph,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['arm_boundaries_verified']!=34 or r['original_arm_boundaries']!=boundaries or
                len(r['original_arm_hit_counts'])!=34 or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!=dict(model=140,prepared=304,context=124) or
                r['stopped_health_boundaries']!=['0x4a27ce04','0x4a27ce9c'] or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                len(r['limitations'])!=4 or len(r['coverage'])!=18):
                raise RuntimeError('Incomplete detached ModelConditions preparation evidence')
        if (pr['result_sha256']!=ph['result_sha256'] or pr['coverage']!=ph['coverage'] or
            pr['result_sha256']!='694160a07e4e473a515fd3613104f80d4318789bfaa81d0e736ba7c6c0236700'):
            raise RuntimeError('Detached ModelConditions preparation ABI/digest mismatch')
        mutation_path='docs/recovery/move-context-prepare-mutation.json'
        mutation=json.loads((ROOT/mutation_path).read_text())
        if (mutation['status']!='pass' or not mutation['detected'] or not mutation['restored_cmp'] or
            mutation['diagnostic']!='signed orientations' or
            mutation['restored_sha256']!=sha256((ROOT/'engine/src/move_context_prepare.c').read_bytes())):
            raise RuntimeError('Detached context mutation evidence/source restoration mismatch')
        verify(mutation_path,sha256((ROOT/mutation_path).read_bytes()))
        state['move_context_prepare_results']={k:pr[k] for k in
            ('statistics','arm_boundaries_verified','result_sha256','portable_arm32_layouts','coverage','stopped_health_boundaries')}
        state['move_context_prepare_results'].update(model_conditions_detached_4a4853d0=True,
            active_fight=False,enemy=False,caller_4a486d88=False,candidate_producer_4a4884f0=False,
            integrated_into_fighter_preview=False,mutation_evidence=mutation_path)
        state['move_context_prepare_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-context-prepare')}
        state['checkpoint_digest_preservation']=dict(previous_runtime_checkpoint='move-context-animation-183',
            previous_checkpoint_results=177,preserved_checkpoint_results=177,current_results=179)
    if 'move-context-fight-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/move-context-prepare-185/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=179:raise RuntimeError('Prior 185 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior move-context-prepare-185 result digest changed: {name}')
        fr=json.loads((destination/'move-context-fight-validation.json').read_text())
        fh=json.loads((destination/'move-context-fight-hardfp-validation.json').read_text())
        expected_stats={'active_triples': 960, 'capacity_refusals': 1728, 'fixture_specs': 36, 'matches': 2696, 'metadata_stores': 2832, 'mod_matches': 692, 'mod_specs': 308, 'mod_true': 577, 'parsed_specs': 580, 'preparations': 384, 'refusals': 960, 'retired_triples': 480, 'source_action_names': 957, 'true_values': 2374}
        boundaries={'prepare_names': '0x4a485020', 'model_physics': '0x4a495bbc', 'physics_active': '0x4a49f934', 'physics_names': '0x4a495bc4', 'model_move': '0x4a495ba0', 'animation_move': '0x4a44efd8', 'move_names': '0x4a46b32c', 'data_reference': '0x4a495ad8', 'word_260': '0x4a495f4c', 'word_264': '0x4a495f54', 'names_copy': '0x4a410f08', 'event_matcher': '0x4a488368', 'animation_matcher': '0x4a487fcc', 'names_intersect': '0x4a484ab0', 'prepare': '0x4a4853d0', 'fight': '0x4a40b268', 'enemy': '0x4a495b08', 'relations': '0x4a496700', 'sign': '0x4a44efb0', 'publish_model': '0x4a495bb0', 'publish': '0x4a48cda0', 'intervals_model': '0x4a495ba8', 'intervals': '0x4a44efd0', 'player': '0x4a495b88', 'base_virtual': '0x4a494070', 'physics_model': '0x4a495af0', 'physics_frame': '0x4a49f91c', 'health': '0x4a6d540c', 'decode': '0x4a27cd54', 'ranged': '0x4a497390', 'magic_count': '0x4a496e14', 'raid_count': '0x4a49704c', 'animation_model': '0x4a495ae8', 'frame': '0x4a44ed7c', 'manager_ctor': '0x4a701660', 'active': '0x4a6fda74', 'retired': '0x4a6fc408', 'descriptions_copy': '0x4a45dba4', 'descriptions_destroy': '0x4a44a620', 'mod_exists': '0x4a461cc0'}
        for r,hard,art in ((fr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (fh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['arm_boundaries_verified']!=40 or r['original_arm_boundaries']!=boundaries or
                len(r['original_arm_hit_counts'])!=40 or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!=dict(model=140,prepared=336,context=124,storage=24) or
                r['stopped_health_boundaries']!=['0x4a27ce04','0x4a27ce9c'] or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                len(r['limitations'])!=4 or len(r['coverage'])!=18):
                raise RuntimeError('Incomplete active-Fight ModelConditions preparation evidence')
        if (fr['result_sha256']!=fh['result_sha256'] or fr['coverage']!=fh['coverage'] or
            fr['result_sha256']!='5cb31b24bb245c0b4e290f9c77deafa55e760416c088ec62a88986f47b7d5ffc'):
            raise RuntimeError('Active-Fight ModelConditions ABI/digest mismatch')
        mutation_path='docs/recovery/move-context-fight-mutation.json'
        mutation=json.loads((ROOT/mutation_path).read_text())
        if (mutation['status']!='pass' or not mutation['detected'] or not mutation['restored_cmp'] or
            mutation['diagnostic']!='retired descriptions' or
            mutation['restored_sha256']!=sha256((ROOT/'engine/src/move_context_prepare.c').read_bytes())):
            raise RuntimeError('Active-Fight mutation evidence/source restoration mismatch')
        verify(mutation_path,sha256((ROOT/mutation_path).read_bytes()))
        state['move_context_fight_results']={k:fr[k] for k in
            ('statistics','arm_boundaries_verified','result_sha256','portable_arm32_layouts','coverage','stopped_health_boundaries')}
        state['move_context_fight_results'].update(model_conditions_active_fight_no_enemy_4a4853d0=True,
            manager_description_queries=True,prepared_context_to_mod_exists=True,enemy=False,
            caller_4a486d88=False,candidate_producer_4a4884f0=False,
            integrated_into_fighter_preview=False,mutation_evidence=mutation_path)
        state['move_context_fight_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-context-fight')}
        state['checkpoint_digest_preservation']=dict(previous_runtime_checkpoint='move-context-prepare-185',
            previous_checkpoint_results=179,preserved_checkpoint_results=179,current_results=181)
    if state.get('fighter_gui_passes'):
        fighter_art='build/fighter-preview/sf2-fighter-preview.3dsx'
        passes=state['fighter_gui_passes']
        if set(passes)!={'old-depth0','old-depth100','new-depth0','new-depth100'}:
            raise RuntimeError('Incomplete fighter GUI profiles')
        for profile,digest in passes.items():
            path=destination/('fighter-'+profile+'.json')
            verify(path.relative_to(ROOT).as_posix(),digest)
            r=json.loads(path.read_text())
            if (r['status']!='pass' or not same_artifact(r['binary_sha256'],fighter_art) or
                not same_artifact(r['elf_sha256'],'build/fighter-preview/sf2-fighter-preview.elf') or
                not r['two_original_models'] or (r.get('short') and profile.endswith('depth100')) or
                not r.get('short') and (not r['original_attack_edges'] or
                not r['animation_end_return_to_stance'] or r['recreate_cycles']!=6)):
                raise RuntimeError('Fighter GUI evidence/binary mismatch')
            verify('tools/check-fighter-preview.py',r['verifier_sha256'])
            for name,entry in r['screenshots'].items():
                verify('docs/recovery/fighter-'+profile+'-'+name,entry['sha256'])
        state['fighter_preview_gui_status']='passed Old/New x depth 0/100 for matching binary; diagnostic poses only'
        state['model_scene_results']['fighter_preview_gui_validated']=True
        state['pose_loop_results']['fighter_preview_gui_validated']=True
    # Keep the older numeric report's scope explicit; the new string path is
    # its own report, and a complete actor/query runtime is still unfinished.
    state['limitations']=[s for s in state['limitations'] if not s.startswith(('C Perk covers XML/map plans','C Perk now includes fresh ASCII'))]
    new='C Perk now includes fresh ASCII string interpretation and intermediate default-6 decimal rounding with Aspect/numeric PlayerParameter'
    if 'perk_query_results' in state:new+=' plus current decoded PlayerAttribute/Variable snapshots and CurrentFight.isRaid'
    if 'perk_context_results' in state:new+='; Hit/RoundParameter getter snapshots, Round, StringInArray and two-step UniformFloatRandom are checked separately'
    if 'perk_persistent_results' in state:new+='; persistent ASCII tree retains missing variable values'
    if 'perk_handler_results' in state:
        new+='; remaining dispatcher names include Coord over named nodes/Position state, UTC-reseeded RandomAspect, Abs/Compare/Player/Style'
    else:new+='; Coord/RandomAspect and other remaining handlers remain'
    if 'perk_provider_results' in state:
        new+='; external dollar-provider routing/rebinding and actual default Perk no-op are checked with borrowed contexts'
    else:new+='; external dollar-variable lifecycle remains'
    if 'perk_trigger_results' in state:
        new+='; partial Trigger Events/Conditions with real predicate bodies/caller and raw-byte inversion checked'
        if 'perk_event_results' in state:
            new+='; all source Event types and EveryFrame nonzero Step checked with real namespace hash map, Hit raw bytes/NaN ranges and ModExpires Namespace bypass'
        if 'perk_condition_results' in state:
            new+='; all 630 source Condition records including 159 composed query records checked in shared live-field actor/Fight/Hit/Coord/Variable bindings; PerkStart account-miss load/insert and rehash checked, cached values survive account changes; unavailable account remains UNSUPPORTED; full actor/Fight/Account construction remains'
        else:new+='; remaining Conditions remain'
        if 'perk_modifier_results' in state:
            new+='; ModAttributes/ModFlag/ClearMods payload/apply/undo/registration and no-Fight expiration/timer checked over 441 source action records'
            if 'perk_expiration_results' in state:
                new+='; Fight-present expiration removes Namespace references, binds ModExpires/Namespace/ParentPerk, executes real indexed Trigger/Conditions/queued supported Actions and deferred retirement; shared parent Perk owner is mutable even after a failed Event; registration/Fight constructors and nonempty observers remain'
            else:new+='; Fight-present expiration/ModExpires remains'
            if 'perk_setmodframes_results' in state:
                new+='; SetModFrames payload/runtime checked over all 66 source records, independent repeated expressions, local/Namespace write order, elapsed reset, timer/nested delivery and PerkStart decrement/consumable usage projection'
            if 'perk_modvariable_results' in state:
                new+='; ModVariable payload/runtime checked over all 94 source records with real Value expressions, float prefix/RPN conversion, exact target map assignment/insertion and live Variable queries; expiration reevaluates Frames without Value undo; indexed states use stable spare-capacity vectors, original sweep iterator invalidation on vector reallocation is outside this bounded projection'
            if 'perk_setvariable_results' in state:
                new+='; SetVariable payload/runtime checked over all 121 source records with three independent parsed trees, MinValue/MaxValue presence flags, ordered Value/min/max float conversion and clamp, nonretained target assignment and real nested expiration delivery; empty enabled numeric fallbacks are parser-only'
            if 'perk_setcooldown_results' in state:
                new+='; SetCooldown payload/runtime checked over all 3 source records: independent parsed integer Frames and base interpreter, 18 exact MovesMaps buttons and miss insertion, reset then notification 12 with real Fight indicator listeners then signed max(Frames,1) installation, no retention/PerkStart and real nested expiration; other observer methods and full regeneration remain'
            if 'perk_changeimpulse_results' in state:
                new+='; ChangeImpulse payload/runtime checked over all 4 source records: exact MultiplierX/Y/Z pugixml float prefix parsing with original NaN payload grammar and ordered raw XYZ target assignment, independent base Frames, nonretained/no own expiration/notification/PerkStart, explicit 700c34 removal resets XYZ to 1 after Frames reevaluation, real nested expiration; later physical use is not activated'
            if 'perk_hiteffectscale_results' in state:
                new+='; ChangeHitEffectScale payload/runtime checked with directed records (zero source occurrences): exact Scale float parser, raw target+770 assignment, independent optional base Frames, no retention/own expiration/notification/PerkStart, explicit 700c34/497854 removal resets to 1 after Frames reevaluation and real nested expiration; later graphical hit effect use is not activated'
            if 'perk_additionaldamage_results' in state:
                new+='; ChangeAdditionalDamageValue payload/runtime checked over the single source Action and directed compositions: exact Value float parser, raw target+774 assignment before current owner.isPlayer check and unique source statistic vector append, retained local/name/Namespace registration, 700c34/497870 zero reset after Frames reevaluation, real timer/nested ModExpires and deferred retirement; statistic IDs survive removal, later damage consumption is not activated'
            if 'perk_disableinterval_results' in state:
                new+='; DisableInterval kind 6 checked over its source Action, directed compositions and all 563 original interval blocks: exact strings, Type priority including enum-zero miss, real stack enum-pointer ABI, live playback vector with captured end/separate erase index/skipped shifted entries/stale tail, live CurrentInterval Conditions and nested expiration; interval membership is supplied, pose-loop activation remains'
            if 'perk_sethit_results' in state:
                new+='; SetHit kind 9 checked over all 30 source Actions and directed compositions: exact Critical/Block/Shock/Disarm pugixml as_int(-1) (absent=-1, present empty=0), optional nonempty Damage interpreter, source (record+4) mutation in Critical/Shock/Disarm/Block/raw-Damage/Damage order with single eval and double float/RPN conversion, current owner raw isPlayer and Critical!=0 unique source statistic append, live Fight+1f4 Hit queries, real 4a40ed54 HitPreCrit/HitPostCrit/PostHit delivery and Fight.Namespace reflection, nonretained/no undo and nested ModExpires; unsafe non-numeric zero-fallback RPN Damage is parser-only, later HP/stun/disarm consumption remains'
            if 'perk_addmagiccharge_results' in state:
                new+='; AddMagicCharge kind 8 checked over its source Action (Value="0.05" from PERK_BOSS_HERMIT_MAGIC) and directed compositions: unconditional embedded Value interpreter (+0x44), independent optional base Frames (+0x18), single eval + strtof/RPN conversion, 4a496d3c target charge add/clamp (preserving -0 and NaN) and 4a496e1c parent-root normalize (ordered >=1 increment, signed >1 clamp to 1, unsigned >1 diagnostic), notification 12 {16, frac_or_1, -1, -1} gated by root ModelInfo+0x8d (isPlayer & 255) into real Fight listener 4a4076ac (+0x134 Magic indicator with 97..100 visual clamp and untouched rate), live MagicCharge/MagicBullet queries and Conditions, nonretained/no undo/no stats/no PerkStart and nested ModExpires; unsafe zero-fallback RPN Value is parser-only, later MagicCharged event/spell activation remains'
            if 'perk_addbullets_results' in state:
                new+='; AddBullets kind 7 checked with directed compositions (zero source Perk Actions): exact BulletType (+0xf4), unconditional embedded Value interpreter (+0x44), independent optional base Frames (+0x18), single eval + atoi/RPN conversion BEFORE BulletType check, exact MagicBullet -> 4a496dd0 (target+0x684 magic_spends on negative delta, target+0x6f0 wrap add, diagnostic at 4a496e08) + 4a496e1c (parent-root normalize, signed >1 clamp, diagnostic at 4a496e7c, root isPlayer notification 12 into real Fight listener 4a4076ac), all other BulletType values (including RaidChargeBullet/empty/unknown) are no-ops tolerating NULL target with zero raid mutations and zero event-18 notifications, live MagicBullet/MagicCharge queries and Bullets/MagicCharge Conditions, nonretained/no undo/no stats/no PerkStart and nested ModExpires; unsafe zero-fallback RPN Value is parser-only (even for non-MagicBullet)'
            if 'perk_modinvisibility_results' in state:
                new+='; ModInvisibility kind 15 checked over its 1 source Action (<ModInvisibility Name="Invisibility" /> from Lynx invisibility perk) and directed compositions: retained=1, optional base Frames (+0x18), no extra attributes, Fight-singleton-gated 4a6fb1b8(0)/700c34(1) -> 4a40b17c -> 4a4a8b0c first-match entry+4 write -> real CCSprite vtable 4a8b2af0 +0x90 (4a10335c -> 4a027954 / 4a042b30 batch dirty) in exact +0x138 -> +0x140 -> +0x13c order, NULL target safe no-op, no stats/no PerkStart, ClearMods/SetModFrames/ModExists/timer/no-Fight retention and nested ModExpires expire->reapply cycle; recursive child dirty (m_bHasChildren!=0) and PICA200 rendering remain'
            if 'perk_settactic_results' in state:
                new+='; SetTactic kind 16 checked over all 5 source Actions (Shogun_Aggressive, Shogun, Lynx_Invisible, 2x Lynx_Ranged) and directed compositions: retained=0, exact Name into both +0x1c and +0x44, optional base Frames (+0x18), real tacticSettings.xml template expansion 4a440fe4 and loader 4a42e3ac/4a43760c (13 real Tactic objects in 4a902b18..4a902b20), Fight-independent 4a6fb4d0 -> 4a49721c -> 4a443294 -> 4a42dcf4 linear first-match scan via 4a435898 (tactic+8) with 4a902b24 fallback and conditional strne write to Computer+0x6c (ModelObject+0x634) only when non-NULL, no stats/no PerkStart/no notify, explicit 700c34 case 0x10 removal reevaluates Frames without tactic undo or ModExpires, and nested ModExpires across all 16 supported Action kinds; AI decision-making consumption of Computer+0x6c remains'
            if 'perk_provoke_results' in state:
                new+='; Provoke kind 13 checked over all 20 source Actions (19x Slave + 1x SetFlagFakeAnimation from PERK_SHROUD_FALL) and directed compositions: retained=0, exact Trigger into +0x44, optional base Frames (+0x18), Fight-singleton-gated 4a7013e4 -> 4a6fb29c -> 4a6fbd40 -> 4a6f8fd4 -> 4a700298 ignoring Events and association enabled byte, preserving parent Perk+0xe8 owner, evaluating all matching Triggers over Perk+0xcc..+0xd0 against the single pre-scan local_names snapshot before synchronously executing passing Triggers with source=incoming=provoke.target, dynamic PerkState allocation for registered Fight+0x1dc actors (even at 0 actions) vs Phase-1-only skip for unregistered/NULL targets, explicit 700c34 case 0xd removal reevaluating Frames without Provoke/undo/ModExpires, and deep nested Provoke/ModExpires across all 17 supported Action kinds (C recursion depth bounded to 32)'
            if 'perk_lifesteal_results' in state:
                new+='; Lifesteal kind 14 checked with directed compositions (zero source Perk Actions in perks.xml): retained=0, exact DamagePart via pugixml as_float 4a2382dc(0.0f) into +0x44 (missing/empty=+0, original NaN grammar), independent optional base Frames (+0x18), Fight-singleton-gated 4a6fb13c -> 4a6d540c -> exact VFP binary32 (DamagePart * source+0x1a4) * (target->enemy+0x6ac / source->hit_player+0x6ac) -> 4a40ab44 -> 4a2a1734 (Fight+0x22c+0x140 fight_type==0 no-op) -> 4a497298/4a6d541c ObfuscatedFloat add/clamp (ordered <0 -> +0, else ordered >max_hp -> max_hp, preserving -0 and NaN) -> 4a6d54b8 ordered <=0.0f death check (NaN stays alive) writing ModelInfo+0x106=1 only when dead (strbne), live SetHit->Lifesteal, real 4a40ed54 PostHit delivery, live Health Conditions and PlayerParameter.Health queries, Provoke->Lifesteal (source=incoming=target), no stats/no PerkStart/no notify, explicit 700c34 case 0xe removal reevaluating Frames without health undo/ModExpires, and nested Provoke/ModExpires across all 18 supported Action kinds'
            if 'perk_modhealthchange_results' in state:
                new+='; ModHealthChange kind 12 checked with directed compositions (zero source Perk Actions in perks.xml): retained=1, exact PerFrameValue via pugixml as_float 4a2382dc(0.0f) into +0x44 (missing/empty=+0, original NaN grammar), independent optional base Frames (+0x18), 4a6ff11c case 0xc registers retained record without HP change (tolerating Player=Both on apply), 4a7010d8 timer tick (4a701160..4a70118c) calls 4a40ab44 when Fight!=NULL BEFORE checking Frames>0 or expiration (so Frames<=0 ticks permanently, expiring/pre-expired records tick HP before ModExpires, and captured-end stale tail double-ticks trailing ModHealthChange), fight_type==0 no-op, ObfuscatedFloat add/clamp and ordered <=0.0f ModelInfo+0x106=1 write (NaN alive), ClearMods/sweep removes without tick/undo, SetModFrames resets Frames/elapsed, live Health Conditions/PlayerParameter.Health, expire->reapply cycle, no stats/no PerkStart/no notify, and nested Provoke/ModExpires across all 19 supported Action kinds'
            if 'perk_applymodeffect_results' in state:
                new+='; ApplyModEffect kind 11 checked over all 57 source Actions (52x Me + 5x Enemy <ApplyModEffect Name="Icon" Type="Pulse"/>) and directed compositions: retained=0, exact Name (+0x1c/+0x44) and exact Type=="Pulse" (+0x50=1 else 0), independent optional base Frames (+0x18), 4a6fed54 empty Namespace scanning all exact-Name matches in state->active (empty Name exact, sees same-batch ClearMods-marked records before sweep) vs non-empty Namespace via 4a6fecc0->4a6fe8f8 inserting missing keys even when Fight==NULL with first-match-only lookup and no local fallback, Fight-singleton-gated 4a494d84->4a40b214->4a495b88 routing by matched->target raw isPlayer byte (ignoring ApplyModEffect Player/source/owner) to hud+0x140 (player) or +0x144 (enemy) -> +0x174 icon panel (NULL holders/panels safe no-op) -> 4a3f681c incrementing +0x160 (uint32 wrap) on every icon with +0x128==matched when effect_type==1, no stats/no PerkStart/no notify, explicit 700c34 case 0xb removal reevaluating Frames without undo/ModExpires, and nested Provoke/ModExpires across all 20 supported Action kinds; HUD pulse visual rendering remains'
            if 'perk_modicon_results' in state:
                new+='; ModIcon kind 1 checked over all 112 source Actions (with real parent Perk +0x3c/+0x48 icon strings) and directed compositions across all 21/21 Perk Action kinds: retained=1, exact Image (+0x44), Stack (+0x50), ShowExpiration (+0x5c via pugixml as_bool 4a23831c(0)), ExpirationVer (+0x60 via pugixml as_int 4a238160(0)), independent optional base Frames (+0x18), 4a6fd790(undo=0) calling real 4a6fd408 (PerkStart decrement + consumable player_result usage) BEFORE HUD dispatch, resolving icon_path into rec+0x18 (parent+0x48 default_icon when Image empty, else parent+0x3c + Image + ".png"), routing by target raw isPlayer byte through 4a494d50->4a40b1b4->4a401fa8->4a3f8048 up to the explicit Cocos2d PNG/font graphics boundary 4a3f7a20, real unchanged ARM 4a700c34 case 1 -> 4a700ef8 -> 4a6fd790(undo=1) skipping PerkStart and executing 4a401fc8->4a3f6888 first-match active(+0x140)=0/fading(+0x141)=1 removal before ModExpires, zero-interception Fight==0 and NULL HUD holder/panel paths, and live ModIcon->ApplyModEffect->SetModFrames->ClearMods->ModExpires/Provoke cycles'
                if 'perk_manager_results' in state:
                    new+='; PerkManager lifecycle, 13-bucket indexing over all 149 source perks (626 Triggers, 636 Events, 1227 bucket entries), forced caller, and real Fight ModExpires observers checked across 32 genuine ARM functions: constructor 4a701660 (193-bucket Namespace hash table) & destructor 4a6fd5fc, addActor/addPerk/indexPerkTriggers/getEventBucket(1..13)/removeActor/clearActors/resetActors/enableAllPerks, 4a700814 across all 13 codes + out-of-range + use_namespace + forced caller (param_5!=NULL skips Events, honors first-assoc enabled, updates parent Perk+0xe8 owner, synchronous 4a700298 with dynamic PerkState creation even at 0 actions, skips 4a700238 flush), Subject observer attach/dedup/detach/notify (4a2025c4/4a202508/4a202560) + 4a6fd0a8 -> real Fight listener 4a407634 (ARM EABI -0x114 this-adjustment) -> emitter+0x154 write -> 4a4863b8 -> 4a485d74 pool slot reuse (event 15), RoundStageStart emitter+0x210 stage read, 4a7011a0 update, 4a6fd048/4a6fcf84 end-frame cleanup (only when states exist), 4a4076a4->4a701208 disablePerks (empty perks tolerates unknown actor, active removal + ModExpires before disabling first matching assoc), 4a701338 resetAll (4a6fbef8 clears PerkStart cache 4a90d6e8 first, preserves enabled), 4a6fda74 active descriptions ({perk, name, tag}) and 4a6fc408 retired descriptions ({perk, name, name})'
                    if 'perk_rating_results' in state:
                        new+='; Perk Rating Evaluation checked across 35 genuine ARM functions (4a6d8638/4a6d9644/4a6da818/4a6b6a5c/4a6b7258/4a6d8cdc/4a6d7b04/4a6d70b8/4a6d66c4/4a6d41e0/4a6d4638/4a6d4704/4a6d4ba8/4a6dac3c/4a6dac34/4a6dad14/4a2176ac/4a6d4174/4a6b3c0c/4a6b3d00/4a6b0a50/4a6b0b48/4a284ef0/4a2774e4/4a6b4b58/4a6b0c54/4a6b5530/4a6b5368/4a6db218/4a6dae00): real internalSettings.xml RatingEvaluation/Aspect/AlignTargetAttributes/ModifiedAlignFormula/Magic loaders, all 23 real perks.xml RatingEvaluation definitions (41 Rating entries including TIME_BOMB missing Aspect -> strtof 0.0f) + specialized overrides, 0 ULP bit-exact on all non-powf paths (strtof, double-pow aspect curve, target_diff/k/shift, item/perk collection) and <=1 ULP (softfp)/<=2 ULP (hardfp/host) on single-precision powf/logf paths, Eclipse/Raid/mode align rules, CancellingItem on attacker for both Damage and Defense, defender clone preservation and integer-truncated deltas, Enemy loop reading defender_clone EnemyAttribute (missing -> -1e35f with diagnostic 4a6d41c8), Account enchantment & set-bonus checks, disabled tags (including empty-tag wipe), and MagicRechargeRate > 0 scaling; Cocos2d PerkIcon/PerkIconStack rendering (4a3f7a20/4a3f5e90/4a3f650c/4a3f77e8), full runtime destructors in C, complete Fight constructor and ModelObject remain'
                    else:
                        new+='; Cocos2d PerkIcon/PerkIconStack rendering (4a3f7a20/4a3f5e90/4a3f650c/4a3f77e8), Perk rating, full runtime destructors in C, complete Fight constructor and ModelObject remain'
                else:
                    new+='; Cocos2d PerkIcon/PerkIconStack rendering (4a3f7a20/4a3f5e90/4a3f650c/4a3f77e8), rating, full runtime destructors, manager/Fight constructors, forced caller and ModelObject remain'
            else:
                new+='; remaining Action kinds, rating, full runtime destructors and ModelObject remain'
        else:new+='; rating, modifiers, full runtime destructors and ModelObject remain'
    else:new+='; Trigger Events/Conditions, rating, modifiers, full runtime destructors and ModelObject remain'
    if 'fight_cooldown_results' in state:
        new+='; full Fight cooldown member 4a4076ac->4a419bb4->4a418080->4a1643c8 checked across all five buttons, signed duration branches, rate-before-target clamping, exact VCVT/wrapping abs(INT_MIN), Magic 97..100 threshold, raw NaN/Inf/negative-zero and unchanged input/current/canaries; genuine Subject ctor/attach/dedup/detach/notify/ARM EABI this-adjustment executes in oracle, C member consumes borrowed registrations; complete Fight/HUD constructors and other observer members remain'
    if 'fight_zoom_results' in state:
        new+='; full Fight ZoomEffect notification-17 member 4a40775c->4a458000->4a3f06c0 checked with genuine 4a4a9708/4a4a968c scale and endpoint-distance getter closure, low-byte locked gate, settings-width guard, nonfused binary32 distance, VFP NaN priority, upper-only ratio clamp, exact ordered writes and preserved borrowed input/canaries; source XML constructor runs in oracle, C receives borrowed parsed payload/live model fields and registrations; full constructors, camera update/rendering and generic C Subject registry remain'
    if 'fight_shake_results' in state:
        new+='; full Fight ShakeScreen notification-15 member 4a40773c->4a455bcc->4a3f0660 and nested scene channel-0 Subject delivery to real Fight pause listener 4a407664->4a3feb98->4a405f9c->4a40298c->4a3f9228 checked with exact signed int32-to-binary32, retained borrowed payload pointer, all six scene stores before notification, optional/aliased player then enemy pause bytes then Fight+0x286=0; all 16 source XML nodes execute original constructors/parsers, C accepts borrowed parsed fields and stable typed registrations; timer advance, pause-end, constructors, generic C Subject registry and camera rendering remain'
    if 'fight_pause_end_results' in state:
        new=new.replace('timer advance, pause-end, constructors', 'timer advance/end producer, constructors')
        new+='; complete scene channel-1 Fight pause-end member 4a407684 and real Subject/EABI delivery checked: player then enemy pause bytes=0, then Fight+0x286=1, repeated stores through shared bars and unchanged scene/effect state; existing ARM32 layouts reused; no scene timer advance/end producer, full constructors, generic C Subject registry or rendering'
    if 'scene_timer_results' in state:
        new+='; bounded scene timer phase 4a3f0938 to terminal camera boundary 4a3f0a2c now checked with zero pending visibility/blood flags and empty effect-end channel 2: pause/effect expiry before decrement, real Subject channels 1/2 and synchronous pause-end listeners, signed zoom counter with uint32 wrap, exact binary32/NaN and ordered stores; C uses borrowed views and ordered notification journal; full 4a3f0938, nonzero pending graphics, nonempty effect-end observers and camera/rendering remain without runtime PASS'
    if 'scene_visibility_results' in state:
        new+='; separate bounded pending visibility entry phase now checked before timer gate: all live pose/playback getters, uint32 frame wrap, non-short-circuit model scan, actual view and CCSprite arrow setVisible/dirty closure with arrow+0x112=0; stable spare list storage and borrowed current fields, no constructors, recursive children, full scene update or rendering PASS'
    if 'sprite_dirty_results' in state:
        new+='; a separate recursive-children entry phase now checks real RTTI/virtual methods for closed CCNode/CCSprite/Picture acyclic graphs: raw root flags, child value=1, depth-first repeated stores and first NULL termination; prior zero-children visibility and timer fixtures remain unchanged, custom classes/mutation/ownership, full scene update and rendering remain without PASS'
    if 'camera_follow_results' in state:
        new+='; complete standalone camera-follow helper 4a3f0730 and Verlet integrator 4a48c510 now checked with live target/camera history, raw damping/scene gates, exact binary32/NaN and ordered stores, strict correction>200 and displacement>50 limits; this does not execute caller camera phase, target advancement, zoom/shake/rendering or full 4a3f0938, prior fixtures and all 119 previous result digests are preserved'
    if 'camera_caller_results' in state:
        new+='; separately bounded camera caller 4a3f0a2c through complete follow, stopping BEFORE 4a3f0a8c, now checked from real scene entry with zero pending visibility/blood and inactive timers: target history XYZ, real view/renderer/model getters, nonfused midpoint and live model changes; all 121 prior result digests preserved; camera application, shake/zoom progression, rendering, constructors and full 4a3f0938 remain open'
    if 'scene_zoom_results' in state:
        new+='; a separate standalone zoom progression tail now checked from INTERNAL block entry 4a3f0b88, stopping before either original epilogue (4a3f09a8 or 4a3f0be4), with r4 as sole live-in and other general registers/SP/LR poisoned: signed fixed-point Time/2 conversion, signed half-time branch, raw binary32/NaN scale then wrapping elapsed stores; existing ZoomState layout and all 123 prior result digests preserved; preceding scene/timer/camera/shake blocks are not executed, full scene update, camera application, shake and rendering remain open'
    if 'model_scene_results' in state:
        new+='; multi-file ModelScene composition, pixel.png adapter lifecycle, cloth/ragdoll physics, COM, MacroNodes, and Capsule/Triangle silhouette visuals (31 genuine ARM boundaries: 4a49ecd0/4a493134/4a49238c/4a49ca24/4a4924c8/4a48e0dc/4a48e660/4a49c99c/4a49c6ac/4a49d344/4a49c81c/4a49d5dc/4a49f374/4a49f8e8/4a49f410/4a48c510/4a49f6b0/4a49f578/4a48aaf8/4a49c714/4a49d624/4a48b04c/4a21ba30/4a21b9a0/4a21b9f4/4a21bdc4/4a4a8ee4/4a49f134/4a49d350/4a032ddc/4a032db4) now checked across Shadow (skeleton+body+head), Kenji (skeleton+body_kenji+head_kenji), shadow_body_only, and skeleton_only with real StanceIdle frames, 0 ULP on ARM11 softfp/hardfp and inside sf2-fighter-preview.elf; all 125 prior result digests preserved; standalone 3DS PICA200 fighter preview .3dsx built (not yet GUI-validated in Azahar); full ModelObject (4a49b8d8/4a497d80/4a49a410), pose-loop event dispatch, two fighters and combat remain open'
    if 'pose_loop_results' in state:
        new+='; integrated pose+event loop (14 genuine ARM boundaries: 4a44f800/4a44f1cc/4a44e874/4a44dfa4/4a44f5a0/4a44e40c/4a46a290/4a44e17c/4a49c61c/4a44eff8/4a452640/4a202560/4a202330/4a49446c) now checked across 6 real Shadow/Kenji Move scenarios (UpperCut/FrontKick/LowKick/StanceIdle: 538 f800 ticks, 24 f1cc ticks, 36046 pose node checks, 188 attacking edge bindings, channels 1-4 synchronous observers with +0x52/+0x53 gate and re-arming), 0 ULP on ARM11 softfp/hardfp and inside two-fighter sf2-fighter-preview.elf; all 128 prior result digests preserved; Azahar GUI run of sf2-fighter-preview.3dsx, full ModelObject ctor/dtor, input->move state machine, hit detection/damage and enemy AI remain open'
    if 'move-context-manager-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/move-context-fight-187/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=181:raise RuntimeError('Prior 187 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior move-context-fight-187 result digest changed: {name}')
        mr=json.loads((destination/'move-context-manager-validation.json').read_text())
        mh=json.loads((destination/'move-context-manager-hardfp-validation.json').read_text())
        expected_stats={'animation_matches':1988,'animation_true':1892,'caller_runs':216,'capacity_refusals':60,
            'duplicate_preparations':144,'empty_runs':54,'late_refusals':144,'mod_matches':7452,
            'mod_true':3726,'preparations':558,'structural_refusals':36}
        boundaries=dict(fr['original_arm_boundaries'],manager_prepare='0x4a486d88',
            context_resize='0x4a486b88',embedded_context='0x4a495f80')
        for r,hard,art in ((mr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (mh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['arm_boundaries_verified']!=43 or r['original_arm_boundaries']!=boundaries or
                len(r['original_arm_hit_counts'])!=43 or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!=dict(model=140,prepared=336,owned_model=504,manager=20,context=124,storage=24) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                r['animation_specs']!=580 or r['mod_specs']!=18 or len(r['coverage'])!=14 or len(r['limitations'])!=3):
                raise RuntimeError('Incomplete model-owned context caller evidence')
        if (mr['result_sha256']!=mh['result_sha256'] or mr['coverage']!=mh['coverage'] or
            mr['result_sha256']!='5ec8042be38bda7d9e59ef99c066e5d053db1b438a068eabd4aa356e8a4a7d4f'):
            raise RuntimeError('Model-owned context caller ABI/digest mismatch')
        mutation_path='docs/recovery/move-context-manager-mutation.json'
        mutation=json.loads((ROOT/mutation_path).read_text())
        if (mutation['status']!='pass' or not mutation['detected'] or not mutation['restored_cmp'] or
            mutation['diagnostic']!='model-owned context vector' or
            mutation['restored_sha256']!=sha256((ROOT/'engine/src/move_context_manager.c').read_bytes())):
            raise RuntimeError('Context caller mutation/restoration mismatch')
        verify(mutation_path,sha256((ROOT/mutation_path).read_bytes()))
        state['move_context_manager_results']={k:mr[k] for k in
            ('statistics','arm_boundaries_verified','result_sha256','portable_arm32_layouts','coverage','animation_specs','mod_specs')}
        state['move_context_manager_results'].update(caller_4a486d88_no_enemy=True,embedded_model_contexts=True,
            bounded_caller_vector=True,prepared_context_to_mod_exists=True,prepared_context_to_animation_matcher=True,
            enemy=False,candidate_producer_4a4884f0=False,integrated_into_fighter_preview=False,mutation_evidence=mutation_path)
        state['move_context_manager_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-context-manager')}
        state['checkpoint_digest_preservation']=dict(previous_runtime_checkpoint='move-context-fight-187',
            previous_checkpoint_results=181,preserved_checkpoint_results=181,current_results=183)
    if 'move-candidate-producer-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/move-context-manager-189/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=183:raise RuntimeError('Prior 189 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior move-context-manager-189 result digest changed: {name}')
        pr=json.loads((destination/'move-candidate-producer-validation.json').read_text())
        ph=json.loads((destination/'move-candidate-producer-hardfp-validation.json').read_text())
        expected_stats={'arm_static_guard_stops':1,'candidates_total':108,'capacity_refusals':2,
            'chained_key_observations':3,'condition_evals':75,'enemy_refusals':2,
            'hit_type_observations':23,'missing_part_refusals':2,'producer_calls':44,
            'structural_refusals':4,'unsupported_condition_refusals':6}
        for r,hard,art in ((pr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (ph,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['arm_boundaries_verified']!=64 or len(r['original_arm_boundaries'])!=64 or
                len(r['original_arm_hit_counts'])!=64 or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!=dict(event_spec=40,move=32,model=24,event=36,candidate=24,candidate_buffer=12,stats=32) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                r['corpus_moves_tested']!=35 or r['fixture_moves_tested']!=19 or
                len(r['coverage'])!=16 or len(r['limitations'])!=3):
                raise RuntimeError('Incomplete move candidate producer evidence')
        if (pr['result_sha256']!=ph['result_sha256'] or pr['coverage']!=ph['coverage'] or
            pr['result_sha256']!='9dd21c769ba89ec966042923c6bcf4c11a33c4e58fb43ad21f0a564a0bf736f3'):
            raise RuntimeError('Move candidate producer ABI/digest mismatch')
        mutation_path='docs/recovery/move-candidate-producer-mutation.json'
        mutation=json.loads((ROOT/mutation_path).read_text())
        if (mutation['status']!='pass' or not mutation['detected'] or not mutation['restored_cmp'] or
            mutation['diagnostic']!='ctx+0xa8 keys_check mismatch' or
            mutation['restored_sha256']!=sha256((ROOT/'engine/src/move_candidate_producer.c').read_bytes())):
            raise RuntimeError('Move candidate producer mutation/restoration mismatch')
        verify(mutation_path,sha256((ROOT/mutation_path).read_bytes()))
        state['move_candidate_producer_results']={k:pr[k] for k in
            ('statistics','arm_boundaries_verified','result_sha256','portable_arm32_layouts','coverage','corpus_moves_tested','fixture_moves_tested')}
        state['move_candidate_producer_results'].update(producer_4a4884f0_no_enemy=True,model_owned_contexts=True,
            dedup_before_matcher=True,player_filter_1_to_5=True,event_match_before_move_names=True,
            chained_keypressed_unconditional_restore=True,hit_type_temp_and_clear=True,
            enemy=False,outer_caller_4a489afc=False,actions_branch_4a488a00=False,
            integrated_into_fighter_preview=False,mutation_evidence=mutation_path)
        state['move_candidate_producer_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-candidate-producer')}
        state['checkpoint_digest_preservation']=dict(previous_runtime_checkpoint='move-context-manager-189',
            previous_checkpoint_results=183,preserved_checkpoint_results=183,current_results=185)
    if 'move-action-producer-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/move-candidate-producer-191/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=185:raise RuntimeError('Prior 191 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior move-candidate-producer-191 result digest changed: {name}')
        ar=json.loads((destination/'move-action-producer-validation.json').read_text())
        ah=json.loads((destination/'move-action-producer-hardfp-validation.json').read_text())
        expected_stats={'arm_static_guard_stops': 1, 'capacity_refusals': 4, 'chained_observations': 8, 'condition_evals': 170, 'enemy_refusals': 4, 'hit_observations': 48, 'missing_part_refusals': 2, 'producer_calls': 60, 'queued_total': 125, 'structural_refusals': 4, 'unsupported_refusals': 12}
        boundaries={'manager_prepare': '0x4a486d88', 'embedded_context': '0x4a495f80', 'prepare': '0x4a4853d0', 'trigger_ctor': '0x4a481004', 'producer': '0x4a488a00', 'trigger_conditions': '0x4a480d7c', 'queue_push': '0x4a485ab8', 'event_matcher': '0x4a488368', 'parent': '0x4a495f64', 'player_model': '0x4a496700', 'animation_matcher': '0x4a487fcc', 'hit_matcher': '0x4a48449c', 'interval_matcher': '0x4a4843ac', 'mod_matcher': '0x4a484604', 'operator_model': '0x4a45d404', 'player_get': '0x4a458b7c', 'player_restore': '0x4a458b84', 'player_set': '0x4a458a38', 'hit_type': '0x4a03fc48'}
        for r,hard,art in ((ar,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (ah,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['arm_boundaries_verified']!=19 or r['original_arm_boundaries']!=boundaries or
                len(r['original_arm_hit_counts'])!=19 or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!=dict(trigger=20,queue_item=8,queue=12,stats=28) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                r['original_arm_code_sha256']!='ce96ff0c037c1407d28c5368c9ceecb8d1aa682d4d60f43905650810fe9ef853' or
                r['corpus_triggers']!=18 or r['fixture_triggers']!=13 or
                len(r['source_trigger_inventory'])!=18 or
                r['excluded_whole_triggers']!=['CriticalEffect','HitEffect','KaliShroud','DeleteChild'] or
                len(r['coverage'])!=22 or len(r['limitations'])!=4):
                raise RuntimeError('Incomplete Actions queue producer evidence')
        if (ar['result_sha256']!=ah['result_sha256'] or ar['coverage']!=ah['coverage'] or
            ar['result_sha256']!='d96aa2a5724e0f8b555f3018b98c594670b085a5472fd55b9c0f98f8a3bf504b'):
            raise RuntimeError('Actions queue producer ABI/digest mismatch')
        mutation_path='docs/recovery/move-action-producer-mutation.json'
        mutation=json.loads((ROOT/mutation_path).read_text())
        if (mutation['status']!='pass' or not mutation['detected'] or not mutation['restored_cmp'] or
            mutation['diagnostic']!='Actions temporary Hit Type mismatch' or
            mutation['restored_sha256']!=sha256((ROOT/'engine/src/move_action_producer.c').read_bytes())):
            raise RuntimeError('Actions queue producer mutation/restoration mismatch')
        verify(mutation_path,sha256((ROOT/mutation_path).read_bytes()))
        state['move_action_producer_results']={k:ar[k] for k in
            ('statistics','arm_boundaries_verified','result_sha256','portable_arm32_layouts','coverage','corpus_triggers','fixture_triggers','excluded_whole_triggers')}
        state['move_action_producer_results'].update(producer_4a488a00_no_enemy=True,model_owned_contexts=True,
            trigger_conditions_4a480d7c=True,queue_4a485ab8=True,duplicates_preserved=True,
            block_reads_source=True,move_context_fields_retained=True,
            locks_and_bucket_registration=False,action_payload_execution=False,
            outer_caller_4a489afc=False,move_manager_update_4a489fa0=False,
            integrated_into_fighter_preview=False,mutation_evidence=mutation_path)
        state['move_action_producer_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-action-producer')}
        state['checkpoint_digest_preservation']=dict(previous_runtime_checkpoint='move-candidate-producer-191',
            previous_checkpoint_results=185,preserved_checkpoint_results=185,current_results=187)
        state.update(runtime_checkpoint='move-action-producer-193',previous_runtime_checkpoint='move-candidate-producer-191',
            current_result_digest_count=187,checkpoint_light_steps=['move-action-producer'],light_steps_since_checkpoint=[])
        state['next_action']='Prove no-enemy outer caller 0x4a489afc with genuine bucket getters 0x4a495c5c/0x4a495d7c, event then model order, per-event/model +0x228/+0x22c reset and BOTH existing Move candidate and Actions queue branches over owned contexts from 0x4a486d88. Preserve Move dedup vs Actions duplicates and source-Block semantics. Then prove complete MoveManager update 0x4a489fa0, queued Trigger delivery 0x4a497304 over *(Trigger+4)+0x28, calling each actual Action vtable+8 in source order. Upstream registration/Locks, Enemy, point/Distance/Direction/Event Conditions, full ModelObject and fighter input-to-Move/combat remain open.'
    if 'move-event-dispatch-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/move-action-producer-193/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=187:raise RuntimeError('Prior 193 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior move-action-producer-193 result digest changed: {name}')
        dr=json.loads((destination/'move-event-dispatch-validation.json').read_text())
        dh=json.loads((destination/'move-event-dispatch-hardfp-validation.json').read_text())
        expected_stats={'arm_static_guard_stops': 1, 'candidates_total': 405, 'capacity_refusals': 4, 'cross_branch_dollar_move_hits': 40, 'dispatch_calls': 56, 'enemy_refusals': 2, 'events_total': 168, 'missing_part_refusals': 2, 'model_visits': 420, 'queued_final_total': 285, 'structural_refusals': 2, 'unsupported_refusals': 2}
        boundaries={'outer_dispatch': '0x4a489afc', 'candidates_fill_insert': '0x4a489058', 'move_bucket_getter': '0x4a495c5c', 'trigger_bucket_getter': '0x4a495d7c', 'manager_prepare': '0x4a486d88', 'embedded_context': '0x4a495f80', 'prepare': '0x4a4853d0', 'move_producer': '0x4a4884f0', 'candidate_push': '0x4a485f74', 'move_names_getter': '0x4a46b32c', 'move_names_copy': '0x4a410f08', 'move_conditions': '0x4a46a62c', 'action_producer': '0x4a488a00', 'trigger_ctor': '0x4a481004', 'trigger_conditions': '0x4a480d7c', 'queue_push': '0x4a485ab8', 'event_matcher': '0x4a488368', 'anim_matcher': '0x4a487fcc', 'hit_matcher': '0x4a48449c', 'interval_matcher': '0x4a4843ac', 'mod_expires_matcher': '0x4a484604', 'parent_getter': '0x4a495f64', 'player_model': '0x4a496700', 'operator_model': '0x4a45d404', 'hit_type_assign': '0x4a03fc48'}
        for r,hard,art in ((dr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (dh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['arm_boundaries_verified']!=25 or r['original_arm_boundaries']!=boundaries or
                len(r['original_arm_hit_counts'])!=25 or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!=dict(move_bucket=8,trigger_bucket=8,dispatch_model=220,candidate_table=12,stats=84) or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                r['original_arm_code_sha256']!='f07e738cda366b8a69233720f7a53210d6143d9711e8d7d30edff6035ca30cae' or
                r['corpus_moves']!=18 or r['fixture_moves']!=14 or
                r['corpus_triggers']!=18 or r['fixture_triggers']!=13 or
                len(r['source_move_inventory'])!=18 or len(r['source_trigger_inventory'])!=18 or
                r['excluded_whole_triggers']!=['CriticalEffect','HitEffect','KaliShroud','DeleteChild'] or
                len(r['coverage'])!=25 or len(r['limitations'])!=4):
                raise RuntimeError('Incomplete outer event dispatch evidence')
        if (dr['result_sha256']!=dh['result_sha256'] or dr['coverage']!=dh['coverage'] or
            dr['result_sha256']!='df6768a4407c99d9a625a01294a0a0e6b8196c49b1474c268f1b74bdf2b76917'):
            raise RuntimeError('Outer event dispatch ABI/digest mismatch')
        mutation_path='docs/recovery/move-event-dispatch-mutation.json'
        mutation=json.loads((ROOT/mutation_path).read_text())
        if (mutation['status']!='pass' or not mutation['detected'] or not mutation['restored_cmp'] or
            mutation['diagnostic']!='action queue mismatch in cross_and_dedup' or
            mutation['restored_sha256']!=sha256((ROOT/'engine/src/move_event_dispatch.c').read_bytes())):
            raise RuntimeError('Outer event dispatch mutation/restoration mismatch')
        verify(mutation_path,sha256((ROOT/mutation_path).read_bytes()))
        state['move_event_dispatch_results']={k:dr[k] for k in
            ('statistics','arm_boundaries_verified','result_sha256','portable_arm32_layouts','coverage','corpus_moves','fixture_moves','corpus_triggers','fixture_triggers','excluded_whole_triggers')}
        state['move_event_dispatch_results'].update(outer_caller_4a489afc_no_enemy=True,
            bucket_getters_4a495c5c_4a495d7c=True,switch_miss_returns_base_bucket=True,
            shared_context_move_to_actions=True,move_dedup_and_trigger_duplicates=True,
            locks_and_bucket_registration=False,action_payload_execution=False,
            move_manager_update_4a489fa0=False,enemy=False,
            integrated_into_fighter_preview=False,mutation_evidence=mutation_path)
        state['move_event_dispatch_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-event-dispatch')}
        state['checkpoint_digest_preservation']=dict(previous_runtime_checkpoint='move-action-producer-193',
            previous_checkpoint_results=187,preserved_checkpoint_results=187,current_results=189)
        state.update(runtime_checkpoint='move-event-dispatch-195',previous_runtime_checkpoint='move-action-producer-193',
            current_result_digest_count=189,checkpoint_light_steps=['move-event-dispatch'],light_steps_since_checkpoint=[])
        state['next_action']='Prove complete no-enemy MoveManager update 0x4a489fa0 -> 0x4a489d18: context preparation 0x4a486d88, outer dispatch 0x4a489afc, post-dispatch animation/event notifications, inner/outer Move selector 0x4a4872c0/0x4a487ac0 and queued Trigger delivery 0x4a497304(model, *(trigger+4)+0x28) calling each actual Action vtable+8 in source order. Upstream registration/Locks, Enemy, point/Distance/Direction/Event Conditions, full ModelObject and fighter input-to-Move/combat remain open.'
    if 'move-manager-update-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/move-event-dispatch-195/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=189:raise RuntimeError('Prior 195 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior move-event-dispatch-195 result digest changed: {name}')
        ur=json.loads((destination/'move-manager-update-validation.json').read_text())
        uh=json.loads((destination/'move-manager-update-hardfp-validation.json').read_text())
        expected_stats={'applied_inner': 31, 'applied_physical': 138, 'applied_transition': 998, 'candidates': 6435, 'corpus_event_groups_run': 156, 'draws': 1167, 'empty_updates': 5, 'event_action_notifications': 378, 'events_dispatched': 1707, 'events_kept_from_delivery': 285, 'events_lost': 20, 'events_overwritten': 182, 'original_refused_bodies': 2, 'pending_rotations': 144, 'refusals': 24, 'sequences': 38, 'ties': 326, 'tracker_folds': 30, 'trigger_notifications': 6573, 'triggers_delivered': 3467, 'updates': 380}
        boundaries={'outer_dispatch': '0x4a489afc', 'candidates_fill_insert': '0x4a489058', 'move_bucket_getter': '0x4a495c5c', 'trigger_bucket_getter': '0x4a495d7c', 'manager_prepare': '0x4a486d88', 'embedded_context': '0x4a495f80', 'prepare': '0x4a4853d0', 'move_producer': '0x4a4884f0', 'candidate_push': '0x4a485f74', 'move_names_getter': '0x4a46b32c', 'move_names_copy': '0x4a410f08', 'move_conditions': '0x4a46a62c', 'action_producer': '0x4a488a00', 'trigger_ctor': '0x4a481004', 'trigger_conditions': '0x4a480d7c', 'queue_push': '0x4a485ab8', 'event_matcher': '0x4a488368', 'anim_matcher': '0x4a487fcc', 'hit_matcher': '0x4a48449c', 'interval_matcher': '0x4a4843ac', 'mod_expires_matcher': '0x4a484604', 'parent_getter': '0x4a495f64', 'player_model': '0x4a496700', 'operator_model': '0x4a45d404', 'hit_type_assign': '0x4a03fc48', 'manager_ctor': '0x4a485ec4', 'update': '0x4a489fa0', 'update_body': '0x4a489d18', 'event_post': '0x4a4863b8', 'pool_get': '0x4a485d74', 'event_ctor': '0x4a44c0a8', 'animation_getter': '0x4a495ae8', 'event_actions': '0x4a44f244', 'action_event_match': '0x4a452668', 'observer_ctor': '0x4a2024c4', 'observer_register': '0x4a2025c4', 'observer_notify': '0x4a202560', 'observer_invoke': '0x4a202330', 'model_action_listener': '0x4a49446c', 'trigger_delivery': '0x4a497304', 'action_factory': '0x4a4582ac', 'delete_apply': '0x4a4964bc', 'effect_apply': '0x4a496658', 'stop_effect_apply': '0x4a496684', 'stop_follow_effect_apply': '0x4a4966b0', 'try_on_end_apply': '0x4a4966dc', 'shake_screen_apply': '0x4a4966e8', 'zoom_effect_apply': '0x4a4966f4', 'action_link': '0x4a4526a8', 'tracker_fold': '0x4a49fd08', 'current_move_getter': '0x4a44efd8', 'debug_flags': '0x4a6b0eac', 'outer_selector': '0x4a487ac0', 'random_scaled': '0x4a20ef80', 'inner_selector': '0x4a4872c0', 'exclusion': '0x4a46ccc4', 'inner_choose': '0x4a485b80', 'brain_choose': '0x4a442298', 'transition_select': '0x4a483b00', 'deferred_setter': '0x4a494ab8', 'node_shift': '0x4a44f3e0', 'physical_setter': '0x4a494b54', 'pending_assign': '0x4a484ef0'}
        for r,hard,art in ((ur,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (uh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['original_arm_boundaries']!=boundaries or r['arm_boundaries_verified']!=63 or
                set(r['original_arm_hit_counts'])!=set(boundaries) or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!={'UAction': 24, 'UMove': 60, 'UTrigger': 28, 'TrackerRec': 28, 'TrackerList': 16, 'UModel': 284, 'Slot': 40, 'Scratch': 28, 'UManager': 116, 'Payload': 28, 'Result': 84, 'Stats2': 116, 'Choice': 16} or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                r['original_arm_code_sha256']!='2354cb7d020c5fb5d2f0f22f0313356660d0a9f0121dfaa6009f3966d69da4f8' or
                r['coverage']!=['channel:14', 'channel:15', 'channel:17', 'channel:5', 'channel:7', 'channel:8', 'channel:9', 'delete_target:False', 'delete_target:True', 'event:0', 'event:1', 'event:10', 'event:12', 'event:13', 'event:14', 'event:15', 'event:2', 'event:3', 'event:4', 'event:6', 'event:7', 'event:9', 'inner_kept:False', 'inner_kept:True', 'reentrant:14:13', 'reentrant:15:9', 'reentrant:17:10', 'reentrant:17:12', 'reentrant:5:14', 'reentrant:5:drop_child', 'reentrant:7:13', 'reentrant:8:3', 'reentrant:9:12', 'refusal:chained_tactics', 'refusal:enemy', 'refusal:event_action_sound', 'refusal:foreign_dispatch_model', 'refusal:null_scratch', 'refusal:null_state', 'refusal:pending_larger_than_events', 'refusal:scratch_models', 'refusal:trigger_sound'] or
                r['candidate_corpus_moves']!=22 or r['candidate_fixture_moves']!=9 or
                r['current_corpus_moves']!=152 or r['current_moves_excluded_create_player']!=18 or
                r['event_groups_not_run'] or r['corpus_triggers']!=['Rule_Earthquake_screen_shake', 'DeleteTitansHand', 'DeleteTitansShield', 'SoulExtractEffect'] or
                r['fixture_triggers']!=7 or len(r['excluded_whole_triggers'])!=18 or
                r['genuine_actions']!=905 or r['genuine_action_tags']!={'Delete': 97, 'Effect': 152, 'RandomSound': 42, 'ShakeScreen': 10, 'Sound': 507, 'StopEffect': 17, 'StopFollowEffect': 19, 'StopSound': 1, 'TryOnEnd': 57, 'ZoomEffect': 3} or
                r['source_current_move_inventory']!='62ef17d1c45fe342217d6a254e8ce9a74ca7ccbd4c9c7f6b60dd1a6e04a1de5c' or
                r['newborn_phase'] or r['enemy'] or r['locks_and_bucket_registration'] or
                r['integrated_into_fighter_preview'] or len(r['limitations'])!=5):
                raise RuntimeError('Incomplete MoveManager update evidence')
        if (ur['result_sha256']!=uh['result_sha256'] or
            ur['result_sha256']!='9f07ccb0508cf0801aa973110fdd6f03fddd7ae8f3b3e94c98ec7ff942e79d99'):
            raise RuntimeError('MoveManager update ABI/digest mismatch')
        mutation_path='docs/recovery/move-manager-update-mutation.json'
        mutation=json.loads((ROOT/mutation_path).read_text())
        if (mutation['status']!='pass' or not mutation['detected'] or not mutation['restored_cmp'] or
            mutation['diagnostic']!='s0/u2/native: events : [] != [0]' or mutation['mutated_sha256']==mutation['restored_sha256'] or
            mutation['restored_sha256']!=sha256((ROOT/'engine/src/move_manager_update.c').read_bytes())):
            raise RuntimeError('MoveManager update mutation/restoration mismatch')
        verify(mutation_path,sha256((ROOT/mutation_path).read_bytes()))
        state['move_manager_update_results']={k:ur[k] for k in
            ('statistics','arm_boundaries_verified','result_sha256','portable_arm32_layouts','coverage',
             'candidate_corpus_moves','candidate_fixture_moves','current_corpus_moves','current_moves_excluded_create_player',
             'corpus_triggers','fixture_triggers','excluded_whole_triggers','genuine_actions','genuine_action_tags',
             'delivered_triggers','selected_moves','limitations')}
        state['move_manager_update_results'].update(update_4a489fa0_no_enemy=True,event_post_4a4863b8=True,
            event_actions_4a44f244=True,trigger_delivery_4a497304=True,selection_4a487ac0_connected=True,
            action_payloads_supported=['Delete','Effect','StopEffect','StopFollowEffect','TryOnEnd','ShakeScreen','ZoomEffect'],
            action_payloads_refused=['AddBullets','CreatePlayer','HitEffect','RandomSound','SetCooldown','Sound','StopSound'],
            final_listeners_are_fixtures=True,newborn_phase=False,enemy=False,locks_and_bucket_registration=False,
            integrated_into_fighter_preview=False,mutation_evidence=mutation_path)
        state['move_manager_update_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-manager-update')}
        state['checkpoint_digest_preservation']=dict(previous_runtime_checkpoint='move-event-dispatch-195',
            previous_checkpoint_results=189,preserved_checkpoint_results=189,current_results=191)
        state.update(runtime_checkpoint='move-manager-update-197',previous_runtime_checkpoint='move-event-dispatch-195',
            current_result_digest_count=191,checkpoint_light_steps=['move-manager-update'],light_steps_since_checkpoint=[])
        state['next_action']='Port model registration 0x4a485848 -> 0x4a49505c (Locks, Move/Trigger bucket construction, observer registration) so that the verified no-enemy update 0x4a489fa0 runs on buckets built from the whole corpus instead of pre-indexed fixtures. Then the Sound/RandomSound/StopSound/HitEffect Action bodies of the selected stance/walk/kick Moves, loading of the selected pending Move inside ModelObject update 0x4a49b21c, Enemy preparation and the newborn phase (CreatePlayer 0x4a49a410 -> 0x4a4869f8). Point/Distance/Direction/Event Conditions, fighter input-to-Move and combat remain open.'
    if 'move-registration-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/move-manager-update-197/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=191:raise RuntimeError('Prior 197 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior move-manager-update-197 result digest changed: {name}')
        rr=json.loads((destination/'move-registration-validation.json').read_text())
        rh=json.loads((destination/'move-registration-hardfp-validation.json').read_text())
        expected_stats={'candidates': 200, 'corpus_locks_item': 2010, 'corpus_locks_operator': 240, 'corpus_locks_perk': 43, 'corpus_locks_screen': 219, 'direct_posts': 449, 'events': 689, 'exclusions_outside_the_sets': 4088, 'fight_rebinds': 63, 'fixture_edits': 8, 'lock_predicates': 665151, 'move_bucket_entries': 124976, 'moves_excluded': 29, 'moves_selected': 48763, 'node_diagnostics': 5181, 'notifications': 109, 'observed_events': 371, 'refusals': 40, 'refused_updates': 48, 'registrations': 224, 'reloads': 447, 'repeated_registrations': 196, 'screen_names': 10, 'selected_moves': 32, 'trigger_bucket_entries': 15864, 'triggers_delivered': 28, 'triggers_selected': 4153, 'updates': 314, 'worlds': 56}
        boundaries={'corpus_loader': '0x4a44a248', 'document_loader': '0x4a47f418', 'moves_loader': '0x4a47e258', 'triggers_loader': '0x4a47cb98', 'move_ctor': '0x4a46dd94', 'trigger_ctor': '0x4a481004', 'keys_exclusions': '0x4a44a010', 'lock_item_ctor': '0x4a45bacc', 'lock_screen_ctor': '0x4a4642b8', 'lock_screen_enum': '0x4a4640b8', 'lock_perk_ctor': '0x4a462adc', 'reload': '0x4a49ac08', 'select_moves': '0x4a44b4d4', 'select_triggers': '0x4a44acec', 'move_locks': '0x4a46a5c4', 'trigger_locks': '0x4a4801b0', 'exclusion_names': '0x4a46bda8', 'lock_item': '0x4a45b974', 'lock_screen': '0x4a463fb8', 'lock_perk': '0x4a462968', 'lock_operator': '0x4a45cfb4', 'clear_move_buckets': '0x4a495be8', 'build_move_buckets': '0x4a49a8c4', 'build_trigger_buckets': '0x4a49a5e8', 'resolve_nodes': '0x4a4948f8', 'align_scene': '0x4a494890', 'node_index': '0x4a49c5b4', 'node_mirror': '0x4a49d868', 'mirror_pairs': '0x4a49d344', 'fight_rebind': '0x4a408db0', 'register_model': '0x4a485848', 'observer_add': '0x4a2025c4', 'points_all': '0x4a49505c', 'points_pair': '0x4a494f10', 'points_move': '0x4a46afb0', 'points_trigger': '0x4a4802d4', 'observer_notify': '0x4a202560', 'listen_interval_start': '0x4a486740', 'listen_interval_end': '0x4a4862d0', 'listen_animation_start': '0x4a486910', 'listen_animation_end': '0x4a486658', 'listen_every_frame': '0x4a486828', 'listen_key_pressed': '0x4a4860cc', 'listen_key_released': '0x4a486570'}
        for r,hard,art in ((rr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (rh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['original_arm_boundaries']!=boundaries or r['arm_boundaries_verified']!=44 or
                set(r['original_arm_hit_counts'])!=set(boundaries) or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!={'Lock': 40, 'LockItem': 24, 'LockCtx': 28, 'AlignNodes': 48, 'NodeScene': 16, 'NodeScenes': 12, 'RegMove': 20, 'RegTrigger': 12, 'Vec': 12, 'MoveSet': 352, 'SetStats': 24, 'MgrModels': 16} or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                r['original_arm_code_sha256']!='25ae271b61a5ac7a276ec21225cb0fbffbb7133ef4b4d0f94745c7aa086d18e8' or
                r['coverage']!=['base_bucket_twice', 'channel:0', 'channel:1', 'channel:10', 'channel:11', 'channel:2', 'channel:3', 'channel:4', 'enemy:False', 'enemy:True', 'event:10:ok', 'event:10:refused', 'event:11:ok', 'event:12:ok', 'event:12:refused', 'event:13:refused', 'event:14:ok', 'event:14:refused', 'event:15:ok', 'event:15:refused', 'event:1:ok', 'event:1:refused', 'event:2:ok', 'event:2:refused', 'event:3:ok', 'event:3:refused', 'event:6:refused', 'event:9:ok', 'event:9:refused', 'flagged_bucket', 'node:aligned_to_self', 'node:pivot_node_missing', 'node:position_scene_missing', 'parent:False', 'parent:True', 'refusal:base_bucket_full', 'refusal:deep_lock', 'refusal:event_bucket_full', 'refusal:move_list_full', 'refusal:newborn_channel', 'refusal:null_context', 'refusal:null_move', 'refusal:null_scenes', 'refusal:null_self_scene', 'refusal:pivot_without_scene', 'refusal:trigger_bucket_full', 'refusal:trigger_list_full', 'refusal:unknown_lock', 'refused_predicate:Distance', 'refused_predicate:Event', 'refused_predicate:short_circuit', 'stale_mod_expires_bucket', 'trigger_buckets_appended'] or
                r['corpus_moves']!=903 or r['corpus_triggers']!=22 or r['corpus_animation_files']!=526 or
                not r['every_corpus_move_selected'] or not r['every_corpus_trigger_selected'] or
                r['selected_moves']!={'AxesStartStance-Left': 3, 'EnergyballMiddle': 14, 'EnergyballStart': 18, 'FireballMiddle': 2, 'FireballStart': 16, 'FistsStartStance-Left': 14, 'IceballMiddle': 5, 'IceballStart': 9, 'KatanaStartStance-Left': 6, 'KnivesStartStance-Left': 2, 'MagicBombMiddle': 5, 'MagicBombStart': 10, 'MagicSawMiddle': 5, 'MagicSawStart': 11, 'MassBombMiddle': 3, 'MassBombStart': 9, 'ShopMagicEnergyball': 1, 'ShopMagicOther': 1, 'ShopMagicSnowball': 1, 'ShopMagicTryOnEnergyballEnd': 7, 'ShopMagicTryOnFireballEnd': 4, 'ShopMagicTryOnMassBombMiddle_1': 1, 'ShopMagicTryOnMassBombMiddle_3': 4, 'ShopMagicTryOnSnowballEnd': 1, 'ShopMagicTryOnWaterBallEnd': 2, 'ShurikenFly': 3, 'SnowballMiddle': 3, 'SnowballStart': 8, 'StaffStartStance-Left': 2, 'ThrowForwardVProfile': 1, 'WaterBallMiddle': 4, 'WaterBallStart': 9} or
                r['point_caches_4a49505c'] or r['newborn_phase'] or r['enemy'] or
                r['integrated_into_fighter_preview'] or len(r['limitations'])!=5):
                raise RuntimeError('Incomplete Move registration evidence')
        if (rr['result_sha256']!=rh['result_sha256'] or
            rr['result_sha256']!='49bae0694066cc5e75528975fa308269ab36a477fe2328a24dcd5cac99a20bc3'):
            raise RuntimeError('Move registration ABI/digest mismatch')
        mutation_path='docs/recovery/move-registration-mutation.json'
        mutation=json.loads((ROOT/mutation_path).read_text())
        if (mutation['status']!='pass' or not mutation['detected'] or not mutation['restored_cmp'] or
            mutation['diagnostic']!='set 10/2/native: .move_buckets[12]: [] != [318]' or mutation['mutated_sha256']==mutation['restored_sha256'] or
            mutation['restored_sha256']!=sha256((ROOT/'engine/src/move_registration.c').read_bytes())):
            raise RuntimeError('Move registration mutation/restoration mismatch')
        verify(mutation_path,sha256((ROOT/mutation_path).read_bytes()))
        state['move_registration_results']={k:rr[k] for k in
            ('statistics','arm_boundaries_verified','result_sha256','portable_arm32_layouts','coverage','corpus_moves',
             'corpus_triggers','corpus_animation_files','selected_moves','limitations')}
        state['move_registration_results'].update(reload_4a49ac08=True,trigger_sets_4a44acec=True,registration_4a485848=True,
            original_loader_4a44a248_in_oracle=True,point_caches_4a49505c=False,newborn_phase=False,enemy=False,
            integrated_into_fighter_preview=False,mutation_evidence=mutation_path)
        state['move_registration_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-registration')}
        state['checkpoint_digest_preservation']=dict(previous_runtime_checkpoint='move-manager-update-197',
            previous_checkpoint_results=191,preserved_checkpoint_results=191,current_results=193)
        state.update(runtime_checkpoint='move-registration-199',previous_runtime_checkpoint='move-manager-update-197',
            current_result_digest_count=193,checkpoint_light_steps=['move-registration'],light_steps_since_checkpoint=[])
        state['next_action']='Port the point caches 0x4a48281c behind 0x4a49505c/0x4a408db0 (0x4a494f10 -> 0x4a46afb0 -> 0x4a46adf8, Trigger 0x4a4802d4), the point resolver 0x4a482df8 and the Conditions Distance 0x4a45a83c and Direction 0x4a459cdc. In a complete fists fighter set 12 of 36 KeyPressed, 14 of 50 AnimationEnd, 12 of 43 IntervalEnd and 8 of 10 EveryFrame Moves test Distance, so every such update is refused until then. Next the Event Condition 0x4a45aeb8, the Sound/RandomSound/StopSound/HitEffect bodies, loading of the selected pending Move inside ModelObject update 0x4a49b21c, Enemy preparation and the newborn phase (CreatePlayer 0x4a49a410 -> 0x4a4869f8). Fighter input-to-Move and combat remain open.'
    if 'move-points-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/move-registration-199/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=193:raise RuntimeError('Prior 199 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior move-registration-199 result digest changed: {name}')
        pr=json.loads((destination/'move-points-validation.json').read_text())
        ph=json.loads((destination/'move-points-hardfp-validation.json').read_text())
        expected_stats={'bind_calls': 173195, 'caches_compared': 25341, 'candidates': 467, 'child_links': 28656, 'corpus_direction': 3, 'corpus_distance': 420, 'corpus_points': 3395, 'direction_false': 903, 'direction_true': 792, 'distance_false': 8505, 'distance_true': 4018, 'events': 299, 'fighter_end_updates': 42, 'fighter_key_updates': 103, 'fists_updates': 85, 'fuzz_cases': 6000, 'near_far_changes': 1, 'null_dereferences': 1934, 'pivot_edits': 63, 'predicate_checks': 16152, 'refusals': 10, 'refused_updates': 4, 'registrations': 96, 'resolved_points': 18768, 'selected_moves': 26, 'tactic_lists': 2496, 'tactic_lists_true': 823, 'update_point_predicates': 1232, 'updates': 117, 'updates_with_distance': 103, 'worlds': 24}
        boundaries={'point_ctor': '0x4a482400', 'point_parse': '0x4a482044', 'object_enum': '0x4a477498', 'distance_ctor': '0x4a45ab08', 'direction_ctor': '0x4a45a138', 'direction_parse': '0x4a47aeec', 'impulse_parse': '0x4a46b690', 'point_bind': '0x4a48281c', 'node_by_name': '0x4a49c3f0', 'distance_bind': '0x4a45ac84', 'direction_bind': '0x4a459ec4', 'conditions_bind': '0x4a46adf8', 'move_bind': '0x4a46afb0', 'trigger_bind': '0x4a4802d4', 'effect_bind': '0x4a453754', 'effect_pair_bind': '0x4a483768', 'pivot_list': '0x4a49d7e0', 'pair_bind': '0x4a494f10', 'model_bind': '0x4a49505c', 'distance_unbind': '0x4a45acd8', 'point_unbind': '0x4a48312c', 'point_resolve': '0x4a482df8', 'named_link': '0x4a482ca4', 'pivot_node': '0x4a482a80', 'point_x': '0x4a481fbc', 'point_y': '0x4a481fe8', 'distance': '0x4a45a83c', 'direction': '0x4a459cdc', 'direction_value': '0x4a46b7bc', 'node_position': '0x4a48c3b4', 'node_previous': '0x4a48c3c4', 'mass_center': '0x4a49c6a4', 'conditions_direct': '0x4a46a5c4', 'direction_model': '0x4a459cd0', 'direction_keep_player': '0x4a459cd8', 'scene_ctor': '0x4a49ecd0', 'scene_load': '0x4a493134', 'scene_mirror_pairs': '0x4a49d344'}
        for r,hard,art in ((pr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (ph,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['original_arm_boundaries']!=boundaries or r['arm_boundaries_verified']!=38 or
                set(r['original_arm_hit_counts'])!=set(boundaries) or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!={'PLink': 12, 'PLinks': 12, 'Point': 80, 'Pair': 164, 'PScene': 16, 'PCtx': 8, 'PMove': 36, 'PTrigger': 20, 'PModel': 12, 'PStats': 8, 'Runtime': 88} or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                r['original_arm_code_sha256']!='75b989ae8b3eb1c22c3c528e0b05fb12b4129d34303c3328613ca068dfe681f6' or
                r['coverage']!=['child_context:0', 'child_context:1', 'corpus_object:1', 'corpus_object:2', 'corpus_object:3', 'corpus_object:4', 'corpus_object:5', 'direction_mode:0', 'direction_mode:1', 'direction_mode:2', 'direction_mode:5', 'event:10:ok', 'event:10:refused', 'event:11:ok', 'event:12:ok', 'event:13:ok', 'event:1:ok', 'event:2:ok', 'event:2:refused', 'event:3:ok', 'event:9:ok', 'fault:base_player', 'fault:child_player', 'fault:parent_of_base', 'fault:scene', 'fault:unbound_child', 'fight_rebind', 'log:direction_player', 'log:frame', 'log:model', 'log:object', 'log:wall_model', 'mirror_pivot', 'mode:0', 'mode:1', 'mode:2', 'mode:3', 'object:0', 'object:1', 'object:2', 'object:3', 'object:4', 'object:5', 'object:6', 'refusal:call_child_list', 'refusal:foreign_pivot', 'refusal:full_child_list', 'refusal:model_scene', 'refusal:null_scene', 'refused_move:KatanaHeavySlash', 'refused_predicate:Event', 'unbind'] or
                r['corpus_moves']!=903 or r['corpus_triggers']!=22 or r['scene_nodes']!=[205, 317, 6, 32] or
                r['selected_moves']!={'AxeKick': 1, 'BackFlip': 25, 'BackRoll': 5, 'DodgeKick': 1, 'DodgeReverseKick': 2, 'Duck': 7, 'ForwardRoll': 1, 'FrontFlip': 4, 'HeavyPunch': 6, 'HighKick': 3, 'HighKneeUp': 11, 'HighPunch': 2, 'JumpUp': 2, 'KunaiOfWindFly': 1, 'LowKick': 14, 'LowPunch': 3, 'ReverseJumpKick': 3, 'ShortJumpKick': 5, 'ShortUpwardElbowStrike': 28, 'ShurikenFly': 2, 'SpinningPunch': 3, 'StandupAfterThrowFall': 2, 'StepBack': 9, 'StepForward': 3, 'Sweep': 18, 'UpperCut': 1} or
                not r['point_caches_4a49505c'] or not r['distance_4a45a83c'] or not r['direction_4a459cdc'] or
                r['event_condition'] or r['enemy'] or r['integrated_into_fighter_preview'] or len(r['limitations'])!=5):
                raise RuntimeError('Incomplete Move points evidence')
        if (pr['result_sha256']!=ph['result_sha256'] or
            pr['result_sha256']!='777cbb50055e44075198f23dc7f756881abbbcf39e654d58bec79c72075f5c46'):
            raise RuntimeError('Move points ABI/digest mismatch')
        mutation_path='docs/recovery/move-points-mutation.json'
        mutation=json.loads((ROOT/mutation_path).read_text())
        if (mutation['status']!='pass' or not mutation['detected'] or not mutation['restored_cmp'] or
            mutation['diagnostic']!='w1/register/native: point 0x41373c20 [1][0][0][1]: (3, 18) != None' or mutation['mutated_sha256']==mutation['restored_sha256'] or
            mutation['restored_sha256']!=sha256((ROOT/'engine/src/move_points.c').read_bytes())):
            raise RuntimeError('Move points mutation/restoration mismatch')
        verify(mutation_path,sha256((ROOT/mutation_path).read_bytes()))
        state['move_points_results']={k:pr[k] for k in
            ('statistics','arm_boundaries_verified','result_sha256','portable_arm32_layouts','coverage','corpus_moves',
             'corpus_triggers','scene_files','scene_nodes','selected_moves','limitations')}
        state['move_points_results'].update(point_caches_4a49505c=True,resolver_4a482df8=True,distance_4a45a83c=True,
            direction_4a459cdc=True,original_model_scenes_in_oracle=True,event_condition=False,enemy=False,
            integrated_into_fighter_preview=False,mutation_evidence=mutation_path)
        state['move_points_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-points')}
        state['checkpoint_digest_preservation']=dict(previous_runtime_checkpoint='move-registration-199',
            previous_checkpoint_results=193,preserved_checkpoint_results=193,current_results=195)
        state.update(runtime_checkpoint='move-points-201',previous_runtime_checkpoint='move-registration-199',
            current_result_digest_count=195,checkpoint_light_steps=['move-points'],light_steps_since_checkpoint=[])
        state['next_action']='Port the Action bodies Sound 0x4a4965b0, RandomSound 0x4a49661c, StopSound 0x4a496604 and HitEffect of the selected stance, walk and strike Moves, so that whole current Moves such as LowKick, FrontKick and UpperCut run their frame and event Actions without a refusal. Then load the selected pending Move inside ModelObject update 0x4a49b21c (+0x708) in one loop with the verified MoveManager update, so that a key press starts the Move, its AnimationEnd returns the fighter to StanceIdle, and the caches, live pivot and node positions come from the real Sf2ModelRuntime. Then the Event Condition 0x4a45aeb8 -> 0x4a466060 (Hit Moves, KatanaHeavySlash), Enemy preparation with the direction 0x4a46b334, the child context class 0x4a8d16d0, CreatePlayer 0x4a49a410 -> 0x4a4869f8, fighter input-to-Move and combat.'
    if 'move-sound-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/move-points-201/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=195:raise RuntimeError('Prior 201 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior move-points-201 result digest changed: {name}')
        sr=json.loads((destination/'move-sound-validation.json').read_text())
        sh=json.loads((destination/'move-sound-hardfp-validation.json').read_text())
        expected_stats={'attack_frames': 240, 'bind_calls': 317300, 'caches_compared': 30406, 'child_links': 57050, 'corpus_random_sounds': 428, 'corpus_sounds': 2365, 'corpus_stop_sounds': 10, 'draws': 600, 'event_lists': 1218, 'fixture_runs': 35, 'frame_lists': 8363, 'lists_refused': 426, 'lists_run': 9439, 'other_notes': 1307, 'picks_changed_by_random_sound': 7, 'pivot_edits': 63, 'random_sound_sizes': 5, 'refusals': 6, 'refused_updates': 2, 'registrations': 224, 'selected_moves': 30, 'selections_after_random_sound': 84, 'sounds_played': 5802, 'sounds_stopped': 23, 'tied_picks': 24, 'trigger_lists': 44, 'trigger_update_sounds': 14, 'trigger_updates': 14, 'update_sounds': 113, 'updates': 374, 'updates_with_random_sound': 89, 'worlds': 56}
        boundaries={'sound': '0x4a455f44', 'sound_apply': '0x4a4965b0', 'sound_voice': '0x4a455fa8', 'sound_name': '0x4a455ffc', 'sound_looped': '0x4a456004', 'sound_volume': '0x4a45600c', 'random_sound': '0x4a4547c4', 'random_sound_apply': '0x4a49661c', 'random_sound_voice': '0x4a4548dc', 'random_sound_name': '0x4a454930', 'random_scaled': '0x4a20ef80', 'random_next': '0x4a20f450', 'stop_sound': '0x4a45765c', 'stop_sound_apply': '0x4a496604', 'stop_sound_name': '0x4a4576b0', 'frame_actions': '0x4a44eff8', 'frame_match': '0x4a452640', 'event_actions': '0x4a44f244', 'event_match': '0x4a452668', 'observer_notify': '0x4a202560', 'observer_invoke': '0x4a202330', 'action_listener': '0x4a49446c', 'trigger_delivery': '0x4a497304', 'update': '0x4a489fa0', 'play_sound': '0x4a2302e8', 'stop_call': '0x4a22e110'}
        for r,hard,art in ((sr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (sh,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['original_arm_boundaries']!=boundaries or r['arm_boundaries_verified']!=26 or
                set(r['original_arm_hit_counts'])!=set(boundaries) or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!={'SoundAction': 48, 'VoicedModel': 292, 'SoundCall': 12, 'Audio': 8} or
                r['original_functions_stubbed'] or r['audio_calls_recorded']!=['0x4a2302e8','0x4a22e110'] or
                r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                r['original_arm_code_sha256']!='fdc9c8b2b8061e23c646586c059aa73ec5588242d17dc7b22458c7e35dbef5f4' or
                r['coverage']!=['draw:1:0', 'draw:2:0', 'draw:2:1', 'draw:3:0', 'draw:3:1', 'draw:3:2', 'draw:4:0', 'draw:4:1', 'draw:4:2', 'draw:4:3', 'draw:6:0', 'draw:6:1', 'draw:6:2', 'draw:6:3', 'draw:6:4', 'draw:6:5', 'draw:past_end', 'empty_random_sound', 'refusal:create_player', 'refusal:index', 'refusal:no_audio', 'refusal:update_without_audio', 'refused:AddBullets', 'refused:CreatePlayer', 'refused:HitEffect', 'refused_body:CreatePlayer', 'trigger_refused:Rule_Earthquake', 'trigger_sound:play:blizzard_1', 'trigger_sound:play:blizzard_2', 'trigger_sound:play:blizzard_3', 'trigger_sound:play:magic_bomb_start', 'trigger_sound:stop:blizzard_1', 'trigger_sound:stop:blizzard_2', 'trigger_sound:stop:blizzard_3', 'voice_attribute:Female', 'voice_attribute:Male', 'voice_attribute:absent', 'voice_attribute:empty'] or
                r['corpus_moves']!=903 or r['corpus_triggers']!=22 or
                r['selected_moves']!={'AxeKick': 3, 'BackFlip': 17, 'BackKick': 4, 'BackRoll': 2, 'DodgeKick': 1, 'DodgeReverseKick': 2, 'Duck': 3, 'ForwardRoll': 4, 'FrontFlip': 5, 'FrontJumpKick': 1, 'FrontKick': 7, 'HeavyPunch': 6, 'HighKick': 1, 'HighKneeUp': 26, 'HighPunch': 2, 'JumpUp': 2, 'LowKick': 18, 'LowPunch': 2, 'ShortJumpKick': 3, 'ShortUpwardElbowStrike': 22, 'SpinningPunch': 3, 'StanceIdle': 12, 'StepBack': 9, 'StepForward': 6, 'Sweep': 15, 'UpperCut': 1, 'WallJump_100': 1, 'WallJump_200': 1, 'WallJump_250': 1, 'WallJump_50': 2} or
                r['attack_timeline']!={'LowKick/0/Male': [[2, 'play', 'm_pl_attack4'], [3, 'play', 'swish5'], [6, 'play', 'hit3']], 'LowKick/1/Female': [[2, 'play', 'f_pl_attack4'], [3, 'play', 'swish5'], [6, 'play', 'hit3']], 'LowKick/0/none': [[3, 'play', 'swish5'], [6, 'play', 'hit6']], 'FrontKick/0/Male': [[3, 'play', 'm_pl_attack5'], [4, 'play', 'swish5'], [7, 'play', 'hit5']], 'FrontKick/1/Female': [[3, 'play', 'f_pl_attack5'], [4, 'play', 'swish5'], [7, 'play', 'hit6']], 'FrontKick/0/none': [[4, 'play', 'swish5'], [7, 'play', 'hit1']], 'UpperCut/0/Male': [[3, 'play', 'm_pl_attack3'], [5, 'play', 'swish5'], [8, 'play', 'hit4']], 'UpperCut/1/Female': [[3, 'play', 'f_pl_attack3'], [5, 'play', 'swish5'], [8, 'play', 'hit5']], 'UpperCut/0/none': [[5, 'play', 'swish5'], [8, 'play', 'hit1']], 'Sweep/0/Male': [[3, 'play', 'm_pl_attack5'], [4, 'play', 'swish7'], [7, 'play', 'hit6']], 'Sweep/1/Female': [[3, 'play', 'f_pl_attack5'], [4, 'play', 'swish7'], [7, 'play', 'hit6']], 'Sweep/0/none': [[4, 'play', 'swish7'], [7, 'play', 'hit6']]} or
                not r['sound_4a4965b0'] or not r['random_sound_4a49661c'] or not r['stop_sound_4a496604'] or
                not r['frame_gate_4a44eff8'] or r['audio_mixer'] or r['hit_effect'] or r['enemy'] or
                r['integrated_into_fighter_preview'] or len(r['limitations'])!=6):
                raise RuntimeError('Incomplete Move sound evidence')
        if (sr['result_sha256']!=sh['result_sha256'] or
            sr['result_sha256']!='6e5dc537f80687c872736f9d3c28157231bc361780357e614e6463641fcf45ac'):
            raise RuntimeError('Move sound ABI/digest mismatch')
        mutation_path='docs/recovery/move-sound-mutation.json'
        mutation=json.loads((ROOT/mutation_path).read_text())
        if (mutation['status']!='pass' or not mutation['detected'] or not mutation['restored_cmp'] or
            mutation['diagnostic']!='ShopMagicTryOnMassBombMiddle_1/1/Male/native: generator 0x7cd95ee6 != 0x25a65ed4' or mutation['mutated_sha256']==mutation['restored_sha256'] or
            mutation['restored_sha256']!=sha256((ROOT/'engine/src/move_sound.c').read_bytes())):
            raise RuntimeError('Move sound mutation/restoration mismatch')
        verify(mutation_path,sha256((ROOT/mutation_path).read_bytes()))
        state['move_sound_results']={k:sr[k] for k in
            ('statistics','arm_boundaries_verified','result_sha256','portable_arm32_layouts','coverage','corpus_moves',
             'corpus_triggers','selected_moves','attack_timeline','audio_calls_recorded','limitations')}
        state['move_sound_results'].update(sound_4a4965b0=True,random_sound_4a49661c=True,stop_sound_4a496604=True,
            frame_gate_4a44eff8=True,audio_mixer=False,hit_effect=False,enemy=False,
            integrated_into_fighter_preview=False,mutation_evidence=mutation_path)
        state['move_sound_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('move-sound')}
        state['checkpoint_digest_preservation']=dict(previous_runtime_checkpoint='move-points-201',
            previous_checkpoint_results=195,preserved_checkpoint_results=195,current_results=197)
        state.update(runtime_checkpoint='move-sound-203',previous_runtime_checkpoint='move-points-201',
            current_result_digest_count=197,checkpoint_light_steps=['move-sound'],light_steps_since_checkpoint=[])
        state['next_action']='Load the selected pending Move inside ModelObject update 0x4a49b21c (+0x708, transition 0x4a494c18) in one loop with the verified sf2_move_manager_update_audio: a key press starts the Move, its frame Actions run through sf2_actions_dispatch and sf2_move_manager_run_actions, AnimationEnd returns the fighter to StanceIdle, a new Move is accepted after Uninterrupt, and the caches, live pivot and node positions come from the real Sf2ModelRuntime. Prove the order of 0x4a49b21c and 0x4a489fa0 in the fight frame 0x4a4165f4 and the mode change 0x4a409e4c. Then connect input-to-Move to fighter/ with the confirmed buttons, the Event Condition 0x4a45aeb8 -> 0x4a466060, HitEffect 0x4a496444 together with the hit point +0x6b4/+0x6d0, Enemy preparation with the direction 0x4a46b334, the child context class 0x4a8d16d0, CreatePlayer 0x4a49a410 -> 0x4a4869f8, and combat.'
    if 'fight-cycle-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/move-sound-203/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=197:raise RuntimeError('Prior 203 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior move-sound-203 result digest changed: {name}')
        cr=json.loads((destination/'fight-cycle-validation.json').read_text())
        ch=json.loads((destination/'fight-cycle-hardfp-validation.json').read_text())
        expected_stats={'bind_calls': 90585, 'caches_compared': 9865, 'child_links': 18290, 'frames': 2876, 'frames_with_fight': 2040, 'frames_without_fight': 836, 'moves_ended': 17, 'moves_started': 157, 'nodes_compared': 3002544, 'notifications': 148, 'refused_frames': 3, 'registrations': 80, 'selections': 120, 'sounds': 144, 'worlds': 20, 'worlds_live': 20}
        boundaries={'animation_ctor': '0x4a44ce20', 'physics_ctor': '0x4a49f374', 'member_ctor': '0x4a48a124', 'combo_ctor': '0x4a48a54c', 'tracker_ctor': '0x4a49fb14', 'setter': '0x4a494ab8', 'update': '0x4a49b21c', 'pending_play': '0x4a494c18', 'play_virtual': '0x4a4940bc', 'play': '0x4a4511a4', 'working_frames': '0x4a46f764', 'mirror': '0x4a44d258', 'align': '0x4a44d520', 'seed_history': '0x4a44de08', 'bounds': '0x4a49567c', 'pose_update': '0x4a44f800', 'curve': '0x4a44dfa4', 'step': '0x4a44f5a0', 'walls': '0x4a44e874', 'intervals': '0x4a44e40c', 'attack_edges': '0x4a44e17c', 'frame_actions': '0x4a44eff8', 'event_actions': '0x4a44f244', 'controller_tick': '0x4a48d124', 'controller_press': '0x4a48d354', 'controller_release': '0x4a48c9d4', 'listen_press': '0x4a494078', 'listen_release': '0x4a49408c', 'listen_play': '0x4a494548', 'listen_end': '0x4a4944b0', 'listen_interval_start': '0x4a4940a0', 'listen_interval_end': '0x4a494194', 'listen_actions': '0x4a49446c', 'member_word_20': '0x4a48a3a4', 'tracker_fold': '0x4a49fd08', 'tracker_count': '0x4a4a0598', 'tracker_find': '0x4a4a0284', 'delay_settings': '0x4a6aef10', 'delay_parse': '0x4a6b9ad8', 'delay_interval': '0x4a6af3f0', 'delay_draw': '0x4a6af47c', 'random_range': '0x4a20f008', 'combo_tick': '0x4a48a58c', 'physics_step': '0x4a49f8e8', 'physics_verlet': '0x4a49f410', 'physics_solver': '0x4a49f6b0', 'mass_center': '0x4a49c714', 'macro_nodes': '0x4a49d624', 'rage_tick': '0x4a24d180', 'fades': '0x4a497588', 'regeneration': '0x4a4955b8', 'observer_notify': '0x4a202560', 'fight_update': '0x4a4165f4', 'perk_update': '0x4a7011a0', 'hits': '0x4a409260', 'hit_figures': '0x4a494ca4', 'hit_test': '0x4a49a06c', 'ai': '0x4a4954dc', 'contexts': '0x4a486d88', 'manager_update': '0x4a489fa0', 'selection': '0x4a487ac0', 'transition': '0x4a483b00'}
        for r,hard,art in ((cr,False,'build/recovery/armv6k/sf2-animation-armv6k.elf'),
                           (ch,True,'build/recovery/armv6k/sf2-engine-hardfp.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['statistics']!=expected_stats or
                r['original_arm_boundaries']!=boundaries or r['arm_boundaries_verified']!=62 or
                set(r['original_arm_hit_counts'])!=set(boundaries) or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!={'FightDelay': 16, 'FightDelays': 16, 'FightMove': 48, 'FightStorage': 40, 'Fight': 44, 'FightRing': 16, 'FightModel': 1004} or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                r['original_arm_code_sha256']!='bdaad43a4873a69cc637e92396b307a2b096c11c68426624f4bd3943040641c7' or
                r['coverage']!=['refusal:unknown_move', 'refused_body:CreatePlayer', 'refused_predicate:recenter', 'refused_predicate:transition'] or
                r['selected_moves']!={'BackFlip': 3, 'BackKick': 1, 'BackRoll': 7, 'Duck': 11, 'ForwardRoll': 4, 'FrontFlip': 8, 'FrontJumpKick': 2, 'FrontKick': 1, 'HighKick': 1, 'HighKneeUp': 9, 'HighPunch': 1, 'JumpUp': 12, 'LowKick': 5, 'LowPunch': 2, 'ShortJumpKick': 4, 'ShortUpwardElbowStrike': 10, 'StanceIdle': 16, 'StepBack': 6, 'StepForward': 7, 'Sweep': 1, 'UpperCut': 2, 'WallJump_100': 2, 'WallJump_200': 5} or
                r['attack_timeline']!={'LowKick/70/0': [['StanceIdle', 8, 4], ['Duck', 4, 3], ['LowKick', 49, 16], ['StanceIdle', 8, 4]], 'LowKick/70/1/no fight': [['StanceIdle', 8, 4], ['Duck', 4, 3], ['LowKick', 49, 16], ['StanceIdle', 8, 4]], 'FrontKick/190/0/no fight': [['StanceIdle', 8, 4], ['StepForward', 4, 3], ['FrontKick', 73, 24], ['StanceIdle', 8, 4]], 'FrontKick/190/1': [['StanceIdle', 8, 4], ['StepForward', 4, 3], ['HighKneeUp', 43, 14], ['StanceIdle', 8, 4]], 'UpperCut/70/0': [['StanceIdle', 8, 4], ['JumpUp', 4, 2], ['UpperCut', 73, 25], ['StanceIdle', 8, 4]], 'UpperCut/70/1/no fight': [['StanceIdle', 8, 4], ['JumpUp', 4, 2], ['UpperCut', 73, 25], ['StanceIdle', 8, 4]], 'Sweep/260/0/no fight': [['StanceIdle', 8, 4], ['Duck', 4, 3], ['Sweep', 67, 22], ['StanceIdle', 8, 4]], 'Sweep/260/1': [['StanceIdle', 8, 4], ['Duck', 4, 3], ['LowKick', 49, 16], ['StanceIdle', 8, 4]], 'LowKick/70/0/early': [['StanceIdle', 23, 7], ['Duck', 4, 3], ['LowKick', 38, 13], ['ShortUpwardElbowStrike', 37, 12], ['StanceIdle', 23, 7]]} or
                r['tactics_random']!=[['Uninterrupt', 'SelfUninterrupt'], [['Step', 0, 0], ['Controlled', 0, 10], ['SweepHit', 15, 20], ['MiddleHit', 5, 20]]] or
                not r['model_update_4a49b21c'] or r['fight_update_4a4165f4']!='entry to the return of 0x4a489fa0' or
                r['enemy'] or r['hits'] or r['integrated_into_fighter_preview'] or len(r['limitations'])!=6):
                raise RuntimeError('Incomplete fight cycle evidence')
        if (cr['result_sha256']!=ch['result_sha256'] or
            cr['result_sha256']!='38d72498787c98456f7b5aab07ac7ae93ececd9de0de0db2d352d9974405c9c0'):
            raise RuntimeError('Fight cycle ABI/digest mismatch')
        mutation_path='docs/recovery/fight-cycle-mutation.json'
        mutation=json.loads((ROOT/mutation_path).read_text())
        if (mutation['status']!='pass' or not mutation['detected'] or not mutation['restored_cmp'] or
            mutation['diagnostic']!='w8/LowKick/70/0/36/native: rng : 306061512 != 2107627654' or mutation['mutated_sha256']==mutation['restored_sha256'] or
            mutation['restored_sha256']!=sha256((ROOT/'engine/src/fight_cycle.c').read_bytes())):
            raise RuntimeError('Fight cycle mutation/restoration mismatch')
        verify(mutation_path,sha256((ROOT/mutation_path).read_bytes()))
        state['fight_cycle_results']={k:cr[k] for k in
            ('statistics','arm_boundaries_verified','result_sha256','portable_arm32_layouts','coverage','selected_moves',
             'attack_timeline','key_codes','tactics_random','original_logs','limitations')}
        state['fight_cycle_results'].update(model_update_4a49b21c=True,fight_update_to_manager_return_4a4165f4=True,
            interval_end_delay_4a6af47c=True,use_counter_4a4a0598='without the powf decay by hits',enemy=False,hits=False,
            integrated_into_fighter_preview=False,mutation_evidence=mutation_path)
        state['fight_cycle_reports_in_engine']={n:h for n,h in manifest['reports'].items() if n.startswith('fight-cycle')}
        state['checkpoint_digest_preservation']=dict(previous_runtime_checkpoint='move-sound-203',
            previous_checkpoint_results=197,preserved_checkpoint_results=197,current_results=199)
        state.update(runtime_checkpoint='fight-cycle-205',previous_runtime_checkpoint='move-sound-203',
            current_result_digest_count=199,checkpoint_light_steps=['fight-cycle'],light_steps_since_checkpoint=[])
        state['next_action']='Connect the verified cycle to fighter/: prepare the Moves, Conditions, intervals, node words and sound payload of the Fists set for the 3DS (intervals without End last EndFrame + 2), map the confirmed buttons and the Circle Pad directions to original key codes, run sf2_fight_frame for both fighters, then a sequential Azahar Old/New x 0/100 GUI run and a build for the user console. Next give both fighters the enemy relation +0x1e4: enemy preparer and producer with direction 0x4a46b334, the enemy parts of play and of the listeners, then Collision, Defense, Damage, HP, Reaction with the +0x218 physics transition 0x4a4950d4, the powf decay of 0x4a4a0598 and HitEffect 0x4a496444; round stages 0x4a409e4c with the recentering 0x4a40b66c.'
    if 'fight-pack-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/fight-cycle-205/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=199:raise RuntimeError('Prior 205 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior fight-cycle-205 result digest changed: {name}')
        kr=json.loads((destination/'fight-pack-validation.json').read_text())
        kh=json.loads((destination/'fight-pack-hardfp-validation.json').read_text())
        kb=json.loads((destination/'fighter-preview-fight-pack-validation.json').read_text())
        expected={
            'fight-pack':{'frames': 2289, 'frames_with_fight': 2289, 'keys': 629, 'moves_ended': 19, 'moves_started': 132, 'nodes_compared': 2405376, 'notifications': 104, 'point_caches': 5610, 'selections': 102, 'sessions': 15, 'set_entries': 10530, 'sounds': 104, 'worlds': 15},
            'application':{'frames': 809, 'frames_with_fight': 809, 'keys': 50, 'moves_ended': 12, 'moves_started': 54, 'nodes_compared': 856080, 'notifications': 19, 'point_caches': 4114, 'selections': 32, 'sessions': 11, 'set_entries': 7722, 'sounds': 19, 'worlds': 11}}
        for r,hard,stats,art in ((kr,False,'fight-pack','build/recovery/armv6k/sf2-animation-armv6k.elf'),
                                 (kh,True,'fight-pack','build/recovery/armv6k/sf2-engine-hardfp.elf'),
                                 (kb,True,'application','build/fighter-preview/sf2-fighter-preview.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['application_elf']!=(r is kb) or r['statistics']!=expected[stats] or
                r['original_arm_boundaries']!={'fight_key_down': '0x4a408088', 'fight_key_up': '0x4a416d8c', 'object_accepts': '0x4a495ab0', 'object_press': '0x4a495860', 'object_release': '0x4a495994', 'object_enable': '0x4a495138', 'controller_reset': '0x4a48c91c'} or
                r['arm_boundaries_verified']!=7 or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!={'Pack': 80, 'FightMove': 48, 'AttackSet': 48, 'FighterSpec': 40, 'SessionConfig': 116} or
                r['pack']['sha256']!='cb8e971819fb8a98b8a2979f8b85e8eff845f93497474ded2cc61824fa9e6e35' or
                r['pack']['relocations']!=10936 or len(r['pack']['moves'])!=127 or len(r['pack']['triggers'])!=9 or
                r['session_block_bytes']!=945664 or not r['pack_equals_built_application'] or
                'press_on_tick_30_is_lost' not in r['coverage'] or len(r['coverage'])!=11 or
                r['original_functions_stubbed'] or r['native_sanitizers']!='ASan + UBSan passed' or
                r['sanitizer_run']!='test_fight_pack: PASS, 18000 frames, 31 different Moves, 879 sounds, 0 notes, block 1057872' or not r['source_files_unchanged'] or
                not same_artifact(r['arm_elf_sha256'],art) or r['enemy'] or r['hits'] or len(r['limitations'])!=5):
                raise RuntimeError('Incomplete fight pack evidence')
        if (kr['result_sha256']!=kh['result_sha256'] or
            kr['result_sha256']!='7201f0a5b04f970f835aa96eae0176477450838bd2fecf2e7d77a991e6930256' or
            kb['result_sha256']!='39f13562e37124de9fcb00cba3b9ad730536bc13380015a4b84ada2dc9520abe' or
            kr['selected_moves']!={'BackFlip': 4, 'BackRoll': 3, 'DodgeKick': 1, 'Duck': 10, 'ForwardRoll': 5, 'FrontFlip': 6, 'FrontJumpKick': 1, 'FrontKick': 1, 'HighKick': 2, 'HighKneeUp': 9, 'JumpUp': 7, 'LowKick': 6, 'LowPunch': 1, 'ReverseJumpKick': 1, 'ShortJumpKick': 1, 'ShortUpwardElbowStrike': 6, 'SpinningPunch': 1, 'StanceIdle': 17, 'StepBack': 7, 'StepForward': 6, 'Sweep': 1, 'UpperCut': 3, 'WallJump_200': 1, 'WallJump_250': 1, 'WallJump_50': 1}):
            raise RuntimeError('Fight pack ABI/digest mismatch')
        mutation_path='docs/recovery/fight-pack-mutation.json'
        mutation=json.loads((ROOT/mutation_path).read_text())
        if (mutation['status']!='pass' or not mutation['detected'] or not mutation['restored_cmp'] or
            mutation['diagnostic']!='w19/walk60/native: pool [0][2]: 2 != 3' or mutation['mutated_sha256']==mutation['restored_sha256'] or
            mutation['restored_sha256']!=sha256((ROOT/'engine/src/fight_session.c').read_bytes())):
            raise RuntimeError('Fight pack mutation/restoration mismatch')
        verify(mutation_path,sha256((ROOT/mutation_path).read_bytes()))
        for path in ('fighter/source/main.cpp','fighter/Makefile','tools/prepare-fighter-preview.py','tools/build-fighter-preview',
                     'tools/sf2_emulator.py','tools/run-azahar'):
            verify(path,sha256((ROOT/path).read_bytes()))
        state['fight_pack_results']={k:kr[k] for k in ('statistics', 'coverage', 'selected_moves', 'attack_timeline', 'key_codes', 'pack', 'session_block_bytes', 'portable_arm32_layouts', 'original_arm_boundaries')}
        state['fight_pack_results'].update(result_sha256=kr['result_sha256'],application_statistics=kb['statistics'],
            application_result_sha256=kb['result_sha256'],enemy=False,hits=False,integrated_into_fighter_preview=True,
            mutation_evidence=mutation_path)
        state['fight_cycle_results']['integrated_into_fighter_preview']=True
        state['fight_pack_reports_in_engine']={n:h for n,h in manifest['reports'].items() if 'fight-pack' in n}
        state['checkpoint_digest_preservation']=dict(previous_runtime_checkpoint='fight-cycle-205',
            previous_checkpoint_results=199,preserved_checkpoint_results=199,current_results=202)
        state.update(runtime_checkpoint='fight-pack-208',previous_runtime_checkpoint='fight-cycle-205',
            current_result_digest_count=202,checkpoint_light_steps=['fight-pack'],light_steps_since_checkpoint=[],
            fighter_preview_gui_status='passed Old/New x depth 0/100 for matching binary; fight cycle with original Move selection, no hits')
        state['next_action']='Give both fighters of fighter/ the enemy relation +0x1e4: enemy preparer 0x4a4853d0 and producer with the direction 0x4a46b334, the enemy parts of play (+0x48) and of the listeners, so that both face each other, then the Event Condition 0x4a45aeb8 -> 0x4a466060. Next Collision, Defense, Damage, HP and Reaction with HitEffect 0x4a496444, the +0x218 physics transition 0x4a4950d4 and the powf decay of 0x4a4a0598; then round stages 0x4a409e4c with the recentering 0x4a40b66c, HUD, the sound mixer and restart.'
    if 'fight-enemy-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/fight-pack-208/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=202:raise RuntimeError('Prior 208 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior fight-pack-208 result digest changed: {name}')
        er=json.loads((destination/'fight-enemy-validation.json').read_text())
        eh=json.loads((destination/'fight-enemy-hardfp-validation.json').read_text())
        eb=json.loads((destination/'fighter-preview-fight-enemy-validation.json').read_text())
        expected={
            'fight-enemy':{'capsule_pairs': 24000, 'contexts_with_mods': 72, 'directions': 207, 'enemy_mods': 140, 'frames': 3688, 'frames_with_fight': 3688, 'keys': 705, 'moves_ended': 25, 'moves_started': 196, 'nodes_compared': 3880548, 'notifications': 129, 'point_caches': 10846, 'selections': 140, 'sessions': 29, 'set_entries': 20358, 'sounds': 129, 'touches': 31, 'touches_ignored': 2, 'worlds': 29},
            'application':{'directions': 100, 'frames': 2188, 'frames_with_fight': 2188, 'keys': 106, 'moves_ended': 22, 'moves_started': 119, 'nodes_compared': 2309328, 'notifications': 54, 'point_caches': 8976, 'selections': 73, 'sessions': 24, 'set_entries': 16848, 'sounds': 54, 'touches': 18, 'touches_ignored': 2, 'worlds': 24}}
        for r,hard,stats,art in ((er,False,'fight-enemy','build/recovery/armv6k/sf2-animation-armv6k.elf'),
                                 (eh,True,'fight-enemy','build/recovery/armv6k/sf2-engine-hardfp.elf'),
                                 (eb,True,'application','build/fighter-preview/sf2-fighter-preview.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['application_elf']!=(r is eb) or r['statistics']!=expected[stats] or
                r['original_arm_boundaries']!={'link': '0x4a49a1c4', 'link_animation': '0x4a44ed54', 'enemy': '0x4a495b08', 'direction': '0x4a46b334', 'direction_point': '0x4a481fbc', 'point': '0x4a482df8', 'names': '0x4a485020', 'mods': '0x4a6fda74', 'enemy_model': '0x4a496700', 'align': '0x4a44d520', 'tracker_fold': '0x4a49fd08', 'tracker_count': '0x4a4a0598', 'hits': '0x4a409260', 'capsules': '0x4a494ca4', 'capsule': '0x4a48aa64', 'hit_test': '0x4a49a06c', 'hit_test_body': '0x4a499e34', 'live_interval': '0x4a44e79c', 'hit_edges': '0x4a44e86c', 'hit_search': '0x4a48a188', 'touch': '0x4a21c0dc', 'line': '0x4a21c038', 'between': '0x4a21cc0c', 'hit_body': '0x4a499d68'} or
                r['arm_boundaries_verified']!=24 or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!={'HitCapsule': 40, 'FightContact': 48, 'FightEnemies': 28, 'SessionEnemies': 20, 'ActorView': 40} or
                r['coverage']!=['even_frame_touch', 'odd_frame_touch', 'refusal:hit without a listener', 'refusal:turns count', 'refusal:turns foreign pack', 'refusal:turns header', 'refusal:turns kind', 'refusal:turns magic', 'refusal:turns short', 'refusal:turns version'] or
                r['pack_sha256']!=state['fight_pack_results']['pack']['sha256'] or
                r['turns']!={'sha256': '4619cf983eff54086818f9b9b2de82db96b2e9cf713b0a5d3ff3c8e5834e534e', 'bytes': 143, 'kinds': {'0': 18, '1': 68, '3': 41}} or
                not r['files_equal_built_application'] or r['session_block_bytes']!=954308 or r['turn']['facing']!=[-1,1] or
                r['original_functions_stubbed']!=['0x4a499d68 returns at once after its arguments are read'] or
                r['native_sanitizers']!='ASan + UBSan passed' or
                r['sanitizer_run']!='test_fight_enemy: PASS, 24000 frames, 36 different Moves, 1085 sounds, 0 notes, 87 touches (1 ignored, 3 without an edge), block 1069048' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                not r['enemy'] or not r['hit_search'] or r['hits'] or len(r['limitations'])!=5):
                raise RuntimeError('Incomplete fight enemy evidence')
        if (er['result_sha256']!=eh['result_sha256'] or
            er['result_sha256']!='4bebfc2f48151a44add13e8a8ef984d92cdaec6c607d2dbca2bb80ace4b9197f' or
            eb['result_sha256']!='d40c132484c132e7e5e94cd7a8a5aef04af139a5689a0697cbe4a733e6e89795' or
            er['capsule_answers']!={'cross': 2681, 'end': 9779, 'no': 11001, 'thin cross': 50, 'thin no': 489} or
            er['selected_moves']!={'BackFlip': 2, 'BackRoll': 6, 'DodgeKick': 1, 'DodgeReverseKick': 1, 'Duck': 19, 'ForwardRoll': 5, 'FrontFlip': 9, 'FrontJumpKick': 1, 'FrontKick': 4, 'HeavyPunch': 1, 'HighKick': 2, 'HighKneeUp': 4, 'HighPunch': 1, 'JumpUp': 12, 'LowKick': 7, 'ShortJumpKick': 1, 'ShortUpwardElbowStrike': 3, 'StanceIdle': 24, 'StandupAfterThrowFall': 1, 'StepBack': 5, 'StepForward': 10, 'Sweep': 6, 'ThrowForward': 2, 'ThrowForwardV': 2, 'ThrowThroughTheBack': 2, 'ThrowThroughTheBackV': 2, 'UpperCut': 5, 'WallJump_50': 2} or
            er['touches']!={'DodgeReverseKick -> EInstep_1': 1, 'FrontKick -> EThigh_1': 2, 'HighKick -> EHead': 2, 'HighKneeUp -> EChest': 1, 'HighKneeUp -> EPelvis_1': 1, 'HighKneeUp -> EStomach': 1, 'HighKneeUp -> EThigh_2': 1, 'LowKick -> EPelvis_1': 1, 'LowKick -> EThigh_1': 2, 'LowKick -> EThigh_2': 4, 'ShortJumpKick -> EStomach': 1, 'ShortUpwardElbowStrike -> ECalf_1': 1, 'ShortUpwardElbowStrike -> EPelvis_1': 1, 'ShortUpwardElbowStrike -> EThigh_2': 1, 'Sweep -> ECalf_1': 2, 'Sweep -> EInstep_1': 2, 'ThrowForward -> anywhere': 2, 'ThrowThroughTheBack -> anywhere': 2, 'UpperCut -> EPelvis_1': 2, 'UpperCut -> EThigh_1': 1} or
            any(er[k]!=eh[k] for k in ('selected_moves','touches','strikes','clashes','throws','turn','capsule_answers'))):
            raise RuntimeError('Fight enemy ABI/digest mismatch')
        mutation_path='docs/recovery/fight-enemy-mutation.json'
        mutation=json.loads((ROOT/mutation_path).read_text())
        if (mutation['status']!='pass' or not mutation['detected'] or not mutation['restored_cmp'] or
            mutation['diagnostic']!='w3/LowKick/70/0/10/native: model 0 member [0]: 0 != 4' or mutation['mutated_sha256']==mutation['restored_sha256'] or
            mutation['restored_sha256']!=sha256((ROOT/'engine/src/fight_cycle.c').read_bytes())):
            raise RuntimeError('Fight enemy mutation/restoration mismatch')
        verify(mutation_path,sha256((ROOT/mutation_path).read_bytes()))
        state['fight_enemy_results']={k:er[k] for k in ('statistics','coverage','selected_moves','strikes','clashes','throws','turn','touches',
            'capsule_answers','turns','session_block_bytes','portable_arm32_layouts','original_arm_boundaries','original_functions_stubbed')}
        state['fight_enemy_results'].update(result_sha256=er['result_sha256'],application_statistics=eb['statistics'],
            application_result_sha256=eb['result_sha256'],enemy=True,hit_search_4a409260=True,hit_consequences_4a499d68=False,hits=False,
            integrated_into_fighter_preview=True,mutation_evidence=mutation_path)
        state['fight_enemy_reports_in_engine']={n:h for n,h in manifest['reports'].items() if 'fight-enemy' in n}
        state['checkpoint_digest_preservation']=dict(previous_runtime_checkpoint='fight-pack-208',
            previous_checkpoint_results=202,preserved_checkpoint_results=202,current_results=205)
        state.update(runtime_checkpoint='fight-enemy-211',previous_runtime_checkpoint='fight-pack-208',
            current_result_digest_count=205,checkpoint_light_steps=['fight-enemy'],light_steps_since_checkpoint=[],
            fighter_preview_current_sha256=manifest['artifacts']['build/fighter-preview/sf2-fighter-preview.3dsx'],
            fighter_preview_gui_status='passed Old/New x depth 0/100 for matching binary; fighters face each other and the place of a hit is found, no damage')
        state['next_action']='Port what a hit does: 0x4a499d68 -> 0x4a499740 (the target record +0x14c..+0x1dc, block interval 5 and +0x1c2, critical +0x1c3, damage 0x4a4984f8, HP 0x4a6d540c, part and defense names of the edge, +0x6f8, Attack hit name 0x4a4708b0, trackers 0x4a4a04a4/0x4a4a09d4, combo 0x4a48a5fc), then the Fight callbacks 0x4a40efd8/0x4a40efe8/0x4a40fab0 that post Hit and Strike, the Event Condition 0x4a45aeb8 -> 0x4a466060, the reactions HighHit..OverheadHit with SetDirection against the impulse +0xb4, the physical transition 0x4a4950d4 and the powf decay of 0x4a4a0598. Then round stages 0x4a409e4c with 0x4a40b66c, HUD, sound mixer and restart.'
    if 'fight-hit-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/fight-enemy-211/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=205:raise RuntimeError('Prior 211 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior fight-enemy-211 result digest changed: {name}')
        hr=json.loads((destination/'fight-hit-validation.json').read_text())
        hh=json.loads((destination/'fight-hit-hardfp-validation.json').read_text())
        hb=json.loads((destination/'fighter-preview-fight-hit-validation.json').read_text())
        expected={
            'fight-hit':{'damage_cases': 1200, 'directions': 463, 'frames': 4312, 'frames_with_fight': 4312, 'hits': 52, 'hits_blocked': 16, 'hits_critical': 10, 'hits_dead': 2, 'hits_fatal': 2, 'hits_first': 26, 'hits_head': 3, 'hits_shock': 5, 'keys': 1756, 'moves_ended': 20, 'moves_started': 289, 'nodes_compared': 4528872, 'notifications': 254, 'point_caches': 9724, 'power_cases': 30000, 'selections': 259, 'sessions': 26, 'set_entries': 18252, 'sounds': 254, 'touches': 59, 'touches_ignored': 7, 'worlds': 26},
            'application':{'directions': 250, 'frames': 2712, 'frames_with_fight': 2712, 'hits': 30, 'hits_blocked': 12, 'hits_critical': 0, 'hits_dead': 2, 'hits_fatal': 2, 'hits_first': 22, 'hits_head': 1, 'hits_shock': 0, 'keys': 708, 'moves_ended': 20, 'moves_started': 181, 'nodes_compared': 2853252, 'notifications': 145, 'point_caches': 7854, 'selections': 153, 'sessions': 21, 'set_entries': 14742, 'sounds': 145, 'touches': 36, 'touches_ignored': 6, 'worlds': 21}}
        coverage={
            'fight-hit':['defense:BodyDefense', 'defense:HeadDefense', 'even_frame_touch', 'fiftieth_hit', 'odd_frame_touch', 'prepared:combo', 'prepared:factors', 'prepared:invulnerable', 'refusal:hits checksum', 'refusal:hits event kind', 'refusal:hits event place', 'refusal:hits foreign pack', 'refusal:hits header', 'refusal:hits magic', 'refusal:hits moves', 'refusal:hits short', 'refusal:hits size', 'refusal:hits text', 'refusal:hits version', 'refusal:no clock'],
            'application':['defense:BodyDefense', 'defense:HeadDefense', 'even_frame_touch', 'fiftieth_hit', 'odd_frame_touch', 'prepared:combo', 'prepared:factors', 'prepared:invulnerable', 'refusal:hits checksum', 'refusal:hits event kind', 'refusal:hits event place', 'refusal:hits foreign pack', 'refusal:hits header', 'refusal:hits magic', 'refusal:hits moves', 'refusal:hits short', 'refusal:hits size', 'refusal:hits text', 'refusal:hits version', 'refusal:no clock']}
        for r,hard,stats,art in ((hr,False,'fight-hit','build/recovery/armv6k/sf2-animation-armv6k.elf'),
                                 (hh,True,'fight-hit','build/recovery/armv6k/sf2-engine-hardfp.elf'),
                                 (hb,True,'application','build/fighter-preview/sf2-fighter-preview.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['application_elf']!=(r is hb) or r['statistics']!=expected[stats] or
                r['coverage']!=coverage[stats] or
                r['original_arm_boundaries']!={'hit': '0x4a499d68', 'record': '0x4a499740', 'hit_name': '0x4a4708b0', 'source_frame': '0x4a494bc0', 'combo_active': '0x4a48a650', 'combo_add': '0x4a48a5fc', 'combo_tick': '0x4a48a58c', 'chance': '0x4a494e44', 'roll': '0x4a6ad6c4', 'damage': '0x4a4984f8', 'block_factor': '0x4a498234', 'critical_factor': '0x4a4982ec', 'rating': '0x4a6b7258', 'difference': '0x4a6b6a5c', 'power': '0x4a79ec00', 'health': '0x4a6d540c', 'shock': '0x4a498000', 'clock': '0x4a20f120', 'unit': '0x4a20ee98', 'fight_hit': '0x4a40fab0', 'effect_request': '0x4a497348', 'drop_interval': '0x4a44e518', 'change_health': '0x4a6d541c', 'lifesteal': '0x4a40a34c', 'charge': '0x4a4983a4', 'pain': '0x4a6b0a50', 'dealt': '0x4a6b0b48', 'magic': '0x4a496e1c', 'tracker_damage': '0x4a4a04a4', 'tracker_hits': '0x4a4a09d4', 'nested_hit': '0x4a45aeb8', 'nested_match': '0x4a467aa4', 'fall': '0x4a4950d4', 'loosen': '0x4a49d830', 'push': '0x4a4a0bd0', 'reset_animation': '0x4a44eeac', 'effect': '0x4a496444', 'perk_events': '0x4a700814', 'settings': '0x4a6a8028'} or
                r['arm_boundaries_verified']!=39 or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!={'HitRecord': 92, 'HitModel': 292, 'Hits': 52, 'SessionHits': 24, 'HitEvent': 24, 'CurrentEvent': 16, 'HitsHeader': 64} or
                r['pack_sha256']!=state['fight_pack_results']['pack']['sha256'] or
                r['hits_file']!={'sha256': 'ab5a8978282265009033fbc79a8f798f064272463874b180d4e2c5f14cea1887', 'bytes': 3541} or
                not r['files_equal_built_application'] or r['session_block_bytes']!=956720 or
                r['original_functions_stubbed']!=['0x4a40a31c returns after its arguments are read', '0x4a41d4f4 / 0x4a41c034 answer 0', 's3eTimerGetUTC returns the clock of the frame'] or
                r['original_arm_code_sha256']!='ab99d316cf7f07c6fd7e41d05e8a9def00a56ce77dc513b6bfa09ec6658c46f5' or
                r['native_sanitizers']!='ASan + UBSan passed' or
                r['sanitizer_run']!='test_fight_hit: PASS, 32000 frames, 51 different Moves, 268 hits (59 guarded, 209 critical, 44 head), 266 effects, 17 clock reads, 16 fighters without health, 7634 frames of falling, block 1073280' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                not r['enemy'] or not r['hit_search'] or not r['hits'] or len(r['limitations'])!=7):
                raise RuntimeError('Incomplete fight hit evidence')
        if (hr['result_sha256']!=hh['result_sha256'] or
            hr['result_sha256']!='1845f96768a517e38f8c2a9e1b0389c98e9f5ff9639c3fac480963490c213254' or
            hb['result_sha256']!='6f6445ede2a857874e96ebde03be82824db1be718395653deeac5247aa7ed28b' or
            hr['reactions']!={'': 4, 'High': 16, 'Middle': 19, 'Spinning': 1, 'Sweep': 12} or
            hr['falls']!={'PhysicalFall': 6, 'PhysicalGroundHit': 5, 'PhysicalLying': 5} or
            hr['damage_answers']!={'plain': 690, 'zero': 283, 'huge': 121, 'small': 106} or
            hr['selected_moves']!={'AxeKick': 1, 'BackRoll': 2, 'DodgeKick': 1, 'DodgeReverseKick': 2, 'DoubleStepForward': 5, 'Duck': 22, 'ForwardRoll': 5, 'FrontFlip': 1, 'FrontJumpKick': 1, 'FrontKick': 9, 'HeavyPunch': 5, 'HighBlock': 4, 'HighHit': 9, 'HighHitFall': 2, 'HighKick': 6, 'HighKneeUp': 12, 'HighPunch': 14, 'JumpUp': 6, 'LowKick': 16, 'LowPunch': 1, 'MiddleBlock': 5, 'MiddleHit': 8, 'MiddleHitFall': 4, 'ReverseJumpKick': 2, 'ShortJumpKick': 1, 'ShortUpwardElbowStrike': 17, 'StanceIdle': 19, 'Standup': 3, 'StandupAfterThrowFall': 1, 'StandupBack': 2, 'StepForward': 20, 'Sweep': 5, 'SweepBlock': 5, 'SweepHit': 5, 'ThrowForward': 2, 'ThrowForwardV': 2, 'ThrowThroughTheBack': 2, 'ThrowThroughTheBackV': 2, 'UpperCut': 2, 'WallHit': 7, 'WallHitFall': 2, 'WallJump_200': 1, 'WallJump_250': 2} or
            any(hr[k]!=hh[k] for k in ('selected_moves', 'reactions', 'falls', 'knockout', 'strikes', 'clashes', 'throws', 'damage_answers'))):
            raise RuntimeError('Fight hit ABI/digest mismatch')
        mutation_path='docs/recovery/fight-hit-mutation.json'
        mutation=json.loads((ROOT/mutation_path).read_text())
        if (mutation['status']!='pass' or not mutation['detected'] or not mutation['restored_cmp'] or
            mutation['diagnostic']!="w3/LowKick/70/0/10/native: notifications [('play', b'hit2', 0, 1065353216)] != [('play', b'hit1', 0, 1065353216)]" or mutation['mutated_sha256']==mutation['restored_sha256'] or
            mutation['restored_sha256']!=sha256((ROOT/'engine/src/fight_hit.c').read_bytes())):
            raise RuntimeError('Fight hit mutation/restoration mismatch')
        verify(mutation_path,sha256((ROOT/mutation_path).read_bytes()))
        state['fight_hit_results']={k:hr[k] for k in ('statistics','coverage','selected_moves','reactions','falls','knockout','strikes','clashes','throws',
            'damage_answers','hits_file','session_block_bytes','portable_arm32_layouts','original_arm_boundaries','original_functions_stubbed')}
        state['fight_hit_results'].update(result_sha256=hr['result_sha256'],application_statistics=hb['statistics'],
            application_result_sha256=hb['result_sha256'],hit_consequences_4a499d68=True,hits=True,ai=False,perks=False,rounds=False,
            integrated_into_fighter_preview=True,mutation_evidence=mutation_path)
        state['fight_hit_reports_in_engine']={n:h for n,h in manifest['reports'].items() if 'fight-hit' in n}
        state['checkpoint_digest_preservation']=dict(previous_runtime_checkpoint='fight-enemy-211',
            previous_checkpoint_results=205,preserved_checkpoint_results=205,current_results=208)
        state.update(runtime_checkpoint='fight-hit-214',previous_runtime_checkpoint='fight-enemy-211',
            current_result_digest_count=208,checkpoint_light_steps=['fight-hit'],light_steps_since_checkpoint=[],
            fighter_preview_current_sha256=manifest['artifacts']['build/fighter-preview/sf2-fighter-preview.3dsx'],
            fighter_preview_gui_status='passed Old/New x depth 0/100 for matching binary; strikes hurt: guard, damage, health, reactions and falls, no AI and no round')
        state['next_action']='Give the fight its round: stages 0x4a409e4c with the recentering 0x4a40b66c and FistsStartStance, the end of a round when health is 0 (0x4a416ba0 reads attributes +0x106, Win_Fists / Loss_*), result and restart; then the AI of the opponent (0x4a4954dc, selector 0x4a44218c / 0x4a435a14, tactics Beginner), the original HUD, the sound mixer behind 0x4a2302e8 and the shown HitEffect 0x4a3f0e00. Open besides: CreatePlayer 0x4a49a410 with the newborn phase, Perks in a hit (0x4a700814 events 5..8), weapon loss 0x4a49aff0, layer order of the fighters.'
    if 'fight-round-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/fight-hit-214/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=208:raise RuntimeError('Prior 214 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior fight-hit-214 result digest changed: {name}')
        rr=json.loads((destination/'fight-round-validation.json').read_text())
        rh=json.loads((destination/'fight-round-hardfp-validation.json').read_text())
        rb=json.loads((destination/'fighter-preview-fight-round-validation.json').read_text())
        expected={
            'fight-round':{'directions': 205, 'fights': 5, 'frames': 5794, 'frames_with_fight': 5794, 'hits': 14, 'hits_blocked': 6, 'hits_critical': 5, 'hits_dead': 4, 'hits_fatal': 4, 'hits_first': 7, 'hits_head': 1, 'hits_shock': 2, 'keys': 1123, 'labels_2': 4, 'labels_5': 8, 'labels_6': 1, 'labels_7': 1, 'labels_9': 2, 'moves_ended': 49, 'moves_started': 137, 'nodes_compared': 6048936, 'notifications': 214, 'round_frames': 5794, 'selections': 152, 'slow_frames': 160, 'sounds': 202, 'touches': 16, 'touches_ignored': 2, 'worlds': 5},
            'application':{'directions': 135, 'fights': 2, 'frames': 3060, 'frames_with_fight': 3060, 'hits': 9, 'hits_blocked': 5, 'hits_critical': 0, 'hits_dead': 3, 'hits_fatal': 3, 'hits_first': 6, 'hits_head': 1, 'hits_shock': 0, 'keys': 455, 'labels_2': 2, 'labels_5': 4, 'labels_6': 1, 'labels_7': 1, 'moves_ended': 32, 'moves_started': 84, 'nodes_compared': 3194640, 'notifications': 128, 'round_frames': 3060, 'selections': 99, 'slow_frames': 24, 'sounds': 119, 'touches': 9, 'touches_ignored': 0, 'worlds': 2}}
        fights={
            'fight-round':{'knockouts': {'frames': 2360, 'rounds': 3, 'wins': [2, 1], 'over': 1}, 'times': {'frames': 1219, 'rounds': 2, 'wins': [0, 2], 'over': 1}, 'missed': {'frames': 515, 'rounds': 1, 'wins': [0, 0], 'over': 0}, 'brawl': {'frames': 900, 'rounds': 1, 'wins': [0, 0], 'over': 0}, 'corner': {'frames': 800, 'rounds': 2, 'wins': [0, 1], 'over': 0}},
            'application':{'knockouts': {'frames': 2360, 'rounds': 3, 'wins': [2, 1], 'over': 1}, 'brawl': {'frames': 700, 'rounds': 1, 'wins': [0, 0], 'over': 0}}}
        for r,hard,stats,art in ((rr,False,'fight-round','build/recovery/armv6k/sf2-animation-armv6k.elf'),
                                 (rh,True,'fight-round','build/recovery/armv6k/sf2-engine-hardfp.elf'),
                                 (rb,True,'application','build/fighter-preview/sf2-fighter-preview.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['application_elf']!=(r is rb) or r['statistics']!=expected[stats] or
                {k:{n:v[n] for n in ('frames','rounds','wins','over')} for k,v in r['fights'].items()}!=fights[stats] or
                r['original_arm_boundaries']!={'stage': '0x4a409e4c', 'stage_controls': '0x4a40a010', 'round_check': '0x4a4162c4', 'round_over': '0x4a409f04', 'winner': '0x4a4090c0', 'results': '0x4a408b9c', 'next_round': '0x4a415f98', 'round_won': '0x4a40ba9c', 'clear_models': '0x4a40c948', 'reset_model': '0x4a49b4f0', 'reset_state': '0x4a49b424', 'reload_nodes': '0x4a49d614', 'reload_node': '0x4a493b30', 'merge_files': '0x4a4937dc', 'move_to': '0x4a49c81c', 'reset_flags': '0x4a409154', 'tactic_memory': '0x4a49ff54', 'round_number': '0x4a49722c', 'clear_events': '0x4a484a9c', 'recenter': '0x4a40b66c', 'move_model': '0x4a495a3c', 'move_frames': '0x4a44dc80', 'move_curves': '0x4a44dd3c', 'slow': '0x4a40a0e4', 'slow_hit': '0x4a40fe34', 'slow_speed': '0x4a494c9c', 'slow_start': '0x4a407f34', 'slow_end': '0x4a40a1d0', 'animation_start': '0x4a40e964', 'animation_end': '0x4a40ebe4', 'step_frame': '0x4a40eff8', 'timer': '0x4a406854', 'time_up': '0x4a3fea70', 'label_tick': '0x4a199260', 'label_end': '0x4a199230', 'label_screen': '0x4a3fe134', 'label_fight': '0x4a416204', 'enable': '0x4a495138', 'pending_key': '0x4a495860', 'effect_shown': '0x4a497384', 'camera_target': '0x4a4959c8', 'perks_off': '0x4a701338', 'score': '0x4a3f13ac'} or
                r['arm_boundaries_verified']!=43 or
                not all(v or (r is rb and k=='move_curves') for k,v in r['original_arm_hit_counts'].items()) or
                r['original_functions_stubbed']!={'stage 2 controls': '0x4a418ac4', 'stage 3 controls': '0x4a418af4', 'panel bars': '0x4a3fe654', 'panel running': '0x4a3feba0', 'bar value': '0x4a401f94', 'rage shown': '0x4a24d3e8', 'rage untouched': '0x4a24d3d0', 'statistics of a side': '0x4a3feb80', 'round statistics': '0x4a6adbfc', 'score time': '0x4a3f2a3c', 'score health': '0x4a3f28fc', 'score perfect': '0x4a3f20c4', 'score rest': '0x4a3f27f4', 'panel wins': '0x4a40605c', 'results': '0x4a40b8ec', 'after the fight': '0x4a40cab4', 'profile': '0x4a677470', 'profile round': '0x4a67a084', 'sounds stop': '0x4a22e068', 'location': '0x4a3f0fb4', 'camera reset': '0x4a4ab55c', 'effects off': '0x4a40b578', 'label sprites': '0x4a3ff6b4', 'bars reset': '0x4a403bcc', 'bar tick': '0x4a403ca4', 'bar end': '0x4a401e54', 'equipment': '0x4a414e54', 'location shown': '0x4a3f0db8', 'frame rate': '0x4a51c080', 'frame rate value': '0x4a51ba04', 'controls': '0x4a419bb4', 'controls tick': '0x4a4180e8', 'log': '0x4a1d5660', 'timer text': '0x4a1845fc', 'battle list': '0x4a2a1cd8'} or
                r['original_labels_by_their_fields']!=['0x4a400268', '0x4a3fe6dc', '0x4a3feb88', '0x4a3fe704'] or
                r['portable_arm32_layouts']!={'Rules': 60, 'Round': 108, 'SessionRounds': 12} or
                r['pack_sha256']!=state['fight_pack_results']['pack']['sha256'] or
                r['rules']!={'rounds': 2, 'seconds': 99, 'recovery': 1.0, 'location': 'bamboo_grove', 'ring': [200.0, 1736.0], 'starts': [[868.0, -94.0, 0.0], [1068.0, -94.0, 0.0]], 'slow': 7, 'great': 0.10000000149011612, 'label_frames': {'2': 100, '5': 70, '6': 70, '7': 70, '9': 70}, 'sources': [{'path': 'input/marmalade-1.9.38/unpacked/files/assets/stages.xml', 'sha256': '311cf5dc12245863820b5c686098acd060467abf14b9a4fb285dc63d085e3262'}, {'path': 'input/marmalade-1.9.38/assets/locations/bamboo_grove/params.xml', 'sha256': 'd17f69e02ead4f8e7c14e3656c8bd2882f4b7362671eb0bc89a5d73cc591e885'}, {'path': 'input/marmalade-1.9.38/unpacked/files/assets/internalSettings.xml', 'sha256': '3f2498c06409ebf1d283d857c193900fa8453d4b8bf6eb875a9afd4f02461d59'}]} or
                not r['files_equal_built_application'] or r['session_block_bytes']!=1069472 or
                r['original_arm_code_sha256']!='2534b974bf71230b61c040e97b1f254b36d9cadf83689f146bfee5b39d3a5f30' or
                r['native_sanitizers']!='ASan + UBSan passed' or
                r['sanitizer_run']!='test_fight_round: PASS, 51498 frames, 10 fights, 27 rounds, 304 hits, 629 slow frames, 3 by time, 0 perfect, 1 great, block 1186032' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                not r['rounds'] or not r['recentering'] or not r['slow_motion'] or len(r['limitations'])!=7):
                raise RuntimeError('Incomplete fight round evidence')
        if (rr['result_sha256']!=rh['result_sha256'] or rr['result_sha256']!='5f8d2c6a185f8583edde5d3fcc1fe064eba94e159584548a613cb5268c34ae93' or
            rb['result_sha256']!='6624e8b6483b6c99f965eebd6128b0209af26f61bbc2b8022c725e9c91eeac01' or rr['fights']!=rh['fights'] or
            rr['selected_moves']!={'AxeKick': 1, 'BackFlip': 1, 'DoubleStepForward': 3, 'Duck': 7, 'FistsStartStance-Left': 8, 'FistsStartStance-Right': 8, 'FistsStartStanceIdle-Left': 12, 'FistsStartStanceIdle-Right': 14, 'FrontKick': 2, 'HeavyPunch': 2, 'HighHit': 2, 'HighKick': 4, 'HighKneeUp': 5, 'HighPunch': 4, 'JumpUp': 1, 'Loss_2': 4, 'LowKick': 5, 'MiddleBlock': 1, 'MiddleHit': 1, 'MiddleHitFall': 2, 'OverheadHitHeavy': 1, 'ShortJumpKick': 1, 'ShortUpwardElbowStrike': 2, 'StanceIdle': 18, 'Standup': 1, 'StepForward': 16, 'Sweep': 1, 'SweepBlock': 2, 'TimeoutLoss': 2, 'UpperCut': 1, 'WallHit': 1, 'Win_Fists': 4} or rr['selected_moves']!=rh['selected_moves'] or
            rr['falls']!={'PhysicalFall': 5, 'PhysicalGroundHit': 5, 'PhysicalLying': 5} or rr['falls']!=rh['falls']):
            raise RuntimeError('Fight round ABI/digest mismatch')
        mutation_path='docs/recovery/fight-round-mutation.json'
        mutation=json.loads((ROOT/mutation_path).read_text())
        if (mutation['status']!='pass' or not mutation['detected'] or not mutation['restored_cmp'] or
            mutation['diagnostic']!="w3/knockouts1852/native: round {'slow': (1, 0), 'factor': (7, 1)}" or mutation['mutated_sha256']==mutation['restored_sha256'] or
            mutation['restored_sha256']!=sha256((ROOT/'engine/src/fight_cycle.c').read_bytes())):
            raise RuntimeError('Fight round mutation/restoration mismatch')
        verify(mutation_path,sha256((ROOT/mutation_path).read_bytes()))
        state['fight_round_results']={k:rr[k] for k in ('statistics','fights','rules','selected_moves','falls','session_block_bytes',
            'portable_arm32_layouts','original_arm_boundaries','original_functions_stubbed','limitations')}
        state['fight_round_results'].update(result_sha256=rr['result_sha256'],application_statistics=rb['statistics'],
            application_result_sha256=rb['result_sha256'],rounds=True,recentering_4a40b66c=True,slow_motion=True,player_loses_on_time=True,
            ai=False,perks=False,integrated_into_fighter_preview=True,mutation_evidence=mutation_path)
        state['fight_round_reports_in_engine']={n:h for n,h in manifest['reports'].items() if 'fight-round' in n}
        state['checkpoint_digest_preservation']=dict(previous_runtime_checkpoint='fight-hit-214',
            previous_checkpoint_results=208,preserved_checkpoint_results=208,current_results=211)
        state.update(runtime_checkpoint='fight-round-217',previous_runtime_checkpoint='fight-hit-214',
            current_result_digest_count=211,checkpoint_light_steps=['fight-round'],light_steps_since_checkpoint=[],
            fighter_preview_current_sha256=manifest['artifacts']['build/fighter-preview/sf2-fighter-preview.3dsx'],
            fighter_preview_gui_status='passed Old/New x depth 0/100 for matching binary; whole fights of two won rounds with labels, stances, timer, winner and restart, no AI')
        state['next_action']='Give the opponent its AI: 0x4a4954dc for each model after the hits (attributes +0x8e, delay +0x664, event 2 with chained 1), the tactic +0x19c/+0x6c of the Warrior (Beginner, BeginnerCheat, 0x4a4971f4 at the start of a round, half-life and memory of 0x4a4430a4), the inner selector 0x4a4872c0 with 0x4a44218c / 0x4a435a14 and the Tactics of Moves, the gate 0x4a488984. Then the original HUD, the sound mixer behind 0x4a2302e8, the fight camera, the shown HitEffect 0x4a3f0e00 and the results screen 0x4a40cab4. Open besides: CreatePlayer 0x4a49a410 with the newborn phase, Perks in a hit (0x4a700814 events 5..8, PERK_BEGINNER of this warrior), weapon loss 0x4a49aff0, layer order of the fighters.'
    if 'fight-ai-validation.json' in manifest['reports']:
        prior=json.loads((destination/'history/fight-round-217/snapshot-manifest.json').read_text())
        if len(prior['result_sha256'])!=211:raise RuntimeError('Prior 217 digest inventory changed')
        for name,digest in prior['result_sha256'].items():
            if name not in manifest['reports'] or json.loads((destination/name).read_text())['result_sha256']!=digest:
                raise RuntimeError(f'Prior fight-round-217 result digest changed: {name}')
        ar=json.loads((destination/'fight-ai-validation.json').read_text())
        ah=json.loads((destination/'fight-ai-hardfp-validation.json').read_text())
        ab=json.loads((destination/'fighter-preview-fight-ai-validation.json').read_text())
        expected={
            'fight-ai':{'decisions': 70, 'directions': 1665, 'draws': 200, 'draws_of_fractions': 400, 'draws_without_a_move': 296, 'fights': 5, 'frames': 5795, 'frames_with_fight': 5795, 'hits': 29, 'hits_blocked': 11, 'hits_critical': 0, 'hits_dead': 3, 'hits_fatal': 3, 'hits_first': 11, 'hits_head': 7, 'hits_shock': 0, 'keys': 649, 'labels_2': 1, 'labels_5': 6, 'moves_ended': 36, 'moves_started': 173, 'nodes_compared': 6049980, 'notifications': 269, 'numbers': 11000, 'numbers_with_lists': 33, 'offered_moves': 1169, 'round_frames': 5795, 'selections': 202, 'slow_frames': 69, 'sounds': 260, 'spared_strikes': 249, 'touches': 29, 'touches_ignored': 0, 'worlds': 5},
            'application':{'decisions': 11, 'directions': 139, 'draws': 200, 'draws_of_fractions': 400, 'draws_without_a_move': 296, 'fights': 2, 'frames': 1600, 'frames_with_fight': 1600, 'hits': 2, 'hits_blocked': 0, 'hits_critical': 0, 'hits_dead': 1, 'hits_fatal': 1, 'hits_first': 1, 'hits_head': 2, 'hits_shock': 0, 'keys': 303, 'labels_2': 1, 'labels_5': 2, 'moves_ended': 11, 'moves_started': 34, 'nodes_compared': 1670400, 'notifications': 64, 'numbers': 11000, 'numbers_with_lists': 33, 'offered_moves': 117, 'round_frames': 1600, 'selections': 37, 'slow_frames': 0, 'sounds': 61, 'spared_strikes': 150, 'touches': 2, 'touches_ignored': 0, 'worlds': 2}}
        fights={
            'fight-ai':{'thrown': {'frames': 833, 'rounds': 1, 'wins': [0, 0], 'over': 0}, 'watched': {'frames': 900, 'rounds': 1, 'wins': [0, 0], 'over': 0}, 'played': {'frames': 2262, 'rounds': 2, 'wins': [2, 0], 'over': 1}, 'two-brains': {'frames': 1100, 'rounds': 1, 'wins': [1, 0], 'over': 0}, 'corner': {'frames': 700, 'rounds': 1, 'wins': [0, 0], 'over': 0}},
            'application':{'watched': {'frames': 700, 'rounds': 1, 'wins': [0, 0], 'over': 0}, 'played': {'frames': 900, 'rounds': 2, 'wins': [1, 0], 'over': 0}}}
        for r,hard,stats,art in ((ar,False,'fight-ai','build/recovery/armv6k/sf2-animation-armv6k.elf'),
                                 (ah,True,'fight-ai','build/recovery/armv6k/sf2-engine-hardfp.elf'),
                                 (ab,True,'application','build/fighter-preview/sf2-fighter-preview.elf')):
            if (r['status']!='pass' or r['hard_float']!=hard or r['application_elf']!=(r is ab) or r['statistics']!=expected[stats] or
                {k:{n:v[n] for n in ('frames','rounds','wins','over')} for k,v in r['fights'].items()}!=fights[stats] or
                r['original_arm_boundaries']!={'think': '0x4a4954dc', 'cheat': '0x4a488984', 'inner': '0x4a4872c0', 'tactics_conditions': '0x4a46a5c4', 'pick': '0x4a485b80', 'decide': '0x4a442298', 'state': '0x4a44218c', 'weighted': '0x4a435a14', 'value': '0x4a4399d8', 'weight_name': '0x4a46bc84', 'random_float': '0x4a20ee98', 'random_unit': '0x4a20ee30', 'memory_read': '0x4a4a067c', 'memory_record': '0x4a4a0284', 'distance': '0x4a4420a0', 'side': '0x4a441f5c', 'distance_node': '0x4a44ed90', 'child_frames': '0x4a441e1c', 'ranged': '0x4a497390', 'own_move': '0x4a4422f0', 'enemy_move': '0x4a442580', 'enemy_chances': '0x4a442428', 'distance_error': '0x4a435cac', 'frame_error': '0x4a435d10', 'response_delay': '0x4a435d78', 'keys_of': '0x4a46ba58', 'keys_compare': '0x4a45c494', 'tactic_set': '0x4a4971f4', 'brain_ctor': '0x4a441894', 'half_life': '0x4a4430a4', 'power': '0x4a79ec00'} or
                r['arm_boundaries_verified']!=31 or not all(r['original_arm_hit_counts'].values()) or
                r['portable_arm32_layouts']!={'TacticWeight': 68, 'Tactic': 376, 'TacticState': 52, 'Mind': 116, 'Ai': 24, 'AiRules': 24, 'SessionAi': 16} or
                r['pack_sha256']!=state['fight_pack_results']['pack']['sha256'] or
                (r['tactic']['name'],r['tactic']['cheat'],r['tactic']['half_life'],r['tactic']['memory'],len(r['tactic']['weights']),
                 r['tactic']['equivalents'],r['tactic']['pack_checksum'])!=('Beginner', 1, 3.0, 1.0, 5, [[2, 1]], 3389168096) or
                not r['files_equal_built_application'] or r['session_block_bytes']!=1069727 or
                r['original_arm_code_sha256']!='05e084ec50e378fb0d199a8a3e10c307657ecfd1d31eb811c29f9dbb9302b977' or
                r['native_sanitizers']!='ASan + UBSan passed' or
                r['sanitizer_run']!='test_fight_ai: PASS, 63507 frames, 12 fights, 2138 decisions, 1353 Moves of the brain, 437 hits, 3994 sparing frames, 10 fights won by it, block 1186287' or
                not r['source_files_unchanged'] or not same_artifact(r['arm_elf_sha256'],art) or
                not r['ai'] or not r['beginner_cheat'] or len(r['limitations'])!=6):
                raise RuntimeError('Incomplete fight AI evidence')
        if (ar['result_sha256']!=ah['result_sha256'] or ar['result_sha256']!='35f34f7c0a9e0bc5ff993c51ed4312c27eaa6fd6d0a7ddc8a36f94cff2e2e9e5' or
            ab['result_sha256']!='03015c61ebd6e9770c2f9be8ef7c919b2a40bf44b927b17df8164dfb90705312' or ar['fights']!=ah['fights'] or
            ar['choices']!={'AxeKick': 3, 'DodgeKick': 2, 'DodgeReverseKick': 3, 'DoublePunch': 1, 'DoubleStepForward': 5, 'Duck': 4, 'ForwardRoll': 6, 'FrontFlip': 4, 'FrontJumpKick': 7, 'FrontKick': 1, 'HeavyPunch': 2, 'HighKick': 2, 'HighKneeUp': 1, 'HighPunch': 2, 'JumpUp': 7, 'LowKick': 2, 'LowPunch': 2, 'MiddleBlock': 1, 'ShortJumpKick': 4, 'ShortUpwardElbowStrike': 2, 'SpinningPunch': 2, 'StandupAfterThrowFall': 1, 'StepForward': 5, 'Sweep': 2, 'ThrowForward': 1, 'ThrowForwardV': 1, 'ThrowThroughTheBack': 1, 'UpperCut': 1} or ar['choices']!=ah['choices'] or
            ar['falls']!={'PhysicalFall': 9, 'PhysicalGroundHit': 8, 'PhysicalLying': 8} or ar['falls']!=ah['falls']):
            raise RuntimeError('Fight AI ABI/digest mismatch')
        mutation_path='docs/recovery/fight-ai-mutation.json'
        mutation=json.loads((ROOT/mutation_path).read_text())
        diagnostics=['w3/watched517/native: models [1].context[0]: 1 != 0', 'native: fractions pick (2, 384534174) != (1, 384534174) of [3.043545878950659, 0.7949614702124786, 1.9889025509996605, 0.492552524229926, 2.778632695135574] [113, 120, 14]', 'w3/watched101/native: rng : 166076690 != 1686665952']
        for row,diagnostic in zip([mutation,*mutation['others']],diagnostics):
            if (mutation['status']!='pass' or len(mutation['others'])!=2 or not row['detected'] or not row['restored_cmp'] or
                row['diagnostic']!=diagnostic or row['mutated_sha256']==row['restored_sha256'] or
                row['restored_sha256']!=sha256((ROOT/row['source']).read_bytes())):
                raise RuntimeError('Fight AI mutation/restoration mismatch')
        verify(mutation_path,sha256((ROOT/mutation_path).read_bytes()))
        state['fight_ai_results']={k:ar[k] for k in ('statistics','fights','tactic','choices','falls','session_block_bytes',
            'portable_arm32_layouts','original_arm_boundaries','limitations')}
        state['fight_ai_results'].update(result_sha256=ar['result_sha256'],application_statistics=ab['statistics'],
            application_result_sha256=ab['result_sha256'],ai=True,tabular_tactics=False,beginner_cheat=True,perks=False,
            integrated_into_fighter_preview=True,mutation_evidence=mutation_path)
        state['fight_ai_reports_in_engine']={n:h for n,h in manifest['reports'].items() if 'fight-ai' in n}
        state['checkpoint_digest_preservation']=dict(previous_runtime_checkpoint='fight-round-217',
            previous_checkpoint_results=211,preserved_checkpoint_results=211,current_results=214)
        state.update(runtime_checkpoint='fight-ai-220',previous_runtime_checkpoint='fight-round-217',
            current_result_digest_count=214,checkpoint_light_steps=['fight-ai'],light_steps_since_checkpoint=[],
            fighter_preview_current_sha256=manifest['artifacts']['build/fighter-preview/sf2-fighter-preview.3dsx'],
            fighter_preview_gui_status='passed Old/New x depth 0/100 for matching binary; whole fights against an opponent that decides by itself with the Tactic Beginner')
        state['next_action']='Show the fight as the original does: its HUD (health bars, timer, round marks, labels 0x4a400268/0x4a3fe6dc, combo and critical messages) from the original textures, then the sound mixer behind 0x4a2302e8, the fight camera, HitEffect 0x4a3f0e00 and the results screen 0x4a40cab4; Tabular Tactics 0x4a449898 with assets/tactics/*.atf when an opponent after the first one is needed. Open besides: CreatePlayer 0x4a49a410 with the newborn phase, Perks in a hit (0x4a700814 events 5..8, PERK_BEGINNER of this warrior), weapon loss 0x4a49aff0, layer order of the fighters. Measure the new frame times on the console of the user.'
    if state.get('fighter_gui_passes'):
        new=new.replace('not yet GUI-validated in Azahar','GUI-validated Old/New x 0/100')
        new=new.replace('Azahar GUI run of sf2-fighter-preview.3dsx, full ModelObject ctor/dtor',
            'full ModelObject ctor/dtor')
    if 'input_history_results' in state:
        new+='; real ModelController constructor/press/release/tick/snapshot/reset and live producer -> all 385 source Keys predicates now checked (12 ARM boundaries, 501 scenarios, 23024 operations, 5832 live predicates); all 133 input-keys-139 result digests preserved; physical mapping/cooldown/round filters, full Move Conditions/priorities/Actions and hit pipeline remain open; not connected to fighter preview'
    if 'input_dispatch_results' in state:
        new+='; real Fight key down/up 4a408088/4a416d8c (active gate, player/roster selection with signed index gate, accept byte 4a495ab0, swap table, BigButtons 9..12 gate, mode 1 pending key / mode 2 forward, developer tail 4a416ba0 with device flag 0) -> ModelObject filters 4a495860/4a495994/4a495138 (Magic word/global, Punch/Kick/Ranged/RaidCharge binary32 pair gates, +0x20c enable/reset) -> verified producer now checked (20 ARM boundaries, 456 scenarios, 42558 operations, 1027 executed missing-object faults); project A/B/X/Y -> Punch/Kick/Magic/Ranged layout feeds real UpperCut/FrontKick/LowKick Keys; all 135 input-history-141 result digests preserved; 3DS directions, full Move selector/Conditions/priorities/Actions and hit pipeline remain open; not connected to fighter preview'
    if 'input_round_start_results' in state:
        new+='; absent models in Fight key dispatch now checked against genuine NULL player/roster pointers and zero objects (534 scenarios, 88110 operations): C checks the model only where 4a408088/4a416d8c dereference it; genuine round-start block 4a40a028..4a40a0b4 of 4a40a010 (r6=Fight live-in, stop before the +0x86d/4a409b08 tail) enables every roster model via 4a495138, sets the +0x1bc controls byte via 4a4bfec8 and replays mode-1 pending keys +0x25c through 4a495860 before storing -1 (333 scenarios, 9152 operations, 768 live Keys); mode switch 4a409e4c, 4a3fe73c, ModelObject update 4a49b21c, full selector and hits remain open; not connected to fighter preview'
    if 'model_frame_results' in state:
        new+='; genuine pose-gated frame block 4a49b2f8..4a49b308 of ModelObject::update 4a49b21c (r4=ModelObject live-in): +0x1f4->+0x108 gate, pose loop 4a44f800, controller tick 4a48d124 under +0x8f, 4a44ef48 playing / 4a49f934 physics and 4a44f1cc, on the real Shadow/Kenji pose-loop fixture with a genuinely constructed controller fed by genuine press/release (24 scenarios, 3320 blocks, 2230 controller ticks, 580 physics frames incl. channel-4 gate flips; 22 ARM boundaries); +0x218 transition, +0x65c/+0x670, 4a49567c and the physics/visual/channel-4 tail remain open; all 141 input-round-start-147 result digests preserved; not connected to fighter preview'
    if 'model_frame_prelude_results' in state:
        new+='; genuine frame prelude 4a49b284..4a49b308 of ModelObject::update 4a49b21c (r4=ModelObject live-in): +0x6f8 cleared, signed +0x65c idle countdown under +0x4dc (zero countdown reaching 4a49aff0 is refused by C before any write and probed to its entry), +0x670 decay by *(4a6b1db0()+4) with 0.0f clamp, 4a49567c node-x bound extension -> 4a49f404 unless the physics byte is set, then the verified pose-gated block; 4a4950d4/4a494c18 (virtual 4a4940bc -> ModelAnimation::play 4a4511a4), 4a49aff0 and the physics/visual/channel-4 tail remain open'
    if 'model_animation_play_results' in state:
        new+='; genuine ModelAnimation::play 4a4511a4 as its own boundary (NULL Move, +0x40 priority log, +0x7f channel-3 flush, resume/default start frame, working container reset, sign byte, empty animation, 4a46f764, 4a49d830/4a48c444 node flags, +0x58/+0x5c pivot, 4a44d258 mirror, 4a44d520 align, 4a44de08 seed or frame-2 copies, +0x118 resize, counters/velocity/acceleration, 4a44d034 target offset and origin latch, Subject channel 0) on real Shadow/Kenji ModelScenes and real Moves (13 scenarios, 11 started plays, 108 chained 4a44f800 updates, 18 ARM boundaries); 4a4940bc/4a494c18 (physics clear 4a49f924, gates, 4a48a3b0, +0x708..+0x718), 4a4950d4, 4a49aff0 and the full selector remain open; all 145 model-frame-prelude-151 result digests preserved; not connected to fighter preview'
    if 'model_update_play_results' in state:
        new+='; genuine ModelObject::update head 4a49b21c with +0x218 clear: pending-Move transition 4a494c18 (+0x708 Move, +0x70c sign, +0x710, +0x714 resume byte, +0x718 frame; physics clear 4a49f924 of visual +0x24/+0x34; clears only on nonzero return) -> virtual ModelObject::play 4a4940bc (vtable 4a8d1680+0xc: +0x1f4->+0x108 gate, physics refusal, default sign from signed byte +0x54 via 4a44efb0, 4a48a3b0 +0x24 clear, Move+0x9c^1 seed, ModelAnimation::play 4a4511a4) followed by the verified prelude/pose block, on real Shadow/Kenji scenes and real Moves (10 scenarios, 112 update frames, 9 plays, 3 direct virtual calls, 9 ARM boundaries); +0x218 transition 4a4950d4, +0x6f8 latch physics arm 4a4a0bd0/4a49f6b0, setter 4a494ab8, 4a49aff0, the frame tail and the full selector remain open; all 147 model-animation-play-153 result digests preserved; not connected to fighter preview'
    if 'model_pending_set_results' in state:
        new+='; genuine deferred-Move setter 4a494ab8 of ModelObject (+0x708 Move, strb +0x714 resume, +0x70c sign word, +0x718 frame; Move velocity +0xd8 via 4a46c1fc; |vx|+|vy| tested against 1e-6 with bmi so NaN shifts; x scaled by (float)(int32)sign; 4a44f3e0 sets every ModelScene node previous=position then position+=v) followed in lockstep by the verified update head 4a49b21c, on real Shadow/Kenji scenes and real Moves (6 scenarios, 12 setter calls, 10 node shifts incl. -0/inf/NaN and the 1e-6 equality edge, 94 update frames, 6 plays, 16 ARM boundaries); callers 4a483b00 (Condition lists 4a47ffe0) and 4a4a1c0c, +0x218 transition 4a4950d4, latch physics arm, 4a49aff0, the frame tail and the full selector remain open; all 149 model-update-play-155 result digests preserved; not connected to fighter preview'
    if 'move_transition_results' in state:
        new+='; genuine Move transition entry 4a483b00 (records *(Move+0x94)+0x40..+0x44, first record whose Conditions list 4a47ffe0 holds gives resume byte +0 FrameShift/FirstFrame and frame +4, else 0/-1, then the verified setter 4a494ab8) with the genuine predicates CurrentAnimation 4a45973c (Player list/physics byte, $Move, $NoAnimation$, wrong-type log), CurrentInterval 4a45b390 (Name/Type over the live interval vector) and Operator 4a45cfb4 (And/Or short circuit); all 172 original records of 150 <Transitions> parsed by the genuine 4a47a7e0/factory 4a465374 and matched by the offline converter (4804 predicate, 2008 list evaluations, 628 selections, 20 ARM boundaries); ModelConditions producer, other Move-Condition kinds, selector 4a4872c0/4a487ac0, physics setter 4a494b54 and hits remain open; all 151 model-pending-set-157 result digests preserved; not connected to fighter preview'
    if 'move_select_results' in state:
        new+='; genuine outer Move selector 4a487ac0 (per candidate list: chained +9 copy, best signed priority Move+0x68 from floor -2000000000 with ties in list order, random index 4a20ef80 over the LCG 4a20f450 of state 0x4a8faea0, std::out_of_range when the index reaches the top size, then 4a483b00 for Move+0x99 == 0 or the physical setter 4a494b54 (+0x218 Move, +0x21c Move+0xa8, +0x220 byte), +0x22c = Move+0x5c, +0x228 = candidate+0x10) on genuine Transitions records (3528 random pairs, 360 scenarios, 532 lists, 252 ties, 305 transitions, 113 physical, 80 out_of_range and 34 chained stops refused by C before writes, 18 ARM boundaries); inner selector 4a4872c0, candidate producer 4a489afc and ModelConditions producer remain open; all 153 move-transition-159 result digests preserved; not connected to fighter preview'
    if 'move_conditions_results' in state:
        new+='; genuine Move Conditions RoundStage 4a4634fc (ModelConditions +0xa4: StartStance 1, Fight 2, EndStance 3, TryOn 7) and ModExists 4a461cc0 (mod vectors +0xc8 Me / +0xd4 Enemy / both via 4a45dba4+4a45f29c, Perk +0x20 then Name +0x14) and Keys 4a45c438 (current KeyInfo *(+0x0), gate +0x40 or direction +0x84 > 0 -> direct set +0x14 else mirrored +0x58, check byte +0xa8 -> matcher 4a44c658, then Not) on the <Conditions> of all 795 Moves parsed by the genuine factory (3294/3680 ported top-level conditions, 422 RoundStage, 248 ModExists, 381 Keys, 13452 predicate and 4440 list evaluations, 219 unported lists refused before writes, 10 ARM boundaries); the KeyInfo/ModelConditions producer, Distance, events and other kinds remain open'
    if 'move_conditions_name_results' in state:
        new+='; genuine Move Conditions Name 4a462434 (Value +0x14 against ModelConditions string +0x5c: memcmp over the shorter length, equal lengths) and Player 4a463218 (byte (Number==1) against ModelConditions byte +0xa9) on the <Conditions> of all 795 Moves (170 Name, 78 Player, 4208 predicate and 3152 list evaluations, 29 lists with still unported kinds refused, 4 ARM boundaries); all 157 move-conditions-keys-163 digests preserved; Distance, events, RoundResult, Bullets and the ModelConditions producer remain open'
    if 'move_conditions_round_results' in state:
        new+='; genuine Move Conditions RoundResult 4a463a78 (Name Victory/Defeat +0x14, Type Timeout/Ringout +0x18 against ModelConditions bytes +0xb8/+0xb9 and +0x80 in 2..5; raw bytes under Not) and Bullets 4a459248 (count +0xfc/+0x100 against signed Min/Max) on the <Conditions> of all 795 Moves (62 RoundResult, 33 Bullets, 1616 predicate and 1024 list evaluations, 5 ARM boundaries); Distance, events and the round/bullet producers remain open'
    if 'move_conditions_numeric_results' in state:
        new+='; genuine Move Conditions Health 4a45b0a4 (float +0x9c / +0xa0 against Min/Max, NaN outside) and PhysicsFrameNumber 4a462f30 ((float)+0xb0 against Min/Max with -1.0 = no bound) on the <Conditions> of all 795 Moves (12 Health, 8 PhysicsFrameNumber, 5 ARM boundaries); only Distance, events (Hit/AnimationEnd) and Direction remain unported among Move-Condition kinds of the corpus'
    if 'move_inner_results' in state:
        new+='; genuine inner Move selector 4a4872c0 pieces without the AI: exclusions 4a46ccc4 (Move +4 vector), phase 1 in-place compaction over the partially compacted copy (4a4852d0/4a487240), the idle path where 4a485b80 returns NULL (empty work, or 4a442298 -> -1 without an enemy at *(*(model+0x634)+0x14)+0x1e4), Keys lookup 4a46b980 (dynamic_cast Keys, Operator recursion) on all 795 <Conditions> and Keys vtable +0x20 4a45c494 (1200 exclusion calls, 705 runs, 176 AI stops at 4a44218c and 134 Tactics refusals by C, 800 lookups, 23298 comparisons, 13 ARM boundaries); the AI 4a44218c/4a435a14, Tactics phase 2 (Distance, SetDirection points 4a46b334) and phase 3 remain open; all 163 move-conditions-numeric-169 digests preserved'
    if 'move_model_conditions_results' in state:
        new+='; genuine Conditions of a Move on a ModelObject 4a46a62c: Player -> ModelObject 4a496700 (1 itself, 2 +0x1e4, 3 +0x620, 4 last child, otherwise a log and 0), predicate on that model with Player forced to 1, Operator 4a45d404/4a45d328 on the CALLER model, event link ctx+0x7c / event+4 for the evaluated prefix (735 of 802 lists on 6 model configurations with and without an event, 8820 evaluations, 11 ARM boundaries); event conditions 0x15, Distance/Direction and the ModelConditions producer remain open'
    if 'move_event_results' in state:
        new+='; genuine Move <Events> parser 4a47a2ac (factory 4a4693f4, base parse 4a46608c, RoundStageStart stage 4a4c562c(Name)) and event matcher 4a488368: type against event +0x10, RoundStage stage, KeyPressed/EveryFrame/Birth, IntervalStart/End 4a4843ac (Type Attack/Block/Invulnerable, Name), Not (904 Events lists, 1891 specs, 39232 matches, 9 ARM boundaries); AnimationStart/End 4a487fcc, Hit/Strike 4a48449c, KeyReleased and ModExpires matchers and the candidate producer 4a4884f0 remain open'
    if 'move_event_animation_results' in state:
        new+='; genuine animation branch of the Move event matcher 4a487fcc (KeyReleased/AnimationStart/AnimationEnd: empty Name 1, Player 1/5 ctx+0x20, 2 ctx+0x2c unless the event model has a parent +0x620, 3 +0x38, 4 +0x44; $Move: the first animation name against all Move names +0x14; 4a484ab0 then Not) on 564 specs, 10152 matches, 8 ARM boundaries; all 169 move-event-175 digests preserved; Hit/Strike 4a48449c, ModExpires 4a484604 and the candidate producer 4a4884f0 remain open'
    if 'move_event_hit_results' in state:
        new+='; genuine Hit/Strike event branch 4a48449c with Critical/Shock gates (Strike forces shock zero), RTTI 4a791850, frame getter 4a494bc0 and first inclusive Attack part 4a4708b0 (284 specs, 6647 matches, 169 missing-part calls stopped at the static guard and refused by C, 11 ARM boundaries); concrete objects use genuine constructors, current models and parts are borrowed fixtures; not connected to fighter preview'
    if 'move_event_mod_expires_results' in state:
        new+='; genuine ModExpires event matcher 4a484604, dedicated Name parser 4a468f7c/getter 4a469260, exact equality (empty Name is not a wildcard) and Not (11 specs, 121 matches, 6 ARM boundaries); borrowed event/name fixture, no producer or lifetime proof; not connected to fighter preview'
    if 'move_context_animation_results' in state:
        new+='; complete animation-name preparation helper 4a485020 with genuine getters/copy, empty-physics retention versus empty-Move clearing, three ordered metadata stores, then genuine 488368/487fcc/484ab0 matcher (903 sequential typed models, 652 specs, 13946 matches, 14 ARM boundaries); immutable names are borrowed by C; full 4853d0/486d88, candidate producer and fighter integration remain open; all 175 move-event-181 digests preserved'
    if 'move_context_prepare_results' in state:
        new+='; genuine 4853d0 from entry to return for Fight=NULL/enemy=NULL base models, real KeyInfo publish and encoded-health decode, parent/last-child relations, all written fields and downstream animation matcher (384 preparations, 2832 metadata stores, 2696 matches, 34 ARM boundaries); active Fight/mods, enemy, caller 486d88 and candidate producer remain open; all 177 previous result digests preserved; not connected to fighter preview'
    if 'move_context_fight_results' in state:
        new+='; active Fight/no Enemy 4853d0 now executes real Fight+1c0 PerkManager active/retired descriptions, ordered copy/destroy and Enemy clearing, then all detached fields and real ModExists/animation predicates (384 preparations, 1440 triples, 40 ARM boundaries); source manager state/record graphs remain typed fixtures, C borrows names; caller 486d88, Enemy path, candidate producer and fighter integration remain open; all 179 previous result digests preserved'
    if 'move_context_manager_results' in state:
        new+='; no-enemy 486d88 now rebuilds the context vector through genuine resize and model+2a4 getter, then complete detached/active-Fight preparation in model order including repeats (216 caller runs, 558 preparations, 144 duplicates, 43 ARM boundaries); stable model-owned C contexts and borrowed names, bounded caller reserve; Enemy, producer, Actions and fighter integration remain open; all 181 previous digests preserved'
    if 'move_candidate_producer_results' in state:
        new+='; no-enemy 4a4884f0 candidate producer now runs over model-owned prepared contexts (0x4a486d88) with genuine Events (0x4a488368/0x4a487fcc/0x4a48449c/0x4a484604) and Conditions (0x4a46a62c), dedup before matcher, Player 1..5 filter, event match before Move names copy, ctx+0x84=1, ctx+0x88=MoveInfo+0x80, temporary chained KeyPressed ctx+0xa8=0 with unconditional 1 restore, temporary Hit Type Critical/Shock/Critical|Shock/Block with clear to empty, and full 0x18 candidate records (44 calls, 108 candidates, 35 corpus + 19 fixture moves, 64 ARM boundaries); Enemy, outer caller 0x4a489afc, Actions branch 0x4a488a00, MoveManager update 0x4a489fa0 and fighter integration remain open; all 183 previous digests preserved'
    if 'move_action_producer_results' in state:
        new+='; separate no-enemy Actions queue producer 4a488a00 now executes genuine Trigger constructor/virtual Conditions 4a480d7c and queue 4a485ab8 over owned prepared contexts: trigger/spec order, repeats, source-model Block, retained Move context fields, chained gate/Hit Type cleanup (60 calls, 170 evaluations, 125 queue entries, 18 complete source Trigger lists plus 13 fixtures, 19 ARM boundaries); pre-indexed registration/Locks and payload Actions are explicit fixture boundaries, outer caller/full update/fighter remain open; all 185 previous digests preserved'
    if 'move_event_dispatch_results' in state:
        new+='; no-enemy outer event dispatch caller 4a489afc now executes genuine candidate-table clear/resize 4a489058, events-outer/models-inner traversal, per-visit model+0x228/+0x22c clear, genuine bucket getters 4a495c5c/4a495d7c (base bucket +0x00 on switch miss for 0/4/5/8/>=16), Move branch 4a4884f0 and Actions branch 4a488a00 over shared model-owned contexts from 4a486d88 (56 calls, 168 events, 420 visits, 405 candidates, 285 queued actions, 40 cross-branch $Move hits, 18 corpus + 14 fixture Moves, 18 corpus + 13 fixture Triggers, 25 ARM boundaries); Move dedup vs Trigger duplicates and Move->Actions shared-context visibility verified; registration/Locks, payload Actions, MoveManager update 4a489fa0, Enemy and fighter integration remain open; all 187 previous digests preserved'
    if 'move_manager_update_results' in state:
        new+='; complete no-enemy MoveManager update 4a489fa0 -> 4a489d18 now runs from entry to return: event post 4a4863b8 with pool 4a485d74, context preparation and outer dispatch, current-Move event Actions 4a44f244, release of the event vector, queued Trigger delivery 4a497304 in source order through every real Action vtable+8, selection 4a487ac0 with the chained inner selector, pending rotation and counter (380 updates, 1707 events, 6435 candidates, 1167 draws, 3467 delivered Triggers, 378+6573 notifications, 152 whole current corpus Moves, 63 ARM boundaries); Delete/Effect/StopEffect/StopFollowEffect/TryOnEnd/ShakeScreen/ZoomEffect bodies run, other Actions refuse the whole update; final listeners, buckets and shells are fixtures; newborn/CreatePlayer, registration/Locks, Enemy and fighter integration remain open; all 189 previous digests preserved'
    if 'move_registration_results' in state:
        new+='; the original loader 4a44a248 now builds all 903 Moves and 22 Triggers in the oracle, and 4a49ac08 (Locks 4a44b4d4/4a46a5c4, exclusions 4a46bda8, buckets 4a495be8/4a49a8c4, Align nodes 4a4948f8), Trigger sets 4a44acec/4a49a5e8, registration 4a485848 with its eight listeners, and whole updates on registered sets are checked (447 reloads, 665151 Lock predicates, every Move and Trigger selected, 314 updates and 48 explained refusals over 56 worlds, 44 ARM boundaries); the ModExpires bucket is never cleared; point caches 4a48281c, Distance/Direction, newborn models, Enemy and fighter integration remain open; all 191 previous digests preserved'
    if 'move_points_results' in state:
        new+='; point caches 4a48281c behind 4a49505c/4a408db0 (Conditions, Tactics, Align, weapon and Effect points of every Move and Trigger), the point resolver 4a482df8 and the Conditions Distance 4a45a83c and Direction 4a459cdc are checked on four ModelScenes built by the original 4a49ecd0/4a493134 (173195 bindings, 25341 compared caches, 16152 predicates, 18768 resolved points, 117 whole updates, 38 ARM boundaries); a complete Fists fighter set no longer refuses KeyPressed, AnimationEnd, IntervalEnd or EveryFrame, and one Down+Kick press selects LowKick near and Sweep far; Event Conditions, Enemy, the child context class, sound Actions and fighter integration remain open'
    if 'move_sound_results' in state:
        new+='; the Action bodies Sound 4a4965b0, RandomSound 4a49661c and StopSound 4a496604 run in C up to the audio calls 4a2302e8/4a22e110: Voice tests 4a455fa8/4a4548dc, the name draw 4a454930 from the generator of the Move selector, frame Actions through the real gate 4a44eff8 and listener 4a49446c, event and Trigger Actions and whole updates (2365 Sound, 428 RandomSound and 10 StopSound source Actions, 9439 executed lists, 426 explained refusals, 374 updates, 26 ARM boundaries); LowKick, FrontKick, UpperCut and Sweep run all their Actions frame by frame without a refusal, and a RandomSound changes a later tied choice of the same update; sound files, channels and the mixer, HitEffect, SetCooldown, AddBullets, CreatePlayer, pending Move loading, Event Conditions, Enemy and fighter integration remain open; all 195 previous digests preserved'
    if 'fight_cycle_results' in state:
        new+='; the fight cycle without an enemy now runs whole: 4a49b21c from entry to return and 4a4165f4 up to the return of 4a489fa0 on two live fighters built by their original constructors, so a key press selects a Move, the next frame loads it, its frame Actions sound, the end of Uninterrupt draws the AI delay from the shared generator and AnimationEnd returns the stance (2876 compared frames, 157 started Moves, 23 different selected Moves, 3002544 compared nodes); hits, the enemy relation, physics Moves through 4a4950d4, newborn models, the recentering 4a40b66c and fighter/ remain open'
    if 'fight_pack_results' in state:
        new=new.replace('not connected to fighter preview','connected through fight_session.c').replace('not integrated into fighter','integrated through fight_session.c')
        new+='; the cycle runs in fighter/ on a prepared image of the 127 Moves and 9 Triggers the original selects for bare fists, keys enter at 4a408088/4a416d8c, and 2289 frames equal the original bit for bit, 809 of them repeated with the code inside the built application; one press in thirty is lost by the tick 4a48d124 in the original too; enemy relation, hits, AI, sound output and rounds remain open'
    if 'fight_enemy_results' in state:
        new=new.replace('; enemy relation, hits, AI, sound output and rounds remain open','')
        new+='; both fighters are linked as 4a49a1c4 links them: the Enemy side of 4a4853d0 (mods by 4a6fda74 twice), the direction 4a46b334, Conditions, Align and listeners about the enemy, throws, and the search for hits 4a409260/4a49a06c/4a48a188/4a21c0dc equal the original over 3688 whole frames and 24000 capsule pairs, 2188 frames repeated with the code inside the built application; 4a499d68, what a hit does, is cut out on both sides, so damage, HP, reactions, AI, sound output and rounds remain open'
    if 'fight_hit_results' in state:
        new=new.replace('; 4a499d68, what a hit does, is cut out on both sides, so damage, HP, reactions, AI, sound output and rounds remain open','')
        new+='; what a hit does, 4a499d68/4a499740/4a40fab0 whole: guard, critical roll, damage 4a4984f8, HP, shock with the generator seeded anew from the clock, combo, magic charge, events 6/7 with a nested Hit 4a45aeb8, reactions, falls 4a4950d4/4a4a0bd0 and both trackers equal the original over 4312 whole frames with 52 hits and 1200 damage formulas, 2712 frames repeated with the code inside the built application; Perks in a hit, AI, rounds, HUD and sound output remain open'
    if 'fight_round_results' in state:
        new=new.replace('; Perks in a hit, AI, rounds, HUD and sound output remain open','')
        new+='; the rounds of a fight: 4a4165f4 from entry to return with 4a4162c4, stages 4a409e4c, labels by their own timer 4a199260, stances brought under the camera by 4a40b66c, the round timer, winner (the player loses on time), slow motion 4a40a0e4, the next round from the model files and the end after two wins equal the original over 5794 whole frames of five fights, 3060 frames repeated with the code inside the built application; drawing, statistics and the equipment put on again between rounds are cut out; Perks in a hit, AI, HUD and sound output remain open'
    if 'fight_ai_results' in state:
        new=new.replace('; Perks in a hit, AI, HUD and sound output remain open','')
        new+='; a fighter that decides by itself: 4a4954dc with its delay, every Move open to a chained KeyPressed, the BeginnerCheat gate 4a488984, the inner selector 4a4872c0 from entry to return with Tactics conditions 4a46a5c4, the weighted draw 4a435a14 over numbers 4a4399d8 and the filter by equal Keys, and what a brain hears of started Moves with its draws (4a442580/4a442428/4a4422f0), with the Tactic Beginner loaded by 4a440fe4/4a42fbec (whole frames of five fights, ABI-equal digest); Perks in a hit, Tabular Tactics 4a449898, HUD, camera and sound output remain open'
    if 'fight-labels-validation.json' in manifest['reports']:
        from sf2_fight_labels_audit import audit_labels
        audit_labels(destination,manifest,state,verify)
    if (destination/'fight-pace-emulator.json').is_file():
        from sf2_fight_pace_audit import audit_pace
        audit_pace(destination,manifest,state,verify)
    if 'fight-bars-validation.json' in manifest['reports']:
        from sf2_fight_bars_audit import audit_bars
        audit_bars(destination,manifest,state,verify)
    if 'fight-timer-validation.json' in manifest['reports']:
        from sf2_fight_hud_audit import audit_hud
        audit_hud(destination,manifest,state,verify)
    if 'fight-camera-validation.json' in manifest['reports']:
        from sf2_fight_scene_audit import audit_scene
        audit_scene(destination,manifest,state,verify)
    if 'fight-results-validation.json' in manifest['reports']:
        from sf2_fight_results_audit import audit_results
        audit_results(destination,manifest,state,verify)
    if 'fight-sparks-validation.json' in manifest['reports']:
        from sf2_fight_effects_audit import audit_effects
        audit_effects(destination,manifest,state,verify)
    if 'fight-perks-validation.json' in manifest['reports']:
        from sf2_fight_battles_audit import audit_battles
        audit_battles(destination,manifest,state,verify)
    state['limitations'].insert(2,new)
    audit=dict(status='passed',reports=len(manifest['reports']),
        distinct_source_and_implementation_files=len(checked),artifacts=len(manifest['artifacts']),
        unchanged_gui_reports=len(state['current_gui_passes']),prepared_catalogs_checked=True,
        gui_binary_identical=True,engine_checkpoint_sha256=checkpoint,app_sha256=app,
        checked_files=dict(sorted(checked.items())))
    state['checkpoint_audit']={k:v for k,v in audit.items() if k not in ('status','checked_files','engine_checkpoint_sha256','app_sha256')}
    for directory in (destination,build):
        (directory/'checkpoint-audit.json').write_text(json.dumps(audit,indent=2)+'\n')
        (directory/'latest-state.json').write_text(json.dumps(state,indent=2)+'\n')
    print(f"PASS audit: {audit['reports']} reports, {len(checked)} source/workflow files, {audit['artifacts']} artifacts; identical GUI binary")


if __name__=='__main__':main()
