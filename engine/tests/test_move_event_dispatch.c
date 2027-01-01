#include "sf2/move_event_dispatch.h"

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

static void init_owned(Sf2MoveContextOwnedModel *o, Sf2InputHistory *in, uint32_t actor,
                       const Sf2MoveTextList *anim_list)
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
    o->model.names.move_names = anim_list;
    o->actor = actor;
}

int main(void)
{
    /* Verify bucket index mapping matches 0x4a495c5c / 0x4a495d7c. */
    const uint32_t expect_idx[17] = {
        0u, 1u, 2u, 3u, 0u, 0u, 8u, 9u, 0u, 4u, 5u, 6u, 7u, 10u, 11u, 12u, 0u
    };
    for (uint32_t c = 0u; c < 17u; ++c)
        if (sf2_move_event_bucket_index(c) != expect_idx[c]) return 1;
    if (sf2_move_event_bucket_index(0xffffffffu) != 0u) return 2;

    Sf2MoveText anim_kick = {"FrontKick", 9u};
    Sf2MoveTextList anim_list = {&anim_kick, 1u};
    Sf2MoveContextOwnedModel owned0;
    Sf2InputHistory input0;
    init_owned(&owned0, &input0, 1u, &anim_list);

    /* Duplicate model pointer in manager list: [owned0, owned0]. */
    Sf2MoveContextOwnedModel *owned_list[] = { &owned0, &owned0 };
    Sf2MoveContextFightPrepared *contexts[2];
    Sf2MoveContextManager manager = {owned_list, 2u, contexts, 0u, 2u};
    if (sf2_move_context_manager_prepare(&manager, 0) != SF2_ANIM_OK) return 3;

    Sf2MoveProducerModel pmodel0 = {0};
    pmodel0.owner = &owned0;

    /* Move in AnimationEnd bucket (slot 5) sets ctx->moves = {"FrontKick"},
     * which the Actions Trigger in the same bucket immediately observes via $Move! */
    Sf2MoveSelectMove sel_move = {0};
    Sf2MoveProducerEventSpec mv_spec = {0};
    mv_spec.spec.type = 10u; /* AnimationEnd */
    mv_spec.spec.player = 1u;
    mv_spec.id = 101u;
    Sf2MoveProducerMove mv = {0};
    mv.select = &sel_move;
    mv.names.items = &anim_kick;
    mv.names.count = 1u;
    mv.events = &mv_spec;
    mv.event_count = 1u;
    mv.word_80 = 0x55u;

    Sf2MoveProducerEventSpec tr_spec = {0};
    tr_spec.spec.type = 10u; /* AnimationEnd */
    tr_spec.spec.name = (Sf2MoveText){"$Move", 5u};
    tr_spec.spec.player = 1u;
    tr_spec.id = 201u;
    Sf2MoveActionTrigger tr = {&tr_spec, 1u, 0, 0u, 1u};
    const Sf2MoveActionTrigger *tr_list[] = { &tr, &tr };

    /* Base bucket (slot 0) has a Move/Trigger to confirm switch-miss visits base bucket. */
    Sf2MoveProducerEventSpec base_spec = {0};
    base_spec.spec.type = 4u; /* RoundStart -> returns 0 in matcher */
    base_spec.spec.player = 2u; /* skipped for source==model */
    base_spec.id = 301u;
    Sf2MoveActionTrigger base_tr = {&base_spec, 1u, 0, 0u, 2u};
    const Sf2MoveActionTrigger *base_tr_list[] = { &base_tr };

    Sf2MoveDispatchModel dm0;
    memset(&dm0, 0, sizeof(dm0));
    dm0.model = &pmodel0;
    dm0.word_228 = 0xdeadbeefu;
    dm0.word_22c = 0xfeedfaceu;
    dm0.move_buckets[5u] = (Sf2MoveEventMoveBucket){&mv, 1u};
    dm0.trigger_buckets[5u] = (Sf2MoveEventTriggerBucket){tr_list, 2u};
    dm0.trigger_buckets[0u] = (Sf2MoveEventTriggerBucket){base_tr_list, 1u};

    Sf2MoveDispatchModel *dmodels[] = { &dm0, &dm0 };

    Sf2MoveCandidate cbuf_items0[4], cbuf_items1[4];
    Sf2MoveCandidateBuffer cbuffs[2] = {
        {cbuf_items0, 2u, 4u}, /* pre-populated stale counts must be cleared */
        {cbuf_items1, 1u, 4u}
    };
    Sf2MoveCandidateTable ctable = {cbuffs, 2u, 2u};
    Sf2MoveActionQueueItem qitems[16];
    Sf2MoveActionQueue queue = {qitems, 0u, 16u};
    Sf2MoveEventDispatchStats stats;

    /* 1) Empty events: clears candidates to model_count, does NOT clear word_228/word_22c. */
    if (sf2_move_event_dispatch(&manager, dmodels, 2u, 0, 0u, &ctable, &queue, &stats) != SF2_ANIM_OK)
        return 4;
    if (ctable.count != 2u || cbuffs[0].count != 0u || cbuffs[1].count != 0u ||
        dm0.word_228 != 0xdeadbeefu || dm0.word_22c != 0xfeedfaceu ||
        stats.events_processed != 0u || stats.model_visits != 0u)
        return 5;

    /* 2) Dispatch AnimationEnd + RoundStart (switch miss -> base bucket) + AnimationEnd (dedup). */
    Sf2MoveProducerEvent ev_anim = {0};
    ev_anim.base.type = 10u;
    ev_anim.source = &pmodel0;
    Sf2MoveProducerEvent ev_miss = {0};
    ev_miss.base.type = 4u;
    ev_miss.source = &pmodel0;
    const Sf2MoveProducerEvent *events[] = { &ev_anim, &ev_miss, &ev_anim };

    if (sf2_move_event_dispatch(&manager, dmodels, 2u, events, 3u, &ctable, &queue, &stats) != SF2_ANIM_OK)
        return 6;

    /* word_228/word_22c cleared; each model_index got 1 deduped Move candidate;
     * Actions got 2 triggers x 2 model visits x 2 AnimationEnd events = 8 queued items;
     * base bucket visited for ev_miss on both model visits (2 player_skips). */
    if (dm0.word_228 != 0u || dm0.word_22c != 0u) return 7;
    if (cbuffs[0].count != 1u || cbuffs[1].count != 1u) return 8;
    if (queue.count != 8u || stats.actions_queued != 8u) return 9;
    if (stats.move_stats.dedup_skips != 2u) return 10;
    if (stats.move_bucket_base_hits != 2u || stats.trigger_bucket_base_hits != 2u) return 11;
    if (stats.action_stats.player_skips != 2u) return 12;

    /* 3) Capacity refusal on candidate table before writes. */
    ctable.capacity = 1u;
    ctable.count = 1u;
    if (sf2_move_event_dispatch(&manager, dmodels, 2u, events, 3u, &ctable, &queue, 0) != SF2_ANIM_RANGE)
        return 13;
    ctable.capacity = 2u;

    /* 4) Enemy refusal before writes. */
    owned0.model.enemy = &owned0.model;
    dm0.word_228 = 0x1234u;
    if (sf2_move_event_dispatch(&manager, dmodels, 2u, events, 3u, &ctable, &queue, 0) != SF2_ANIM_UNSUPPORTED)
        return 14;
    if (dm0.word_228 != 0x1234u || cbuffs[0].count != 1u) return 15;

    puts("test_move_event_dispatch: PASS");
    return 0;
}
