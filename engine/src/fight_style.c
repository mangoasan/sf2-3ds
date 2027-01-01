#include "sf2/fight_style.h"
#include <string.h>

_Static_assert(sizeof(Sf2FightStyle) == 548, "style layout");
_Static_assert(sizeof(Sf2FightStyleRules) == 36, "style rules layout");

void sf2_fight_style_init(Sf2FightStyle *style) {
    if (style) memset(style, 0, sizeof(*style));
}

void sf2_fight_style_round(Sf2FightStyle *style) {
    if (!style) return;
    const int32_t best = style->best;
    memset(style, 0, sizeof(*style));
    style->best = best;
}

int sf2_fight_style_hit(Sf2FightStyle *style, const Sf2FightStyleRules *rules, uint32_t move, float weight) {
    if (!style || !rules) return 1;
    uint32_t i = 0;
    while (i < style->count && style->moves[i].move != move) ++i;
    if (i == style->count) {
        if (i == SF2_STYLE_MOVES) return 1;
        style->moves[i].move = (uint16_t)move;
        style->moves[i].again = 0u;
        ++style->count;
    } else if (style->moves[i].again < UINT16_MAX) {
        ++style->moves[i].again;
    }
    /* 4a4023f4: pow(penalty, -again); the Penalty 2 of the game makes these divisions exact. */
    double part = 1.0;
    for (uint32_t k = 0; k < style->moves[i].again && part > 0.0; ++k) part /= (double)rules->penalty;
    const float gain = rules->per_hit * rules->multiplier[style->level] * (float)part * weight;
    const float value = gain + style->value[style->level];
    int32_t level = (int32_t)value + style->level;
    float rest = value - (float)(int32_t)value;                     /* 4a79e960: fmodf(value, 1) */
    if ((uint32_t)level >= SF2_STYLE_LEVELS) {
        rest = 1.0f;
        level = SF2_STYLE_LEVELS - 1;
    }
    for (int32_t k = style->level; k < level; ++k) style->value[k] = 1.0f;
    style->level = level;
    if (style->best < level) style->best = level;
    style->value[level] = rest;
    return 0;
}

void sf2_fight_style_update(Sf2FightStyle *style, const Sf2FightStyleRules *rules, uint32_t factor) {
    if (!style || !rules) return;
    float *value = &style->value[style->level];
    const float step = rules->decrease / 60.0f / (float)factor;
    *value = *value - step > 0.0f ? *value - step : 0.0f;
}

void sf2_fight_style_column(const Sf2FightStyle *style, uint32_t below, Sf2FightStyleColumn *out) {
    if (!style || !out) return;
    const float length = 158.0f, width = style->value[style->level] * length;
    out->right = 71.5f;
    out->width = width;
    if (!below) return;
    out->right = (-width + 179.0f * 0.5f) + -18.0f;                  /* 4a1570d8: two roundings */
    out->width = style->level ? (1.0f - style->value[style->level]) * length : 0.0f;
}

void sf2_fight_style_place(uint32_t side, Sf2FightStylePlace *out) {
    if (!out) return;
    out->x = side ? 254.5f : -254.5f;
    out->y = -115.0f;
    out->scale_x = side ? 1.0f : -1.0f;
    out->name_x = side ? 320.0f : -320.0f;
    out->name_y = -145.0f;
}
