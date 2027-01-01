#include "sf2/fight_cooldown.h"
#include <limits.h>
#include <math.h>
#include <string.h>

static float from_bits(uint32_t bits) {
    float value;
    memcpy(&value, &bits, sizeof value);
    return value;
}

static uint32_t to_bits(float value) {
    uint32_t bits;
    memcpy(&bits, &value, sizeof bits);
    return bits;
}

static int32_t signed32(uint32_t value) {
    return value <= INT32_MAX ? (int32_t)value :
        (int32_t)((int64_t)value - INT64_C(4294967296));
}

Sf2AnimResult sf2_fight_cooldown_notify(const Sf2FightCooldownHud *hud,
    const Sf2FightCooldownMessage *message) {
    if (!message) return SF2_ANIM_ARGUMENT;
    uint32_t button = message->button;
    float percent = from_bits(message->fraction_bits) * 100.0f;
    int32_t duration = signed32(message->duration);
    if (button == 16u && percent > 97.0f && percent < 100.0f) percent = 97.0f;
    /* 0x4a418080 uses an unsigned range check after subtracting 13. */
    uint32_t index = button - 13u;
    if (index > 4u) return SF2_ANIM_OK;
    if (!hud || !hud->indicators[index]) return SF2_ANIM_ARGUMENT;
    volatile Sf2PerkCooldownIndicator *indicator = hud->indicators[index];
    if (duration >= 0) {
        float rate = from_bits(indicator->current_bits) - percent;
        if (duration == 0) {
            /* ARM VCVT.S32.F32 is saturating, truncates, and maps NaN to 0.
             * RSBLT wraps INT_MIN back to INT_MIN before conversion to float. */
            uint32_t integer = isnan(rate) ? 0u : rate >= 2147483648.0f ?
                0x7fffffffu : rate <= -2147483648.0f ? 0x80000000u :
                (uint32_t)(int32_t)rate;
            if (signed32(integer) < 0) integer = 0u - integer;
            rate = (float)signed32(integer);
        } else {
            rate = fabsf(rate / (float)duration);
        }
        indicator->rate_bits = to_bits(rate);
    }
    if (percent < 0.0f) indicator->target_bits = 0u;
    else if (percent > 100.0f) indicator->target_bits = 0x42c80000u;
    else indicator->target_bits = to_bits(percent);
    return SF2_ANIM_OK;
}

float sf2_fight_cooldown_step(Sf2PerkCooldownIndicator *indicator, uint32_t *full) {
    float current = from_bits(indicator->current_bits);
    const float target = from_bits(indicator->target_bits);
    if (current != target) {
        const float way = current < target ? 1.0f : -1.0f;
        current += way * from_bits(indicator->rate_bits);
        if (way * (target - current) < 0.0f) current = target;
        if (current < 0.0f) current = 0.0f;
        else if (current > 100.0f) current = 100.0f;
        indicator->current_bits = to_bits(current);
    }
    if (full) *full = current == 100.0f;
    return current * 360.0f / 100.0f;
}
