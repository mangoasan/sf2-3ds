#include "sf2/fight_names.h"

_Static_assert(sizeof(Sf2FightNameFont) == 16, "name font layout");
_Static_assert(sizeof(Sf2FightNamePlace) == 12, "name place layout");

int32_t sf2_fight_name_line_height(const Sf2FightNameFont *font) {
    return font ? (int32_t)((float)font->line_height * font->height_scale * 1.0f) : 0;
}

/* 4a184700: size -> scale of the text node. */
static float scale_of(const Sf2FightNameFont *font, float size) { return (size * font->scale) / (float)font->line_height; }

/* 4a1841c8: the size that makes the text as wide as the limit. */
static float squeeze(const Sf2FightNameFont *font, float scale, float width, float limit) {
    return scale_of(font, (limit / (width * scale)) * (((float)font->line_height * scale) / font->scale));
}

void sf2_fight_name_place(const Sf2FightNameFont *font, uint32_t side, float width, Sf2FightNamePlace *out) {
    if (!font || !out) return;
    const float limit = 250.0f;
    float scale = scale_of(font, 67.0f);
    if (width * scale > limit) {                        /* 4a1842a4 */
        scale = squeeze(font, scale, width, limit);
        if (width * scale < limit * 0.96f) scale = squeeze(font, scale, width, limit);
    }
    const float used = width * scale, half = used * 0.5f;
    const float above = ((float)font->line_height - (float)sf2_fight_name_line_height(font)) * 0.5f + 1.0f * font->shift_y;
    out->x = (side ? 315.0f : -315.0f) + (side ? half + (0.0f - used) : half);      /* 4a183c24: aligned left or right */
    out->y = -65.0f + above * scale;
    out->scale = scale;
}
