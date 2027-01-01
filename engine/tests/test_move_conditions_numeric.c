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
    Sf2MoveCondition health;
    memset(&health, 0, sizeof health);
    health.kind = SF2_MOVE_CONDITION_HEALTH;
    health.player = 1u;
    x.health = 0.0f;
    x.max_health = 100.0f;
    assert(eval(&health, &x) == 1u);    /* Max 0: dead */
    x.health = 1.0f;
    assert(eval(&health, &x) == 0u);
    health.negate = 1u;
    assert(eval(&health, &x) == 1u);    /* Max 0 Not: alive */
    x.health = 0.0f;
    x.max_health = 0.0f;                /* 0/0 = NaN: outside both ways */
    health.negate = 0u;
    assert(eval(&health, &x) == 0u);
    health.negate = 1u;
    assert(eval(&health, &x) == 1u);
    health.negate = 0u;
    health.value_min = 0.25f;
    health.value_max = 1.0f;
    x.health = 25.0f;
    x.max_health = 100.0f;
    assert(eval(&health, &x) == 1u);

    Sf2MoveCondition frame;
    memset(&frame, 0, sizeof frame);
    frame.kind = SF2_MOVE_CONDITION_PHYSICS_FRAME;
    frame.player = 1u;
    frame.value_min = 120.0f;
    frame.value_max = -1.0f;
    x.physics_frame = 119;
    assert(eval(&frame, &x) == 0u);
    x.physics_frame = 120;
    assert(eval(&frame, &x) == 1u);
    frame.value_min = -1.0f;
    frame.value_max = 10.0f;
    assert(eval(&frame, &x) == 0u);
    x.physics_frame = 10;
    assert(eval(&frame, &x) == 1u);
    frame.value_max = -1.0f;
    x.physics_frame = -100000;
    assert(eval(&frame, &x) == 1u);     /* both bounds skipped */
    frame.value_min = 16777216.0f;      /* 16777217 converts to 16777216.0f */
    x.physics_frame = 16777217;
    assert(eval(&frame, &x) == 1u);
    frame.negate = 1u;
    assert(eval(&frame, &x) == 0u);
    puts("test_move_conditions_numeric: PASS");
    return 0;
}
