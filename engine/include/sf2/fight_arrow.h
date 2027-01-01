#ifndef SF2_FIGHT_ARROW_H
#define SF2_FIGHT_ARROW_H
#include "sf2/fight_camera.h"
#ifdef __cplusplus
extern "C" {
#endif
/* The glowing arrow on the ground under the player: the end of 4a4a9868. It follows the node NPivot with the
 * camera but keeps its size, and fades in and out (sine of half a turn in ArrowFlashingFrames). */
typedef struct {
    int32_t frame;                      /* +0x64c */
    float x, y;                         /* of its centre, in the space of the scene (origin in the middle, Y up) */
    uint32_t alpha;                     /* 0..255 */
} Sf2FightArrow;
/* After sf2_fight_camera_step, in the same frames. flashing: ArrowFlashingFrames of internalSettings.xml. */
void sf2_fight_arrow_step(Sf2FightArrow *arrow, const Sf2FightCamera *camera, const Sf2FightScene *scene, float pivot_x, int32_t flashing);
#ifdef __cplusplus
}
#endif
#endif
