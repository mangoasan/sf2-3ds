DEVKITARM ?= $(DEVKITPRO)/devkitARM
CC := $(DEVKITARM)/bin/arm-none-eabi-gcc
CXX := $(DEVKITARM)/bin/arm-none-eabi-g++
CTRULIB := $(DEVKITPRO)/libctru
ARCH := -march=armv6k -mtune=mpcore -marm -mfpu=vfp -mfloat-abi=hard -mtp=soft -mno-unaligned-access
COMMON := $(ARCH) -O2 -g -Wall -Wextra -Werror -ffp-contract=off -fno-fast-math -fno-builtin-sin -fno-builtin-cos -D__3DS__ -Iengine/include -I$(CTRULIB)/include -I$(DEVKITPRO)/portlibs/3ds/include
ENGINE_NAMES := animation vector animation_working animation_step animation_mirror animation_align animation_player animation_wall interval interval_dispatch rotation attack action scene model_scene pose_loop input_keys input_history input_dispatch model_frame model_animation model_play move_transition random move_select move_inner move_model_conditions move_event move_context move_context_prepare move_context_manager move_candidate_producer move_action_producer move_event_dispatch move_manager_update move_registration move_points move_sound fight_contact fight_child fight_cycle fight_pack fight_session item perk perk_expression perk_lifetime perk_numeric perk_interpreter perk_queries perk_context perk_handlers perk_trigger perk_modifier perk_manager perk_rating fight_cooldown pow2 fight_hit fight_hit_data battle_rules fight_round fight_ai fight_labels fight_bars fight_timer fight_marks fight_panel fight_messages fight_names sound_mixer sine fight_camera camera_follow fight_results fight_style arctan fight_sparks scene_effects fight_arrow fight_perks fight_tactic_table fight_triggers data_tree film account quest achievements reward shop perk_tree model_join fight_attributes fight_player difficulty forge ascension
OBJECTS := $(addprefix obj/,$(addsuffix .o,$(ENGINE_NAMES))) obj/main.o obj/fighter_shbin.o
TARGET := sf2-fighter-preview

.PHONY: all
all: $(TARGET).3dsx

obj:
	mkdir -p $@

obj/%.o: engine/src/%.c $(wildcard engine/include/sf2/*.h) | obj
	$(CC) $(COMMON) -std=c11 -Wconversion -c $< -o $@

# one recipe for both files: with -j two targets in one rule would run it twice
obj/fighter_shbin.h: obj/fighter_shbin.o ;
obj/fighter_shbin.o: source/fighter.v.pica | obj
	$(DEVKITPRO)/tools/bin/picasso -o obj/fighter.shbin $<
	$(DEVKITPRO)/tools/bin/bin2s -a 4 -H obj/fighter_shbin.h obj/fighter.shbin | $(CC) $(ARCH) -x assembler -c - -o obj/fighter_shbin.o

obj/main.o: source/main.cpp obj/fighter_shbin.h $(wildcard source/*.h) $(wildcard engine/include/sf2/*.h) | obj
	$(CXX) $(COMMON) -Iobj -D_DEFAULT_SOURCE -std=c++17 -fno-exceptions -fno-rtti -c $< -o $@

$(TARGET).elf: $(OBJECTS) 3dsx-armv6k.specs
	$(CXX) $(ARCH) -specs=3dsx-armv6k.specs -Wl,-Map,$(TARGET).map $(OBJECTS) -L$(CTRULIB)/lib -L$(DEVKITPRO)/portlibs/3ds/lib -lmad -llzma -lz -lcitro2d -lcitro3d -lctru -lm -o $@
	$(DEVKITARM)/bin/arm-none-eabi-readelf -A $@ > $(TARGET).attributes
	$(DEVKITARM)/bin/arm-none-eabi-size $@

$(TARGET).smdh:
	$(DEVKITPRO)/tools/bin/smdhtool --create "Shadow Fight 2" "Shadow Fight 2" "Nekki" $(CTRULIB)/default_icon.png $@

$(TARGET).3dsx: $(TARGET).elf $(TARGET).smdh
	$(DEVKITPRO)/tools/bin/3dsxtool $< $@ --smdh=$(TARGET).smdh --romfs=romfs

.PHONY: universal
universal: $(TARGET).elf $(TARGET).smdh
	$(DEVKITPRO)/tools/bin/3dsxtool $(TARGET).elf ShadowFight2-universal.3dsx --smdh=$(TARGET).smdh
