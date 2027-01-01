#include <assert.h>
#include <string.h>
#include "sf2/move_context_fight.h"

int main(void) {
    Sf2InputHistory input; sf2_input_history_init(&input);
    Sf2InputNotification notice;
    assert(sf2_input_history_press(&input, 13u, &notice) == SF2_ANIM_OK);
    Sf2MoveContextModel model = {0};
    model.input = &input; model.class_kind = 1u; model.health_key_initialized = 1u;
    Sf2PerkModData data = {0};
    data.perk_name = (Sf2ItemText){"Perk",4};
    data.payload.name = (Sf2ItemText){"Flag",4};
    data.payload.tag = (Sf2ItemText){"ModFlag",7};
    Sf2PerkModRecord mine = {0}, other = {0};
    mine.data = other.data = &data; mine.target = 7u; other.target = 8u;
    Sf2PerkModRecord *records[] = {&other, &mine, &mine};
    Sf2PerkModPerkState state = {0};
    state.active = (Sf2PerkModState){records,3,3};
    Sf2PerkModPerkState *states[] = {&state};
    Sf2PerkActorEntry entry = {0}; entry.states = states; entry.state_count = entry.state_capacity = 1;
    Sf2PerkActorEntry *entries[] = {&entry};
    Sf2PerkModFight fight = {0}; fight.retired = (Sf2PerkModState){records,3,3};
    Sf2PerkManager manager = {0}; manager.fight = &fight;
    manager.actors = entries; manager.actor_count = manager.actor_capacity = 1;
    Sf2PerkModDescription active[3], retired[3]; Sf2MoveMod mods[3];
    Sf2MoveContextModStorage storage = {active,3,retired,3,mods,3};
    Sf2MoveContextFightPrepared out = {0};
    out.active[1].items = active; out.retired[1].items = retired;
    out.active[1].count = out.retired[1].count = out.prepared.condition.mods[1].count = 3;
    assert(sf2_move_context_prepare_fight(&out,&model,&manager,7u,&storage) == SF2_ANIM_OK);
    assert(out.active[0].count == 2 && out.retired[0].count == 2);
    assert(active[0].third_text.data == data.payload.tag.data);
    assert(retired[0].third_text.data == data.payload.name.data);
    assert(out.prepared.condition.mods[0].items == mods && out.prepared.condition.mods[0].count == 2);
    assert(mods[1].name.data == data.payload.name.data);
    assert(out.active[1].items == active && out.retired[1].items == retired);
    assert(!out.active[1].count && !out.retired[1].count && !out.prepared.condition.mods[1].count);
    assert(out.prepared.condition.keys == &out.prepared.key_view);
    Sf2MoveContextFightPrepared before = out; Sf2InputHistory input_before = input;
    storage.mod_capacity = 1;
    assert(sf2_move_context_prepare_fight(&out,&model,&manager,7u,&storage) == SF2_ANIM_RANGE);
    assert(!memcmp(&out,&before,sizeof out) && !memcmp(&input,&input_before,sizeof input));
    storage.mod_capacity = 3; model.enemy = &model;
    assert(sf2_move_context_prepare_fight(&out,&model,&manager,7u,&storage) == SF2_ANIM_UNSUPPORTED);
    assert(!memcmp(&out,&before,sizeof out)); model.enemy = 0;
    state.active.count = fight.retired.count = 0;
    assert(sf2_move_context_prepare_fight(&out,&model,&manager,7u,&storage) == SF2_ANIM_OK);
    assert(!out.active[0].count && !out.retired[0].count && !out.prepared.condition.mods[0].count);
    return 0;
}
