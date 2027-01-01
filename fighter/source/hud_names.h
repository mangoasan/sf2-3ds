#pragma once
#include "hud_texture.h"
#include "sf2/fight_names.h"
#include "ui.h"

/* Names of the fighters in the font of the language, over their shadows: size 67, not wider than 250, from -315 and up to
 * 315 (0x4a401b00, sf2_fight_name_place). */
inline void draw_names(const ui::Font &font, const char *const names[2]) {
    const ui::View top = {200.0f, 0.0f, kHudUnit};
    for (unsigned side = 0; side < 2; ++side) {
        const float width = font.width(names[side], 67.0f), k = font.node_scale(67.0f) * (width > 250.0f ? 250.0f / width : 1.0f);
        const float x = side ? 315.0f : -315.0f;
        const ui::Align align = side ? ui::kRight : ui::kLeft;
        font.draw(top, names[side], x + SF2_FIGHT_NAME_SHADOW_X * k, -65.0f + SF2_FIGHT_NAME_SHADOW_Y * k, 67.0f, SF2_FIGHT_NAME_SHADOW_OPACITY << 24, align, 250.0f);
        font.draw(top, names[side], x, -65.0f, 67.0f, 0xffa0d9ffu, align, 250.0f);
    }
}
