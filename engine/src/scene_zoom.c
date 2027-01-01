#include "sf2/scene_zoom.h"
#include <stddef.h>
#include <string.h>

#if UINTPTR_MAX == UINT32_MAX
_Static_assert(sizeof(Sf2FightZoomState) == 32, "unchanged ARM zoom state");
_Static_assert(offsetof(Sf2FightZoomState, model) == 0, "model pointer");
_Static_assert(offsetof(Sf2FightZoomState, words) == 4, "live zoom words");
_Static_assert(offsetof(Sf2FightZoomState, active) == 24, "zoom byte gate");
_Static_assert(offsetof(Sf2FightZoomState, reserved) == 25, "reserved bytes");
_Static_assert(offsetof(Sf2FightZoomState, initial_time) == 28, "countdown");
#endif

static float value(uint32_t b) { float f; memcpy(&f, &b, 4); return f; }
static uint32_t bits(float f) { uint32_t b; memcpy(&b, &f, 4); return b; }
static int32_t signed_word(uint32_t b) { int32_t n; memcpy(&n, &b, 4); return n; }
static int is_nan(uint32_t b) { return (b & 0x7fffffffu) > 0x7f800000u; }
enum Operation { ADD, SUB, DIV };

/* VFP DN=0: first signaling, then first quiet NaN. Finite arithmetic is real
 * binary32, preserving each rounding and the original operand order. */
static uint32_t binary(uint32_t a, uint32_t b, enum Operation op) {
    if (is_nan(a) && !(a & 0x00400000u)) return a | 0x00400000u;
    if (is_nan(b) && !(b & 0x00400000u)) return b | 0x00400000u;
    if (is_nan(a)) return a;
    if (is_nan(b)) return b;
    float x = value(a), y = value(b), r;
    if (op == ADD) r = x + y;
    else if (op == SUB) r = x - y;
    else r = x / y;
    uint32_t out = bits(r);
    return is_nan(out) ? 0x7fc00000u : out;
}

Sf2AnimResult sf2_scene_zoom_progress(Sf2FightZoomState *state) {
    if (!state) return SF2_ANIM_ARGUMENT;
    if (!state->active) return SF2_ANIM_OK;
    int32_t duration = signed_word(state->words[0]);
    int32_t elapsed = signed_word(state->words[1]);
    uint32_t lower = state->words[4], upper = state->words[2];
    uint32_t difference = binary(lower, upper, SUB) & 0x7fffffffu;
    /* VCVT.F32.S32 #1 converts the fixed-point signed integer / 2. All
     * int32 values are far from exponent limits, so this exact power-of-two
     * scale commutes with RNE conversion. Do not use integer duration / 2
     * as the divisor: odd durations must retain their fractional half. */
    float divisor = (float)duration * 0.5f;
    uint32_t delta = binary(difference, bits(divisor), DIV);
    uint32_t next;
    if (elapsed > duration / 2) { /* signed division truncates toward zero */
        next = binary(delta, state->words[3], ADD);
        if (value(upper) < value(next)) next = upper;
    } else {
        next = binary(state->words[3], delta, SUB);
        if (value(lower) > value(next)) next = lower;
    }
    volatile Sf2FightZoomState *out = state;
    out->words[3] = next;
    out->words[1] = state->words[1] + 1u;
    return SF2_ANIM_OK;
}
