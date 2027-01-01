#include "sf2/scene_zoom.h"
#include <assert.h>
#include <stdint.h>
#include <string.h>

int main(void) {
    assert(sf2_scene_zoom_progress(NULL) == SF2_ANIM_ARGUMENT);
    Sf2FightZoomState s = {(const Sf2FightZoomModel *)(uintptr_t)1,
        {3, 0, 0x3f800000u, 0x3f800000u, 0}, 0, {0x5a, 0xc3, 0x69}, 17};
    Sf2FightZoomState old = s;
    assert(sf2_scene_zoom_progress(&s) == SF2_ANIM_OK);
    assert(memcmp(&s, &old, sizeof s) == 0);
    s.active = 255;
    assert(sf2_scene_zoom_progress(&s) == SF2_ANIM_OK);
    assert(s.words[1] == 1 && s.words[3] == 0x3eaaaaaau);
    assert(sf2_scene_zoom_progress(&s) == SF2_ANIM_OK);
    assert(s.words[1] == 2 && s.words[3] == 0);
    assert(sf2_scene_zoom_progress(&s) == SF2_ANIM_OK);
    assert(s.words[1] == 3 && s.words[3] == 0x3f2aaaabu);
    assert(sf2_scene_zoom_progress(&s) == SF2_ANIM_OK);
    assert(s.words[1] == 4 && s.words[3] == 0x3f800000u);
    s.words[1] = UINT32_MAX;
    assert(sf2_scene_zoom_progress(&s) == SF2_ANIM_OK);
    assert(s.words[1] == 0);
    s.words[0] = 0; s.words[2] = s.words[3] = s.words[4] = 0;
    assert(sf2_scene_zoom_progress(&s) == SF2_ANIM_OK);
    assert(s.words[3] == 0x7fc00000u);
    assert(s.model == old.model && s.initial_time == old.initial_time);
    assert(memcmp(s.reserved, old.reserved, sizeof s.reserved) == 0);
    return 0;
}
