#ifndef SF2_ANIMATION_STEP_H
#define SF2_ANIMATION_STEP_H

#include "sf2/animation.h"
#include "sf2/scene.h"

typedef struct {
    Sf2Vec3 offset, velocity, acceleration;
    float inverse_factor;
    uint32_t sample_index, timing_factor;
    uint8_t phase_boundary;
    int8_t turn;            /* <Rotation Angle> of the Move in whole degrees, 0: none (sf2/pose_loop.h) */
    uint8_t turn_node;      /* the node it turns around */
    uint8_t reserved;
} Sf2AnimStep;

typedef struct { uint32_t pivot_node, mirrored; } Sf2AnimMirror;

typedef enum {
    SF2_ALIGN_NONE = 0, SF2_ALIGN_NODES = 1, SF2_ALIGN_WALL = 2,
    SF2_ALIGN_ANIMATION = 3, SF2_ALIGN_PIVOT = 4
} Sf2AnimAlignObject;

typedef struct {
    uint32_t source_type, target_type;
    uint32_t source_node, source_mirror_node, target_node, target_mirror_node;
    uint32_t source_player, target_player; /* 0/1 Me, 2 Enemy, 3 Parent */
    uint32_t axis_mask; /* X=1, Y=2, Z=4 */
    uint32_t source_wall_back, target_wall_back;
    float shift_x, shift_y;
    uint32_t shift_model_node; /* UINT32_MAX disables ShiftModelNode */
} Sf2AnimAlignSpec;

typedef struct {
    Sf2SceneNode *nodes;
    uint32_t node_count, pivot_node, mirrored;
    Sf2Vec3 alignment;
    float wall_at_e0, wall_at_e4;
    uint32_t present;
} Sf2AnimActorView;

typedef struct {
    Sf2AnimActorView actors[3]; /* Me, Enemy, Parent */
    int32_t facing;
    float reference_x; /* ModelAnimation +0x80 */
} Sf2AnimAlignContext;

typedef struct {
    int32_t facing, margin_at_d0, margin_at_d4;
    uint32_t no_wall_repulsion, inherit_parent;
    float wall_at_e0, wall_at_e4, parent_shift, shift;
} Sf2AnimWall;

#ifdef __cplusplus
extern "C" {
#endif

/* FUN_4a44f5a0 with Move.Rotation == 0. Curves are node-major, each with
 * samples entries. Caller owns all buffers. current_factor must be > 0.
 * skip_shocked mirrors ModelObject +0xe4; unset macro Shock is rejected with 1.
 * The original never writes that byte of a MacroNode, yet reads it here.
 * SF2_ANIM_SKIP_SHOCKED_BODY is the caller's rule for it: the byte is 0, a
 * macro point of an animation goes on following the animation. */
#define SF2_ANIM_SKIP_SHOCKED_BODY 2u
Sf2AnimResult sf2_anim_apply_step(Sf2SceneNode *nodes, uint32_t node_count,
                                 const Sf2Vec3 *curves, uint32_t samples,
                                 Sf2AnimStep *state, uint32_t current_factor,
                                 uint32_t skip_shocked);
/* FUN_4a44d258. anchor == UINT32_MAX disables relative node mirroring.
 * Facing -1 negates X in ALL working points; pair swaps affect frames 2+.
 * State.mirrored is left unchanged when the anchor feature is disabled. */
Sf2AnimResult sf2_anim_mirror_working(Sf2AnimWorking *working,
                                     const Sf2SceneNode *nodes, uint32_t model_node_count,
                                     const Sf2ScenePair *pairs, uint32_t pair_count,
                                     uint32_t anchor, int32_t facing, Sf2AnimMirror *state);
/* FUN_4a44d520 after resolving XML node names to IDs. Updates the working
 * points and Me.alignment; ShiftModelNode also shifts Me model/history. */
Sf2AnimResult sf2_anim_align(Sf2AnimWorking *working, const Sf2AnimAlignSpec *spec,
                            Sf2AnimAlignContext *context);
/* FUN_4a44e874: shift the next two source working frames at arena walls.
 * pivot is ModelObject's selected node index (or node zero fallback).
 * inherit_parent means a parent exists AND Move.+0xa4 is enabled.
 * NoWallRepulsion without inheritance preserves state.shift, as original. */
Sf2AnimResult sf2_anim_correct_walls(Sf2AnimWorking *working, uint32_t working_index,
                                    uint32_t pivot, Sf2AnimWall *state);

#ifdef __cplusplus
}
#endif
#endif
