#include "sf2/fight_shake.h"
#include <string.h>

static uint32_t signed_float_bits(int32_t number) {
    float converted = (float)number;
    uint32_t result;
    memcpy(&result, &converted, sizeof result);
    return result;
}

static void started(Sf2FightShakeTarget *target) {
    Sf2FightShakeHud *hud = target->hud;
    /* Volatile preserves repeated stores through aliased bar views. */
    if (hud->player) ((volatile Sf2FightShakeBar *)hud->player)->paused = 1u;
    if (hud->enemy) ((volatile Sf2FightShakeBar *)hud->enemy)->paused = 1u;
    ((volatile Sf2FightShakeTarget *)target)->simulation_enabled = 0u;
}

Sf2AnimResult sf2_fight_shake_notify(Sf2FightShakeState *state,
    const Sf2FightShakePayload *payload) {
    if (!payload) return SF2_ANIM_OK;
    if (!state || (state->start_listener_count && !state->start_listeners))
        return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0; i < state->start_listener_count; ++i) {
        if (!state->start_listeners[i] || !state->start_listeners[i]->hud)
            return SF2_ANIM_ARGUMENT;
    }
    volatile Sf2FightShakeState *out = state;
    out->payload = payload;
    out->pause_active = 1u;
    out->effect_active = 1u;
    out->pause_remaining_bits = signed_float_bits(payload->pause_time);
    out->effect_remaining_bits = signed_float_bits(payload->effect_time);
    out->effect_total_bits = signed_float_bits(payload->effect_time);
    for (uint32_t i = 0; i < state->start_listener_count; ++i)
        started(state->start_listeners[i]);
    return SF2_ANIM_OK;
}
