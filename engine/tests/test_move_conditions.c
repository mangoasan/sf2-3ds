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
    Sf2MoveCondition stage;
    memset(&stage, 0, sizeof stage);
    stage.kind = SF2_MOVE_CONDITION_ROUND_STAGE;
    stage.player = 1u;
    stage.name = text("Fight");
    x.round_stage = 2;
    assert(eval(&stage, &x) == 1u);
    stage.negate = 1u;
    assert(eval(&stage, &x) == 0u);
    stage.negate = 0u;
    x.round_stage = 4;
    assert(eval(&stage, &x) == 0u);
    stage.name = text("TryOn");
    x.round_stage = 7;
    assert(eval(&stage, &x) == 1u);
    stage.name = text("StartStance");
    x.round_stage = 1;
    assert(eval(&stage, &x) == 1u);
    stage.name = text("EndStance");
    x.round_stage = 3;
    assert(eval(&stage, &x) == 1u);
    stage.name = text("EndStanc");
    assert(eval(&stage, &x) == 0u);

    Sf2MoveMod me[2] = {{text("Rock"), text("RockOn")}, {text(""), text("Wasp")}};
    Sf2MoveMod enemy[1] = {{text("Steel"), text("Shield")}};
    x.mods[0] = (Sf2MoveModList){me, 2u};
    x.mods[1] = (Sf2MoveModList){enemy, 1u};
    Sf2MoveCondition mod;
    memset(&mod, 0, sizeof mod);
    mod.kind = SF2_MOVE_CONDITION_MOD_EXISTS;
    mod.player = 1u;
    mod.name = text("RockOn");
    assert(eval(&mod, &x) == 1u);
    mod.perk = text("Other");
    assert(eval(&mod, &x) == 0u);
    mod.perk = text("Rock");
    assert(eval(&mod, &x) == 1u);
    mod.perk = text("");
    mod.name = text("Shield");
    assert(eval(&mod, &x) == 0u);
    mod.player = 2u;
    assert(eval(&mod, &x) == 1u);
    mod.player = 5u;
    assert(eval(&mod, &x) == 1u);
    mod.player = 3u;
    assert(eval(&mod, &x) == 0u);
    mod.negate = 1u;
    assert(eval(&mod, &x) == 1u);

    /* invalid mod vector and an unported kind are refused */
    Sf2MoveConditionResult r;
    x.mods[1] = (Sf2MoveModList){NULL, 1u};
    assert(sf2_move_condition_eval(&mod, &x, &r) == SF2_ANIM_ARGUMENT);
    x.mods[1] = (Sf2MoveModList){enemy, 1u};
    mod.kind = 2u;   /* Distance */
    assert(sf2_move_condition_eval(&mod, &x, &r) == SF2_ANIM_UNSUPPORTED);

    /* Keys: direct set when KeyInfo +0x40 or direction > 0, else mirrored */
    mod.kind = SF2_MOVE_CONDITION_MOD_EXISTS;
    uint32_t forward_punch[2] = {3u, 13u}, back_punch[2] = {7u, 13u}, held[1] = {5u};
    Sf2ConditionKeys keys;
    memset(&keys, 0, sizeof keys);
    keys.direct.tap = (Sf2KeyList){forward_punch, 2u};
    keys.mirrored.tap = (Sf2KeyList){back_punch, 2u};
    keys.negate = 1u;   /* ignored: Not comes from the condition */
    Sf2MoveCondition key;
    memset(&key, 0, sizeof key);
    key.kind = SF2_MOVE_CONDITION_KEYS;
    key.player = 1u;
    key.keys = &keys;
    uint32_t available_tap[3] = {13u, 9u, 3u};
    Sf2KeyInfo available;
    memset(&available, 0, sizeof available);
    available.tap = (Sf2KeyList){available_tap, 3u};
    available.hold = (Sf2KeyList){held, 1u};
    /* a Keys condition needs the current KeyInfo even unchecked */
    x.keys = NULL;
    assert(sf2_move_condition_eval(&key, &x, &r) == SF2_ANIM_ARGUMENT);
    x.keys = &available;
    x.keys_check = 1u;
    x.direction = 1;
    assert(eval(&key, &x) == 1u);
    x.direction = 0;
    assert(eval(&key, &x) == 0u);
    x.keys_orientation = 1u;
    assert(eval(&key, &x) == 1u);
    x.keys_orientation = 0u;
    available_tap[2] = 7u;
    assert(eval(&key, &x) == 1u);   /* mirrored Back+Punch */
    x.keys_check = 0u;
    available_tap[0] = 1u;
    assert(eval(&key, &x) == 1u);   /* no comparison */
    key.negate = 1u;
    assert(eval(&key, &x) == 0u);
    x.keys_check = 1u;
    assert(eval(&key, &x) == 1u);   /* mismatch, then Not */
    key.negate = 0u;
    keys.direct.hold = (Sf2KeyList){NULL, 1u};
    assert(sf2_move_condition_eval(&key, &x, &r) == SF2_ANIM_ARGUMENT);
    keys.direct.hold = (Sf2KeyList){NULL, 0u};
    key.keys = NULL;
    assert(sf2_move_condition_eval(&key, &x, &r) == SF2_ANIM_ARGUMENT);
    key.keys = &keys;
    uint32_t many[SF2_MOVE_CONDITION_KEYS_CAPACITY + 1u];
    memset(many, 0, sizeof many);
    available.release = (Sf2KeyList){many, SF2_MOVE_CONDITION_KEYS_CAPACITY + 1u};
    r = (Sf2MoveConditionResult){7u, 7u, 7u};
    assert(sf2_move_condition_eval(&key, &x, &r) == SF2_ANIM_UNSUPPORTED);
    assert(r.value == 7u && r.predicates == 7u && r.diagnostics == 7u);
    available.release = (Sf2KeyList){many, SF2_MOVE_CONDITION_KEYS_CAPACITY};
    assert(sf2_move_condition_eval(&key, &x, &r) == SF2_ANIM_OK);
    /* without a Keys condition the KeyInfo is not read */
    x.keys = NULL;
    stage.name = text("EndStance");
    assert(eval(&stage, &x) == 1u);
    puts("test_move_conditions: PASS");
    return 0;
}
