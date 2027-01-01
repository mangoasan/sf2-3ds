#include "sf2/perk_numeric.h"
#include <limits.h>
#include <math.h>
#include <string.h>

static int32_t arm_signed(double value)
{
    if (isnan(value)) return 0;
    if (value >= 2147483647.0) return INT32_MAX;
    if (value <= -2147483648.0) return INT32_MIN;
    return (int32_t)value;
}

Sf2AnimResult sf2_perk_numeric_eval(double *out,
    const Sf2NumericInstruction *code, uint32_t count,
    const double *inputs, uint32_t input_count,
    double *stack, size_t capacity)
{
    if (!out || (!code && count) || (!inputs && input_count) || !stack)
        return SF2_ANIM_ARGUMENT;
    size_t depth = 0;
    for (uint32_t i = 0; i < count; ++i) {
        uint32_t op = code[i].op;
        if (op > SF2_NUM_MAX) return SF2_ANIM_UNSUPPORTED;
        if (op <= SF2_NUM_INPUT) {
            if (op == SF2_NUM_INPUT && code[i].input >= input_count)
                return SF2_ANIM_RANGE;
            if (depth == capacity) return SF2_ANIM_RANGE;
            ++depth;
        } else if (op == SF2_NUM_SIN) {
            if (!depth) return SF2_ANIM_FORMAT;
        } else {
            if (depth < 2) return SF2_ANIM_FORMAT;
            --depth;
        }
    }
    if (depth != 1) return SF2_ANIM_FORMAT;
    depth = 0;
    for (uint32_t i = 0; i < count; ++i) {
        uint32_t op = code[i].op;
        if (op <= SF2_NUM_INPUT) {
            stack[depth++] = op == SF2_NUM_LITERAL ? code[i].literal : inputs[code[i].input];
        } else if (op == SF2_NUM_SIN) {
            stack[depth - 1] = sin(stack[depth - 1]);
        } else {
            double b = stack[--depth];
            double a = stack[depth - 1];
            double value;
            switch (op) {
            case SF2_NUM_ADD: value = a + b; break;
            case SF2_NUM_SUB: value = a - b; break;
            case SF2_NUM_MUL: value = a * b; break;
            case SF2_NUM_DIV:
                /* 0x4a20f758: logs and returns 0.0 on division by zero (ModExpires of WEAKNESS/SHIELDING). */
                value = b == 0.0 ? 0.0 : a / b; break;
            case SF2_NUM_MOD: {
                int32_t divisor = arm_signed(b);
                if (!divisor) return SF2_ANIM_RANGE;
                /* int64 avoids INT_MIN / -1 undefined behavior. */
                value = (double)((int64_t)arm_signed(a) % (int64_t)divisor);
                break;
            }
            case SF2_NUM_POW: value = pow(a, b); break;
            case SF2_NUM_OR: value = a != 0.0 || b != 0.0 ? 1.0 : 0.0; break;
            /* Preserve original operand selection, including signed zero/NaN. */
            case SF2_NUM_MAX: value = b > a ? b : a; break;
            default: return SF2_ANIM_UNSUPPORTED;
            }
            stack[depth - 1] = value;
        }
    }
    *out = stack[0];
    return SF2_ANIM_OK;
}

uint32_t sf2_perk_numeric_compare(const double *left, const double *right,
    uint32_t comparison)
{
    if (!left || !right) return 0;
    float a = (float)*left;
    float b = (float)*right;
    switch (comparison) {
    case 1: return (uint32_t)(a == b);
    case 2: return (uint32_t)(a > b);
    case 3: return (uint32_t)(a >= b);
    case 4: return (uint32_t)(a < b);
    case 5: return (uint32_t)(a <= b);
    default: return 0;
    }
}

Sf2AnimResult sf2_perk_aspect_number(uint32_t *out,
    const uint32_t *argument, const uint32_t settings[3])
{
    if (!out || !argument || !settings) return SF2_ANIM_ARGUMENT;
    float x, scale, positive, negative;
    memcpy(&x, argument, 4);
    memcpy(&scale, settings, 4);
    memcpy(&positive, settings + 1, 4);
    memcpy(&negative, settings + 2, 4);
    float value;
    if (x < 0.0f) {
        float ratio = x / scale;
        value = negative + (float)pow(2.0, (double)ratio);
    } else {
        float ratio = -x / scale;
        value = positive - (positive - 1.0f) * (float)pow(2.0, (double)ratio);
    }
    memcpy(out, &value, 4);
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_perk_player_number(Sf2PerkQueryNumber *out,
    const Sf2PerkActorNumbers *actors, uint32_t count, uint32_t me,
    uint32_t enemy_argument, uint32_t property)
{
    if (!out || (!actors && count)) return SF2_ANIM_ARGUMENT;
    if (property < SF2_PLAYER_HEALTH || property >= SF2_PLAYER_RAID_CHARGE_BULLET)
        return SF2_ANIM_END;
    if (me == UINT32_MAX) return SF2_ANIM_END;
    if (me >= count) return SF2_ANIM_RANGE;
    uint32_t index = enemy_argument ? actors[me].enemy : me;
    if (index == UINT32_MAX) return SF2_ANIM_END;
    if (index >= count) return SF2_ANIM_RANGE;
    const Sf2PerkActorNumbers *actor = actors + index;
    Sf2PerkQueryNumber result = {2, 0, 16};
    switch (property) {
    case SF2_PLAYER_HEALTH: result.bits = actor->health_bits; break;
    case SF2_PLAYER_PAIN: result.bits = actor->pain_bits; break;
    case SF2_PLAYER_SHOCK:
        result = (Sf2PerkQueryNumber){0, actor->shock != 0, 0}; break;
    case SF2_PLAYER_DISARM:
        result = (Sf2PerkQueryNumber){0, actor->disarm != 0, 0}; break;
    case SF2_PLAYER_STYLE_GAIN: result.bits = actor->style_gain_bits; break;
    case SF2_PLAYER_COMBO: {
        uint32_t steps = 0;
        while (actors[index].parent != UINT32_MAX) {
            index = actors[index].parent;
            if (index >= count || ++steps >= count) return SF2_ANIM_RANGE;
        }
        result = (Sf2PerkQueryNumber){1, actors[index].combo, 0}; break;
    }
    case SF2_PLAYER_MAGIC_BULLET:
        result = (Sf2PerkQueryNumber){1, actor->magic_bullet, 0}; break;
    case SF2_PLAYER_MAGIC_CHARGE: result.bits = actor->magic_charge_bits; break;
    case SF2_PLAYER_DAMAGE_CONVERTER: result.bits = actor->damage_converter_bits; break;
    case SF2_PLAYER_DEFAULT_ASPECT: result.bits = actor->default_aspect_bits; break;
    case SF2_PLAYER_IS_PLAYER:
        result = (Sf2PerkQueryNumber){0, actor->is_player != 0, 0}; break;
    default: return SF2_ANIM_END;
    }
    *out = result;
    return SF2_ANIM_OK;
}
