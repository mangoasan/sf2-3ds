#ifndef SF2_CAMERA_FOLLOW_H
#define SF2_CAMERA_FOLLOW_H
#include "sf2/animation.h"

/* Borrowed current fields, not original C++ layouts. All coordinates and
 * damping are raw binary32. No precomputed velocity/getter answers. */
typedef struct {
    uint32_t current[3], previous[3], damping_bits;
    uint8_t damped, reserved[3];
} Sf2CameraMotion;
typedef struct {
    const Sf2CameraMotion *target;
    Sf2CameraMotion *camera;
    uint8_t enabled, reserved[3];
} Sf2CameraFollow;

#ifdef __cplusplus
extern "C" {
#endif
/* Complete 4a48c510: Verlet step, optional (1-damping), then Y acceleration.
 * Copy stores preserve original order: previous Y/Z/X, current Y/Z/X. */
Sf2AnimResult sf2_camera_integrate(Sf2CameraMotion *motion, uint32_t acceleration_bits);
/* Complete 4a3f0730, including the above step with +0 acceleration, live
 * position/history getters, planar correction, 200/50 limits and final XYZ
 * setter. This helper does not advance the target or run scene update.
 * Disabled gate needs neither motion. Enabled target/camera must be distinct,
 * nonoverlapping, live and stable until return. No allocation or ownership
 * transfer, constructors, renderer, notifications or full scene-update PASS.
 * Missing required C views fail before writes. RNE, VFP DN=0/FZ=0. */
Sf2AnimResult sf2_camera_follow_step(const Sf2CameraFollow *follow);
#ifdef __cplusplus
}
#endif
#endif
