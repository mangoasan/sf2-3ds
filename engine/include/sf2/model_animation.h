#ifndef SF2_MODEL_ANIMATION_H
#define SF2_MODEL_ANIMATION_H

#include <stddef.h>
#include <stdint.h>

#include "sf2/animation.h"
#include "sf2/animation_step.h"
#include "sf2/pose_loop.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38 ModelAnimation::play, FUN_4a4511a4(this, move, sign, seed,
 * resume, frame). Pointer-free, fixed-layout state; no allocation. */

#define SF2_MODEL_ANIM_NONE UINT32_MAX            /* NULL node pointer / disabled anchor */
#define SF2_MODEL_ANIM_ANCHOR_MISSING (UINT32_MAX - 1u) /* +0x150 name not found */
#define SF2_MODEL_ANIM_EVENT_PLAYED 0u            /* Subject channel 0, payload = Move id */

/* ModelAnimation fields read or written by FUN_4a4511a4. The embedded
 * Sf2PoseLoop holds +0x50..+0x94, +0xa4..+0xc8, +0x124/+0x128 and the live
 * interval/edge counts exactly as the verified pose loop uses them. */
typedef struct {
    Sf2PoseLoop loop;        /* 208 bytes, first: observers receive &loop */
    uint32_t move;           /* +0x20 opaque nonzero Move id, 0 = NULL */
    uint32_t origin_move;    /* +0x24 */
    uint32_t priority_move;  /* +0x40 */
    uint32_t pivot_id;       /* +0x58 */
    uint32_t pivot_node;     /* +0x5c as node index, SF2_MODEL_ANIM_NONE = NULL */
    Sf2Vec3 alignment;       /* +0x98 */
    float reference_x;       /* +0x80 */
    float target_x;          /* +0x84 */
    float origin_x;          /* +0x88 */
    int32_t frame_offset;    /* +0xcc */
    uint32_t curve_count;    /* +0x118 element count (one curve vector per node) */
    uint8_t seeded;          /* +0x7e */
    uint8_t origin_latched;  /* +0x90 */
    uint8_t lists_replaced;  /* port: see sf2_model_animation_play */
    uint8_t reserved;
} Sf2ModelAnimation;

/* Move fields read by FUN_4a4511a4 and its callees. Getters:
 * 0x4a46be80 (+0xc8), 0x4a46c46c (+0xf1), 0x4a46cd14 (+0x16c),
 * 0x4a46a780 (+0xc4), 0x4a46c22c (+0xf0), 0x4a46c1fc (+0xd8),
 * 0x4a46c214 (+0xe4), 0x4a46b3c0 (+0x74), 0x4a46a288 (+0x64). */
typedef struct {
    const Sf2Animation *animation;  /* +0x16c frames / +0xc0 points (0x4a46ab60) */
    const Sf2AnimAlignSpec *align;  /* MoveInfo +0x68..+0xb8; source_node is pivotID +0x70 */
    uint32_t id;                    /* opaque nonzero identity stored in +0x20 */
    uint32_t priority_ref;          /* +0xc8, compared with +0x40 (diagnostic only) */
    uint32_t first_frame;           /* +0x74 */
    uint32_t end_frame;             /* +0x78 byte */
    uint32_t mid_frames;            /* +0x64 halfword */
    uint32_t node_count;            /* +0xc4: points of frame 0 (finalizer 0x4a46b5a0) */
    uint32_t physics;               /* +0x99 */
    uint32_t looped;                /* +0xf1 */
    uint32_t keep_velocity;         /* +0xf0 */
    uint32_t no_wall_repulsion;     /* +0x98 */
    uint32_t inherit_parent;        /* +0xa4 (effective only with a parent) */
    uint32_t anchor;                /* resolved +0x150 node; NONE when +0x168 disables */
    Sf2Vec3 velocity;               /* +0xd8 */
    Sf2Vec3 acceleration;           /* +0xe4 */
} Sf2ModelAnimationMove;

/* Caller-owned model and storage that the original reaches via +0xdc
 * (ModelScene nodes +0x1c, mirror pairs +0x7c), the working container
 * +0xe8 and the Enemy (+0x48) / Parent (+0x44) ModelAnimations. */
typedef struct {
    Sf2SceneNode *nodes;
    uint32_t node_count;
    const Sf2ScenePair *pairs;
    uint32_t pair_count;
    Sf2Vec3 *storage;
    size_t capacity;
    const Sf2AnimActorView *enemy;  /* NULL = +0x48 NULL */
    const Sf2AnimActorView *parent; /* NULL = +0x44 NULL */
} Sf2ModelAnimationScene;

typedef struct {
    uint32_t sign;          /* r2 byte: bit 7 -> -1, nonzero -> +1, zero -> +1 (diagnostic) */
    uint32_t seed_history;  /* r3 word: nonzero runs 0x4a44de08, else copies frame 2 */
    uint32_t resume;        /* [sp] byte */
    int32_t frame;          /* [sp+4] */
} Sf2ModelAnimationArgs;

typedef struct {
    uint32_t flushed;             /* channel-3 notifications from the +0x7f flush */
    uint8_t played;               /* original return value */
    uint8_t empty_animation;      /* zero source frames: +0x50 = 0, return 0 */
    uint8_t priority_conflict;    /* "Animation error need ..." diagnostic */
    uint8_t sign_diagnostic;      /* "set sign value != -1 or 1" diagnostic */
} Sf2ModelAnimationPlayResult;

/* FUN_4a4511a4. move == NULL is the original early "return 0" (no writes).
 * The interval lists +0x08/+0x14 keep pointers into the previous Move until
 * the pose loop dispatches the first frame of the new one. Indices cannot
 * express that, so starting another Move over live lists is refused, unless
 * lists_replaced is set by a caller whose pose loop follows in the same
 * update: they are then dropped, after the +0x7f flush.
 * Every refusal (ARGUMENT/RANGE/FORMAT/UNSUPPORTED) happens before any write
 * or notification. Observers receive channel 3 (interval index) for the
 * +0x7f flush and channel 0 (Move id) after a successful start; the
 * synchronous callbacks must not mutate the state. loop.player.ended is a
 * pulse of the last pose update and is left unchanged. */
Sf2AnimResult sf2_model_animation_play(
    Sf2ModelAnimation *animation,
    Sf2AnimWorking *working,
    const Sf2ModelAnimationScene *scene,
    const Sf2ModelAnimationMove *move,
    const Sf2ModelAnimationArgs *args,
    const Sf2PoseBuffers *buffers,
    const Sf2PoseObserver *observer,
    Sf2ModelAnimationPlayResult *result);

/* The refusal sf2_model_animation_play would return for these inputs (with a
 * non-NULL result), evaluated without any write or notification: lets a
 * caller that mutates other state before reaching 0x4a4511a4 refuse first.
 * A NULL Move is not a refusal (SF2_ANIM_OK). */
Sf2AnimResult sf2_model_animation_play_check(
    const Sf2ModelAnimation *animation,
    const Sf2AnimWorking *working,
    const Sf2ModelAnimationScene *scene,
    const Sf2ModelAnimationMove *move,
    const Sf2ModelAnimationArgs *args,
    const Sf2PoseBuffers *buffers);

#ifdef __cplusplus
}
#endif
#endif
