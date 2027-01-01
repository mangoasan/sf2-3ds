#include <assert.h>
#include <string.h>
#include "sf2/move_context_manager.h"

int main(void) {
    Sf2InputHistory inputs[2];
    Sf2MoveContextOwnedModel owned[2] = {0};
    for (unsigned i=0;i<2;++i) {
        sf2_input_history_init(&inputs[i]);
        owned[i].model.input=&inputs[i]; owned[i].model.class_kind=1;
        owned[i].model.health_key_initialized=1;
    }
    Sf2MoveContextOwnedModel *models[]={&owned[1],&owned[0],&owned[1]};
    Sf2MoveContextFightPrepared *slots[4]={0};
    Sf2MoveContextManager manager={models,3,slots,0,4};
    Sf2PerkManager perks={0}; Sf2PerkModFight fight={0};perks.fight=&fight;
    Sf2InputNotification notice;
    assert(sf2_input_history_press(&inputs[1],13,&notice)==SF2_ANIM_OK);
    assert(sf2_move_context_manager_prepare(&manager,&perks)==SF2_ANIM_OK);
    assert(manager.context_count==3 && slots[0]==slots[2] && slots[1]!=slots[0]);
    assert(slots[0]==&owned[1].context && slots[1]==&owned[0].context);
    assert(slots[0]->prepared.condition.keys==&owned[1].context.prepared.key_view);
    assert(slots[0]->prepared.key_view.tap.count==1);
    Sf2MoveContextOwnedModel saved[2];memcpy(saved,owned,sizeof saved);
    manager.model_count=0;
    assert(sf2_move_context_manager_prepare(&manager,0)==SF2_ANIM_OK);
    assert(!manager.context_count && manager.context_capacity==4 && manager.contexts==slots);
    assert(!memcmp(saved,owned,sizeof saved));
    manager.model_count=3;manager.context_capacity=2;
    Sf2MoveContextManager before=manager;
    assert(sf2_move_context_manager_prepare(&manager,0)==SF2_ANIM_RANGE);
    assert(!memcmp(&before,&manager,sizeof before) && !memcmp(saved,owned,sizeof saved));
    manager.context_capacity=4;
    owned[0].model.enemy=&owned[1].model;
    assert(sf2_move_context_manager_prepare(&manager,0)==SF2_ANIM_UNSUPPORTED);
    assert(manager.context_count==3 && slots[0]==&owned[1].context && slots[1]==&owned[0].context && !slots[2]);
    assert(!memcmp(&saved[0].context,&owned[0].context,sizeof owned[0].context));
    models[1]=0;before=manager;
    assert(sf2_move_context_manager_prepare(&manager,0)==SF2_ANIM_ARGUMENT);
    assert(!memcmp(&before,&manager,sizeof before));
    assert(sf2_move_context_manager_prepare(0,0)==SF2_ANIM_ARGUMENT);
    return 0;
}
