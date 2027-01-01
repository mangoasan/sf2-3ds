#include "sf2/fight_zoom.h"
#include <assert.h>
#include <string.h>

int main(void) {
    Sf2FightZoomPayload payload = {{15, 0xa5a5a5a5u, 42, 43, 0x3f000000u}};
    Sf2FightZoomPoint a = {0, 0}, b = {0x43960000u, 0x43c80000u};
    Sf2FightZoomInfo info = {0x447a0000u};
    Sf2FightZoomSettings settings = {0x43fa0000u};
    Sf2FightZoomModel model = {0, 0x3f800000u, 0x44160000u, &info, &a, &b};
    Sf2FightZoomState state;
    memset(&state, 0xa5, sizeof state);
    state.model = &model;
    Sf2FightZoomState before = state;
    assert(sf2_fight_zoom_notify(NULL, NULL, NULL) == SF2_ANIM_OK);
    assert(sf2_fight_zoom_notify(&state, NULL, NULL) == SF2_ANIM_OK);
    assert(memcmp(&state, &before, sizeof state) == 0);
    assert(sf2_fight_zoom_notify(NULL, &payload, &settings) == SF2_ANIM_ARGUMENT);
    assert(sf2_fight_zoom_notify(&state, &payload, NULL) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&state, &before, sizeof state) == 0);
    model.info = NULL;
    assert(sf2_fight_zoom_notify(&state, &payload, &settings) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&state, &before, sizeof state) == 0);
    model.info = &info;
    assert(sf2_fight_zoom_notify(&state, &payload, &settings) == SF2_ANIM_OK);
    assert(state.active == 1 && state.reserved[0] == 0xa5);
    assert(state.words[0] == 15 && state.initial_time == 15 && state.words[1] == 0);
    assert(state.words[2] == 0x3f400000u && state.words[3] == 0x3f400000u);
    assert(state.words[4] == 0x40000000u);
    model.locked = 0x101u; model.first = NULL; model.second = (void *)1;
    assert(sf2_fight_zoom_notify(&state, &payload, NULL) == SF2_ANIM_OK);
    assert(state.words[2] == 0x3f800000u);
    state.model = NULL;
    before = state;
    assert(sf2_fight_zoom_notify(&state, &payload, &settings) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&state, &before, sizeof state) == 0);
    return 0;
}
