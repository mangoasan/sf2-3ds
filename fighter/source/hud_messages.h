#pragma once
#include <cstdio>
#include "hud_texture.h"
#include "sf2/fight_messages.h"
#include "ui.h"

/* Messages about hits: SHOCK, CRITICAL, FIRST STRIKE, HEAD HIT, COMBO with its number.
 * The list and the places are sf2_fight_messages_*, checked against 0x4a3f8c28; the
 * number uses the original font Carter_one_45 at size 90 (0x4a3f9f00). */
class HudMessages {
    HudTexture pictures, digits;

    static const HudPart *picture(uint32_t type) {
        if (!g_assets || g_assets->hits_part_count < 5u) return nullptr;
        return type <= SF2_MESSAGE_COMBO ? &g_assets->hits_parts[type] : type == SF2_MESSAGE_SHOCK ? &g_assets->hits_parts[4] : nullptr;
    }

    void draw_number(const Sf2FightMessages &list, const Sf2FightMessage &m, const Sf2FightMessagePlace &place, const C2D_ImageTint *tint) const {
        if (!(m.number_scale > 0.0f) || !g_assets) return;
        char number[12];
        Sf2FontLine line;
        std::snprintf(number, sizeof(number), "%lu", static_cast<unsigned long>(m.shown));
        if (sf2_font_line(g_assets->number_glyphs, g_assets->number_glyph_count, g_assets->number_line_height, number, &line)) return;
        const float scale = 90.0f / float(g_assets->number_line_height);
        const float centre = place.number_x - float(list.side) * line.width * scale * 0.5f;
        for (uint32_t k = 0; k < line.count; ++k) {
            const Sf2FontSprite &s = line.sprites[k];
            digits.draw(static_cast<uint16_t>(s.glyph->x), static_cast<uint16_t>(s.glyph->y), static_cast<uint16_t>(s.glyph->width),
                        static_cast<uint16_t>(s.glyph->height), centre + scale * (s.x - line.width * 0.5f),
                        place.number_y + m.number_scale * scale * (s.y - line.height * 0.5f), scale, m.number_scale * scale, tint);
        }
    }

public:
    bool load() { return g_assets && pictures.load(g_assets->hits_texture) && digits.load(g_assets->digits_texture); }
    void destroy() { pictures.destroy(); digits.destroy(); }
    /* hot: the atlas with hot_ground.png, or nullptr (rule_views.h). Its number has the colour 255, 183, 57 (0x4a807f60). */
    void draw(const Sf2FightMessages &list, const ui::Atlas *hot = nullptr) const {
        for (uint32_t i = 0; i < list.count; ++i) {
            const Sf2FightMessage &m = list.items[i];
            const HudPart *p = picture(m.type);
            Sf2FightMessagePlace place;
            if (const ui::Picture *ground = m.type == SF2_MESSAGE_HOT_GROUND && hot ? hot->find("hot_ground") : nullptr) {
                sf2_fight_message_place(&list, i, ground->canvas_w, &place);
                hot->draw({200.0f, 0.0f, kHudUnit}, "hot_ground", place.picture_x, place.picture_y + 4.0f);
                C2D_ImageTint tint;
                C2D_PlainImageTint(&tint, C2D_Color32(255, 183, 57, 255), 1.0f);
                C2D_SetTintMode(C2D_TintMult);
                draw_number(list, m, place, &tint);
                C2D_SetTintMode(C2D_TintSolid);
                continue;
            }
            if (!p) continue;
            sf2_fight_message_place(&list, i, p->width, &place);
            pictures.draw(p->x, p->y, p->width, p->height, place.picture_x, place.picture_y, 1.0f, 1.0f);
            if (m.shown) draw_number(list, m, place, nullptr);
        }
    }
};
