#include "sf2/scene_timers.h"
#include <stddef.h>
#include <string.h>

#if UINTPTR_MAX == UINT32_MAX
_Static_assert(sizeof(Sf2SceneTimers) == 20, "ARM scene timers layout");
_Static_assert(offsetof(Sf2SceneTimers, shake) == 0, "ARM shake view");
_Static_assert(offsetof(Sf2SceneTimers, end_listeners) == 4, "ARM end list");
_Static_assert(offsetof(Sf2SceneTimers, end_listener_count) == 8, "ARM end count");
_Static_assert(offsetof(Sf2SceneTimers, enabled) == 12, "ARM scene gate");
_Static_assert(offsetof(Sf2SceneTimers, zoom_active) == 13, "ARM zoom gate");
_Static_assert(offsetof(Sf2SceneTimers, zoom_remaining) == 16, "ARM zoom counter");
_Static_assert(sizeof(Sf2FightShakeState) == 32, "existing shake layout");
_Static_assert(offsetof(Sf2FightShakeState, pause_remaining_bits) == 8, "pause time");
_Static_assert(offsetof(Sf2FightShakeState, effect_remaining_bits) == 16, "effect time");
#endif
_Static_assert(sizeof(Sf2SceneTimerEvents) == 12, "notification journal layout");
_Static_assert(offsetof(Sf2SceneTimerEvents, channels) == 4, "notification slots");

static float as_float(uint32_t bits) {
    float result;
    memcpy(&result, &bits, sizeof result);
    return result;
}

static uint32_t minus_one(uint32_t bits) {
    /* VFP DN=0 quiets an input NaN, retaining its sign/payload. */
    if ((bits & 0x7fffffffu) > 0x7f800000u) return bits | 0x00400000u;
    float result = as_float(bits) - 1.0f;
    uint32_t output;
    memcpy(&output, &result, sizeof output);
    return output;
}

Sf2AnimResult sf2_scene_timers_step(Sf2SceneTimers *timers,
    Sf2SceneTimerEvents *events) {
    if (!timers || !events) return SF2_ANIM_ARGUMENT;
    if (timers->enabled) {
        if (!timers->shake) return SF2_ANIM_ARGUMENT;
        if (timers->shake->pause_active &&
            as_float(timers->shake->pause_remaining_bits) <= 0.0f) {
            if (timers->end_listener_count && !timers->end_listeners)
                return SF2_ANIM_ARGUMENT;
            for (uint32_t i = 0; i < timers->end_listener_count; ++i)
                if (!timers->end_listeners[i] || !timers->end_listeners[i]->hud)
                    return SF2_ANIM_ARGUMENT;
        }
    }
    volatile Sf2SceneTimerEvents *journal = events;
    journal->count = 0;
    if (!timers->enabled) return SF2_ANIM_OK;
    volatile Sf2FightShakeState *state = timers->shake;
    if (state->pause_active) {
        if (as_float(state->pause_remaining_bits) <= 0.0f) {
            state->pause_active = 0;
            journal->channels[journal->count] = 1;
            journal->count++;
            (void)sf2_fight_pause_end_notify(timers->end_listeners,
                timers->end_listener_count);
        }
        state->pause_remaining_bits = minus_one(state->pause_remaining_bits);
    }
    if (state->effect_active) {
        if (as_float(state->effect_remaining_bits) <= 0.0f) {
            state->effect_total_bits = 0;
            state->effect_active = 0;
            journal->channels[journal->count] = 2;
            journal->count++;
        }
        state->effect_remaining_bits = minus_one(state->effect_remaining_bits);
    }
    if (timers->zoom_active) {
        uint32_t old = timers->zoom_remaining;
        ((volatile Sf2SceneTimers *)timers)->zoom_remaining = old - 1u;
        if (old == 0 || (old & 0x80000000u))
            ((volatile Sf2SceneTimers *)timers)->zoom_active = 0;
    }
    return SF2_ANIM_OK;
}
