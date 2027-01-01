#ifndef SF2_FIGHT_NAMES_H
#define SF2_FIGHT_NAMES_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* The name of a fighter above its health bar: 4a401b00 with the label 4a1843fc /
 * 4a184700 / 4a1842a4. The glyphs of the line come from sf2_font_line (the same
 * 4a17e18c) with the line height that sf2_fight_name_line_height gives. */
typedef struct {
    int32_t line_height;        /* lineHeight of the .fnt */
    float scale;                /* Font Scale of localization.xml */
    float height_scale;         /* CustomHeightScale */
    float shift_y;              /* ShiftY */
} Sf2FightNameFont;

/* Centre of the text node from the top centre of the screen, Y up, and its scale. */
typedef struct { float x, y, scale; } Sf2FightNamePlace;

/* 4a1843fc: the glyphs are laid out with this height, not with the one of the font. */
int32_t sf2_fight_name_line_height(const Sf2FightNameFont *font);
/* width: of the line. Size 67, squeezed to 250 units; the left name starts at
 * -315, the right one ends at 315. */
void sf2_fight_name_place(const Sf2FightNameFont *font, uint32_t side, float width, Sf2FightNamePlace *out);

/* 4a183444 and 4a18391c: every glyph has a black copy under it, moved by (4, -3)
 * units of the text node, with opacity 100 of 255. */
#define SF2_FIGHT_NAME_SHADOW_X 4.0f
#define SF2_FIGHT_NAME_SHADOW_Y (-3.0f)
#define SF2_FIGHT_NAME_SHADOW_OPACITY 100u
/* Colour of the glyphs, 4a8081d0: 0xffd9a0. */
#ifdef __cplusplus
}
#endif
#endif
