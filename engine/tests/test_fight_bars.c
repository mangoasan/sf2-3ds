#include "sf2/fight_bars.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
int main(void) {
    Sf2FightBar bar;
    assert(sf2_fight_bar_init(0, 1.0f, 282.0f, 275.0f, -3.0f) == SF2_FIGHT_BAR_INVALID);
    assert(sf2_fight_bar_init(&bar, NAN, 282.0f, 275.0f, -3.0f) == SF2_FIGHT_BAR_INVALID);
    assert(sf2_fight_bar_reset(0, 1.0f) && sf2_fight_bar_update(0, 1.0f, 0.01f, 1u));
    assert(!sf2_fight_bar_init(&bar, 1.0f, 282.0f, 275.0f, -3.0f) && bar.per_bar == 1.0f);
    assert(!sf2_fight_bar_reset(&bar, 1.0f));
    assert(bar.full.scale_x == 275.0f && bar.full.position_x == 138.0f && bar.full.visible == 1u);
    /* A hit of 0.2: the health moves in 10 frames, the trail waits 60 frames, then 30. */
    sf2_fight_bar_update(&bar, 0.8f, 0.01f, 1u);
    assert(bar.delay == 59.0f && bar.frames == 9 && bar.trail_shown == 1.0f);
    for (int k = 0; k < 59; ++k) sf2_fight_bar_update(&bar, 0.8f, 0.01f, 1u);
    assert(bar.shown == 0.8f && bar.trail_frames == 30 && bar.trail_target == 0.8f);
    for (int k = 0; k < 30; ++k) sf2_fight_bar_update(&bar, 0.8f, 0.01f, 1u);
    assert(bar.trail_shown == 0.8f);
    /* LifeBarMin: a living fighter keeps a visible bar. */
    sf2_fight_bar_update(&bar, 0.001f, 0.01f, 1u);
    assert(bar.target == 0.01f);
    float corners[8];
    sf2_fight_bar_corners(&bar.full, 0.5f, 22.0f, corners);
    assert(corners[1] == -11.0f && corners[7] == 11.0f && corners[2] - corners[0] == bar.full.scale_x);
    sf2_fight_bar_corners(0, 0.5f, 22.0f, corners);
    for (unsigned i = 0; i < 20000u; ++i) {
        const float h = (float)(i % 1201u) / 1000.0f - 0.1f;
        sf2_fight_bar_update(&bar, h, 0.01f, 1u + i % 4u);
        assert(bar.full.scale_x >= 0.0f && bar.trail.scale_x >= 0.0f);
        if (i % 997u == 0u) sf2_fight_bar_reset(&bar, h);
    }
    puts("test_fight_bars: PASS");
}
