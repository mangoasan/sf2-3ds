#include <assert.h>
#include <string.h>

#include "sf2/move_inner.h"

static void test_exclusions(void)
{
    Sf2MoveSelectMove moves[4];
    memset(moves, 0, sizeof moves);
    const Sf2MoveSelectMove *items[2] = {&moves[1], &moves[2]};
    Sf2MoveExclusionList list = {items, 2};
    uint32_t allows = 7;
    assert(sf2_move_exclusion_allows(&list, &moves[2], &allows) == SF2_ANIM_OK && allows == 0);
    assert(sf2_move_exclusion_allows(&list, &moves[3], &allows) == SF2_ANIM_OK && allows == 1);
    Sf2MoveExclusionList bad = {0, 1};
    allows = 7;
    assert(sf2_move_exclusion_allows(&bad, &moves[3], &allows) == SF2_ANIM_ARGUMENT && allows == 7);
}

static void test_phase1(void)
{
    /* A excludes B, B none, C excludes A: A rejected, B kept into slot 0,
     * then C no longer sees A in the compacted copy and is kept. */
    Sf2MoveSelectMove moves[3];
    memset(moves, 0, sizeof moves);
    const Sf2MoveSelectMove *ex_a[1] = {&moves[1]};
    const Sf2MoveSelectMove *ex_c[1] = {&moves[0]};
    Sf2MoveCandidate cands[3];
    memset(cands, 0, sizeof cands);
    Sf2MoveInnerInfo info[3];
    memset(info, 0, sizeof info);
    for (uint32_t i = 0; i < 3; ++i) cands[i].move = &moves[i];
    info[0].exclusions = (Sf2MoveExclusionList){ex_a, 1};
    info[2].exclusions = (Sf2MoveExclusionList){ex_c, 1};
    uint32_t work[3] = {0}, kept = 0, calls = 0;
    assert(sf2_move_inner_exclude(cands, info, 3, work, &kept, &calls) == SF2_ANIM_OK);
    assert(kept == 2 && work[0] == 1 && work[1] == 2 && calls == 2 + 3 + 3);
    Sf2MoveInnerResult r;
    memset(&r, 0xee, sizeof r);
    assert(sf2_move_inner_select_idle(cands, info, 3, 0, work, &r) == SF2_ANIM_OK);
    assert(r.kept == 2 && r.filtered == 2 && r.brain_consulted == 1);
    memset(&r, 0xee, sizeof r);
    assert(sf2_move_inner_select_idle(cands, info, 3, 1, work, &r) == SF2_ANIM_UNSUPPORTED && r.kept == 0xeeeeeeeeu);
    const Sf2MoveCondition *tactic = 0;
    info[1].tactics = &tactic;
    info[1].tactic_count = 1;
    assert(sf2_move_inner_select_idle(cands, info, 3, 0, work, &r) == SF2_ANIM_UNSUPPORTED);
    info[1].tactic_count = 0;
    info[0].tactics = &tactic;   /* rejected candidate: Tactics never read */
    info[0].tactic_count = 1;
    assert(sf2_move_inner_select_idle(cands, info, 3, 0, work, &r) == SF2_ANIM_OK);
    assert(sf2_move_inner_select_idle(cands, info, 0, 1, 0, &r) == SF2_ANIM_OK && r.brain_consulted == 0);
    cands[1].move = 0;
    assert(sf2_move_inner_exclude(cands, info, 3, work, &kept, &calls) == SF2_ANIM_ARGUMENT);
}

static void test_keys(void)
{
    uint32_t kick[1] = {5}, fwd[1] = {6};
    Sf2ConditionKeys a, b;
    memset(&a, 0, sizeof a);
    memset(&b, 0, sizeof b);
    a.direct.tap = (Sf2KeyList){kick, 1};
    b.direct.tap = (Sf2KeyList){kick, 1};
    b.direct.hold = (Sf2KeyList){fwd, 1};
    Sf2MoveCondition ka, kb, other, op;
    memset(&ka, 0, sizeof ka);
    memset(&kb, 0, sizeof kb);
    memset(&other, 0, sizeof other);
    memset(&op, 0, sizeof op);
    ka.kind = kb.kind = SF2_MOVE_CONDITION_KEYS;
    ka.keys = &a;
    kb.keys = &b;
    other.kind = 2;   /* Distance: skipped by the lookup */
    const Sf2MoveCondition *children[2] = {&other, &kb};
    op.kind = SF2_MOVE_CONDITION_OPERATOR;
    op.children = children;
    op.child_count = 2;
    const Sf2MoveCondition *list[3] = {&other, &op, &ka};
    const Sf2MoveCondition *found = 0;
    assert(sf2_move_keys_find(list, 3, &found) == SF2_ANIM_OK && found == &kb);
    assert(sf2_move_keys_find(list, 1, &found) == SF2_ANIM_OK && found == 0);
    uint32_t v = 9;
    assert(sf2_move_keys_compare(&ka, &b.direct, 1, &v) == SF2_ANIM_OK && v == 1);
    assert(sf2_move_keys_compare(&kb, &a.direct, 1, &v) == SF2_ANIM_OK && v == 0);
    kb.negate = 1;
    assert(sf2_move_keys_compare(&kb, &a.direct, 1, &v) == SF2_ANIM_OK && v == 1);
    assert(sf2_move_keys_compare(&kb, 0, 0, &v) == SF2_ANIM_OK && v == 0);
    assert(sf2_move_keys_compare(&other, &a.direct, 1, &v) == SF2_ANIM_ARGUMENT);
}

int main(void)
{
    test_exclusions();
    test_phase1();
    test_keys();
    return 0;
}
