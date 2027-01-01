#include "sf2/fight_pause_end.h"
#include <assert.h>
#include <string.h>

int main(void) {
    Sf2FightShakeBar bar = {255};
    Sf2FightShakeHud hud = {&bar, &bar}, empty = {0};
    Sf2FightShakeTarget target = {&hud, 0, {2, 3, 4}};
    Sf2FightShakeTarget other = {&empty, 255, {5, 6, 7}};
    Sf2FightShakeTarget invalid = {0};
    Sf2FightShakeTarget *listeners[] = {&target, &other};
    assert(sf2_fight_pause_end_notify(0, 0) == SF2_ANIM_OK);
    assert(sf2_fight_pause_end(0) == SF2_ANIM_ARGUMENT);
    assert(sf2_fight_pause_end(&invalid) == SF2_ANIM_ARGUMENT);
    assert(sf2_fight_pause_end_notify(0, 1) == SF2_ANIM_ARGUMENT);
    Sf2FightShakeTarget before = target;
    listeners[1] = 0;
    assert(sf2_fight_pause_end_notify(listeners, 2) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&target, &before, sizeof before) == 0 && bar.paused == 255);
    listeners[1] = &invalid;
    assert(sf2_fight_pause_end_notify(listeners, 2) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&target, &before, sizeof before) == 0 && bar.paused == 255);
    listeners[1] = &other;
    assert(sf2_fight_pause_end_notify(listeners, 2) == SF2_ANIM_OK);
    assert(bar.paused == 0 && target.simulation_enabled == 1);
    assert(other.simulation_enabled == 1 && target.hud == &hud);
    assert(target.reserved[0] == 2 && target.reserved[1] == 3 && target.reserved[2] == 4);
    hud.player = 0;
    bar.paused = 37;
    assert(sf2_fight_pause_end(&target) == SF2_ANIM_OK && bar.paused == 0);
    hud.enemy = 0;
    target.simulation_enabled = 0;
    assert(sf2_fight_pause_end(&target) == SF2_ANIM_OK && target.simulation_enabled == 1);
    return 0;
}
