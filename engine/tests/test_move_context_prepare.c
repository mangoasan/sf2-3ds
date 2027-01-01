#include <assert.h>
#include <math.h>
#include <string.h>
#include "sf2/move_context_prepare.h"
#include "sf2/move_event.h"

int main(void) {
    Sf2InputHistory input;
    sf2_input_history_init(&input);
    input.published.orientation = 255u;
    input.published.opaque[2] = 0x12345678u;
    Sf2InputNotification notice;
    assert(sf2_input_history_press(&input, 13u, &notice) == SF2_ANIM_OK);
    const Sf2MoveText name[] = {{"UpperCut", 8u}};
    Sf2MoveTextList list = {name, 1u};
    Sf2MoveContextModel me = {0}, first = {0}, last = {0};
    me.input = &input; me.class_kind = first.class_kind = last.class_kind = 1u;
    me.health_key_initialized = 1u; /* real encoded zero: words 0,0, key 0 */
    me.names.move_names = &list;
    me.sign = -128; me.animation_latch = 255u; me.animation_frame = 99u;
    me.remaining = INFINITY; me.physics_frame = -1;
    me.player_one = 255u; me.keys_check = 2u;
    first.sign = 1; last.sign = -1; last.names.move_names = &list;
    const Sf2MoveContextModel *children[] = {&first, &last};
    me.children = children; me.child_count = 2u; me.parent = &me;
    Sf2MoveContextPrepared p = {0};
    assert(sf2_move_context_prepare_detached(&p, &me, 0) == SF2_ANIM_OK);
    assert(p.signs[0] == -128 && p.signs[2] == -128 && p.signs[3] == -1);
    assert(p.frames[0] == 99u && p.frames[2] == 99u);
    assert(p.remaining == INT32_MAX && p.condition.player_one == 255u);
    assert(p.condition.keys == &p.key_view && p.key_view.tap.count == 1u);
    assert(p.key_view.tap.values[0] == 13u && input.published.opaque[2] == 0x12345678u);
    assert(p.condition.keys_orientation == 255u && p.condition.health == 0.0f);
    assert(p.condition.animations[3].items == name);
    Sf2MoveEventSpec spec = {{"$Move",5u},{0,0u},10u,1u,0,0,{0}};
    Sf2MoveEvent event = {0,10u,0,0,{0}}; uint32_t matched;
    p.condition.moves = list;
    assert(sf2_move_event_match_context(&spec,&event,&p.condition,0u,&matched) == SF2_ANIM_OK && matched == 1u);
    me.names.physics_active = 255u; me.names.move_names = 0;
    me.child_count = 0u; me.parent = 0; me.remaining = NAN;
    assert(sf2_move_context_prepare_detached(&p,&me,0) == SF2_ANIM_OK);
    assert(p.condition.animations[0].items == name && p.condition.animations[3].items == name);
    assert(p.remaining == 0 && p.signs[3] == 1 && p.frames[3] == 0u);
    Sf2MoveContextPrepared before = p;
    Sf2InputHistory input_before = input;
    me.health_words[1] = 0x7fc00000u;
    assert(sf2_move_context_prepare_detached(&p,&me,0) == SF2_ANIM_ARGUMENT);
    assert(!memcmp(&p,&before,sizeof p) && !memcmp(&input,&input_before,sizeof input));
    me.health_words[1] = 0u; me.health_key_initialized = 0u;
    assert(sf2_move_context_prepare_detached(&p,&me,0) == SF2_ANIM_UNSUPPORTED);
    assert(sf2_move_context_prepare_detached(&p,&me,&me) == SF2_ANIM_UNSUPPORTED);
    me.health_key_initialized = 1u; me.input->current.tap_count = SF2_INPUT_BUTTONS + 1u;
    assert(sf2_move_context_prepare_detached(&p,&me,0) == SF2_ANIM_ARGUMENT);
    assert(!memcmp(&p,&before,sizeof p));
    return 0;
}
