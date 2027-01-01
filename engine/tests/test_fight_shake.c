#include "sf2/fight_shake.h"
#include <assert.h>
#include <limits.h>
#include <string.h>

int main(void) {
    Sf2FightShakePayload payload = { INT_MAX, INT_MIN, 0x7f800001u, 0x80000000u, 0, 0 };
    Sf2FightShakeBar bar = { 0xa5 };
    Sf2FightShakeHud hud = { &bar, &bar };
    Sf2FightShakeTarget target = { &hud, 0xa5, {0xa5, 0xa5, 0xa5} };
    Sf2FightShakeTarget *listeners[] = { &target };
    Sf2FightShakeState state = {0};
    state.start_listeners = listeners;
    state.start_listener_count = 1;
    Sf2FightShakePayload old = payload;
    assert(sf2_fight_shake_notify(&state, &payload) == SF2_ANIM_OK);
    assert(state.payload == &payload && state.pause_active == 1 && state.effect_active == 1);
    assert(state.pause_remaining_bits == 0x4f000000u);
    assert(state.effect_remaining_bits == 0xcf000000u && state.effect_total_bits == 0xcf000000u);
    assert(bar.paused == 1 && target.simulation_enabled == 0 && target.reserved[0] == 0xa5);
    assert(memcmp(&payload, &old, sizeof old) == 0);
    payload.effect_time = 7;
    assert(state.payload->effect_time == 7 && state.effect_total_bits == 0xcf000000u);
    assert(sf2_fight_shake_notify(&state, &payload) == SF2_ANIM_OK);
    assert(state.effect_total_bits == 0x40e00000u);
    Sf2FightShakeState saved = state;
    assert(sf2_fight_shake_notify(&state, NULL) == SF2_ANIM_OK);
    assert(memcmp(&state, &saved, sizeof state) == 0);
    assert(sf2_fight_shake_notify(NULL, NULL) == SF2_ANIM_OK);
    assert(sf2_fight_shake_notify(NULL, &payload) == SF2_ANIM_ARGUMENT);
    target.hud = NULL;
    assert(sf2_fight_shake_notify(&state, &payload) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&state, &saved, sizeof state) == 0);
    listeners[0] = NULL;
    assert(sf2_fight_shake_notify(&state, &payload) == SF2_ANIM_ARGUMENT);
    state.start_listeners = NULL;
    saved = state;
    assert(sf2_fight_shake_notify(&state, &payload) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&state, &saved, sizeof state) == 0);
    state.start_listener_count = 0;
    assert(sf2_fight_shake_notify(&state, &payload) == SF2_ANIM_OK);
    return 0;
}
