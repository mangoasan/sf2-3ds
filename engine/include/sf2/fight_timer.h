#ifndef SF2_FIGHT_TIMER_H
#define SF2_FIGHT_TIMER_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* The text of the round timer: 4a406854 -> 4a4061dc (number) -> 4a1845fc ->
 * 4a17e18c (glyphs of one BMFont line), in the node that 4a406ad4 makes.
 *
 * Only what that label needs: one line, no markup ("|", "<", line breaks), no
 * kerning pairs (sakkalShadowNumbers.fnt has none). Digits are grouped by
 * thousands as the original does (+0x18a, 4a17d38c). The caller supplies the storage; nothing is allocated. */
typedef struct {
    int32_t id;                         /* character */
    int16_t x, y, width, height;        /* pixels of the atlas of the font */
    int16_t xoffset, yoffset, xadvance;
    int16_t pad;
} Sf2FontGlyph;

typedef struct {
    float x, y;                         /* centre of the sprite, Y up */
    const Sf2FontGlyph *glyph;
} Sf2FontSprite;

enum { SF2_FONT_LINE_GLYPHS = 12 };
typedef struct {
    float width, height;                /* content size of the text node */
    uint32_t count;
    Sf2FontSprite sprites[SF2_FONT_LINE_GLYPHS];
} Sf2FontLine;

/* 4a17e18c for a plain line at scale 1: the origin is the left bottom corner of
 * the text node. Characters the font does not have are skipped. Returns 0, or 1
 * when the arguments are missing, the text is empty or too long, or it holds a
 * character that starts markup or a new line. */
int sf2_font_line(const Sf2FontGlyph *glyphs, uint32_t glyph_count, int32_t line_height,
                  const char *text, Sf2FontLine *out);

/* 4a406854: the number shown for the seconds left (never below 0), as 4a4061dc writes it. */
uint32_t sf2_fight_timer_text(int32_t seconds, char out[12]);

/* The place of the label (4a406ad4): font size 150, position (-3, -60) from the
 * top centre of the screen, colour 0xffd9a0 (4a8f3fcc). A point of the text node is
 * at x + scale * (point.x - width / 2), y + scale * (point.y - height / 2) there. */
typedef struct {
    float x, y, scale;
    uint8_t red, green, blue, pad;
} Sf2FightTimerPlace;
void sf2_fight_timer_place(int32_t line_height, Sf2FightTimerPlace *out);
#ifdef __cplusplus
}
#endif
#endif
