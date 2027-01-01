#ifndef SF2_MODEL_PLAY_H
#define SF2_MODEL_PLAY_H

#include <stddef.h>
#include <stdint.h>

#include "sf2/input_history.h"
#include "sf2/model_animation.h"
#include "sf2/model_frame.h"
#include "sf2/pose_loop.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38 ModelObject callers of ModelAnimation::play 0x4a4511a4:
 *
 *   0x4a4940bc  ModelObject vtable 0x4a8d1680 +0xc (play Move now)
 *     if (!*(*(model+0x1f4)+0x108) || 0x4a49f934(*(model+0x628))) return 0;
 *     if (!sign) sign = *(model+0x630) ? 0x4a44efb0(+0x630) : 1;  sxtb +0x54
 *     0x4a48a3b0(*(model+0x62c));                                 word +0x24 = 0
 *     0x4a1d54f4("Play: %s (%s)", move+0x7c, settings+0x8d ? "player" : "bot");
 *     return 0x4a4511a4(+0x630, move, sign, move+0x9c ^ 1, resume, frame);
 *
 *   0x4a494c18  deferred Move set by 0x4a494ab8 (+0x708..+0x718, see
 *               sf2_model_object_set_pending)
 *     if (!+0x708) return 0;
 *     if (0x4a49f934(*(model+0x628))) 0x4a49f924(...);            byte +0x24 = 0, word +0x34 = 0
 *     r = vtable+0xc(model, +0x708, +0x70c, byte +0x714, +0x718);
 *     if (!r) return 1;                                           pending kept
 *     +0x708 = +0x70c = +0x710 = 0; byte +0x714 = 0; +0x718 = -1; return r;
 *
 *   0x4a49b21c..0x4a49b308  ModelObject::update head when +0x218 == 0:
 *     if (!0x4a494c18(model) && byte +0x6f8 && *(0x4a44efd8(+0x630))+0x99)
 *         0x4a4a0bd0(...), 0x4a49f6b0(...)                        NOT ported
 *     then sf2_model_frame_core (0x4a49b284..0x4a49b308).
 *
 * The log 0x4a1d54f4 has no game state and is not reproduced. Only the
 * ModelObject vtable (the one table holding 0x4a4940bc) is modelled. */

/* Deferred Move ModelObject +0x708..+0x71b written by 0x4a494ab8.
 * ARM32 and native layout: 20 bytes. */
typedef struct {
    uint32_t move;       /* +0x708 opaque Move id, 0 = none */
    uint32_t sign;       /* +0x70c word; 0 selects the ModelAnimation sign */
    uint32_t word_710;   /* +0x710, only cleared here */
    int32_t frame;       /* +0x718, cleared to -1 */
    uint8_t resume;      /* +0x714 */
    uint8_t reserved[3];
} Sf2ModelPendingMove;

/* Member fields outside ModelObject written by the path. 8 bytes. */
typedef struct {
    uint32_t visual_word_34; /* *(ModelObject+0x628) +0x34, cleared by 0x4a49f924 */
    uint32_t member_word_24; /* *(ModelObject+0x62c) +0x24, cleared by 0x4a48a3b0 */
} Sf2ModelPlayMembers;

/* The ModelAnimation at ModelObject+0x630 and what play needs. Borrowed;
 * ARM32 layout: 20 bytes. */
typedef struct {
    Sf2ModelAnimation *animation;
    Sf2AnimWorking *working;
    const Sf2ModelAnimationScene *scene;
    const Sf2PoseBuffers *buffers;
    const Sf2PoseObserver *observer;
} Sf2ModelPlayTarget;

/* Move argument: the fields play reads plus byte +0x9c (seed = byte ^ 1).
 * ARM32 layout: 8 bytes. */
typedef struct {
    const Sf2ModelAnimationMove *fields;
    uint32_t byte_9c;
} Sf2ModelPlayMove;

/* What happened, in original order. ARM32/native: 28 bytes. */
typedef struct {
    Sf2ModelAnimationPlayResult play; /* valid when play_called */
    uint32_t returned;      /* r0 of the entry function */
    uint32_t sign;          /* r2 passed to 0x4a4511a4 */
    uint32_t seed;          /* r3 passed to 0x4a4511a4 */
    uint8_t physics_cleared;  /* 0x4a49f924 (0x4a494c18 only) */
    uint8_t default_sign;     /* 0x4a44efb0 */
    uint8_t member_cleared;   /* 0x4a48a3b0 */
    uint8_t play_called;      /* 0x4a4511a4 (after the log) */
    uint8_t pending_cleared;  /* +0x708..+0x718 reset (0x4a494c18 only) */
    uint8_t reserved[3];
} Sf2ModelPlayResult;

/* 0x4a4940bc: gates->pose_enabled is *(+0x1f4)+0x108, gates->physics_active
 * the visual byte; neither is written. sign is r2 (word), resume r3 (byte),
 * frame [sp]. With a gate closed nothing else is read (target and move may
 * be NULL). Otherwise target/animation/working/scene/members/move->fields
 * must be non-NULL and move->fields->id nonzero; every refusal of play is
 * evaluated before the member write. */
Sf2AnimResult sf2_model_object_play(
    const Sf2ModelFrameGates *gates,
    Sf2ModelPlayMembers *members,
    const Sf2ModelPlayTarget *target,
    const Sf2ModelPlayMove *move,
    uint32_t sign,
    uint32_t resume,
    int32_t frame,
    Sf2ModelPlayResult *result);

/* 0x4a494c18 with the virtual 0x4a4940bc. move describes pending->move
 * (fields->id must equal it) and is read only when play is reached. The
 * physics byte of gates is cleared together with members->visual_word_34.
 * All refusals happen before any write. */
Sf2AnimResult sf2_model_object_pending_play(
    Sf2ModelPendingMove *pending,
    Sf2ModelFrameGates *gates,
    Sf2ModelPlayMembers *members,
    const Sf2ModelPlayTarget *target,
    const Sf2ModelPlayMove *move,
    Sf2ModelPlayResult *result);

/* 0x4a494ab8(model, move, sign, byte resume, [sp] frame): the deferred-Move
 * setter (callers 0x4a483b00 and 0x4a4a1c0c).
 *
 *   +0x708 = move; strb +0x714 = resume; +0x70c = sign; +0x718 = frame;
 *   v = *(Vec3 *)(move + 0xd8);                       0x4a46c1fc
 *   if (!(|v.x - 0| + |v.y - 0| < 1e-6f)) {           bmi skips; NaN shifts
 *       v.x = (float)(int32_t)sign * v.x;
 *       0x4a44f3e0(+0x630, &v): for each node of *(+0x630+0xdc)+0x1c
 *           previous (+0x18) = position (+0xc); position += v;
 *   }
 *
 * +0x710 and the bytes +0x715..+0x717 are not written. Result: 20 bytes. */
typedef struct {
    Sf2Vec3 offset;      /* the vector 0x4a44f3e0 receives (valid when shifted) */
    uint32_t nodes_shifted;
    uint8_t shifted;     /* 0x4a44f3e0 called */
    uint8_t reserved[3];
} Sf2ModelSetPendingResult;

/* move->fields must be non-NULL (the original reads move+0xd8) and its id
 * nonzero; it is stored as pending->move. When the velocity test shifts,
 * target->scene must be non-NULL and hold its nodes (nodes may be NULL
 * only with node_count 0); otherwise target is not read. All refusals
 * happen before any write. */
Sf2AnimResult sf2_model_object_set_pending(
    Sf2ModelPendingMove *pending,
    const Sf2ModelPlayTarget *target,
    const Sf2ModelPlayMove *move,
    uint32_t sign,
    uint32_t resume,
    int32_t frame,
    Sf2ModelSetPendingResult *result);

/* Every refusal of sf2_model_object_set_pending for this target/move,
 * without writing (the same velocity test decides whether target is read). */
Sf2AnimResult sf2_model_object_set_pending_check(
    const Sf2ModelPlayTarget *target,
    const Sf2ModelPlayMove *move);

/* ModelObject fields of the update head. ARM32/native: 64 bytes. */
typedef struct {
    uint32_t transition_move;     /* +0x218; nonzero runs 0x4a4950d4 (NOT ported) */
    Sf2ModelPendingMove pending;  /* +0x708..+0x718 */
    Sf2ModelPlayMembers members;
    Sf2ModelFramePrelude prelude; /* key_latch (+0x6f8) is read before the prelude clears it */
    Sf2ModelFrameGates gates;
} Sf2ModelUpdateState;

/* Borrowed inputs. frame describes the Move current before the update; once
 * play has been called (+0x20 now names the pending Move, even when play
 * returns 0 for an empty animation) the pose block uses pending_pose_move.
 * frame->loop/working/nodes/node_count/buffers/observer must be the
 * target's animation loop, working, scene nodes, buffers and observer.
 * ARM32 layout: 36 bytes. */
typedef struct {
    const Sf2ModelPlayTarget *target;
    const Sf2ModelFrameAnimation *frame;
    const Sf2ModelPlayMove *pending_move;
    const Sf2PoseMove *pending_pose_move;
    const Sf2SceneNode *prelude_nodes;
    uint32_t prelude_node_count;
    uint32_t frame_time_bits;
    uint32_t current_factor;
    Sf2InputHistory *controller;
} Sf2ModelUpdateInputs;

/* ARM32/native: 48 bytes. */
typedef struct {
    Sf2ModelPlayResult play;          /* 0x4a494c18 */
    Sf2ModelFramePreludeResult prelude;
    Sf2ModelFramePose pose;
    uint8_t latch_checked;            /* +0x6f8 set without pending: Move +0x99 read (0x4a44efd8) */
    uint8_t reserved[3];
} Sf2ModelUpdateResult;

/* 0x4a49b21c from entry to 0x4a49b308 for +0x218 == 0. Refused with
 * SF2_ANIM_UNSUPPORTED before any write: +0x218 != 0 (0x4a4950d4), the
 * +0x6f8 arm with a physics Move (0x4a4a0bd0) and the zero idle countdown
 * (0x4a49aff0) of the prelude, which in the original follows the play,
 * and a deferred Move without frames reaching play (its empty working
 * container is not representable by the pose block of the same frame;
 * sf2_model_object_pending_play handles that call on its own).
 * Errors of the verified pose_loop / input_history calls pass through
 * after the earlier parts have been applied. */
Sf2AnimResult sf2_model_update_frame(
    Sf2ModelUpdateState *state,
    const Sf2ModelUpdateInputs *inputs,
    Sf2ModelUpdateResult *result);

#ifdef __cplusplus
}
#endif
#endif
