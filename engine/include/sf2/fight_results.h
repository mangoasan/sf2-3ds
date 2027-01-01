#ifndef SF2_FIGHT_RESULTS_H
#define SF2_FIGHT_RESULTS_H
#include "sf2/fight_names.h"
#include "sf2/fight_timer.h"
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* The results of a fight: the counters of the score, the prize 4a3f8fe8 and the
 * dialog EndFightDialog 4a367ab8 with its rows and their animation. Units of the
 * 768 assets from the centre of the screen, Y up. Nothing is allocated. */
typedef struct { int32_t perfect, first, combo, shock; } Sf2FightScore;

/* 4a405e40: the counters of one hit, of the fighter who struck. */
void sf2_fight_score_hit(Sf2FightScore *score, uint32_t shock, uint32_t blocked, uint32_t first);

/* RewardsPrize of internalSettings.xml; style: of the style of the fighter. */
typedef struct { float perfect, first, combo, shock, style; } Sf2FightPrizeFactors;
/* In the order of the rows. */
enum { SF2_RESULT_PRIZE, SF2_RESULT_PERFECT, SF2_RESULT_FIRST, SF2_RESULT_COMBO, SF2_RESULT_SHOCK, SF2_RESULT_STYLE,
       SF2_RESULT_TOTAL, SF2_RESULT_ROWS };
typedef struct { int64_t gold[SF2_RESULT_ROWS]; } Sf2FightPrize;
/* 4a3f8fe8: adds one Reward to the prize, which starts as zeros. base: of the bonuses. */
void sf2_fight_prize_add(Sf2FightPrize *prize, const Sf2FightPrizeFactors *factors, const Sf2FightScore *score,
                         int64_t money, int64_t base);
/* The same behind a <Denomination>: every row is rounded up to whole new coins, unit old ones each (sf2_account_unit; 0x4a6b1228). */
void sf2_fight_prize_add_unit(Sf2FightPrize *prize, const Sf2FightPrizeFactors *factors, const Sf2FightScore *score,
                              int64_t money, int64_t base, int64_t unit);
/* 4a7091b4: PrizeBase of the Reward when it has one, else a share of the money, rounded up. */
int64_t sf2_fight_prize_base(float prize_base, int64_t money, float share);

/* The animation at 60 frames a second. A label slides in for 30 frames, its number counts for 30 frames
 * (the total for 60), then the button appears. */
enum { SF2_RESULTS_BUTTON_FRAME = 272 };
typedef struct {
    double value[SF2_RESULT_ROWS], step[SF2_RESULT_ROWS], goal[SF2_RESULT_ROWS];
    float elapsed[SF2_RESULT_ROWS], shade;
    uint32_t frame, finished, started, pad;
} Sf2FightResults;
void sf2_fight_results_init(Sf2FightResults *results, const Sf2FightPrize *prize);
/* 4a0236b4: one frame. Goes on after the end: the shadow may still be fading in. */
void sf2_fight_results_update(Sf2FightResults *results);
/* 4a36a450: the first press shows everything; the next one (finished) closes the dialog. */
void sf2_fight_results_finish(Sf2FightResults *results);

/* Opacity of Background_Shadow.png, which fades in for a second (4a31ba7c, 4a021d24). */
uint32_t sf2_fight_results_shade(const Sf2FightResults *results);

typedef struct {
    uint32_t label_visible, number_visible;
    int32_t number;             /* below 2^31, as the original converts it */
    float label_x, y;           /* left end of the label; the line of the row */
    float label_size, number_size, coin_size;       /* the number ends at SF2_RESULT_RIGHT */
} Sf2FightResultRow;
#define SF2_RESULT_RIGHT 315.0f
void sf2_fight_results_row(const Sf2FightResults *results, uint32_t row, Sf2FightResultRow *out);
/* 4a3672dc: right end of the coin before a number whose text is width units wide at scale 1. */
float sf2_fight_result_coin(const Sf2FightNameFont *font, float number_size, float width);
/* Centre of the text node and its scale: right 0 for a label that starts at x, 1 for a number that ends there.
 * The glyphs of a number come from sf2_font_line with the line height of the font, those of a label with
 * sf2_fight_name_line_height. */
void sf2_fight_result_text(const Sf2FightNameFont *font, uint32_t right, float size, float x, float y, float width, Sf2FightNamePlace *out);

/* "WORD" or, with a count that is not negative, "WORD xN" with the multiplication sign of the font (4a36956c). */
enum { SF2_RESULT_LABEL_GLYPHS = 36 };
typedef struct { float width; uint32_t count; Sf2FontSprite sprites[SF2_RESULT_LABEL_GLYPHS]; } Sf2FightResultLabel;
int sf2_fight_result_label(const Sf2FontGlyph *glyphs, uint32_t glyph_count, int32_t line_height, const char *word,
                           int32_t count, Sf2FightResultLabel *out);
#ifdef __cplusplus
}
#endif
#endif
