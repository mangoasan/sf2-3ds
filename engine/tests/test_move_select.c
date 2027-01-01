#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "sf2/move_select.h"
#include "sf2/random.h"

static uint32_t lcg(uint32_t x) { return (x * 0x41c64e6du + 0x3039u) & 0x7fffffffu; }

int main(void)
{
    /* 0x4a20f450 / 0x4a20ef80 */
    uint32_t s = 0u;
    assert(sf2_random_next(&s) == 0x3039u && s == 0x3039u);
    s = 0xffffffffu;
    assert(sf2_random_next(&s) == lcg(0xffffffffu));
    s = 7u;
    uint32_t v = sf2_random_scaled(&s, 0u);
    assert(v == 0u && s == lcg(lcg(7u)));
    /* a state whose next step is 0x7fffffff: a == 1.0f, so n * (a + b) == n */
    uint32_t inv = 1u;
    for (int i = 0; i < 31; ++i) inv *= 2u - 0x41c64e6du * inv;   /* inverse mod 2^32 */
    uint32_t seed = ((0x7fffffffu - 0x3039u) * inv) & 0x7fffffffu;
    assert(lcg(seed) == 0x7fffffffu);
    s = seed;
    assert(sf2_random_scaled(&s, 3u) == 3u);
    s = seed;
    assert(sf2_random_scaled(&s, 0xffffffffu) == 0xffffffffu);

    /* Selector: physical Move, then a tie between two transition Moves. */
    Sf2ModelAnimationMove fields_a, fields_b, fields_p;
    memset(&fields_a, 0, sizeof fields_a);
    memset(&fields_b, 0, sizeof fields_b);
    memset(&fields_p, 0, sizeof fields_p);
    fields_a.id = 0x1000u;
    fields_b.id = 0x2000u;
    fields_p.id = 0x3000u;
    Sf2ModelPlayMove play_a = {&fields_a, 0u}, play_b = {&fields_b, 0u}, play_p = {&fields_p, 0u};
    Sf2MoveSelectMove a = {&play_a, NULL, 0u, 0x10a8u, 120, 0x55u, 0u, {0}};
    Sf2MoveSelectMove b = {&play_b, NULL, 0u, 0x20a8u, 120, 0x66u, 0u, {0}};
    Sf2MoveSelectMove low = {&play_b, NULL, 0u, 0x20a8u, 5, 0x77u, 0u, {0}};
    Sf2MoveSelectMove p = {&play_p, NULL, 0u, 0x30a8u, 1, 0x88u, 1u, {0}};
    Sf2MoveCandidate list0[1] = {{&p, 1u, 0u, 0xaau, 0u, 0x42u, 0u, {0}}};
    Sf2MoveCandidate list1[3] = {{&low, 1u, 0u, 1u, 0u, 0u, 0u, {0}}, {&a, 1u, 0u, 2u, 0u, 0u, 0u, {0}},
                                 {&b, 0xffffffffu, 0u, 3u, 0u, 0u, 0u, {0}}};
    Sf2MoveCandidateList lists[3] = {{list0, 1u}, {list1, 3u}, {NULL, 0u}};
    Sf2ModelPendingMove pending[3];
    Sf2MoveSelectState state[3];
    memset(pending, 0, sizeof pending);
    memset(state, 0, sizeof state);
    Sf2MoveSelectModel models[3] = {{&pending[0], NULL, &state[0]}, {&pending[1], NULL, &state[1]},
                                    {&pending[2], NULL, &state[2]}};
    Sf2MoveConditionContext context;
    memset(&context, 0, sizeof context);
    const Sf2MoveConditionContext *contexts[1] = {&context};
    Sf2MoveSelectResult results[3];
    uint32_t rng = 1234u, copy = 1234u;
    assert(sf2_move_select_apply(models, 3u, lists, 3u, contexts, 1u, &rng, results) == SF2_ANIM_OK);
    (void)sf2_random_scaled(&copy, 1u);
    uint32_t pick = sf2_random_scaled(&copy, 2u);
    assert(rng == copy);
    assert(results[0].applied == SF2_MOVE_SELECT_PHYSICAL && state[0].physical_move == 0x3000u &&
           state[0].physical_ref == 0x30a8u && state[0].physical_byte == 0x42u && state[0].word_22c == 0x88u &&
           state[0].word_228 == 0xaau && pending[0].move == 0u);
    assert(results[1].applied == SF2_MOVE_SELECT_TRANSITION && results[1].top_count == 2u &&
           results[1].chosen == 1u + pick && pending[1].frame == -1);
    assert(pending[1].move == (pick ? 0x2000u : 0x1000u) && state[1].word_228 == 2u + pick);
    assert(results[2].applied == SF2_MOVE_SELECT_SKIPPED && results[2].chosen == SF2_MOVE_SELECT_NONE);

    /* Refusals before any write. */
    Sf2ModelPendingMove pending_before = pending[1];
    uint32_t rng_before = rng;
    list1[2].chained = 1u;
    assert(sf2_move_select_apply(models, 3u, lists, 3u, contexts, 1u, &rng, results) == SF2_ANIM_UNSUPPORTED);
    list1[2].chained = 0u;
    list1[0].move = NULL;
    assert(sf2_move_select_apply(models, 3u, lists, 3u, contexts, 1u, &rng, results) == SF2_ANIM_ARGUMENT);
    list1[0].move = &low;
    assert(sf2_move_select_apply(models, 1u, lists, 3u, contexts, 1u, &rng, results) == SF2_ANIM_ARGUMENT);
    assert(sf2_move_select_apply(models, 3u, lists, 3u, contexts, 0u, &rng, results) == SF2_ANIM_ARGUMENT);
    a.priority = b.priority = low.priority = -2000000001;
    assert(sf2_move_select_apply(models, 3u, lists, 3u, contexts, 1u, &rng, results) == SF2_ANIM_UNSUPPORTED);
    assert(rng == rng_before && memcmp(&pending[1], &pending_before, sizeof pending_before) == 0);
    puts("test_move_select: PASS");
    return 0;
}
