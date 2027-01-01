#include "sf2/fight_timer.h"

_Static_assert(sizeof(Sf2FontGlyph) == 20, "glyph layout");
_Static_assert(sizeof(Sf2FightTimerPlace) == 16, "place layout");

static const Sf2FontGlyph *find(const Sf2FontGlyph *glyphs, uint32_t count, int32_t id) {
    for (uint32_t i = 0; i < count; ++i)
        if (glyphs[i].id == id) return &glyphs[i];
    return 0;
}

/* 4a17d38c: a run of four digits or more gets 10 units before each group of three. */
static float spread(Sf2FontSprite *run, uint32_t count) {
    float total = 0.0f;
    if (count < 4u) return total;
    for (uint32_t group = count % 3u ? count % 3u : 3u; group < count; group += 3u) {
        for (uint32_t i = group; i < count; ++i) run[i].x += 10.0f;
        total += 10.0f;
    }
    return total;
}

int sf2_font_line(const Sf2FontGlyph *glyphs, uint32_t glyph_count, int32_t line_height,
                  const char *text, Sf2FontLine *out) {
    if (!glyphs || !text || !out || !text[0]) return 1;
    uint32_t length = 0;
    for (; text[length]; ++length)
        if (text[length] == '|' || text[length] == '<' || text[length] == '\n' || length >= SF2_FONT_LINE_GLYPHS) return 1;
    float pen = 0.0f, longest = 0.0f;
    const Sf2FontGlyph *last = 0;
    uint32_t run = 0u;                  /* first sprite of the digits being read */
    out->count = 0u;
    for (uint32_t i = 0; i < length; ++i) {
        const Sf2FontGlyph *g = find(glyphs, glyph_count, (unsigned char)text[i]);
        if (!g) continue;
        const float width = (float)g->width, height = (float)g->height;
        Sf2FontSprite *s = &out->sprites[out->count++];
        s->glyph = g;
        s->x = pen + ((float)g->xoffset + width * 0.5f);
        s->y = ((float)line_height - (float)g->yoffset) - height * 0.5f;
        /* 4a17f778: a text of the single character "1" moves left by a tenth of it. */
        if (length == 1u && text[0] == '1') s->x -= width * 0.1f;
        if (text[i] < '0' || text[i] > '9') {
            const float extra = spread(&out->sprites[run], out->count - 1u - run);
            if (extra > 0.0f) {
                s->x += extra;
                pen += extra;
            }
            run = out->count;
        }
        pen += (float)g->xadvance;
        if (longest < pen) longest = pen;
        last = g;
    }
    pen += spread(&out->sprites[run], out->count - run);
    if (longest < pen) longest = pen;
    if (last && (float)last->xadvance < (float)last->width)
        longest += (float)last->width - (float)last->xadvance;
    out->width = longest;
    out->height = (float)line_height;
    return 0;
}

uint32_t sf2_fight_timer_text(int32_t seconds, char out[12]) {
    uint32_t value = seconds > 0 ? (uint32_t)seconds : 0u, digits = 1u;
    if (!out) return 0u;
    for (uint32_t rest = value; rest >= 10u; rest /= 10u) ++digits;
    out[digits] = '\0';
    for (uint32_t i = digits; i-- > 0u; value /= 10u) out[i] = (char)('0' + value % 10u);
    return digits;
}

void sf2_fight_timer_place(int32_t line_height, Sf2FightTimerPlace *out) {
    if (!out) return;
    out->x = -3.0f;
    out->y = -60.0f;
    out->scale = 150.0f / (float)line_height;      /* 4a184700, height scale 1 of the font */
    out->red = 0xffu;
    out->green = 0xd9u;
    out->blue = 0xa0u;
    out->pad = 0u;
}
