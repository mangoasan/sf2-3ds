#ifndef SF2_POSE_LOOP_H
#define SF2_POSE_LOOP_H

#include <stddef.h>
#include <stdint.h>

#include "sf2/action.h"
#include "sf2/animation_player.h"
#include "sf2/attack.h"
#include "sf2/interval.h"
#include "sf2/model_scene.h"

#ifdef __cplusplus
extern "C" {
#endif

#define SF2_POSE_MAX_SUPPRESSED 8u

typedef enum {
    SF2_POSE_EVENT_ANIMATION_END = 1,
    SF2_POSE_EVENT_INTERVAL_START = 2,
    SF2_POSE_EVENT_INTERVAL_END = 3,
    SF2_POSE_EVENT_ACTIONS = 4
} Sf2PoseEventChannel;

/* Pointer-free, fixed-layout control state combining ModelAnimation playback
 * (+0x50..+0x94, +0x124), wall state (+0x54, +0xd0..+0xe4, +0x94), mirror flag
 * (+0x7c), live active/ending/attacking counts, and suppressed interval types. */
typedef struct {
    Sf2AnimPlayer player;
    Sf2AnimWall wall;
    uint32_t mirrored;        /* ModelAnimation +0x7c */
    uint32_t active_count;    /* live size of active_intervals (+0x08..+0x0c) */
    uint32_t ending_count;    /* live size of ending_intervals (+0x14..+0x18) */
    uint32_t attacking_count; /* live size of attacking_edges  (+0x28..+0x2c) */
    uint32_t suppressed_count;
    uint32_t suppressed_types[SF2_POSE_MAX_SUPPRESSED];
} Sf2PoseLoop;

/* Immutable Move metadata consumed by FUN_4a44f800 / FUN_4a44f1cc / FUN_4a44e40c / FUN_4a44eff8. */
typedef struct {
    uint32_t first_frame; /* Move +0x74 (for FUN_4a46a290 lower clip) */
    uint32_t last_frame;  /* Move +0x78 (8-bit EndFrame for FUN_4a46a290 upper clip) */
    const Sf2Interval *intervals;
    uint32_t interval_count;
    const Sf2Attacks *attacks;            /* optional SFA1 image for Attack intervals */
    const uint32_t *interval_attack_index; /* length interval_count; SF2_ATTACK_NOT_FOUND if none */
    const Sf2ActionBase *actions;
    uint32_t action_count;
} Sf2PoseMove;

/* Read-only view of the actor's ModelScene for wall pivot (0x4a44e874) and
 * attacking edge binding (0x4a44e17c -> 0x4a49c61c). */
typedef struct {
    const Sf2ModelRuntime *runtime;
    uint32_t wall_pivot; /* SF2_MODEL_NODE_NONE uses runtime->primary_node or 0 */
} Sf2PoseModelView;

/* Caller-owned mutable buffers replacing std::vector members on ModelAnimation
 * (+0x08 active, +0x14 ending, +0x28 attacking edges, local_34 action scratch). */
typedef struct {
    uint32_t *active_intervals;
    size_t active_capacity;
    uint32_t *ending_intervals;
    size_t ending_capacity;
    uint32_t *attacking_edges;
    size_t attacking_capacity;
    uint32_t *action_scratch;
    size_t action_capacity;
} Sf2PoseBuffers;

/* Synchronous Subject notification observer matching FUN_4a202560 channels 1..4.
 * Observers may inspect live state and buffers, or re-arm loop->player.frame_changed. */
typedef void (*Sf2PoseEventFn)(
    void *context,
    Sf2PoseLoop *loop,
    uint32_t channel,
    uint32_t payload_index,
    const uint32_t *action_indices,
    uint32_t action_count);

typedef struct {
    void *context;
    Sf2PoseEventFn on_event;
} Sf2PoseObserver;

/* Configuration for sf2_pose_loop_begin. */
typedef struct {
    uint32_t mid_frames;
    uint32_t looped;
    uint32_t physics;
    uint32_t mode;
    uint32_t mirrored;
    Sf2AnimWall wall;
    const uint32_t *suppressed_types;
    uint32_t suppressed_count;
} Sf2PoseBeginConfig;

/* Initialize a pose loop as FUN_4a4511a4. Does not allocate. */
Sf2AnimResult sf2_pose_loop_begin(
    Sf2PoseLoop *loop,
    const Sf2AnimWorking *working,
    const Sf2PoseBeginConfig *config);

/* FUN_4a4511a4 lines 33-45: when transitioning out of a Move with mode != 0,
 * notify channel 3 for all active intervals and clear attacking edges. */
Sf2AnimResult sf2_pose_loop_end_mode_intervals(
    Sf2PoseLoop *loop,
    const Sf2PoseBuffers *buffers,
    const Sf2PoseObserver *observer);

/* FUN_4a44e17c against a multi-file Sf2ModelRuntime (FUN_4a49c61c first-match
 * edge lookup with _1/_2 swap when mirrored != 0). Appends edge indices to output. */
Sf2AnimResult sf2_pose_loop_bind_attack_edges(
    const Sf2Attacks *attacks,
    uint32_t attack_index,
    const Sf2ModelRuntime *model,
    uint32_t mirrored,
    uint32_t *output,
    size_t capacity,
    size_t *count);

/* Full FUN_4a44f800: wall correction (0x4a44e874), curve build/step (0x4a44dfa4,
 * 0x4a44f5a0), live interval dispatch (0x4a44e40c -> 0x4a46a290 + 0x4a44e17c +
 * channels 2/3), +0x52/+0x53 gated Action dispatch (0x4a44eff8 -> channel 4),
 * and end-of-Move active interval channel-3 flush (mode == 0) + channel 1. */
Sf2AnimResult sf2_pose_loop_update(
    Sf2PoseLoop *loop,
    Sf2AnimWorking *working,
    Sf2SceneNode *nodes,
    uint32_t node_count,
    Sf2Vec3 *curves,
    size_t curve_capacity,
    uint32_t current_factor,
    uint32_t skip_shocked,
    const Sf2PoseMove *move,
    const Sf2PoseModelView *model,
    Sf2PoseBuffers *buffers,
    const Sf2PoseObserver *observer);

/* FUN_4a44f1cc: physics-mode frame advance called from ModelObject::update
 * (0x4a49b21c) when !playing && physics_active. Advances groups/working_index,
 * dispatches intervals on frame_id change, arms +0x52, then dispatches Actions. */
Sf2AnimResult sf2_pose_loop_update_physics_frame(
    Sf2PoseLoop *loop,
    const Sf2PoseMove *move,
    const Sf2PoseModelView *model,
    Sf2PoseBuffers *buffers,
    const Sf2PoseObserver *observer);

#ifdef __cplusplus
}
#endif
#endif
