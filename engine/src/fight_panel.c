#include "sf2/fight_panel.h"

_Static_assert(sizeof(Sf2FightPlace) == 16, "place layout");

void sf2_fight_panel_bar(uint32_t side, float width, float height, Sf2FightPlace *node, Sf2FightPlace *picture) {
    const float x = (side ? 53.0f : -53.0f) - width * 0.5f;
    const float y = height * 0.5f - 100.0f;
    const float scale = side ? -1.0f : 1.0f;
    if (node) *node = (Sf2FightPlace){x, y, scale, 1.0f};
    /* The content of the bar node is a square of width, its anchor 0.5 is ignored
     * (+0xdd): its origin lands at x + anchor - scale * anchor. The picture sits there. */
    if (picture) *picture = (Sf2FightPlace){x + width * 0.5f - scale * (width * 0.5f), y, scale, 1.0f};
}

void sf2_fight_panel_portrait(uint32_t side, Sf2FightPlace *picture) {
    if (!picture) return;
    *picture = (Sf2FightPlace){side ? 415.0f : -415.0f, -110.0f, (side ? 200.0f : -200.0f) / 325.0f, 200.0f / 325.0f};
}
