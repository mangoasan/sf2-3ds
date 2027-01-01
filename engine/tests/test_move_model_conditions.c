#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "sf2/move_model_conditions.h"

static Sf2MoveText text(const char *s) { return (Sf2MoveText){s, (uint32_t)strlen(s)}; }

static Sf2MoveCondition name_cond(const char *value, uint32_t player)
{
    Sf2MoveCondition c;
    memset(&c, 0, sizeof c);
    c.kind = SF2_MOVE_CONDITION_NAME;
    c.player = player;
    c.name = text(value);
    return c;
}

int main(void)
{
    Sf2MoveConditionContext cs, ce, cp;
    memset(&cs, 0, sizeof cs);
    memset(&ce, 0, sizeof ce);
    memset(&cp, 0, sizeof cp);
    cs.model_name = text("Self");
    ce.model_name = text("Enemy");
    cp.model_name = text("Parent");
    uint32_t ls = 0xa5a5a5a5u, le = 0xa5a5a5a5u, lp = 0xa5a5a5a5u;
    Sf2MoveConditionModel self, enemy, parent;
    self = (Sf2MoveConditionModel){&cs, &enemy, &parent, 0, &ls};
    enemy = (Sf2MoveConditionModel){&ce, &self, 0, 0, &le};
    parent = (Sf2MoveConditionModel){&cp, 0, 0, 0, &lp};

    /* Player selects the model; the predicate runs on that model with Player 1. */
    Sf2MoveCondition a = name_cond("Self", 1u), b = name_cond("Enemy", 2u), c = name_cond("Parent", 3u);
    const Sf2MoveCondition *list[4] = {&a, &b, &c, 0};
    Sf2MoveModelConditionsResult r;
    assert(sf2_move_conditions_eval_model(list, 3u, &self, 0x1234u, &r) == SF2_ANIM_OK);
    assert(r.value == 1u && r.predicates == 3u && r.evaluated == 3u && r.player_logs == 0u);
    assert(r.event_model == &parent && ls == 0x1234u && le == 0x1234u && lp == 0x1234u);
    assert(a.player == 1u && b.player == 2u && c.player == 3u);

    /* no event: no link writes, no event model */
    ls = le = lp = 0xa5a5a5a5u;
    assert(sf2_move_conditions_eval_model(list, 3u, &self, 0u, &r) == SF2_ANIM_OK);
    assert(r.value == 1u && r.event_model == 0 && ls == 0xa5a5a5a5u && le == 0xa5a5a5a5u);

    /* first false stops; the links of the evaluated prefix only */
    b = name_cond("Self", 2u);
    assert(sf2_move_conditions_eval_model(list, 3u, &self, 7u, &r) == SF2_ANIM_OK);
    assert(r.value == 0u && r.predicates == 2u && r.evaluated == 2u && r.event_model == &enemy);
    assert(ls == 7u && le == 7u && lp == 0xa5a5a5a5u);

    /* a missing model (no child) ends with 0 without a predicate or link */
    ls = le = lp = 0xa5a5a5a5u;
    Sf2MoveCondition d = name_cond("Self", 4u);
    list[0] = &d;
    assert(sf2_move_conditions_eval_model(list, 1u, &self, 7u, &r) == SF2_ANIM_OK);
    assert(r.value == 0u && r.predicates == 0u && r.evaluated == 0u && r.player_logs == 0u && ls == 0xa5a5a5a5u);
    /* an unknown Player (Both 5, Null 0) logs once */
    d.player = 5u;
    assert(sf2_move_conditions_eval_model(list, 1u, &self, 7u, &r) == SF2_ANIM_OK);
    assert(r.value == 0u && r.player_logs == 1u);
    d.player = 0u;
    assert(sf2_move_conditions_eval_model(list, 1u, &self, 7u, &r) == SF2_ANIM_OK);
    assert(r.value == 0u && r.player_logs == 1u);

    /* Operator: children run on the CALLER's context, the Operator itself is
     * not a predicate call; its Player only selects the linked model. */
    Sf2MoveCondition child = name_cond("Self", 1u);
    const Sf2MoveCondition *kids[1] = {&child};
    Sf2MoveCondition op;
    memset(&op, 0, sizeof op);
    op.kind = SF2_MOVE_CONDITION_OPERATOR;
    op.player = 2u;
    op.children = kids;
    op.child_count = 1u;
    list[0] = &op;
    ls = le = 0xa5a5a5a5u;
    assert(sf2_move_conditions_eval_model(list, 1u, &self, 9u, &r) == SF2_ANIM_OK);
    assert(r.value == 1u && r.predicates == 1u && r.event_model == &enemy && le == 9u && ls == 0xa5a5a5a5u);
    op.negate = 1u;
    assert(sf2_move_conditions_eval_model(list, 1u, &self, 9u, &r) == SF2_ANIM_OK);
    assert(r.value == 0u);
    op.negate = 0u;
    op.player = 3u;
    parent.link = 0;                     /* an event needs the linked model's slot */
    assert(sf2_move_conditions_eval_model(list, 1u, &self, 9u, &r) == SF2_ANIM_ARGUMENT);
    parent.link = &lp;

    /* refusals before any write */
    Sf2MoveModelConditionsResult keep;
    memset(&keep, 0xee, sizeof keep);
    r = keep;
    Sf2MoveCondition bad;
    memset(&bad, 0, sizeof bad);
    bad.kind = 2u;                       /* Distance: not ported */
    bad.player = 1u;
    list[0] = &a;
    list[1] = &bad;
    ls = 0xa5a5a5a5u;
    assert(sf2_move_conditions_eval_model(list, 2u, &self, 7u, &r) == SF2_ANIM_UNSUPPORTED);
    child.kind = 0x15u;                  /* event condition inside an Operator */
    list[1] = &op;
    assert(sf2_move_conditions_eval_model(list, 2u, &self, 7u, &r) == SF2_ANIM_UNSUPPORTED);
    assert(sf2_move_conditions_eval_model(0, 1u, &self, 7u, &r) == SF2_ANIM_ARGUMENT);
    assert(sf2_move_conditions_eval_model(list, 1u, 0, 7u, &r) == SF2_ANIM_ARGUMENT);
    assert(sf2_move_conditions_eval_model(list, 1u, &self, 7u, 0) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&r, &keep, sizeof r) == 0 && ls == 0xa5a5a5a5u);
    puts("test_move_model_conditions: PASS");
    return 0;
}
