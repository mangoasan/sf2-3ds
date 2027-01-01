#include <assert.h>
#include <stdio.h>
#include "sf2/move_event.h"

int main(void)
{
    Sf2MoveEventSpec s = {0};
    Sf2MoveEvent e = {0};
    Sf2MoveText name = {0};
    s.type = e.type = 15u;
    uint32_t v = 0xeeeeeeeeu;
    assert(sf2_move_event_match_mod_expires(&s, &e, &name, &v) == SF2_ANIM_OK && v == 1u);
    name = (Sf2MoveText){"x", 1u};
    assert(sf2_move_event_match_mod_expires(&s, &e, &name, &v) == SF2_ANIM_OK && v == 0u);
    s.name = (Sf2MoveText){"x", 1u};
    assert(sf2_move_event_match_mod_expires(&s, &e, &name, &v) == SF2_ANIM_OK && v == 1u);
    s.negate = 255u;
    assert(sf2_move_event_match_mod_expires(&s, &e, &name, &v) == SF2_ANIM_OK && v == 0u);
    e.type = 14u;
    assert(sf2_move_event_match_mod_expires(&s, &e, &name, &v) == SF2_ANIM_OK && v == 0u);
    e.type = 15u;
    v = 0xeeeeeeeeu;
    assert(sf2_move_event_match(&s, &e, &v) == SF2_ANIM_UNSUPPORTED && v == 0xeeeeeeeeu);
    name = (Sf2MoveText){NULL, 1u};
    assert(sf2_move_event_match_mod_expires(&s, &e, &name, &v) == SF2_ANIM_ARGUMENT && v == 0xeeeeeeeeu);
    assert(sf2_move_event_match_mod_expires(&s, &e, NULL, &v) == SF2_ANIM_ARGUMENT && v == 0xeeeeeeeeu);
    puts("test_move_event_mod_expires: PASS");
    return 0;
}
