#include "sf2/scene_timers.h"
#include <assert.h>
#include <string.h>

int main(void) {
    Sf2FightShakeBar bar = {1};
    Sf2FightShakeHud hud = {&bar, &bar};
    Sf2FightShakeTarget target = {&hud, 0, {3, 4, 5}};
    Sf2FightShakeTarget *listeners[] = {&target, &target};
    Sf2FightShakeState state = {0};
    Sf2SceneTimers timers = {&state, listeners, 2, 1, 1, {6, 7}, 0x80000000u};
    Sf2SceneTimerEvents events = {55, {77, 88}};
    state.pause_active = 2; state.effect_active = 0xffffffffu;
    state.pause_remaining_bits = 0x80000000u;
    state.effect_remaining_bits = 0xbf000000u;
    state.effect_total_bits = 0x7f800001u;
    assert(sf2_scene_timers_step(&timers, &events) == SF2_ANIM_OK);
    assert(events.count == 2 && events.channels[0] == 1 && events.channels[1] == 2);
    assert(!state.pause_active && !state.effect_active && !state.effect_total_bits);
    assert(state.pause_remaining_bits == 0xbf800000u);
    assert(state.effect_remaining_bits == 0xbfc00000u);
    assert(!bar.paused && target.simulation_enabled == 1 && target.reserved[0] == 3);
    assert(!timers.zoom_active && timers.zoom_remaining == 0x7fffffffu);
    assert(sf2_scene_timers_step(&timers, &events) == SF2_ANIM_OK);
    assert(!events.count && state.pause_remaining_bits == 0xbf800000u);
    state.pause_active = 1; state.pause_remaining_bits = 0x7f800001u;
    assert(sf2_scene_timers_step(&timers, &events) == SF2_ANIM_OK);
    assert(!events.count && state.pause_active == 1 && state.pause_remaining_bits == 0x7fc00001u);
    timers.enabled = 0; timers.shake = 0; timers.end_listeners = 0;
    assert(sf2_scene_timers_step(&timers, &events) == SF2_ANIM_OK);
    timers.enabled = 1;
    Sf2SceneTimerEvents saved = events;
    assert(sf2_scene_timers_step(&timers, &events) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&events, &saved, sizeof saved) == 0);
    timers.shake = &state; state.pause_remaining_bits = 0;
    Sf2FightShakeState before = state;
    assert(sf2_scene_timers_step(&timers, &events) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&state, &before, sizeof state) == 0);
    listeners[1] = 0; timers.end_listeners = listeners;
    assert(sf2_scene_timers_step(&timers, &events) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&state, &before, sizeof state) == 0);
    assert(bar.paused == 0 && memcmp(&events, &saved, sizeof saved) == 0);
    listeners[1] = &target; target.hud = 0;
    assert(sf2_scene_timers_step(&timers, &events) == SF2_ANIM_ARGUMENT);
    assert(sf2_scene_timers_step(0, &events) == SF2_ANIM_ARGUMENT);
    assert(sf2_scene_timers_step(&timers, 0) == SF2_ANIM_ARGUMENT);
    return 0;
}
