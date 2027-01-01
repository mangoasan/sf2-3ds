#include "sf2/model_frame.h"

#include <stddef.h>
#include <string.h>

_Static_assert(sizeof(Sf2ModelFrameGates) == 4u, "model frame gates layout");
_Static_assert(sizeof(Sf2ModelFramePose) == 8u, "model frame pose result layout");
_Static_assert(sizeof(Sf2ModelFramePrelude) == 28u, "model frame prelude layout");
_Static_assert(offsetof(Sf2ModelFramePrelude, idle_animation) == 24u, "model frame prelude byte offset");
_Static_assert(sizeof(Sf2ModelFramePreludeResult) == 8u, "model frame prelude result layout");
#if UINTPTR_MAX == 0xffffffffu
_Static_assert(sizeof(Sf2ModelFrameAnimation) == 44u, "model frame animation ARM32 layout");
_Static_assert(offsetof(Sf2ModelFrameAnimation, observer) == 40u, "model frame observer ARM32 offset");
#endif

Sf2AnimResult sf2_model_frame_pose(
    const Sf2ModelFrameGates *gates,
    const Sf2ModelFrameAnimation *animation,
    uint32_t current_factor,
    Sf2InputHistory *controller,
    Sf2ModelFramePose *result)
{
    if (!gates || !result) return SF2_ANIM_ARGUMENT;
    if (gates->pose_enabled &&
        (!animation || !animation->loop || !animation->working || !animation->nodes ||
         !animation->curves || !controller))
        return SF2_ANIM_ARGUMENT;

    *result = (Sf2ModelFramePose){0};
    /* 4a49b2f8: ldrb [*(+0x1f4), #0x108]; zero skips straight to 4a49b308. */
    if (!gates->pose_enabled) return SF2_ANIM_OK;

    /* 4a49b380: 0x4a44f800(+0x630). */
    Sf2AnimResult rc = sf2_pose_loop_update(
        animation->loop, animation->working, animation->nodes, animation->node_count,
        animation->curves, animation->curve_capacity, current_factor, animation->skip_shocked,
        animation->move, animation->model, animation->buffers, animation->observer);
    if (rc != SF2_ANIM_OK) return rc;
    result->pose_updated = 1u;

    /* 4a49b388: the accept byte is read after the pose loop and its observers. */
    if (gates->controls_accept) {
        rc = sf2_input_history_tick(controller);
        if (rc != SF2_ANIM_OK) return rc;
        result->controller_ticked = 1u;
    }

    /* 4a49b398: 0x4a44ef48 returns the byte ModelAnimation +0x50. */
    result->playing_checked = 1u;
    if ((animation->loop->player.playing & 0xffu) != 0u) return SF2_ANIM_OK;

    /* 4a49b3a8: 0x4a49f934 returns the byte ModelScene/visual +0x24. */
    result->physics_checked = 1u;
    if (!gates->physics_active) return SF2_ANIM_OK;

    /* 4a49b3b8: 0x4a44f1cc(+0x630). */
    rc = sf2_pose_loop_update_physics_frame(
        animation->loop, animation->move, animation->model, animation->buffers, animation->observer);
    if (rc != SF2_ANIM_OK) return rc;
    result->physics_frame = 1u;
    return SF2_ANIM_OK;
}

static float frame_float(uint32_t bits)
{
    float value;
    memcpy(&value, &bits, sizeof(value));
    return value;
}

static uint32_t frame_bits(float value)
{
    uint32_t bits;
    memcpy(&bits, &value, sizeof(bits));
    return bits;
}

/* Arguments the prelude dereferences; checked before any write. */
static Sf2AnimResult prelude_check(const Sf2ModelFramePrelude *prelude, uint8_t physics_active,
                                   const Sf2SceneNode *scene_nodes, uint32_t scene_node_count,
                                   const Sf2ModelFramePreludeResult *result)
{
    if (!prelude || !result) return SF2_ANIM_ARGUMENT;
    if (!physics_active && scene_node_count && !scene_nodes) return SF2_ANIM_ARGUMENT;
    /* 4a49b2a4: zero countdown with +0x4dc clear calls 0x4a49aff0 (not ported). */
    if (!prelude->idle_animation && prelude->idle_countdown == 0) return SF2_ANIM_UNSUPPORTED;
    return SF2_ANIM_OK;
}

static inline int32_t frame_order(uint32_t bits) { return (int32_t)(bits ^ ((bits >> 31) != 0u ? 0x7fffffffu : 0u)); }

static void prelude_apply(Sf2ModelFramePrelude *prelude, uint8_t physics_active, uint32_t frame_time_bits,
                          const Sf2SceneNode *scene_nodes, uint32_t scene_node_count,
                          Sf2ModelFramePreludeResult *result)
{
    *result = (Sf2ModelFramePreludeResult){0};

    /* 4a49b284: +0x4dc is loaded, then +0x6f8 is cleared. */
    uint8_t idle_animation = prelude->idle_animation;
    prelude->key_latch = 0u;
    /* 4a49b298: signed countdown; zero was refused by prelude_check. */
    if (!idle_animation && prelude->idle_countdown >= 0) {
        prelude->idle_countdown -= 1;
        result->idle_counted = 1u;
    }

    /* 4a49b2bc: vsub/vcmpe #0/bmi; the else arm reloads both operands. */
    float frame_time = frame_float(frame_time_bits);
    if (frame_float(prelude->fade_bits) - frame_time < 0.0f) {
        prelude->fade_bits = 0u; /* 4a49b378: literal 0.0f */
        result->fade_clamped = 1u;
    } else {
        prelude->fade_bits = frame_bits(frame_float(prelude->fade_bits) - frame_time);
    }

    /* 4a49567c: skipped entirely when the physics byte is set. */
    result->bounds_checked = 1u;
    if (physics_active) return;
    uint32_t lo_bits = prelude->limit_min_bits, hi_bits = prelude->limit_max_bits;
    /* Nearly every node is within both: that is seen on the bits, ordered as the floats are. */
    int32_t least = frame_order(lo_bits), most = frame_order(hi_bits);
    for (uint32_t i = 0; i < scene_node_count; ++i) {
        __builtin_prefetch(&scene_nodes[i + 2u].position);
        const uint32_t bits = frame_bits(scene_nodes[i].position.x);
        const int32_t order = frame_order(bits);
        if (order >= least && order <= most) continue;
        const float x = frame_float(bits);
        /* 4a4956d4 vcmpe/bpl, 4a4956e4 vcmp/movmi against the reloaded +0x260. */
        if (x < frame_float(lo_bits) && x < frame_float(prelude->limit_min_bits)) lo_bits = bits;
        /* 4a4956f0 vcmpe/ble, 4a495700 vcmp/movgt against the reloaded +0x264. */
        if (x > frame_float(hi_bits) && x > frame_float(prelude->limit_max_bits)) hi_bits = bits;
        least = frame_order(lo_bits);
        most = frame_order(hi_bits);
    }
    /* 4a49572c: tail call 0x4a49f404(visual, lo, hi) stores +0x10/+0x14. */
    prelude->bound_min_bits = lo_bits;
    prelude->bound_max_bits = hi_bits;
    result->bounds_written = 1u;
}

Sf2AnimResult sf2_model_frame_prelude(
    Sf2ModelFramePrelude *prelude,
    uint8_t physics_active,
    uint32_t frame_time_bits,
    const Sf2SceneNode *scene_nodes,
    uint32_t scene_node_count,
    Sf2ModelFramePreludeResult *result)
{
    Sf2AnimResult rc = prelude_check(prelude, physics_active, scene_nodes, scene_node_count, result);
    if (rc != SF2_ANIM_OK) return rc;
    prelude_apply(prelude, physics_active, frame_time_bits, scene_nodes, scene_node_count, result);
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_model_frame_core_check(
    const Sf2ModelFramePrelude *prelude,
    const Sf2ModelFrameGates *gates,
    const Sf2SceneNode *scene_nodes,
    uint32_t scene_node_count,
    const Sf2ModelFrameAnimation *animation,
    const Sf2InputHistory *controller)
{
    static const Sf2ModelFramePreludeResult present = {0};
    if (!gates) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = prelude_check(prelude, gates->physics_active, scene_nodes, scene_node_count, &present);
    if (rc != SF2_ANIM_OK) return rc;
    if (gates->pose_enabled &&
        (!animation || !animation->loop || !animation->working || !animation->nodes ||
         !animation->curves || !controller))
        return SF2_ANIM_ARGUMENT;
    return SF2_ANIM_OK;
}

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
    Sf2ModelFramePose *pose_result)
{
    if (!pose_result || !prelude_result) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = sf2_model_frame_core_check(prelude, gates, scene_nodes, scene_node_count,
                                                  animation, controller);
    if (rc != SF2_ANIM_OK) return rc;

    *pose_result = (Sf2ModelFramePose){0};
    /* 4a49b284..4a49b2f4, then 4a49b2f8..4a49b308 in the same frame. */
    prelude_apply(prelude, gates->physics_active, frame_time_bits, scene_nodes, scene_node_count,
                  prelude_result);
    return sf2_model_frame_pose(gates, animation, current_factor, controller, pose_result);
}
