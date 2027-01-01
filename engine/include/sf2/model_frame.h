#ifndef SF2_MODEL_FRAME_H
#define SF2_MODEL_FRAME_H

#include <stddef.h>
#include <stdint.h>

#include "sf2/input_history.h"
#include "sf2/pose_loop.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Pose-gated frame block of ModelObject::update 0x4a49b21c, internal range
 * 0x4a49b2f8..0x4a49b308 (with its out-of-line arms 0x4a49b380..0x4a49b3c0
 * and 0x4a49b410..0x4a49b41c):
 *
 *   if (*(*(model+0x1f4)+0x108)) {
 *       0x4a44f800(*(model+0x630));                       pose loop
 *       if (*(*(model+0x1f4)+0x8f)) 0x4a48d124(model+0x4fc); controller tick
 *       if (!0x4a44ef48(*(model+0x630))                    byte +0x50 playing
 *           && 0x4a49f934(*(model+0x628)))                 byte +0x24 physics
 *           0x4a44f1cc(*(model+0x630));                    physics frame
 *   }
 *
 * The preceding prelude 0x4a49b284..0x4a49b2f8 is sf2_model_frame_prelude
 * below. The rest of 0x4a49b21c (deferred transition +0x218 / 0x4a494c18,
 * 0x4a49aff0, physics/visual tail, channel 4, 0x4a4955b8) is NOT ported. */

/* Caller-owned bytes read at the original points: pose_enabled before the
 * pose loop, controls_accept after it and physics_active after the tick, so
 * a synchronous observer that changes them is seen as in the original.
 * ARM32 and native layout: 4 bytes. */
typedef struct {
    uint8_t pose_enabled;    /* *(ModelObject+0x1f4) +0x108 */
    uint8_t controls_accept; /* *(ModelObject+0x1f4) +0x8f  */
    uint8_t physics_active;  /* *(ModelObject+0x628) +0x24 (0x4a49f934) */
    uint8_t reserved;
} Sf2ModelFrameGates;

/* ModelAnimation (+0x630) state for the verified pose_loop module. Borrowed;
 * ARM32 layout: 44 bytes. */
typedef struct {
    Sf2PoseLoop *loop;
    Sf2AnimWorking *working;
    Sf2SceneNode *nodes;
    uint32_t node_count;
    Sf2Vec3 *curves;
    size_t curve_capacity;
    uint32_t skip_shocked;
    const Sf2PoseMove *move;
    const Sf2PoseModelView *model;
    Sf2PoseBuffers *buffers;
    const Sf2PoseObserver *observer;
} Sf2ModelFrameAnimation;

/* Which original calls the block made, in order. ARM32/native: 8 bytes. */
typedef struct {
    uint8_t pose_updated;      /* 0x4a44f800 */
    uint8_t controller_ticked; /* 0x4a48d124 */
    uint8_t playing_checked;   /* 0x4a44ef48 */
    uint8_t physics_checked;   /* 0x4a49f934 */
    uint8_t physics_frame;     /* 0x4a44f1cc */
    uint8_t reserved[3];
} Sf2ModelFramePose;

/* Runs the block. The result is cleared first and then records each call as
 * it is made. With pose_enabled == 0 nothing else is read (animation and
 * controller may be NULL). With the gate open, the animation, its loop and
 * the controller (embedded at ModelObject+0x4fc in the original, never NULL
 * there) are validated before any mutation; a NULL argument gives
 * SF2_ANIM_ARGUMENT with no state change. Errors returned by the verified
 * pose_loop / input_history calls are passed through unchanged and stop the
 * block at that call (the original has no such error path). */
Sf2AnimResult sf2_model_frame_pose(
    const Sf2ModelFrameGates *gates,
    const Sf2ModelFrameAnimation *animation,
    uint32_t current_factor,
    Sf2InputHistory *controller,
    Sf2ModelFramePose *result);

/* Frame prelude of ModelObject::update 0x4a49b21c, internal range
 * 0x4a49b284..0x4a49b2f8 (with the out-of-line arm 0x4a49b378..0x4a49b37c),
 * the code between the deferred transition and the pose-gated block:
 *
 *   model+0x6f8 = 0;                                       byte
 *   if (!model+0x4dc && (int)model+0x65c >= 0) {           byte, signed word
 *       if (model+0x65c == 0) 0x4a49aff0(model);           NOT ported
 *       model+0x65c -= 1;
 *   }
 *   if (model+0x670 - *(0x4a6b1db0()+4) < 0) model+0x670 = 0.0f;
 *   else model+0x670 = model+0x670 - *(0x4a6b1db0()+4);    reloaded
 *   0x4a49567c(model):
 *     if (!*(model+0x628)+0x24) {                          0x4a49f934
 *         lo = model+0x260; hi = model+0x264;
 *         for node in *(model+0x3f8+0x1c) vector:           0x4a49d7f0
 *             x = node+0xc (0x4a48c3b4);
 *             if (x < lo && x < model+0x260) lo = x;        vcmpe/vcmp
 *             if (x > hi && x > model+0x264) hi = x;
 *         0x4a49f404(*(model+0x628), lo, hi);              visual +0x10/+0x14
 *     }
 *
 * 0x4a49aff0 starts an idle animation (0x4a267390 / 0x4a49adcc, +0x4dc = 1,
 * channel 16) and is not ported: a call that would reach it (+0x4dc == 0 and
 * +0x65c == 0) is refused with SF2_ANIM_UNSUPPORTED before any write (the
 * original has already cleared +0x6f8 at that point). Caller-owned
 * ModelObject / visual fields; floats are binary32 bit patterns. ARM32 and
 * native layout: 28 bytes. */
typedef struct {
    int32_t idle_countdown;  /* ModelObject +0x65c, constructor -1 */
    uint32_t fade_bits;      /* ModelObject +0x670, binary32 */
    uint32_t limit_min_bits; /* ModelObject +0x260, binary32 */
    uint32_t limit_max_bits; /* ModelObject +0x264, binary32 */
    uint32_t bound_min_bits; /* *(ModelObject+0x628) +0x10, written by 0x4a49f404 */
    uint32_t bound_max_bits; /* *(ModelObject+0x628) +0x14, written by 0x4a49f404 */
    uint8_t idle_animation;  /* ModelObject +0x4dc, read only here */
    uint8_t key_latch;       /* ModelObject +0x6f8, cleared */
    uint8_t reserved[2];
} Sf2ModelFramePrelude;

/* What the prelude did, in original order. ARM32/native: 8 bytes. */
typedef struct {
    uint8_t idle_counted;   /* +0x65c decremented */
    uint8_t fade_clamped;   /* first difference < 0: +0x670 = 0.0f, 0x4a6b1db0 read once */
    uint8_t bounds_checked; /* 0x4a49567c read the physics byte */
    uint8_t bounds_written; /* 0x4a49f404 called (physics byte zero) */
    uint8_t reserved[4];
} Sf2ModelFramePreludeResult;

/* Runs the prelude. scene_nodes/scene_node_count are the node vector of the
 * ModelScene embedded at ModelObject+0x3f8 (only Sf2SceneNode.position.x is
 * read); physics_active is the visual byte +0x24 (the same byte as
 * Sf2ModelFrameGates.physics_active). frame_time_bits is the binary32 word
 * *(0x4a6b1db0()+4). NULL prelude/result, and NULL scene_nodes with a nonzero
 * count while the bounds would be scanned, give SF2_ANIM_ARGUMENT with no
 * state change; the result is cleared first otherwise. */
Sf2AnimResult sf2_model_frame_prelude(
    Sf2ModelFramePrelude *prelude,
    uint8_t physics_active,
    uint32_t frame_time_bits,
    const Sf2SceneNode *scene_nodes,
    uint32_t scene_node_count,
    Sf2ModelFramePreludeResult *result);

/* 0x4a49b284..0x4a49b308: the prelude followed by the pose-gated block, as
 * one contiguous part of 0x4a49b21c. The bounds are taken from the node
 * positions before the pose loop. All arguments of both parts (including
 * the unsupported 0x4a49aff0 state) are validated before any mutation;
 * errors of the verified pose_loop / input_history calls pass through
 * after the prelude has been applied. */
Sf2AnimResult sf2_model_frame_core(
    Sf2ModelFramePrelude *prelude,
    Sf2ModelFrameGates *gates,
    uint32_t frame_time_bits,
    const Sf2SceneNode *scene_nodes,
    uint32_t scene_node_count,
    const Sf2ModelFrameAnimation *animation,
    uint32_t current_factor,
    Sf2InputHistory *controller,
    Sf2ModelFramePreludeResult *prelude_result,
    Sf2ModelFramePose *pose_result);

/* The refusal sf2_model_frame_core would return for these inputs (with
 * non-NULL results), evaluated without any write. */
Sf2AnimResult sf2_model_frame_core_check(
    const Sf2ModelFramePrelude *prelude,
    const Sf2ModelFrameGates *gates,
    const Sf2SceneNode *scene_nodes,
    uint32_t scene_node_count,
    const Sf2ModelFrameAnimation *animation,
    const Sf2InputHistory *controller);

#ifdef __cplusplus
}
#endif
#endif
