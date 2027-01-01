#include "sf2/fight_style.h"
#include <assert.h>
#include <stdio.h>
int main(void) {
    static const Sf2FightStyleRules rules = {0.5f, 0.08f, 2.0f, {1.0f, 1.0f, 1.0f, 1.0f, 1.0f, 1.0f}};
    Sf2FightStyle style;
    Sf2FightStyleColumn top, below;
    Sf2FightStylePlace place;
    sf2_fight_style_init(&style);
    sf2_fight_style_init(0);
    assert(!sf2_fight_style_hit(&style, &rules, 3u, 1.0f) && style.value[0] == 0.5f);
    assert(!sf2_fight_style_hit(&style, &rules, 3u, 1.0f) && style.value[0] == 0.75f && style.count == 1u);
    sf2_fight_style_column(&style, 1u, &below);
    assert(below.width == 0.0f);
    assert(!sf2_fight_style_hit(&style, &rules, 4u, 1.0f) && style.level == 1 && style.value[1] == 0.25f && style.value[0] == 1.0f);
    sf2_fight_style_column(&style, 0u, &top);
    sf2_fight_style_column(&style, 1u, &below);
    assert(top.right == 71.5f && below.right == top.right - top.width && below.width + top.width == 158.0f);
    for (uint32_t i = 0; i < 200u; ++i) sf2_fight_style_update(&style, &rules, 1u);
    assert(style.value[1] == 0.0f && style.level == 1);
    for (uint32_t i = 10u; i < 10u + SF2_STYLE_MOVES - 2u; ++i) assert(!sf2_fight_style_hit(&style, &rules, i, 1.3f));
    assert(sf2_fight_style_hit(&style, &rules, 9999u, 1.0f) == 1 && style.level == 5 && style.value[5] == 1.0f);
    sf2_fight_style_round(&style);
    assert(!style.level && style.best == 5 && !style.count && style.value[5] == 0.0f);
    sf2_fight_style_place(0u, &place);
    assert(place.scale_x == -1.0f && place.name_x == -320.0f);
    puts("test_fight_style: PASS");
}
