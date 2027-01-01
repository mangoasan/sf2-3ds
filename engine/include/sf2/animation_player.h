#ifndef SF2_ANIMATION_PLAYER_H
#define SF2_ANIMATION_PLAYER_H

#include "sf2/animation_step.h"

/* Typed control state from ModelAnimation +0x50..+0x8c and +0x124.
 * This API runs the pose-only closure of FUN_4a44f800/4a44dfa4:
 * Rotation=0, no interval/trigger callbacks, wall correction supplied by
 * the caller (or NoWallRepulsion). It does not interpret a Move XML. */
typedef struct {
    Sf2AnimStep step;
    uint32_t first_frame, last_frame, groups, working_index;
    int32_t phase_counter;
    uint32_t ticks, frame_id, update_count, curve_samples;
    uint32_t mid_frames, looped, physics, mode;
    uint32_t playing, pending_end, frame_changed, ended;
} Sf2AnimPlayer;

#ifdef __cplusplus
extern "C" {
#endif

/* Initialize counters as FUN_4a4511a4; caller seeds working history and
 * sets velocity/acceleration from the resolved Move before updating. */
Sf2AnimResult sf2_anim_player_begin(Sf2AnimPlayer *player, const Sf2AnimWorking *working,
                                    uint32_t mid_frames, uint32_t looped,
                                    uint32_t physics, uint32_t mode);
/* Curves are node-major. Rebuilt only when the previous curve is consumed.
 * working->frame_count becomes zero at completion, like original views.
 * ended is an output pulse for the original event 1; callbacks are outside
 * this restricted API. No allocation and no input-file writes. */
Sf2AnimResult sf2_anim_player_update_pose(Sf2AnimPlayer *player, Sf2AnimWorking *working,
                                         Sf2SceneNode *nodes, uint32_t node_count,
                                         Sf2Vec3 *curves, size_t curve_capacity,
                                         uint32_t current_factor, uint32_t skip_shocked);

#ifdef __cplusplus
}
#endif
#endif
