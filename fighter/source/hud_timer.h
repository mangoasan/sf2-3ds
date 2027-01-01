#pragma once
#include "hud_texture.h"
#include "sf2/fight_timer.h"

/* The round timer with the original font sakkalShadowNumbers. The number, the glyph
 * layout and the place are sf2_fight_timer_* and sf2_font_line, checked against
 * 0x4a406854 and 0x4a17e18c; this file draws the glyph rectangles of the font. */
class HudTimer {
    HudTexture texture;

public:
    bool load() { return g_assets && texture.load(g_assets->timer_texture); }
    void destroy() { texture.destroy(); }
    void draw(int32_t seconds) const {
        if (!g_assets) return;
        char number[12];
        Sf2FontLine line;
        sf2_fight_timer_text(seconds, number);
        if (sf2_font_line(g_assets->timer_glyphs, g_assets->timer_glyph_count, g_assets->timer_line_height, number, &line)) return;
        Sf2FightTimerPlace place;
        sf2_fight_timer_place(g_assets->timer_line_height, &place);
        /* The original multiplies the pixels of the sprite by its colour. */
        C2D_ImageTint tint;
        C2D_PlainImageTint(&tint, C2D_Color32(place.red, place.green, place.blue, 255), 1.0f);
        C2D_SetTintMode(C2D_TintMult);
        for (uint32_t i = 0; i < line.count; ++i) {
            const Sf2FontSprite &s = line.sprites[i];
            texture.draw(static_cast<uint16_t>(s.glyph->x), static_cast<uint16_t>(s.glyph->y), static_cast<uint16_t>(s.glyph->width),
                         static_cast<uint16_t>(s.glyph->height), place.x + place.scale * (s.x - line.width * 0.5f),
                         place.y + place.scale * (s.y - line.height * 0.5f), place.scale, place.scale, &tint);
        }
        C2D_SetTintMode(C2D_TintSolid);
    }
};
