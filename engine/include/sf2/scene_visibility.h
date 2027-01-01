#ifndef SF2_SCENE_VISIBILITY_H
#define SF2_SCENE_VISIBILITY_H
#include "sf2/animation.h"

/* Borrowed live fields, not original C++ layouts. No constructors implied. */
typedef struct { uint32_t frame; uint8_t active, reserved[3]; } Sf2SceneVisibilityPose;
typedef struct { uint8_t physics; } Sf2SceneVisibilityMove;
typedef struct {
    const Sf2SceneVisibilityMove *move;
    uint32_t first_frame, working_index;
} Sf2SceneVisibilityPlayback;
typedef struct {
    const Sf2SceneVisibilityPose *pose;
    const Sf2SceneVisibilityPlayback *playback;
} Sf2SceneVisibilityModel;
/* Real CCSprite arrow, with +0x112=0 (no recursive children update).
 * batch_node is tested only for nonzero; it is never dereferenced here. */
typedef struct {
    uint32_t batch_node;
    uint8_t visible, recursive_dirty, dirty, reserved;
} Sf2SceneVisibilitySprite;
typedef struct {
    Sf2SceneVisibilitySprite *arrow;
    uint8_t visible, reserved[3];
} Sf2SceneVisibilityView;
typedef struct {
    const Sf2SceneVisibilityModel *const *models;
    uint32_t model_count;
    Sf2SceneVisibilityView *view;
    uint8_t pending, reserved[3];
} Sf2SceneVisibility;

/* 4a494b78: active pose overrides playback. Missing move => UINT32_MAX.
 * Physics uses working_index; otherwise first+max(working-2,0), uint32 wrap.
 * Caller owns all views and keeps them stable/alive throughout the call. */
Sf2AnimResult sf2_scene_visibility_frame(const Sf2SceneVisibilityModel *model,
    uint32_t *frame);
/* Bounded 4a3f0938 entry phase, stopping before the timer gate loads.
 * Scan EVERY model (no early exit); any frame==UINT32_MAX retains pending.
 * Empty list is ready. Ready: view visible=1, arrow visible=1, optional
 * arrow recursive_dirty=1 then dirty=1, finally pending=0. No allocations,
 * callbacks, timers, notifications or rendering. Shared model inputs allowed;
 * mutable outputs must not overlap inputs. Invalid C views return ARGUMENT. */
Sf2AnimResult sf2_scene_visibility_step(Sf2SceneVisibility *scene);
#endif
