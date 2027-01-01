CC := $(DEVKITARM)/bin/arm-none-eabi-gcc
AR := $(DEVKITARM)/bin/arm-none-eabi-ar
OBJDUMP := $(DEVKITARM)/bin/arm-none-eabi-objdump
READELF := $(DEVKITARM)/bin/arm-none-eabi-readelf
SIZE := $(DEVKITARM)/bin/arm-none-eabi-size
OUT := out
ARCH := -march=armv6k -mtune=mpcore -marm -mfpu=vfp -mfloat-abi=softfp -mno-unaligned-access
CFLAGS := $(ARCH) -std=c11 -O2 -g -Wall -Wextra -Werror -Wconversion \
          -fno-fast-math -ffp-contract=off -ffreestanding -fno-builtin -Iinclude
HARD_ARCH := $(filter-out -mfloat-abi=softfp,$(ARCH)) -mfloat-abi=hard -mtp=soft
HARD_CFLAGS := $(filter-out -mfloat-abi=softfp,$(CFLAGS)) -mfloat-abi=hard -mtp=soft
ENGINE_NAMES := animation vector animation_working animation_step animation_mirror animation_align animation_player animation_wall interval interval_dispatch rotation attack action action_payload bullets item item_resolve item_data model_assets perk perk_expression perk_lifetime perk_numeric perk_interpreter perk_queries perk_context perk_handlers perk_trigger perk_modifier perk_manager perk_rating fight_cooldown fight_zoom fight_shake fight_pause_end scene_timers scene_visibility sprite_dirty camera_follow camera_caller scene_zoom scene model_scene pose_loop input_keys input_history input_dispatch model_frame model_animation model_play move_transition random move_select move_inner move_model_conditions move_event move_context move_context_prepare move_context_manager move_candidate_producer move_action_producer move_event_dispatch move_manager_update move_registration move_points move_sound fight_contact fight_cycle fight_child fight_pack fight_session pow2 fight_hit fight_hit_data battle_rules fight_round fight_ai fight_labels fight_bars fight_timer fight_marks fight_panel fight_messages fight_names sound_mixer sine fight_camera fight_results fight_style arctan fight_sparks scene_effects fight_arrow fight_perks fight_tactic_table fight_triggers data_tree fight_attributes
HARD_OBJECTS := $(addprefix $(OUT)/hard_,$(addsuffix .o,$(ENGINE_NAMES)))

.PHONY: all
all: $(OUT)/libsf2-animation.a $(OUT)/libsf2-engine.a $(OUT)/sf2-animation-armv6k.elf \
     $(OUT)/libsf2-engine-hardfp.a $(OUT)/sf2-engine-hardfp.elf

$(OUT):
	mkdir -p $@

$(OUT)/animation.o: src/animation.c include/sf2/animation.h include/sf2/vector.h include/sf2/guest_layout.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/vector.o: src/vector.c include/sf2/vector.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/scene_visibility.o: src/scene_visibility.c include/sf2/scene_visibility.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/sprite_dirty.o: src/sprite_dirty.c include/sf2/sprite_dirty.h include/sf2/scene_visibility.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/scene_zoom.o: src/scene_zoom.c include/sf2/scene_zoom.h include/sf2/fight_zoom.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/camera_caller.o: src/camera_caller.c include/sf2/camera_caller.h include/sf2/camera_follow.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/camera_follow.o: src/camera_follow.c include/sf2/camera_follow.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/scene.o: src/scene.c include/sf2/scene.h include/sf2/vector.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/model_scene.o: src/model_scene.c include/sf2/model_scene.h include/sf2/scene.h include/sf2/vector.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/input_history.o: src/input_history.c include/sf2/input_history.h include/sf2/input_keys.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/input_dispatch.o: src/input_dispatch.c include/sf2/input_dispatch.h include/sf2/input_history.h include/sf2/input_keys.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/model_frame.o: src/model_frame.c include/sf2/model_frame.h include/sf2/pose_loop.h include/sf2/input_history.h include/sf2/input_keys.h include/sf2/animation_player.h include/sf2/model_scene.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/model_animation.o: src/model_animation.c include/sf2/model_animation.h include/sf2/pose_loop.h include/sf2/animation.h include/sf2/animation_step.h include/sf2/animation_player.h include/sf2/scene.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/model_play.o: src/model_play.c include/sf2/model_play.h include/sf2/model_animation.h include/sf2/model_frame.h include/sf2/pose_loop.h include/sf2/input_history.h include/sf2/animation.h include/sf2/animation_step.h include/sf2/animation_player.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/move_transition.o: src/move_transition.c include/sf2/move_transition.h include/sf2/model_play.h include/sf2/model_animation.h include/sf2/model_frame.h include/sf2/pose_loop.h include/sf2/input_history.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/random.o: src/random.c include/sf2/random.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/move_select.o: src/move_select.c include/sf2/move_select.h include/sf2/random.h include/sf2/move_transition.h include/sf2/model_play.h include/sf2/model_animation.h include/sf2/model_frame.h include/sf2/pose_loop.h include/sf2/input_history.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/move_inner.o: src/move_inner.c include/sf2/move_inner.h include/sf2/move_select.h include/sf2/move_transition.h include/sf2/input_keys.h include/sf2/model_play.h include/sf2/model_animation.h include/sf2/model_frame.h include/sf2/pose_loop.h include/sf2/input_history.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/move_model_conditions.o: src/move_model_conditions.c include/sf2/move_model_conditions.h include/sf2/move_transition.h include/sf2/input_keys.h include/sf2/model_play.h include/sf2/model_animation.h include/sf2/model_frame.h include/sf2/pose_loop.h include/sf2/input_history.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/move_context.o: src/move_context.c include/sf2/move_context.h include/sf2/move_transition.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/move_context_prepare.o: src/move_context_prepare.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/move_context_manager.o: src/move_context_manager.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/move_action_producer.o: src/move_action_producer.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/move_event_dispatch.o: src/move_event_dispatch.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/move_manager_update.o: src/move_manager_update.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/move_registration.o: src/move_registration.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/move_points.o: src/move_points.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/move_sound.o: src/move_sound.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_contact.o: src/fight_contact.c include/sf2/fight_contact.h include/sf2/model_scene.h include/sf2/scene.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_child.o: src/fight_child.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_cycle.o: src/fight_cycle.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/battle_rules.o: src/battle_rules.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_pack.o: src/fight_pack.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_session.o: src/fight_session.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/pow2.o: src/pow2.c include/sf2/pow2.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_hit.o: src/fight_hit.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_hit_data.o: src/fight_hit_data.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_attributes.o: src/fight_attributes.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_round.o: src/fight_round.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_labels.o: src/fight_labels.c include/sf2/fight_labels.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_bars.o: src/fight_bars.c include/sf2/fight_bars.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_timer.o: src/fight_timer.c include/sf2/fight_timer.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_marks.o: src/fight_marks.c include/sf2/fight_marks.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_panel.o: src/fight_panel.c include/sf2/fight_panel.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_messages.o: src/fight_messages.c include/sf2/fight_messages.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_names.o: src/fight_names.c include/sf2/fight_names.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_style.o: src/fight_style.c include/sf2/fight_style.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_results.o: src/fight_results.c include/sf2/fight_results.h include/sf2/fight_names.h include/sf2/fight_timer.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/sound_mixer.o: src/sound_mixer.c include/sf2/sound_mixer.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/sine.o: src/sine.c include/sf2/sine.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/arctan.o: src/arctan.c include/sf2/arctan.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_sparks.o: src/fight_sparks.c include/sf2/fight_sparks.h include/sf2/arctan.h include/sf2/random.h include/sf2/sine.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/scene_effects.o: src/scene_effects.c include/sf2/scene_effects.h include/sf2/sine.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_arrow.o: src/fight_arrow.c include/sf2/fight_arrow.h include/sf2/fight_camera.h include/sf2/sine.h include/sf2/camera_follow.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_perks.o: src/fight_perks.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_camera.o: src/fight_camera.c include/sf2/fight_camera.h include/sf2/sine.h include/sf2/camera_follow.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_tactic_table.o: src/fight_tactic_table.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_triggers.o: src/fight_triggers.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/data_tree.o: src/data_tree.c include/sf2/data_tree.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_ai.o: src/fight_ai.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/move_candidate_producer.o: src/move_candidate_producer.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/move_event.o: src/move_event.c include/sf2/move_event.h include/sf2/move_transition.h include/sf2/input_keys.h include/sf2/model_play.h include/sf2/model_animation.h include/sf2/model_frame.h include/sf2/pose_loop.h include/sf2/input_history.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/input_keys.o: src/input_keys.c include/sf2/input_keys.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/pose_loop.o: src/pose_loop.c include/sf2/pose_loop.h include/sf2/animation_player.h include/sf2/animation_step.h include/sf2/interval.h include/sf2/action.h include/sf2/attack.h include/sf2/model_scene.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/animation_working.o: src/animation_working.c include/sf2/animation.h include/sf2/vector.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/animation_step.o: src/animation_step.c include/sf2/animation_step.h include/sf2/scene.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/animation_mirror.o: src/animation_mirror.c include/sf2/animation_step.h include/sf2/scene.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/animation_align.o: src/animation_align.c include/sf2/animation_step.h include/sf2/scene.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/animation_player.o: src/animation_player.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/animation_wall.o: src/animation_wall.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/interval.o: src/interval.c include/sf2/interval.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/interval_dispatch.o: src/interval_dispatch.c include/sf2/interval_dispatch.h include/sf2/interval.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/rotation.o: src/rotation.c include/sf2/rotation.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/attack.o: src/attack.c include/sf2/attack.h include/sf2/interval.h include/sf2/scene.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/action.o: src/action.c include/sf2/action.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/action_payload.o: src/action_payload.c include/sf2/action_payload.h include/sf2/action.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/bullets.o: src/bullets.c include/sf2/bullets.h include/sf2/action_payload.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/item.o: src/item.c include/sf2/item.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/item_resolve.o: src/item_resolve.c include/sf2/item_resolve.h include/sf2/item.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/item_data.o: src/item_data.c include/sf2/item_data.h include/sf2/item.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/model_assets.o: src/model_assets.c include/sf2/model_assets.h include/sf2/item_resolve.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/perk.o: src/perk.c include/sf2/perk.h include/sf2/item.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/perk_expression.o: src/perk_expression.c include/sf2/perk_expression.h include/sf2/perk.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/perk_lifetime.o: src/perk_lifetime.c include/sf2/perk_lifetime.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/perk_numeric.o: src/perk_numeric.c include/sf2/perk_numeric.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/perk_interpreter.o: src/perk_interpreter.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/perk_queries.o: src/perk_queries.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/perk_context.o: src/perk_context.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/perk_handlers.o: src/perk_handlers.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/perk_trigger.o: src/perk_trigger.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/perk_modifier.o: src/perk_modifier.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/perk_manager.o: src/perk_manager.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/perk_rating.o: src/perk_rating.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_cooldown.o: src/fight_cooldown.c include/sf2/fight_cooldown.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_zoom.o: src/fight_zoom.c include/sf2/fight_zoom.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_shake.o: src/fight_shake.c include/sf2/fight_shake.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/fight_pause_end.o: src/fight_pause_end.c include/sf2/fight_pause_end.h include/sf2/fight_shake.h include/sf2/animation.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/scene_timers.o: src/scene_timers.c include/sf2/scene_timers.h include/sf2/fight_pause_end.h include/sf2/fight_shake.h | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/arm_text_runtime.o: tests/arm_text_runtime.c | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/hard_arm_text_runtime.o: tests/arm_text_runtime.c | $(OUT)
	$(CC) $(HARD_CFLAGS) -c $< -o $@

$(OUT)/arm_memory.o: tests/arm_memory.c | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/hard_%.o: src/%.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(HARD_CFLAGS) -c $< -o $@

$(OUT)/hard_arm_memory.o: tests/arm_memory.c | $(OUT)
	$(CC) $(HARD_CFLAGS) -c $< -o $@

$(OUT)/libsf2-engine-hardfp.a: $(HARD_OBJECTS)
	$(AR) rcsD $@ $^

$(OUT)/sf2-engine-hardfp.elf: $(HARD_OBJECTS) $(OUT)/hard_arm_memory.o $(OUT)/hard_arm_text_runtime.o $(OUT)/hard_condition_bridge.o $(OUT)/hard_modifier_bridge.o
	$(CC) $(HARD_ARCH) -nostdlib -Wl,-Ttext=0x00100000,-e,sf2_anim_open \
	    -Wl,-Map,$(OUT)/sf2-engine-hardfp.map $^ -Wl,--start-group -lm -lc -lnosys -lgcc -Wl,--end-group -o $@
	$(OBJDUMP) -d $@ > $(OUT)/sf2-engine-hardfp.disasm
	$(READELF) -A $@ > $(OUT)/sf2-engine-hardfp.attributes
	$(SIZE) $@

$(OUT)/libsf2-animation.a: $(OUT)/animation.o $(OUT)/vector.o $(OUT)/animation_working.o $(OUT)/animation_step.o $(OUT)/animation_mirror.o $(OUT)/animation_align.o $(OUT)/animation_player.o $(OUT)/animation_wall.o $(OUT)/rotation.o
	$(AR) rcsD $@ $^

$(OUT)/libsf2-engine.a: $(addprefix $(OUT)/,$(addsuffix .o,$(ENGINE_NAMES)))
	$(AR) rcsD $@ $^

$(OUT)/modifier_bridge.o: tests/perk_modifier_bridge.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/hard_modifier_bridge.o: tests/perk_modifier_bridge.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(HARD_CFLAGS) -c $< -o $@

$(OUT)/condition_bridge.o: tests/perk_condition_bridge.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(CFLAGS) -c $< -o $@

$(OUT)/hard_condition_bridge.o: tests/perk_condition_bridge.c $(wildcard include/sf2/*.h) | $(OUT)
	$(CC) $(HARD_CFLAGS) -c $< -o $@

$(OUT)/sf2-animation-armv6k.elf: $(addprefix $(OUT)/,$(addsuffix .o,$(ENGINE_NAMES))) $(OUT)/arm_memory.o $(OUT)/arm_text_runtime.o $(OUT)/condition_bridge.o $(OUT)/modifier_bridge.o
	$(CC) $(ARCH) -nostdlib -Wl,-Ttext=0x00100000,-e,sf2_anim_open \
	    -Wl,-Map,$(OUT)/sf2-animation-armv6k.map $^ -Wl,--start-group -lm -lc -lnosys -lgcc -Wl,--end-group -o $@
	$(OBJDUMP) -d $@ > $(OUT)/sf2-animation-armv6k.disasm
	$(READELF) -A $@ > $(OUT)/sf2-animation-armv6k.attributes
	$(SIZE) $@
