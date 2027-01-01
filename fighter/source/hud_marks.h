#pragma once
#include "hud_texture.h"
#include "sf2/fight_marks.h"

/* Marks of the won rounds: Round_Undone.png and Round_Done.png in the places of
 * sf2_fight_marks_*, checked against 0x4a40193c and 0x4a401e64. */
class HudMarks {
    HudTexture texture;

public:
    static float mark_width() { return g_assets && g_assets->marks_part_count >= 2u ? static_cast<float>(g_assets->marks_parts[1].width) : 33.0f; }
    bool load() { return g_assets && g_assets->marks_part_count >= 2u && texture.load(g_assets->marks_texture); }
    void destroy() { texture.destroy(); }
    void draw(const Sf2FightMarks &marks) const {
        if (!g_assets || g_assets->marks_part_count < 2u) return;
        for (uint32_t i = 0; i < marks.count; ++i) {
            const Sf2FightMark &m = marks.marks[i];
            const HudPart &p = g_assets->marks_parts[m.done ? 1 : 0];
            texture.draw(p.x, p.y, p.width, p.height, m.x, m.y, m.scale_x, 1.0f);
        }
    }
};
