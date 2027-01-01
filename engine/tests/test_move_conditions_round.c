#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "sf2/move_transition.h"

static uint32_t eval(const Sf2MoveCondition *c, const Sf2MoveConditionContext *x)
{
    Sf2MoveConditionResult r;
    assert(sf2_move_condition_eval(c, x, &r) == SF2_ANIM_OK);
    assert(r.predicates == 1u && r.diagnostics == 0u);
    return r.value;
}

int main(void)
{
    Sf2MoveConditionContext x;
    memset(&x, 0, sizeof x);
    Sf2MoveCondition round;
    memset(&round, 0, sizeof round);
    round.kind = SF2_MOVE_CONDITION_ROUND_RESULT;
    round.player = 1u;
    round.type = 1u;                    /* Victory */
    assert(eval(&round, &x) == 0u);     /* round not over */
    round.negate = 1u;
    assert(eval(&round, &x) == 1u);
    round.negate = 0u;
    x.round_over = 2u;
    x.round_won = 1u;
    assert(eval(&round, &x) == 1u);
    round.negate = 1u;
    assert(eval(&round, &x) == 0u);
    x.round_won = 0u;
    assert(eval(&round, &x) == 2u);     /* raw byte +0xb8 under Not */
    round.negate = 0u;
    assert(eval(&round, &x) == 0u);
    round.type = 2u;                    /* Defeat */
    assert(eval(&round, &x) == 1u);
    x.round_won = 3u;
    round.negate = 1u;
    assert(eval(&round, &x) == 3u);     /* raw byte +0xb9 under Not */
    round.negate = 0u;
    round.type = 0u;
    round.round_type = 1u;              /* Timeout: only for +0x80 in 2..5 */
    x.round_end = 1;
    assert(eval(&round, &x) == 0u);
    x.round_end = 5;
    assert(eval(&round, &x) == 1u);
    x.round_end = 6;
    assert(eval(&round, &x) == 0u);
    round.round_type = 2u;              /* Ringout never holds */
    x.round_end = 3;
    assert(eval(&round, &x) == 0u);

    Sf2MoveCondition bullets;
    memset(&bullets, 0, sizeof bullets);
    bullets.kind = SF2_MOVE_CONDITION_BULLETS;
    bullets.player = 1u;
    bullets.range_min = 1;
    bullets.range_max = 2000000000;
    assert(eval(&bullets, &x) == 0u);
    x.bullets[0] = 1;
    assert(eval(&bullets, &x) == 1u);
    bullets.type = 1u;
    assert(eval(&bullets, &x) == 0u);
    x.bullets[1] = -3;
    bullets.range_min = -5;
    bullets.range_max = -3;
    assert(eval(&bullets, &x) == 1u);
    bullets.negate = 1u;
    assert(eval(&bullets, &x) == 0u);

    /* refusals before any write */
    Sf2MoveConditionResult r = {7u, 7u, 7u};
    bullets.type = 2u;
    assert(sf2_move_condition_eval(&bullets, &x, &r) == SF2_ANIM_UNSUPPORTED);
    round.round_type = 3u;
    assert(sf2_move_condition_eval(&round, &x, &r) == SF2_ANIM_ARGUMENT);
    round.round_type = 0u;
    round.type = 3u;
    assert(sf2_move_condition_eval(&round, &x, &r) == SF2_ANIM_ARGUMENT);
    assert(r.value == 7u && r.predicates == 7u && r.diagnostics == 7u);
    puts("test_move_conditions_round: PASS");
    return 0;
}
