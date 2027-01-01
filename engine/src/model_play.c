#include "sf2/model_play.h"

#include <math.h>
#include <stddef.h>
#include <string.h>

_Static_assert(sizeof(Sf2ModelPendingMove) == 20u, "model pending Move layout");
_Static_assert(offsetof(Sf2ModelPendingMove, resume) == 16u, "model pending +0x714 offset");
_Static_assert(sizeof(Sf2ModelPlayMembers) == 8u, "model play members layout");
_Static_assert(sizeof(Sf2ModelPlayResult) == 28u, "model play result layout");
_Static_assert(sizeof(Sf2ModelUpdateState) == 64u, "model update state layout");
_Static_assert(offsetof(Sf2ModelUpdateState, prelude) == 32u, "model update prelude offset");
_Static_assert(offsetof(Sf2ModelUpdateState, gates) == 60u, "model update gates offset");
_Static_assert(sizeof(Sf2ModelUpdateResult) == 48u, "model update result layout");
_Static_assert(sizeof(Sf2ModelSetPendingResult) == 20u, "model set pending result layout");
_Static_assert(offsetof(Sf2ModelSetPendingResult, shifted) == 16u, "model set pending shifted offset");
#if UINTPTR_MAX == 0xffffffffu
_Static_assert(sizeof(Sf2ModelPlayTarget) == 20u, "model play target ARM32 layout");
_Static_assert(sizeof(Sf2ModelPlayMove) == 8u, "model play Move ARM32 layout");
_Static_assert(sizeof(Sf2ModelUpdateInputs) == 36u, "model update inputs ARM32 layout");
#endif

/* Arguments 0x4a4940bc passes to 0x4a4511a4 once both gates are open. */
typedef struct {
    Sf2ModelAnimationArgs args;
    uint8_t default_sign;
} PlayCall;

static Sf2AnimResult play_prepare(const Sf2ModelPlayMembers *members, const Sf2ModelPlayTarget *target,
                                  const Sf2ModelPlayMove *move, uint32_t sign, uint32_t resume,
                                  int32_t frame, PlayCall *call)
{
    if (!members || !target || !target->animation || !target->working || !target->scene || !move ||
        !move->fields || !move->fields->id)
        return SF2_ANIM_ARGUMENT;
    if (move->byte_9c > UINT8_MAX) return SF2_ANIM_RANGE;
    call->default_sign = 0u;
    if (!sign) {
        /* 4a494108: +0x630 is non-NULL here; 0x4a44efb0 = sxtb byte +0x54. */
        sign = (uint32_t)(int32_t)(int8_t)(uint8_t)(uint32_t)target->animation->loop.wall.facing;
        call->default_sign = 1u;
    }
    call->args.sign = sign;
    call->args.seed_history = move->byte_9c ^ 1u;   /* 4a494168: eor r3, byte +0x9c, #1 */
    call->args.resume = resume;                     /* r7 -> [sp]; play reads its byte */
    call->args.frame = frame;
    return sf2_model_animation_play_check(target->animation, target->working, target->scene, move->fields,
                                          &call->args, target->buffers);
}

/* 4a494120..4a494170 after a validated play_prepare. */
static Sf2AnimResult play_apply(Sf2ModelPlayMembers *members, const Sf2ModelPlayTarget *target,
                                const Sf2ModelPlayMove *move, const PlayCall *call, Sf2ModelPlayResult *result)
{
    result->default_sign = call->default_sign;
    result->sign = call->args.sign;
    result->seed = call->args.seed_history;
    members->member_word_24 = 0u;                   /* 0x4a48a3b0(+0x62c) */
    result->member_cleared = 1u;
    /* 0x4a1d54f4 "Play: %s (%s)" is diagnostic only. */
    result->play_called = 1u;
    Sf2AnimResult rc = sf2_model_animation_play(target->animation, target->working, target->scene,
                                                move->fields, &call->args, target->buffers, target->observer,
                                                &result->play);
    if (rc != SF2_ANIM_OK) return rc;
    result->returned = result->play.played;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_model_object_play(
    const Sf2ModelFrameGates *gates,
    Sf2ModelPlayMembers *members,
    const Sf2ModelPlayTarget *target,
    const Sf2ModelPlayMove *move,
    uint32_t sign,
    uint32_t resume,
    int32_t frame,
    Sf2ModelPlayResult *result)
{
    if (!gates || !result) return SF2_ANIM_ARGUMENT;
    /* 4a4940d8 / 4a4940f4: either gate returns 0 before anything else. */
    if (!gates->pose_enabled || gates->physics_active) {
        *result = (Sf2ModelPlayResult){0};
        return SF2_ANIM_OK;
    }
    PlayCall call;
    Sf2AnimResult rc = play_prepare(members, target, move, sign, resume, frame, &call);
    if (rc != SF2_ANIM_OK) return rc;
    *result = (Sf2ModelPlayResult){0};
    return play_apply(members, target, move, &call, result);
}

/* Refusals of 0x4a494c18 for the given state, before any write. */
static Sf2AnimResult pending_check(const Sf2ModelPendingMove *pending, const Sf2ModelFrameGates *gates,
                                   const Sf2ModelPlayMembers *members, const Sf2ModelPlayTarget *target,
                                   const Sf2ModelPlayMove *move, PlayCall *call, int *reaches_play)
{
    *reaches_play = 0;
    if (!pending->move) return SF2_ANIM_OK;
    if (!members) return SF2_ANIM_ARGUMENT;
    /* The physics byte is cleared before the virtual, so only +0x108 gates it. */
    if (!gates->pose_enabled) return SF2_ANIM_OK;
    if (move && move->fields && move->fields->id != pending->move) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = play_prepare(members, target, move, pending->sign, pending->resume, pending->frame, call);
    if (rc != SF2_ANIM_OK) return rc;
    *reaches_play = 1;
    return SF2_ANIM_OK;
}

static Sf2AnimResult pending_apply(Sf2ModelPendingMove *pending, Sf2ModelFrameGates *gates,
                                   Sf2ModelPlayMembers *members, const Sf2ModelPlayTarget *target,
                                   const Sf2ModelPlayMove *move, const PlayCall *call, int reaches_play,
                                   Sf2ModelPlayResult *result)
{
    *result = (Sf2ModelPlayResult){0};
    /* 4a494c20: no deferred Move returns 0. */
    if (!pending->move) return SF2_ANIM_OK;
    /* 4a494c34 / 4a494c90: 0x4a49f934, then 0x4a49f924 clears +0x24 / +0x34. */
    if (gates->physics_active) {
        gates->physics_active = 0u;
        members->visual_word_34 = 0u;
        result->physics_cleared = 1u;
    }
    /* 4a494c60: vtable+0xc = 0x4a4940bc; its physics query now reads zero. */
    if (reaches_play) {
        Sf2AnimResult rc = play_apply(members, target, move, call, result);
        if (rc != SF2_ANIM_OK) return rc;
    }
    if (!result->returned) {
        result->returned = 1u;                      /* 4a494c68: moveq r0, #1 */
        return SF2_ANIM_OK;
    }
    pending->move = 0u;                             /* 4a494c74..4a494c84 */
    pending->sign = 0u;
    pending->word_710 = 0u;
    pending->resume = 0u;
    pending->frame = -1;
    result->pending_cleared = 1u;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_model_object_pending_play(
    Sf2ModelPendingMove *pending,
    Sf2ModelFrameGates *gates,
    Sf2ModelPlayMembers *members,
    const Sf2ModelPlayTarget *target,
    const Sf2ModelPlayMove *move,
    Sf2ModelPlayResult *result)
{
    if (!pending || !gates || !result) return SF2_ANIM_ARGUMENT;
    PlayCall call;
    int reaches_play;
    Sf2AnimResult rc = pending_check(pending, gates, members, target, move, &call, &reaches_play);
    if (rc != SF2_ANIM_OK) return rc;
    return pending_apply(pending, gates, members, target, move, &call, reaches_play, result);
}

Sf2AnimResult sf2_model_object_set_pending(
    Sf2ModelPendingMove *pending,
    const Sf2ModelPlayTarget *target,
    const Sf2ModelPlayMove *move,
    uint32_t sign,
    uint32_t resume,
    int32_t frame,
    Sf2ModelSetPendingResult *result)
{
    if (!pending || !result || !move || !move->fields || !move->fields->id) return SF2_ANIM_ARGUMENT;
    /* 4a494ae0: 0x4a46c1fc copies Move +0xd8; 4a494af4: 0x4a21ca5c builds (0, 0, 0). */
    Sf2Vec3 v = move->fields->velocity;
    const float zero = 0.0f;
    float distance = fabsf(v.x - zero) + fabsf(v.y - zero);
    /* 4a494b20: vcmpe against the literal 0x358637bd; bmi skips when less,
     * an unordered compare (NaN) does not. */
    int shift = !(distance < 1e-6f);
    Sf2SceneNode *nodes = NULL;
    uint32_t node_count = 0;
    if (shift) {
        if (!target || !target->scene) return SF2_ANIM_ARGUMENT;
        nodes = target->scene->nodes;
        node_count = target->scene->node_count;
        if (!nodes && node_count) return SF2_ANIM_ARGUMENT;
    }

    /* ---- No refusal past this point. ---- */
    pending->move = move->fields->id;               /* 4a494ac4 */
    pending->resume = (uint8_t)resume;              /* 4a494ad0: strb */
    pending->sign = sign;                           /* 4a494ad8 */
    pending->frame = frame;                         /* 4a494adc */
    *result = (Sf2ModelSetPendingResult){0};
    if (!shift) return SF2_ANIM_OK;
    /* 4a494b2c..4a494b40: vcvt.f32.s32 of the whole sign word. */
    v.x = (float)(int32_t)sign * v.x;
    result->offset = v;
    result->shifted = 1u;
    /* 0x4a44f3e0: 0x4a48c488 (previous = position), then position + v
     * (0x4a21cc6c) stored by 0x4a48c478. */
    for (uint32_t i = 0; i < node_count; ++i) {
        Sf2SceneNode *node = &nodes[i];
        node->previous = node->position;
        Sf2Vec3 p = node->position;
        node->position.x = p.x + v.x;
        node->position.y = p.y + v.y;
        node->position.z = p.z + v.z;
    }
    result->nodes_shifted = node_count;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_model_object_set_pending_check(
    const Sf2ModelPlayTarget *target,
    const Sf2ModelPlayMove *move)
{
    if (!move || !move->fields || !move->fields->id) return SF2_ANIM_ARGUMENT;
    Sf2Vec3 v = move->fields->velocity;
    const float zero = 0.0f;
    float distance = fabsf(v.x - zero) + fabsf(v.y - zero);
    if (distance < 1e-6f) return SF2_ANIM_OK;
    if (!target || !target->scene) return SF2_ANIM_ARGUMENT;
    if (!target->scene->nodes && target->scene->node_count) return SF2_ANIM_ARGUMENT;
    return SF2_ANIM_OK;
}

static Sf2AnimResult update_frame(
    Sf2ModelUpdateState *state,
    const Sf2ModelUpdateInputs *inputs,
    Sf2ModelUpdateResult *result)
{
    /* 4a49b228: +0x218 != 0 runs 0x4a4950d4 / 0x4a44eeac / 0x4a44efe8. */
    if (state->transition_move) return SF2_ANIM_UNSUPPORTED;
    const Sf2ModelPlayTarget *target = inputs->target;

    PlayCall call;
    int reaches_play;
    Sf2AnimResult rc = pending_check(&state->pending, &state->gates, &state->members, target,
                                     inputs->pending_move, &call, &reaches_play);
    if (rc != SF2_ANIM_OK) return rc;
    /* A Move without frames leaves +0x50 = 0 and an empty working container;
     * the verified pose loop that follows in this frame does not represent
     * it (sf2_model_object_pending_play alone does). */
    if (reaches_play && !inputs->pending_move->fields->animation->frame_count) return SF2_ANIM_UNSUPPORTED;

    /* 4a49b3d0: without a deferred Move, +0x6f8 then *(+0x20)+0x99. */
    int latch_checked = 0;
    if (!state->pending.move && state->prelude.key_latch) {
        if (!target->animation->move) return SF2_ANIM_ARGUMENT;   /* NULL +0x20 */
        latch_checked = 1;
        if (target->animation->loop.player.physics) return SF2_ANIM_UNSUPPORTED; /* 0x4a4a0bd0 */
    }

    /* The core runs on the state after 0x4a494c18: the physics byte is zero
     * once a deferred Move exists, and the pose block follows +0x20. */
    Sf2ModelFrameGates core_gates = state->gates;
    if (state->pending.move) core_gates.physics_active = 0u;
    Sf2ModelFrameAnimation core = {0};
    const Sf2ModelFrameAnimation *frame = inputs->frame;
    if (frame) {
        core = *frame;
        if (reaches_play) core.move = inputs->pending_pose_move;
        frame = &core;
    }
    rc = sf2_model_frame_core_check(&state->prelude, &core_gates, inputs->prelude_nodes,
                                    inputs->prelude_node_count, frame, inputs->controller);
    if (rc != SF2_ANIM_OK) return rc;
    if (core_gates.pose_enabled) {
        const Sf2ModelAnimationScene *scene = target->scene;
        if (!core.move || frame->loop != &target->animation->loop || frame->working != target->working ||
            (const void *)frame->buffers != (const void *)target->buffers || frame->observer != target->observer ||
            (reaches_play && (!scene || frame->nodes != scene->nodes || frame->node_count != scene->node_count)))
            return SF2_ANIM_ARGUMENT;
    }

    /* ---- No refusal past this point (except pass-through errors). ---- */
    memset(result, 0, sizeof(*result));
    rc = pending_apply(&state->pending, &state->gates, &state->members, target, inputs->pending_move, &call,
                       reaches_play, &result->play);
    if (rc != SF2_ANIM_OK) return rc;
    result->latch_checked = (uint8_t)latch_checked;
    /* 4a49b284..4a49b308. */
    return sf2_model_frame_core(&state->prelude, &state->gates, inputs->frame_time_bits, inputs->prelude_nodes,
                                inputs->prelude_node_count, frame, inputs->current_factor, inputs->controller,
                                &result->prelude, &result->pose);
}

Sf2AnimResult sf2_model_update_frame(
    Sf2ModelUpdateState *state,
    const Sf2ModelUpdateInputs *inputs,
    Sf2ModelUpdateResult *result)
{
    if (!state || !inputs || !result) return SF2_ANIM_ARGUMENT;
    if (!inputs->target || !inputs->target->animation)
        return state->transition_move ? SF2_ANIM_UNSUPPORTED : SF2_ANIM_ARGUMENT;
    /* The gate that lets a Move start also runs the pose loop below, which
     * replaces the interval lists of an interrupted Move. */
    Sf2ModelAnimation *animation = inputs->target->animation;
    animation->lists_replaced = 1u;
    Sf2AnimResult rc = update_frame(state, inputs, result);
    animation->lists_replaced = 0u;
    return rc;
}
