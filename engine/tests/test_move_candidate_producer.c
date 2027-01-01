#include "sf2/move_candidate_producer.h"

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
    Sf2MoveContextOwnedModel owned[3];
    Sf2InputHistory inputs[3];
    for (uint32_t i = 0; i < 3u; ++i) init_owned(&owned[i], &inputs[i], i + 1u);

    const Sf2MoveContextModel *children[2] = { &owned[1].model, &owned[2].model };
    owned[0].model.parent = &owned[1].model;
    owned[0].model.children = children;
    owned[0].model.child_count = 2u;
    owned[0].model.keys_check = 0u;

    Sf2MoveContextOwnedModel *models[3] = { &owned[0], &owned[1], &owned[2] };
    Sf2MoveContextFightPrepared *ctxs[3] = { 0, 0, 0 };
    Sf2MoveContextManager mgr = { models, 3u, ctxs, 0u, 3u };
    if (sf2_move_context_manager_prepare(&mgr, 0) != SF2_ANIM_OK) return 1;

    Sf2MoveProducerModel pmodels[3];
    memset(pmodels, 0, sizeof(pmodels));
    for (uint32_t i = 0; i < 3u; ++i) pmodels[i].owner = &owned[i];
    pmodels[0].parent = &pmodels[1];
    pmodels[0].last_child = &pmodels[2];

    /* Test 1: chained KeyPressed resets keys_check to 0 during Conditions then unconditionally to 1. */
    Sf2MoveSelectMove sel_a = {0};
    Sf2MoveText move_name = { "UpperCut", 8u };
    Sf2MoveProducerEventSpec spec_a;
    memset(&spec_a, 0, sizeof(spec_a));
    spec_a.spec.type = 2u; /* KeyPressed */
    spec_a.spec.player = 1u; /* Me */
    spec_a.id = 0x101u;

    uint32_t tap_key = 13u;
    Sf2ConditionKeys keys_cond_data;
    memset(&keys_cond_data, 0, sizeof(keys_cond_data));
    keys_cond_data.direct.tap.values = &tap_key;
    keys_cond_data.direct.tap.count = 1u;

    Sf2MoveCondition cond_keys;
    memset(&cond_keys, 0, sizeof(cond_keys));
    cond_keys.kind = SF2_MOVE_CONDITION_KEYS;
    cond_keys.player = 1u;
    cond_keys.keys = &keys_cond_data;
    const Sf2MoveCondition *cond_list[1] = { &cond_keys };

    Sf2MoveProducerMove mv = {
        &sel_a, { &move_name, 1u }, &spec_a, 1u, cond_list, 1u, 0x55u
    };

    Sf2MoveProducerEvent ev;
    memset(&ev, 0, sizeof(ev));
    ev.base.type = 2u;
    ev.base.chained = 1u;
    ev.source = &pmodels[0];

    Sf2MoveCandidate cands[4];
    Sf2MoveCandidateBuffer buf = { cands, 0u, 4u };
    Sf2MoveProducerStats stats;
    if (sf2_move_candidates_produce(&mgr, 0u, &pmodels[0], &ev, &mv, 1u, &buf, &stats) != SF2_ANIM_OK)
        return 2;
    if (buf.count != 1u || cands[0].move != &sel_a || cands[0].sign != 1u ||
        cands[0].byte_8 != 0u || cands[0].chained != 1u || cands[0].context != 0u ||
        cands[0].word_10 != 2u || cands[0].word_14 != 0x101u)
        return 3;
    /* Original unconditionally sets ctx+0xa8 = 1 even though it started at 0! */
    if (owned[0].context.prepared.condition.keys_check != 1u) return 4;
    if (pmodels[0].move_word_80 != 0x55u || pmodels[0].event_link != 0x101u ||
        spec_a.linked_model != &owned[0])
        return 5;
    if (stats.chained_key_resets != 1u || stats.candidates_added != 1u) return 6;

    /* Test 2: Dedup skips already-present Move before Player/event matcher. */
    if (sf2_move_candidates_produce(&mgr, 0u, &pmodels[0], &ev, &mv, 1u, &buf, &stats) != SF2_ANIM_OK)
        return 7;
    if (buf.count != 1u || stats.dedup_skips != 1u || stats.event_matches != 0u) return 8;

    /* Test 3: Hit Type mutation + unconditional reset to "". */
    Sf2MoveSelectMove sel_b = {0};
    Sf2MoveProducerEventSpec spec_hit;
    memset(&spec_hit, 0, sizeof(spec_hit));
    spec_hit.spec.type = 6u; /* Hit */
    spec_hit.spec.type_name = (Sf2MoveText){ "Critical", 8u };
    spec_hit.spec.player = 4u; /* Child -> must match last_child = pmodels[2] */
    spec_hit.id = 0x202u;

    Sf2MoveProducerMove mv_hit = { &sel_b, { 0, 0u }, &spec_hit, 1u, 0, 0u, 0x77u };
    pmodels[2].critical = 1u;
    pmodels[2].shock = 1u;
    Sf2MoveEventHitContext hit_ctx;
    memset(&hit_ctx, 0, sizeof(hit_ctx));
    hit_ctx.critical = 1u;
    hit_ctx.shock = 1u;
    Sf2MoveProducerEvent ev_hit;
    memset(&ev_hit, 0, sizeof(ev_hit));
    ev_hit.base.type = 6u;
    ev_hit.source = &pmodels[2];
    ev_hit.target = &pmodels[0];
    ev_hit.hit = &hit_ctx;
    if (sf2_move_candidates_produce(&mgr, 0u, &pmodels[0], &ev_hit, &mv_hit, 1u, &buf, &stats) != SF2_ANIM_OK)
        return 9;
    if (buf.count != 2u || cands[1].byte_8 != 1u || stats.last_hit_type_kind != 3u ||
        spec_hit.spec.type_name.length != 0u)
        return 10;

    /* Test 4: Enemy != NULL refused before writes. */
    owned[0].model.enemy = &owned[1].model;
    if (sf2_move_candidates_produce(&mgr, 0u, &pmodels[0], &ev, &mv, 1u, &buf, &stats) != SF2_ANIM_UNSUPPORTED)
        return 11;
    owned[0].model.enemy = 0;

    /* Test 5: Capacity full returns SF2_ANIM_RANGE. */
    Sf2MoveCandidateBuffer tiny = { cands, 2u, 2u };
    Sf2MoveSelectMove sel_c = {0};
    Sf2MoveProducerEventSpec spec_c;
    memset(&spec_c, 0, sizeof(spec_c));
    spec_c.spec.type = 13u; /* EveryFrame */
    spec_c.spec.player = 5u;
    spec_c.id = 0x303u;
    Sf2MoveProducerMove mv_c = { &sel_c, { 0, 0u }, &spec_c, 1u, 0, 0u, 0u };
    Sf2MoveProducerEvent ev_ef;
    memset(&ev_ef, 0, sizeof(ev_ef));
    ev_ef.base.type = 13u;
    ev_ef.source = &pmodels[0];
    if (sf2_move_candidates_produce(&mgr, 0u, &pmodels[0], &ev_ef, &mv_c, 1u, &tiny, &stats) != SF2_ANIM_RANGE)
        return 12;

    puts("test_move_candidate_producer: PASS");
    return 0;
}
