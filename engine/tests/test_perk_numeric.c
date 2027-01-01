#include "sf2/perk_numeric.h"
#include <assert.h>
#include <math.h>
#include <string.h>

int main(void)
{
    double out = 123.0, stack[8], inputs[] = {1.0, 3.0};
    Sf2NumericInstruction program[] = {
        {SF2_NUM_INPUT, 0, 0}, {SF2_NUM_INPUT, 1, 0}, {SF2_NUM_DIV, 0, 0}
    };
    assert(sf2_perk_numeric_eval(&out, program, 3, inputs, 2, stack, 8) == SF2_ANIM_OK);
    assert(out == 1.0 / 3.0);
    out = 123.0;
    memset(stack, 0xa5, sizeof(stack));
    double before[8]; memcpy(before, stack, sizeof(stack));
    assert(sf2_perk_numeric_eval(&out, program, 3, inputs, 2, stack, 1) == SF2_ANIM_RANGE);
    assert(out == 123.0 && !memcmp(before, stack, sizeof(stack)));
    program[1].input = 2;
    assert(sf2_perk_numeric_eval(&out, program, 3, inputs, 2, stack, 8) == SF2_ANIM_RANGE);
    assert(out == 123.0 && !memcmp(before, stack, sizeof(stack)));
    program[1].input = 1;
    program[2].op = 999;
    assert(sf2_perk_numeric_eval(&out, program, 3, inputs, 2, stack, 8) == SF2_ANIM_UNSUPPORTED);
    assert(out == 123.0 && !memcmp(before, stack, sizeof(stack)));
    program[2].op = SF2_NUM_DIV;
    assert(sf2_perk_numeric_eval(&out, program, 2, inputs, 2, stack, 8) == SF2_ANIM_FORMAT);
    assert(sf2_perk_numeric_eval(&out, NULL, 0, NULL, 0, stack, 8) == SF2_ANIM_FORMAT);
    assert(sf2_perk_numeric_eval(&out, program + 2, 1, inputs, 2, stack, 8) == SF2_ANIM_FORMAT);
    assert(sf2_perk_numeric_eval(NULL, program, 3, inputs, 2, stack, 8) == SF2_ANIM_ARGUMENT);
    inputs[1] = -0.0;
    assert(sf2_perk_numeric_eval(&out, program, 3, inputs, 2, stack, 8) == SF2_ANIM_OK && out == 0.0);
    out = 123.0;
    program[2].op = SF2_NUM_MOD;
    inputs[0] = -2147483648.0; inputs[1] = -1.0;
    assert(sf2_perk_numeric_eval(&out, program, 3, inputs, 2, stack, 8) == SF2_ANIM_OK && out == 0.0);
    inputs[0] = NAN; inputs[1] = 3;
    assert(sf2_perk_numeric_eval(&out, program, 3, inputs, 2, stack, 8) == SF2_ANIM_OK && out == 0.0);
    inputs[1] = .5;
    out = 123;
    assert(sf2_perk_numeric_eval(&out, program, 3, inputs, 2, stack, 8) == SF2_ANIM_RANGE && out == 123.0);
    double a = 16777217.0, b = 16777216.0;
    assert(sf2_perk_numeric_compare(&a, &b, 1));
    assert(!sf2_perk_numeric_compare(&a, &b, 2));
    assert(!sf2_perk_numeric_compare(NULL, &b, 1));
    assert(!sf2_perk_numeric_compare(&a, &b, 0));
    uint32_t bits = 0xa5a5a5a5;
    assert(sf2_perk_aspect_number(&bits, NULL, NULL) == SF2_ANIM_ARGUMENT);
    assert(bits == 0xa5a5a5a5);
    Sf2PerkActorNumbers actors[2] = {0};
    actors[0].parent = 1; actors[1].parent = 0;
    actors[0].enemy = UINT32_MAX;
    Sf2PerkQueryNumber query = {123, 456, 789};
    assert(sf2_perk_player_number(&query, actors, 2, 0, 0, SF2_PLAYER_COMBO) == SF2_ANIM_RANGE);
    assert(query.kind == 123 && query.bits == 456 && query.precision == 789);
    assert(sf2_perk_player_number(&query, actors, 2, 0, 1, SF2_PLAYER_HEALTH) == SF2_ANIM_END);
    assert(query.kind == 123 && query.bits == 456 && query.precision == 789);
    assert(sf2_perk_player_number(&query, actors, 2, 2, 0, SF2_PLAYER_HEALTH) == SF2_ANIM_RANGE);
    assert(sf2_perk_player_number(&query, NULL, 2, 0, 0, SF2_PLAYER_HEALTH) == SF2_ANIM_ARGUMENT);
    actors[0].parent = UINT32_MAX; actors[0].combo = UINT32_MAX;
    assert(sf2_perk_player_number(&query, actors, 2, 0, 0, SF2_PLAYER_COMBO) == SF2_ANIM_OK);
    assert(query.kind == 1 && query.bits == UINT32_MAX && query.precision == 0);
    return 0;
}
