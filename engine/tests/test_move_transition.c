#include "sf2/move_transition.h"
#include <assert.h>
#include <math.h>
#include <string.h>

#define T(s) {s, (uint32_t)(sizeof(s) - 1u)}

static Sf2MoveCondition animation(const char *name, uint32_t length, uint32_t player, uint8_t negate)
{
    Sf2MoveCondition c;
    memset(&c, 0, sizeof c);
    c.kind = SF2_MOVE_CONDITION_CURRENT_ANIMATION;
    c.player = player;
    c.negate = negate;
    if (name) {
        c.name.data = name;
        c.name.length = length;
        c.has_name = 1u;
        c.no_animation = (uint8_t)(length == 13u && !memcmp(name, "$NoAnimation$", 13u));
    }
    return c;
}

static Sf2MoveCondition interval(const char *name, uint32_t length, uint32_t type, uint8_t negate)
{
    Sf2MoveCondition c;
    memset(&c, 0, sizeof c);
    c.kind = SF2_MOVE_CONDITION_CURRENT_INTERVAL;
    c.player = 1u;
    c.name.data = name;
    c.name.length = length;
    c.type = type;
    c.negate = negate;
    return c;
}

static uint32_t eval(const Sf2MoveCondition *c, const Sf2MoveConditionContext *x, uint32_t *diagnostics)
{
    Sf2MoveConditionResult r;
    memset(&r, 0xee, sizeof r);
    assert(sf2_move_condition_eval(c, x, &r) == SF2_ANIM_OK);
    if (diagnostics) *diagnostics = r.diagnostics;
    return r.value;
}

int main(void)
{
    static const Sf2MoveText me[] = {T("Alpha"), T("Idle")};
    static const Sf2MoveText enemy[] = {T("Beta")};
    static const Sf2MoveText moves[] = {T("Gamma"), T("Alpha")};
    static const Sf2MoveLiveInterval live[] = {{T("SemiUninterrupt"), 0u}, {T("Guard"), 5u}};
    Sf2MoveConditionContext x;
    memset(&x, 0, sizeof x);
    x.intervals = live;
    x.interval_count = 2u;
    x.moves.items = moves;
    x.moves.count = 2u;
    x.animations[0].items = me;
    x.animations[0].count = 2u;
    x.animations[1].items = enemy;
    x.animations[1].count = 1u;
    x.physics[0] = 1u;

    uint32_t d = 0;
    Sf2MoveCondition a = animation("Alpha", 5u, 1u, 0u);
    assert(eval(&a, &x, &d) == 1u && d == 0u);
    a = animation("Alph", 4u, 1u, 0u);
    assert(eval(&a, &x, NULL) == 0u);
    a = animation("Beta", 4u, 2u, 1u);
    assert(eval(&a, &x, NULL) == 0u);
    a = animation("Alpha", 5u, 5u, 0u);            /* Both: wrong type, Me list */
    assert(eval(&a, &x, &d) == 1u && d == 1u);
    a = animation("$Move", 5u, 1u, 0u);            /* "Alpha" (first Me name) among Move names */
    assert(eval(&a, &x, NULL) == 1u);
    a = animation("$Move", 5u, 2u, 0u);            /* "Beta" not among Move names */
    assert(eval(&a, &x, NULL) == 0u);
    a = animation("$NoAnimation$", 13u, 3u, 0u);   /* Parent list empty */
    assert(eval(&a, &x, NULL) == 1u);
    a = animation(NULL, 0u, 1u, 0u);               /* physics byte 1 vs flag 0 */
    assert(eval(&a, &x, NULL) == 0u);
    a.physics = 1u;
    assert(eval(&a, &x, NULL) == 1u);
    a.player = 4u;                                 /* Child: wrong type, +0xac */
    assert(eval(&a, &x, &d) == 1u && d == 1u);

    Sf2MoveCondition i = interval("SemiUninterrupt", 15u, 0u, 0u);
    assert(eval(&i, &x, NULL) == 1u);
    i = interval("", 0u, 5u, 0u);
    assert(eval(&i, &x, NULL) == 1u);
    i = interval("Guard", 5u, 4u, 0u);
    assert(eval(&i, &x, NULL) == 0u);
    i = interval("SemiUninterrupt", 15u, 0u, 1u);
    assert(eval(&i, &x, NULL) == 0u);
    Sf2MoveConditionContext empty = x;
    empty.intervals = NULL;
    empty.interval_count = 0u;
    i = interval("", 0u, 0u, 0u);
    assert(eval(&i, &empty, NULL) == 0u);
    i.negate = 1u;
    assert(eval(&i, &empty, NULL) == 1u);

    /* Operator: Or over (miss, hit) stops after the hit; empty And is 1, empty Or 0. */
    Sf2MoveCondition miss = animation("Zeta", 4u, 1u, 0u);
    Sf2MoveCondition hit = animation("Idle", 4u, 1u, 0u);
    const Sf2MoveCondition *pair[] = {&miss, &hit, &miss};
    Sf2MoveCondition op;
    memset(&op, 0, sizeof op);
    op.kind = SF2_MOVE_CONDITION_OPERATOR;
    op.children = pair;
    op.child_count = 3u;
    op.type = 1u;
    Sf2MoveConditionResult r;
    assert(sf2_move_condition_eval(&op, &x, &r) == SF2_ANIM_OK && r.value == 1u && r.predicates == 3u);
    op.type = 0u;
    assert(sf2_move_condition_eval(&op, &x, &r) == SF2_ANIM_OK && r.value == 0u && r.predicates == 2u);
    op.child_count = 0u;
    assert(eval(&op, &x, NULL) == 1u);
    op.type = 1u;
    assert(eval(&op, &x, NULL) == 0u);

    /* Refusals: unsupported kind, NULL children, cycles beyond the depth limit, bad context. */
    Sf2MoveCondition keys = hit;
    keys.kind = 2u;   /* Distance: not ported */
    memset(&r, 0xee, sizeof r);
    Sf2MoveConditionResult canary = r;
    assert(sf2_move_condition_eval(&keys, &x, &r) == SF2_ANIM_UNSUPPORTED && !memcmp(&r, &canary, sizeof r));
    op.children = NULL;
    op.child_count = 1u;
    assert(sf2_move_condition_eval(&op, &x, &r) == SF2_ANIM_ARGUMENT);
    Sf2MoveCondition loop;
    const Sf2MoveCondition *self[] = {&loop};
    memset(&loop, 0, sizeof loop);
    loop.kind = SF2_MOVE_CONDITION_OPERATOR;
    loop.children = self;
    loop.child_count = 1u;
    assert(sf2_move_condition_eval(&loop, &x, &r) == SF2_ANIM_UNSUPPORTED);
    Sf2MoveConditionContext broken = x;
    broken.animations[2].count = 1u;
    assert(sf2_move_condition_eval(&hit, &broken, &r) == SF2_ANIM_ARGUMENT);
    assert(sf2_move_condition_eval(&hit, NULL, &r) == SF2_ANIM_ARGUMENT);
    assert(sf2_move_conditions_eval(NULL, 0u, NULL, &r) == SF2_ANIM_OK && r.value == 1u && r.predicates == 0u);
    const Sf2MoveCondition *with_keys[] = {&miss, &keys};
    assert(sf2_move_conditions_eval(with_keys, 2u, &x, &r) == SF2_ANIM_UNSUPPORTED);

    /* Selection: the second record matches; FrameShift 3 goes to the setter with the sign. */
    const Sf2MoveCondition *first[] = {&miss};
    const Sf2MoveCondition *second[] = {&hit, &i};
    i = interval("Guard", 5u, 5u, 0u);
    Sf2MoveTransition records[2] = {{first, 1u, 7, 0u, {0}}, {second, 2u, 3, 1u, {0}}};
    Sf2ModelAnimationMove fields;
    memset(&fields, 0, sizeof fields);
    fields.id = 0x1234u;
    fields.velocity = (Sf2Vec3){2.0f, -1.0f, 0.5f};
    Sf2ModelPlayMove move = {&fields, 0u};
    Sf2SceneNode nodes[2];
    memset(nodes, 0, sizeof nodes);
    nodes[1].position = (Sf2Vec3){1.0f, 1.0f, 1.0f};
    Sf2ModelAnimationScene scene;
    memset(&scene, 0, sizeof scene);
    scene.nodes = nodes;
    scene.node_count = 2u;
    Sf2ModelPlayTarget target;
    memset(&target, 0, sizeof target);
    target.scene = &scene;
    Sf2ModelPendingMove pending = {0u, 0u, 0xabcdu, -1, 0u, {0}};
    Sf2MoveTransitionResult result;
    memset(&result, 0xee, sizeof result);
    Sf2MoveTransitionResult result_canary = result;
    Sf2ModelPendingMove pending_canary = pending;

    assert(sf2_move_transition_select(&pending, &target, &move, records, 2u, NULL, 0xffffffffu, &result) ==
           SF2_ANIM_ARGUMENT);
    Sf2MoveTransition bad[2] = {records[0], {with_keys, 2u, 0, 0u, {0}}};
    assert(sf2_move_transition_select(&pending, &target, &move, bad, 2u, &x, 1u, &result) == SF2_ANIM_UNSUPPORTED);
    scene.nodes = NULL;
    assert(sf2_move_transition_select(&pending, &target, &move, records, 2u, &x, 1u, &result) == SF2_ANIM_ARGUMENT);
    scene.nodes = nodes;
    assert(!memcmp(&pending, &pending_canary, sizeof pending) && !memcmp(&result, &result_canary, sizeof result));
    assert(nodes[1].position.x == 1.0f);

    assert(sf2_move_transition_select(&pending, &target, &move, records, 2u, &x, 0xffffffffu, &result) ==
           SF2_ANIM_OK);
    assert(result.transition_index == 1u && result.records_tested == 2u && result.conditions.predicates == 3u);
    assert(result.resume == 1u && result.frame == 3 && result.conditions.value == 1u);
    assert(pending.move == 0x1234u && pending.sign == 0xffffffffu && pending.resume == 1u && pending.frame == 3);
    assert(pending.word_710 == 0xabcdu);
    assert(result.pending.shifted == 1u && result.pending.offset.x == -2.0f);
    assert(nodes[1].position.x == -1.0f && nodes[1].previous.x == 1.0f && nodes[0].position.y == -1.0f);

    /* No record matches: resume 0, frame -1; no records reads no context. */
    records[1].condition_count = 1u;
    second[0] = &miss;
    fields.velocity = (Sf2Vec3){0.0f, 0.0f, 9.0f};
    assert(sf2_move_transition_select(&pending, NULL, &move, records, 2u, &x, 1u, &result) == SF2_ANIM_OK);
    assert(result.transition_index == SF2_MOVE_TRANSITION_NONE && result.frame == -1 && result.resume == 0u);
    assert(pending.frame == -1 && pending.resume == 0u && result.pending.shifted == 0u);
    assert(sf2_move_transition_select(&pending, NULL, &move, NULL, 0u, NULL, 1u, &result) == SF2_ANIM_OK);
    assert(result.records_tested == 0u && result.frame == -1);
    fields.velocity = (Sf2Vec3){0.0f, NAN, 0.0f};
    assert(sf2_move_transition_select(&pending, NULL, &move, NULL, 0u, NULL, 1u, &result) == SF2_ANIM_ARGUMENT);
    return 0;
}
