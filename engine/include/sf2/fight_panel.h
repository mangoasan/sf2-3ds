#ifndef SF2_FIGHT_PANEL_H
#define SF2_FIGHT_PANEL_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* Where the HUD panel of one fighter (4a40309c) puts its health bar (4a4011a8) and
 * portrait (4a400e04). All places are centres of pictures from the top centre of the
 * screen, Y up, in units of the 768 assets: 4a3fe328 puts the HUD at (width / 2,
 * height) and 4a4060f4 scales it by height / 768 (4a1c7150). */
typedef struct { float x, y, scale_x, scale_y; } Sf2FightPlace;

#define SF2_FIGHT_HUD_HEIGHT 768.0f

/* width, height: of HealthBar_Empty.png. node gets the fields 4a4011a8 writes into
 * the bar node (position, scale); picture gets the centre of HealthBar_Empty.png,
 * which is the origin of the space of sf2_fight_bar_corners. Either may be NULL. */
void sf2_fight_panel_bar(uint32_t side, float width, float height, Sf2FightPlace *node, Sf2FightPlace *picture);
/* The portrait of image/users/image: 200 units for 325 pixels (4a6ae1d4, the 768 assets). */
void sf2_fight_panel_portrait(uint32_t side, Sf2FightPlace *picture);
#ifdef __cplusplus
}
#endif
#endif
