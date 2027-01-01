#include <assert.h>
#include <stdio.h>
#include "sf2/move_event.h"

int main(void)
{
    Sf2MoveEventSpec s = {0};
    Sf2MoveEvent e = {0};
    Sf2MoveEventHitContext h = {0};
    Sf2MoveEventHitPart parts[] = {{{"A", 1u}, -1, 0}, {{"B", 1u}, 0, 10}};
    Sf2MoveEventHitInterval interval = {parts, 2u, 2u};
    s.type = e.type = 6u;
    s.name = (Sf2MoveText){"A", 1u};
    uint32_t v = 0xeeeeeeeeu;
    assert(sf2_move_event_match_hit(&s, &e, &h, &v) == SF2_ANIM_OK && v == 1u);
    h.interval = &interval;
    assert(sf2_move_event_match_hit(&s, &e, &h, &v) == SF2_ANIM_OK && v == 1u); /* no Move: -1 */
    h.animation_move = 1u;
    h.animation_counter = 2u;
    assert(sf2_move_event_match_hit(&s, &e, &h, &v) == SF2_ANIM_OK && v == 1u); /* first overlapping part */
    h.animation_counter = 3u;
    assert(sf2_move_event_match_hit(&s, &e, &h, &v) == SF2_ANIM_OK && v == 0u);
    h.physics_active = 255u;
    h.physics_frame = -1;
    assert(sf2_move_event_match_hit(&s, &e, &h, &v) == SF2_ANIM_OK && v == 1u);
    s.type_name = (Sf2MoveText){"Shock", 5u};
    h.shock = 255u;
    assert(sf2_move_event_match_hit(&s, &e, &h, &v) == SF2_ANIM_OK && v == 1u);
    s.type = e.type = 7u;
    assert(sf2_move_event_match_hit(&s, &e, &h, &v) == SF2_ANIM_OK && v == 0u);
    s.type_name = (Sf2MoveText){0};
    h.physics_frame = 11;
    v = 0xeeeeeeeeu;
    assert(sf2_move_event_match_hit(&s, &e, &h, &v) == SF2_ANIM_UNSUPPORTED && v == 0xeeeeeeeeu);
    interval.parts = NULL;
    assert(sf2_move_event_match_hit(&s, &e, &h, &v) == SF2_ANIM_ARGUMENT && v == 0xeeeeeeeeu);
    assert(sf2_move_event_match_hit(&s, &e, NULL, &v) == SF2_ANIM_ARGUMENT && v == 0xeeeeeeeeu);
    assert(sf2_move_event_match(&s, &e, &v) == SF2_ANIM_UNSUPPORTED && v == 0xeeeeeeeeu);
    puts("test_move_event_hit: PASS");
    return 0;
}
