#ifndef SF2_FIGHT_LABELS_H
#define SF2_FIGHT_LABELS_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* The atlas requests of the round-label functions, up to 4a1870c4.
 * Other label states have different callers; no sprite is claimed for them. */
const char *sf2_fight_label_sprite(uint32_t label);
/* The X placement in 4a4007e8..4a400844, after font measurement.
 * Dimensions are the live sprite width and the measured, scaled number width.
 * The caller supplies storage. No allocation or old ARM32 layout changes. */
typedef struct { float word_x, number_x; } Sf2FightLabelPlacement;
void sf2_fight_label_place(float word_width, float number_width,
                          Sf2FightLabelPlacement *out);
#ifdef __cplusplus
}
#endif
#endif
