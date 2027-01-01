#include "sf2/move_action_producer.h"

#include <stdio.h>
#include <string.h>

static uint32_t encode_checksum(uint32_t word0)
{
    float f;
    memcpy(&f, &word0, 4u);
    int32_t v;
    if (f != f) v = 0;
    else if (f >= 2147483648.0f) v = 0x7fffffff;
    else if (f <= -2147483648.0f) v = -0x7fffffff - 1;
    else v = (int32_t)f;
    float back = (float)(v >> 4);
    uint32_t bits;
    memcpy(&bits, &back, 4u);
    return ((bits & 0xffu) << 24) | ((bits & 0xff00u) << 8) |
           ((bits & 0xff0000u) >> 8) | ((bits & 0xff000000u) >> 24);
}

static void init_owned(Sf2MoveContextOwnedModel *o, Sf2InputHistory *in, uint32_t actor)
{
    memset(o, 0, sizeof(*o));
    sf2_input_history_init(in);
    o->model.input = in;
    o->model.class_kind = 1u;
    o->model.health_key = 0x12345678u;
    o->model.health_key_initialized = 1u;
    uint32_t hp = 0x42c80000u; /* 100.0f */
    o->model.health_words[0] = hp ^ o->model.health_key;
    o->model.health_words[1] = encode_checksum(o->model.health_words[0]);
    o->model.max_health = 100.0f;
    o->model.round_stage = 2;
    o->model.sign = 1;
    o->actor = actor;
}

int main(void)
{
    Sf2MoveContextOwnedModel owned;
    Sf2InputHistory input;
    init_owned(&owned, &input, 1u);
    Sf2MoveContextOwnedModel *models[] = { &owned };
    Sf2MoveContextFightPrepared *contexts[1];
    Sf2MoveContextManager manager = {models, 1u, contexts, 0u, 1u};
    if (sf2_move_context_manager_prepare(&manager, 0) != SF2_ANIM_OK) return 1;
    Sf2MoveProducerModel model = {0}; model.owner = &owned;
    Sf2MoveProducerEvent event = {0}; event.base.type = 2u;
    event.base.chained = 1u; event.source = &model;
    Sf2MoveProducerEventSpec specs[2] = {0};
    for (uint32_t i=0; i<2u; ++i) {
        specs[i].spec.type = 2u; specs[i].spec.player = 1u; specs[i].id = i+1u;
    }
    Sf2MoveActionTrigger trigger = {specs, 2u, 0, 0u, 1u};
    const Sf2MoveActionTrigger *triggers[] = {&trigger, &trigger};
    Sf2MoveActionQueueItem items[8];
    Sf2MoveActionQueue queue = {items, 0u, 8u};
    Sf2MoveActionProducerStats stats;
    if (sf2_move_actions_produce(&manager,0u,&model,&event,triggers,2u,&queue,&stats)) return 2;
    if (queue.count != 4u || stats.queued != 4u || stats.chained_key_resets != 4u ||
        owned.context.prepared.condition.keys_check != 1u) return 3;
    for (uint32_t i=0;i<queue.count;++i)
        if (items[i].trigger != &trigger || items[i].model != &model) return 4;
    queue.capacity = queue.count;
    if (sf2_move_actions_produce(&manager,0u,&model,&event,triggers,2u,&queue,0) != SF2_ANIM_RANGE) return 5;
    if (owned.context.prepared.condition.keys_check != 1u || queue.count != 4u) return 6;
    owned.model.enemy = &owned.model;
    if (sf2_move_actions_produce(&manager,0u,&model,&event,triggers,2u,&queue,0) != SF2_ANIM_UNSUPPORTED) return 7;
    puts("test_move_action_producer: PASS");
    return 0;
}
