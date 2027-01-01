#pragma once
#include "asset_tables.h"
#include "hud_texture.h"

/* The style bar under each portrait and the name of the style. Its state is sf2_fight_style_*, checked
 * against the original; the columns are sheared as those of the health bars (0x4a1576e4, 0x4a02855c). */
class HudStyle {
    HudTexture texture;

    void column(const Sf2FightStyleColumn &c, const HudPart &p) const {
        if (!(c.width > 0.0f)) return;
        C3D_Mtx saved;
        C2D_ViewSave(&saved);
        C2D_ViewTranslate(c.right - c.width - SF2_FIGHT_STYLE_SLOPE * static_cast<float>(p.height) * 0.5f, -0.5f * static_cast<float>(p.height));
        C2D_ViewShear(SF2_FIGHT_STYLE_SLOPE, 0.0f);
        texture.draw_here(p, true, c.width, -1.0f);
        C2D_ViewRestore(&saved);
    }

public:
    bool load() { return g_assets && g_assets->style_part_count >= 1u + SF2_STYLE_LEVELS + 5u && texture.load(g_assets->style_texture); }
    void destroy() { texture.destroy(); }

    void draw(const Sf2FightStyle &style, unsigned side) const {
        if (!g_assets || g_assets->style_part_count < 1u + SF2_STYLE_LEVELS + 5u) return;
        const HudPart &empty = g_assets->style_parts[0];
        const uint32_t level = static_cast<uint32_t>(style.level);
        Sf2FightStylePlace place;
        Sf2FightStyleColumn part;
        sf2_fight_style_place(side, &place);
        C3D_Mtx saved;
        C2D_ViewSave(&saved);
        C2D_ViewTranslate(hud_x(place.x), hud_y(place.y));
        C2D_ViewScale(place.scale_x * kHudUnit, -kHudUnit);                 /* bar space: Y up */
        C3D_Mtx bar;
        C2D_ViewSave(&bar);
        C2D_ViewTranslate(-0.5f * static_cast<float>(empty.width), -0.5f * static_cast<float>(empty.height));
        texture.draw_here(empty, false, 1.0f, -1.0f);
        C2D_ViewRestore(&bar);
        if (level) {
            sf2_fight_style_column(&style, 1u, &part);
            column(part, g_assets->style_parts[level]);
        }
        sf2_fight_style_column(&style, 0u, &part);
        column(part, g_assets->style_parts[1u + level]);
        C2D_ViewRestore(&saved);
        if (!level) return;
        const HudPart &name = g_assets->style_parts[1 + SF2_STYLE_LEVELS + level - 1];
        texture.draw(name.x, name.y, name.width, name.height, place.name_x + (side ? -0.5f : 0.5f) * static_cast<float>(name.width), place.name_y, 1.0f, 1.0f);
    }
};
