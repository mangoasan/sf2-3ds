#include "sf2/fight_panel.h"
#include <assert.h>
#include <stdio.h>
int main(void) {
    Sf2FightPlace node, picture;
    sf2_fight_panel_bar(0u, 282.0f, 13.0f, &node, &picture);
    assert(node.x == -194.0f && node.y == -93.5f && node.scale_x == 1.0f && picture.x == -194.0f);
    sf2_fight_panel_bar(1u, 282.0f, 13.0f, &node, &picture);
    assert(node.x == -88.0f && node.scale_x == -1.0f && picture.x == 194.0f && picture.y == -93.5f);
    sf2_fight_panel_bar(1u, 282.0f, 13.0f, 0, 0);
    sf2_fight_panel_portrait(0u, &picture);
    assert(picture.x == -415.0f && picture.scale_x < 0.0f && picture.scale_y > 0.615f);
    sf2_fight_panel_portrait(1u, 0);
    puts("test_fight_panel: PASS");
}
