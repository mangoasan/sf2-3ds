#ifndef SF2_FIGHT_STYLE_H
#define SF2_FIGHT_STYLE_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* The style bar of a fighter (4a4012f4 of the panel 4a4011a8): it fills with the hits that were not
 * blocked, varied Moves fill it faster, and a full bar is the next style. Within a round the style
 * never falls, only its bar empties. Nothing is allocated. */
enum { SF2_STYLE_LEVELS = 6, SF2_STYLE_MOVES = 128 };
/* StyleLevels of internalSettings.xml. */
typedef struct { float per_hit, decrease, penalty, multiplier[SF2_STYLE_LEVELS]; } Sf2FightStyleRules;
typedef struct {
    float value[SF2_STYLE_LEVELS];      /* filled part of the bar of each style, 0..1 */
    int32_t level;                      /* +0x158 */
    int32_t best;                       /* +0x15c, of the whole fight: the style of the results */
    uint32_t count;
    struct { uint16_t move, again; } moves[SF2_STYLE_MOVES];    /* +0x160: Moves of this round */
} Sf2FightStyle;
void sf2_fight_style_init(Sf2FightStyle *style);
/* 4a403bcc: a round begins. */
void sf2_fight_style_round(Sf2FightStyle *style);
/* 4a4025ec, a hit that was not blocked. move: any number of the Move, weight: its StyleFactor (+0xa0).
 * Returns 1 when the list of Moves is full. */
int sf2_fight_style_hit(Sf2FightStyle *style, const Sf2FightStyleRules *rules, uint32_t move, float weight);
/* 4a403ca4, once per frame while the clock of the round runs. factor: 0x4a8f414c, 1 at full speed. */
void sf2_fight_style_update(Sf2FightStyle *style, const Sf2FightStyleRules *rules, uint32_t factor);

/* The slope of the columns, +0x16c of the bar: tan of -30 degrees as the original has it, 0xbf13cd3b. */
#define SF2_FIGHT_STYLE_SLOPE (-0.577350318431854248f)
/* The bar hangs below the portrait; its left copy is mirrored. The column of the style fills it from
 * x = 71.5 to the left, the rest is the colour of the style below. Units of CrazyBar_Empty.png from its centre. */
typedef struct { float right, width; } Sf2FightStyleColumn;
void sf2_fight_style_column(const Sf2FightStyle *style, uint32_t below, Sf2FightStyleColumn *out);
/* Centre of the picture of the empty bar from the top centre of the screen, scale X, and the outer end of the name of the style. */
typedef struct { float x, y, scale_x, name_x, name_y; } Sf2FightStylePlace;
void sf2_fight_style_place(uint32_t side, Sf2FightStylePlace *out);
#ifdef __cplusplus
}
#endif
#endif
