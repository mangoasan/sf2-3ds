#include "sf2/fight_results.h"
#include <math.h>
#include <string.h>

_Static_assert(sizeof(Sf2FightScore) == 16, "score layout");
_Static_assert(sizeof(Sf2FightPrizeFactors) == 20, "factors layout");
_Static_assert(sizeof(Sf2FightPrize) == 56, "prize layout");
_Static_assert(sizeof(Sf2FightResults) == 216, "results layout");
_Static_assert(sizeof(Sf2FightResultRow) == 32, "row layout");

/* Frames where the delays of the original action sequences end at 1/60 s a frame: its float sums do
 * not give equal steps. The label of the total is empty and appears with the button. */
static const uint16_t kLabel[SF2_RESULT_ROWS] = {2, 31, 62, 92, 122, 152, SF2_RESULTS_BUTTON_FRAME};
static const uint16_t kNumber[SF2_RESULT_ROWS] = {31, 62, 92, 122, 152, 182, 212};

void sf2_fight_score_hit(Sf2FightScore *score, uint32_t shock, uint32_t blocked, uint32_t first) {
    if (!score) return;
    if (shock) ++score->shock;
    if (!blocked && first) ++score->first;
}

static int64_t times(float amount, int32_t count) {
    return (int64_t)(ceilf(amount) * (float)count + 0.5f);
}

static int64_t up(int64_t gold, int64_t unit) { return unit > 1 && gold % unit > 0 ? gold - gold % unit + unit : gold; }

void sf2_fight_prize_add(Sf2FightPrize *prize, const Sf2FightPrizeFactors *factors, const Sf2FightScore *score, int64_t money, int64_t base) {
    sf2_fight_prize_add_unit(prize, factors, score, money, base, 1);
}

void sf2_fight_prize_add_unit(Sf2FightPrize *prize, const Sf2FightPrizeFactors *factors, const Sf2FightScore *score,
                              int64_t money, int64_t base, int64_t whole) {
    if (!prize || !factors || !score) return;
    int64_t *gold = prize->gold;
    const float unit = (float)base;
    gold[SF2_RESULT_PRIZE] += up(money, whole);
    gold[SF2_RESULT_PERFECT] += up(times(unit * factors->perfect, score->perfect), whole);
    gold[SF2_RESULT_FIRST] += up(times(unit * factors->first, score->first), whole);
    gold[SF2_RESULT_COMBO] += up(times(unit * factors->combo, 1), whole) * score->combo;       /* rounded before the count */
    gold[SF2_RESULT_STYLE] += up(times(unit * factors->style, 1), whole);
    gold[SF2_RESULT_SHOCK] += up(times(unit * factors->shock, score->shock), whole);
    gold[SF2_RESULT_TOTAL] = 0;
    for (uint32_t i = 0; i < SF2_RESULT_TOTAL; ++i) gold[SF2_RESULT_TOTAL] += gold[i];
}

int64_t sf2_fight_prize_base(float prize_base, int64_t money, float share) {
    return prize_base > 0.0f ? (int64_t)prize_base : (int64_t)ceilf((float)money * share);
}

void sf2_fight_results_init(Sf2FightResults *results, const Sf2FightPrize *prize) {
    if (!results || !prize) return;
    memset(results, 0, sizeof(*results));
    for (uint32_t i = 0; i < SF2_RESULT_ROWS; ++i) {
        results->goal[i] = (double)prize->gold[i];
        results->step[i] = results->goal[i] / (double)((i == SF2_RESULT_TOTAL ? 1.0f : 0.5f) * 60.0f);
    }
}

void sf2_fight_results_update(Sf2FightResults *results) {
    if (!results) return;
    if (!results->started) results->started = 1u;
    else results->shade += (float)(1.0 / 60.0);
    if (results->finished) return;
    const uint32_t frame = ++results->frame;
    for (uint32_t i = 0; i < SF2_RESULT_ROWS; ++i) {
        if (frame > kLabel[i]) results->elapsed[i] += (float)(1.0 / 60.0);
        if (frame < kNumber[i] || results->value[i] >= results->goal[i]) continue;
        results->value[i] += results->step[i];                                      /* 4a36aa84 */
        if (!(results->value[i] < results->goal[i])) results->value[i] = results->goal[i];
    }
    if (frame >= SF2_RESULTS_BUTTON_FRAME) sf2_fight_results_finish(results);
}

void sf2_fight_results_finish(Sf2FightResults *results) {
    if (!results) return;
    memcpy(results->value, results->goal, sizeof(results->value));
    results->finished = 1u;
}

uint32_t sf2_fight_results_shade(const Sf2FightResults *results) {
    if (!results) return 0u;
    return (uint32_t)(250.0f * (results->shade < 1.0f ? results->shade : 1.0f));
}

void sf2_fight_results_row(const Sf2FightResults *results, uint32_t row, Sf2FightResultRow *out) {
    if (!results || !out || row >= SF2_RESULT_ROWS) return;
    const uint32_t total = row == SF2_RESULT_TOTAL;
    out->label_visible = results->finished || results->frame >= kLabel[row];
    out->number_visible = results->finished || results->frame >= kNumber[row];
    out->number = (int32_t)results->value[row];
    float part = results->elapsed[row] / 0.5f;
    if (part > 1.0f) part = 1.0f;
    out->label_x = results->finished ? -315.0f : -990.0f + 675.0f * part;           /* 4a3665c8 */
    out->y = 180.0f - 66.0f * (float)row - (total ? 10.0f : 0.0f);
    const float larger = total ? 1.3f : 1.0f;
    out->label_size = larger * 70.0f;
    out->number_size = larger * 85.0f;
    out->coin_size = larger * 45.0f;
}

static float scale_of(const Sf2FightNameFont *font, float size) { return (size * font->scale) / (float)font->line_height; }

/* 4a1842a4 with 4a1841c8: a number is at most 177 units wide. */
static float number_scale(const Sf2FightNameFont *font, float size, float width) {
    const float limit = 177.0f;
    float scale = scale_of(font, size);
    if (!(width * scale > limit)) return scale;
    for (uint32_t pass = 0; pass < 2u; ++pass) {
        if (pass && !(width * scale < limit * 0.96f)) break;
        scale = scale_of(font, (limit / (width * scale)) * (((float)font->line_height * scale) / font->scale));
    }
    return scale;
}

float sf2_fight_result_coin(const Sf2FightNameFont *font, float number_size, float width) {
    return font ? (SF2_RESULT_RIGHT - width * number_scale(font, number_size, width)) - 5.0f : 0.0f;
}

void sf2_fight_result_text(const Sf2FightNameFont *font, uint32_t right, float size, float x, float y, float width, Sf2FightNamePlace *out) {
    if (!font || !out) return;
    const float scale = right ? number_scale(font, size, width) : scale_of(font, size), used = width * scale, half = used * 0.5f;
    /* A number that changed is laid out with the whole line of the font (4a1845fc), a label with its CustomHeightScale. */
    const int32_t line = right ? font->line_height : sf2_fight_name_line_height(font);
    const float above = ((float)font->line_height - (float)line) * 0.5f + 1.0f * font->shift_y;
    out->x = x + (right ? half + (0.0f - used) : half);                             /* 4a183c24 */
    out->y = y + above * scale;
    out->scale = scale;
}

int sf2_fight_result_label(const Sf2FontGlyph *glyphs, uint32_t glyph_count, int32_t line_height, const char *word,
                           int32_t count, Sf2FightResultLabel *out) {
    if (!glyphs || !word || !out) return 1;
    out->width = 0.0f;
    out->count = 0u;
    float pen = 0.0f;
    char part[SF2_FONT_LINE_GLYPHS + 1];
    for (int last = 0; !last;) {
        uint32_t n = 0;
        while (*word && n < SF2_FONT_LINE_GLYPHS) part[n++] = *word++;
        part[n] = '\0';
        if (!n) {
            last = 1;
            if (count < 0) break;
            /* " \xd7N"; the digits are one run, so the number stays in one part */
            part[0] = ' ';
            part[1] = (char)0xd7;
            char number[12];
            (void)sf2_fight_timer_text(count, number);
            for (n = 0; number[n] && n + 2u < SF2_FONT_LINE_GLYPHS; ++n) part[n + 2u] = number[n];
            part[n + 2u] = '\0';
        }
        Sf2FontLine line;
        if (sf2_font_line(glyphs, glyph_count, line_height, part, &line) || out->count + line.count > SF2_RESULT_LABEL_GLYPHS) return 1;
        out->width = pen + line.width;
        for (uint32_t i = 0; i < line.count; ++i) {
            Sf2FontSprite *s = &out->sprites[out->count++];
            *s = line.sprites[i];
            s->x += pen;
        }
        for (uint32_t i = 0; i < line.count; ++i) pen += (float)line.sprites[i].glyph->xadvance;
    }
    return 0;
}
