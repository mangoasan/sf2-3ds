#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "sf2/move_transition.h"

static Sf2MoveText text(const char *s) { return (Sf2MoveText){s, (uint32_t)strlen(s)}; }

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
    Sf2MoveCondition name;
    memset(&name, 0, sizeof name);
    name.kind = SF2_MOVE_CONDITION_NAME;
    name.player = 1u;
    name.name = text("Shadow");
    x.model_name = text("Shadow");
    assert(eval(&name, &x) == 1u);
    name.negate = 1u;
    assert(eval(&name, &x) == 0u);
    name.negate = 0u;
    x.model_name = text("Shadowx");     /* longer: memcmp of the prefix is 0, lengths differ */
    assert(eval(&name, &x) == 0u);
    x.model_name = text("Shado");
    assert(eval(&name, &x) == 0u);
    x.model_name = (Sf2MoveText){NULL, 0u};
    assert(eval(&name, &x) == 0u);
    name.name = (Sf2MoveText){NULL, 0u};  /* empty Value equals an empty name */
    assert(eval(&name, &x) == 1u);

    Sf2MoveCondition player;
    memset(&player, 0, sizeof player);
    player.kind = SF2_MOVE_CONDITION_PLAYER;
    player.player = 1u;
    player.type = 1u;
    x.player_one = 1u;
    assert(eval(&player, &x) == 1u);
    x.player_one = 2u;                  /* a byte compare, not a bool test */
    assert(eval(&player, &x) == 0u);
    player.type = 0u;
    x.player_one = 0u;
    assert(eval(&player, &x) == 1u);
    player.negate = 1u;
    assert(eval(&player, &x) == 0u);

    /* refusals before any write */
    Sf2MoveConditionResult r = {7u, 7u, 7u};
    player.type = 2u;
    assert(sf2_move_condition_eval(&player, &x, &r) == SF2_ANIM_ARGUMENT);
    name.name = (Sf2MoveText){NULL, 3u};
    assert(sf2_move_condition_eval(&name, &x, &r) == SF2_ANIM_ARGUMENT);
    name.name = text("Shadow");
    x.model_name = (Sf2MoveText){NULL, 1u};
    assert(sf2_move_condition_eval(&name, &x, &r) == SF2_ANIM_ARGUMENT);
    assert(r.value == 7u && r.predicates == 7u && r.diagnostics == 7u);
    puts("test_move_conditions_name: PASS");
    return 0;
}
