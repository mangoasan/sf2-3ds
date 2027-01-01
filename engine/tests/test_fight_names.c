#include "sf2/fight_names.h"
#include <assert.h>
#include <stdio.h>
int main(void) {
    static const Sf2FightNameFont font = {107, 1.0f, 0.85f, -5.0f};
    Sf2FightNamePlace left, right, wide;
    assert(sf2_fight_name_line_height(&font) == 90 && sf2_fight_name_line_height(0) == 0);
    sf2_fight_name_place(&font, 0u, 278.0f, &left);
    sf2_fight_name_place(&font, 1u, 162.0f, &right);
    sf2_fight_name_place(&font, 0u, 900.0f, &wide);
    sf2_fight_name_place(&font, 0u, 900.0f, 0);
    sf2_fight_name_place(0, 0u, 900.0f, &wide);
    assert(left.x > -228.0f && left.x < -227.9f && right.x > 264.2f && right.x < 264.4f && left.scale == right.scale);
    assert(wide.scale * 900.0f < 250.1f && wide.scale * 900.0f > 249.9f);
    puts("test_fight_names: PASS");
}
