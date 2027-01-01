#ifndef SF2_CAMERA_CALLER_H
#define SF2_CAMERA_CALLER_H
#include "sf2/camera_follow.h"

/* Live borrowed fields, not original C++ layouts or computed getter answers.
 * The original view embeds its renderer and each model embeds its motion. */
typedef struct { Sf2CameraMotion motion; } Sf2CameraModel;
typedef struct {
    const Sf2CameraModel *first, *second;
} Sf2CameraRenderer;
typedef struct { const Sf2CameraRenderer *renderer; } Sf2CameraView;
typedef struct {
    Sf2CameraMotion *target, *camera;
    const Sf2CameraView *view;
    uint8_t enabled, reserved[3];
} Sf2CameraCaller;

#ifdef __cplusplus
extern "C" {
#endif
/* 4a3f0a2c..4a3f0a8c: copy target history XYZ; fetch both models through
 * the view/renderer; if both exist, compute and store their XYZ midpoint;
 * then execute complete 4a3f0730. Stops before camera application/effects.
 * Caller supplies stable live views, with distinct nonoverlapping mutable
 * target/camera and immutable model/view inputs. Models may share identity.
 * Either missing model skips the midpoint, but history and follow still run.
 * Disabled gate requires no other views. Missing required C views fail before
 * writes. No allocation, ownership transfer, constructors or rendering.
 * RNE, DN=0/FZ=0. Full 4a3f0938 and active timer phases are outside this API. */
Sf2AnimResult sf2_camera_caller_step(const Sf2CameraCaller *caller);
#ifdef __cplusplus
}
#endif
#endif
