#include "sf2/model_animation.h"

#include <stddef.h>
#include <string.h>

_Static_assert(sizeof(Sf2PoseLoop) == 208u, "pose loop layout");
_Static_assert(sizeof(Sf2ModelAnimation) == 264u, "model animation layout");
_Static_assert(offsetof(Sf2ModelAnimation, move) == 208u, "model animation +0x20 offset");
_Static_assert(offsetof(Sf2ModelAnimation, alignment) == 228u, "model animation +0x98 offset");
_Static_assert(offsetof(Sf2ModelAnimation, seeded) == 260u, "model animation +0x7e offset");
_Static_assert(sizeof(Sf2ModelAnimationArgs) == 16u, "model animation args layout");
_Static_assert(sizeof(Sf2ModelAnimationPlayResult) == 8u, "model animation result layout");
#if UINTPTR_MAX == 0xffffffffu
_Static_assert(sizeof(Sf2ModelAnimationMove) == 80u, "model animation Move ARM32 layout");
_Static_assert(offsetof(Sf2ModelAnimationMove, velocity) == 56u, "model animation Move velocity offset");
_Static_assert(sizeof(Sf2ModelAnimationScene) == 32u, "model animation scene ARM32 layout");
#endif

#define FRAME_SENTINEL 2000000000u

/* The pair-list partner, as ModelScene node +8 / 0x4a49d868 (first match). */
static uint32_t partner(const Sf2ScenePair *pairs, uint32_t count, uint32_t node)
{
    if (node == SF2_MODEL_ANIM_NONE) return SF2_MODEL_ANIM_NONE;
    for (uint32_t i = 0; i < count; ++i) {
        if (pairs[i].first == node) return pairs[i].second;
        if (pairs[i].second == node) return pairs[i].first;
    }
    return SF2_MODEL_ANIM_NONE;
}

/* Possible (+0x7c, +0x58, +0x5c) after 0x4a44d258, enumerated before writes. */
typedef struct {
    uint32_t mirrored, pivot_id, pivot_node;
} MirrorOutcome;

static uint32_t selected_node(uint32_t base, uint32_t mirror, uint32_t mirrored)
{
    return mirrored && mirror <= INT32_MAX ? mirror : base;
}

static Sf2AnimResult check_actor_node(const Sf2AnimActorView *view, uint32_t base, uint32_t mirror)
{
    uint32_t index = selected_node(base, mirror, view->mirrored);
    if (!view->nodes || index >= view->node_count) return SF2_ANIM_RANGE;
    return SF2_ANIM_OK;
}

/* Every refusal of sf2_anim_align for one possible self state. */
static Sf2AnimResult check_align(const Sf2AnimAlignSpec *spec, uint32_t points,
                                 const Sf2ModelAnimationScene *scene, const MirrorOutcome *self)
{
    Sf2AnimActorView me = {0};
    me.nodes = scene->nodes;
    me.node_count = scene->node_count;
    me.mirrored = self->mirrored;
    me.pivot_node = self->pivot_node == SF2_MODEL_ANIM_NONE ? SF2_MODEL_ANIM_NONE : self->pivot_id;
    me.present = 1u;
    const Sf2AnimActorView *views[3] = {&me, scene->enemy, scene->parent};
    const Sf2AnimActorView *source = views[spec->source_player < 2u ? 0u : spec->source_player - 1u];
    const Sf2AnimActorView *target = views[spec->target_player < 2u ? 0u : spec->target_player - 1u];
    if (!target) target = &me; /* original target fallback to Me */
    switch (spec->source_type) {
    case SF2_ALIGN_NODES:
        if (!source) return SF2_ANIM_RANGE;
        break;                                /* a node or a pivot behind the last curve: sf2_anim_align takes the first one */
    default: break;
    }
    switch (spec->target_type) {
    case SF2_ALIGN_NODES: {
        Sf2AnimResult r = check_actor_node(target, spec->target_node, spec->target_mirror_node);
        if (r != SF2_ANIM_OK) return r;
        break;
    }
    case SF2_ALIGN_PIVOT:
        if (target->pivot_node != SF2_MODEL_ANIM_NONE &&
            (!target->nodes || target->pivot_node >= target->node_count))
            return SF2_ANIM_RANGE;
        break;
    default: break;
    }
    if (spec->shift_model_node != SF2_MODEL_ANIM_NONE &&
        (spec->shift_model_node >= scene->node_count || spec->shift_model_node >= points))
        return SF2_ANIM_RANGE;
    return SF2_ANIM_OK;
}

/* The frames first.. of an opened animation in one pass over their headers;
 * sf2_anim_frame walks from the beginning for every frame. */
static Sf2AnimResult frames_from(Sf2AnimCursor *cursor, const Sf2Animation *animation, uint32_t first)
{
    Sf2AnimFrame skipped;
    Sf2AnimResult rc = sf2_anim_cursor(cursor, animation);
    while (rc == SF2_ANIM_OK && cursor->index < first) rc = sf2_anim_next(cursor, &skipped);
    return rc;
}

#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
typedef uint32_t __attribute__((may_alias)) AliasWord;
static uint32_t aligned_word(const uint8_t *p)
{
    return *(const AliasWord *)__builtin_assume_aligned(p, 4);
}

/* Three words as the bits of a point. A union stays in registers; memcpy of 12 bytes is a call of the
 * library function in the 3DS build (-mno-unaligned-access), once per point of every frame. */
static void put_point(Sf2Vec3 *out, uint32_t x, uint32_t y, uint32_t z)
{
    union { uint32_t u; float f; } a = {x}, b = {y}, c = {z};
    out->x = a.f;
    out->y = b.f;
    out->z = c.f;
}
#endif

/* sf2_anim_point for a whole frame. A frame starts at any byte and ARM11 reads
 * words, so each stored word is put together from two aligned ones; the last
 * point goes through sf2_anim_point and nothing behind the frame is read. */
static void copy_points(const Sf2AnimFrame *frame, Sf2Vec3 *out)
{
    uint32_t i = 0u;
#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
    const uint8_t *at = frame->xyz_le;
    const uint32_t skew = (uint32_t)((uintptr_t)at & 3u);
    if (!skew) {
        for (; i < frame->point_count; ++i, at += 12) {
            put_point(out + i, aligned_word(at), aligned_word(at + 4) ^ UINT32_C(0x80000000), aligned_word(at + 8));
        }
    } else if (frame->point_count) {
        const uint32_t down = 8u * skew, up = 32u - down;
        uint32_t rest = 0u;
        for (uint32_t k = 0u; k < 4u - skew; ++k) rest |= (uint32_t)at[k] << (8u * k);
        for (at += 4u - skew; i + 1u < frame->point_count; ++i, at += 12) {
            const uint32_t x = aligned_word(at), y = aligned_word(at + 4), z = aligned_word(at + 8);
            put_point(out + i, rest | x << up, (x >> down | y << up) ^ UINT32_C(0x80000000), y >> down | z << up);
            rest = z >> down;
        }
    }
#endif
    for (; i < frame->point_count; ++i) (void)sf2_anim_point(frame, i, out + i);
}

/* sf2_anim_prepare_new (0x4a46f764) for what play_validate has accepted: equal
 * point counts from start to end_frame and enough storage. */
static Sf2AnimResult load_working(Sf2AnimWorking *out, const Sf2Animation *animation, uint32_t first, uint32_t last,
                                  Sf2Vec3 *storage)
{
    Sf2AnimCursor cursor;
    Sf2AnimFrame frame;
    uint32_t nodes = 0u;
    if (last > UINT8_MAX || frames_from(&cursor, animation, first) != SF2_ANIM_OK) return SF2_ANIM_RANGE;
    for (uint32_t f = first; f <= last; ++f) {
        if (sf2_anim_next(&cursor, &frame) != SF2_ANIM_OK) return SF2_ANIM_RANGE;
        if (f == first) {
            nodes = frame.point_count;
            memset(storage, 0, (size_t)nodes * 2u * sizeof(*storage));
        }
        copy_points(&frame, storage + (size_t)(f - first + 2u) * nodes);
    }
    *out = (Sf2AnimWorking){storage, last - first + 3u, nodes, first, last};
    return SF2_ANIM_OK;
}

static Sf2AnimResult frame_x(const Sf2Animation *animation, uint32_t frame, uint32_t point, float *out)
{
    Sf2AnimFrame view;
    Sf2Vec3 value;
    if (sf2_anim_frame(animation, frame, &view) != SF2_ANIM_OK) return SF2_ANIM_RANGE;
    if (sf2_anim_point(&view, point, &value) != SF2_ANIM_OK) return SF2_ANIM_RANGE;
    *out = value.x; /* x is copied as stored; only y is negated by the loader */
    return SF2_ANIM_OK;
}

/* 0x4a44d034 source point for one self state; refuses the NULL +0x5c read. */
static Sf2AnimResult offset_point(const Sf2ModelAnimationScene *scene, const MirrorOutcome *self,
                                  uint32_t *point)
{
    if (self->mirrored) {
        if (self->pivot_node == SF2_MODEL_ANIM_NONE) return SF2_ANIM_UNSUPPORTED;
        uint32_t pair = partner(scene->pairs, scene->pair_count, self->pivot_node);
        if (pair != SF2_MODEL_ANIM_NONE) {
            *point = pair;
            return SF2_ANIM_OK;
        }
    }
    *point = self->pivot_id;
    return SF2_ANIM_OK;
}

static uint32_t sign_of(uint32_t sign_byte)
{
    return (sign_byte & 0x80u) ? UINT32_MAX : 1u;
}

/* Start frames computed by the validation and reused by the writes. */
typedef struct {
    uint32_t start, first_frame;
} PlayPlan;

/* Every refusal of FUN_4a4511a4 for a non-NULL Move, before any write. */
static Sf2AnimResult play_validate(
    const Sf2ModelAnimation *animation,
    const Sf2ModelAnimationScene *scene,
    const Sf2ModelAnimationMove *move,
    const Sf2ModelAnimationArgs *args,
    const Sf2PoseBuffers *buffers,
    PlayPlan *plan)
{
    const Sf2PoseLoop *loop = &animation->loop;
    const Sf2AnimPlayer *player = &loop->player;
    const Sf2Animation *source = move->animation;
    const Sf2AnimAlignSpec *spec = move->align;
    if (!move->id || !source || !source->data || !spec || !scene->nodes || !scene->node_count ||
        (!scene->pairs && scene->pair_count))
        return SF2_ANIM_ARGUMENT;
    if (move->end_frame > UINT8_MAX || move->mid_frames > UINT16_MAX || move->physics > 1u ||
        move->looped > 1u || move->keep_velocity > 1u || move->no_wall_repulsion > 1u ||
        move->inherit_parent > 1u || player->mode > 1u || player->physics > 1u ||
        loop->mirrored > 1u || animation->origin_latched > 1u)
        return SF2_ANIM_RANGE;
    if (spec->source_player > 3u || spec->target_player > 3u || spec->source_type > 4u ||
        spec->target_type > 4u || spec->axis_mask > 7u)
        return SF2_ANIM_UNSUPPORTED;
    if (player->mode && loop->active_count &&
        (!buffers || !buffers->active_intervals || loop->active_count > buffers->active_capacity))
        return SF2_ANIM_RANGE;
    /* Interval indices refer to the current Move's table; stale entries of a
     * different previous Move cannot be represented after the switch. */
    if (animation->move != move->id && (loop->active_count || loop->ending_count) && !animation->lists_replaced)
        return SF2_ANIM_UNSUPPORTED;

    /* 4a45121c: start frame. */
    uint32_t start;
    if (args->resume & 0xffu) {   /* 4a4511bc: ldrb [sp, #0x40] */
        uint32_t base = player->physics ? player->working_index :
            (player->working_index > 2u ? player->working_index - 2u : 0u) + player->first_frame;
        start = (uint32_t)args->frame + 1u + base;
    } else {
        start = args->frame >= 0 ? (uint32_t)args->frame : move->first_frame;
    }
    uint32_t first_frame = start;
    if ((int32_t)move->end_frame <= (int32_t)start) first_frame = move->end_frame - 1u;

    const int empty = source->frame_count == 0u;
    uint32_t points = 0;
    MirrorOutcome outcomes[2];
    uint32_t outcome_count = 1;
    const uint32_t pivot = spec->source_node;
    if (!empty) {
        if ((int32_t)start < 0 || (int32_t)first_frame < 0) return SF2_ANIM_UNSUPPORTED;
        if (start > move->end_frame || move->end_frame >= source->frame_count) return SF2_ANIM_RANGE;
        Sf2AnimFrame view;
        Sf2AnimCursor cursor;
        if (frames_from(&cursor, source, start) != SF2_ANIM_OK ||
            sf2_anim_next(&cursor, &view) != SF2_ANIM_OK) return SF2_ANIM_RANGE;
        points = view.point_count;
        for (uint32_t f = start + 1u; f <= move->end_frame; ++f) {
            if (sf2_anim_next(&cursor, &view) != SF2_ANIM_OK) return SF2_ANIM_RANGE;
            if (view.point_count != points) return SF2_ANIM_FORMAT;
        }
        uint64_t total = ((uint64_t)move->end_frame - start + 3u) * points;
        if (!points || points > scene->node_count) return SF2_ANIM_RANGE;
        if (!scene->storage || total > scene->capacity) return SF2_ANIM_RANGE;
        if (!move->node_count || move->node_count > scene->node_count) return SF2_ANIM_RANGE;
        if ((int32_t)pivot >= 0 && pivot >= scene->node_count) return SF2_ANIM_RANGE;
        if ((int32_t)pivot < 0 && spec->source_type == SF2_ALIGN_PIVOT) return SF2_ANIM_UNSUPPORTED;

        MirrorOutcome base = {loop->mirrored, (int32_t)pivot >= 0 ? pivot : animation->pivot_id,
                              (int32_t)pivot >= 0 ? pivot : SF2_MODEL_ANIM_NONE};
        uint32_t pair = SF2_MODEL_ANIM_NONE;
        if (move->anchor != SF2_MODEL_ANIM_NONE && move->anchor != SF2_MODEL_ANIM_ANCHOR_MISSING) {
            if (move->anchor >= points || move->anchor >= scene->node_count) return SF2_ANIM_RANGE;
            pair = partner(scene->pairs, scene->pair_count, move->anchor);
        }
        if (move->anchor == SF2_MODEL_ANIM_NONE) {
            outcomes[0] = base;
        } else if (pair == SF2_MODEL_ANIM_NONE) {
            outcomes[0] = base;
            outcomes[0].mirrored = 0u;
        } else {
            if (pair >= points || pair >= scene->node_count || base.pivot_id >= scene->node_count)
                return SF2_ANIM_RANGE;
            outcomes[0] = base;
            outcomes[0].mirrored = 0u;
            outcomes[1] = base;
            outcomes[1].mirrored = 1u;
            uint32_t swapped = partner(scene->pairs, scene->pair_count, base.pivot_id);
            if (swapped != SF2_MODEL_ANIM_NONE) outcomes[1].pivot_id = outcomes[1].pivot_node = swapped;
            outcome_count = 2;
        }
        int32_t offset = (int32_t)((move->mid_frames + 1u) * (first_frame - move->first_frame));
        for (uint32_t i = 0; i < outcome_count; ++i) {
            Sf2AnimResult r = check_align(spec, points, scene, outcomes + i);
            if (r != SF2_ANIM_OK) return r;
            if (offset >= 1 && spec->source_type == SF2_ALIGN_NODES) {
                uint32_t point;
                float x;
                r = offset_point(scene, outcomes + i, &point);
                if (r != SF2_ANIM_OK) return r;
                if (frame_x(source, first_frame, point, &x) != SF2_ANIM_OK ||
                    frame_x(source, move->first_frame, point, &x) != SF2_ANIM_OK)
                    return SF2_ANIM_RANGE;
            }
        }
    }
    plan->start = start;
    plan->first_frame = first_frame;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_model_animation_play_check(
    const Sf2ModelAnimation *animation,
    const Sf2AnimWorking *working,
    const Sf2ModelAnimationScene *scene,
    const Sf2ModelAnimationMove *move,
    const Sf2ModelAnimationArgs *args,
    const Sf2PoseBuffers *buffers)
{
    if (!animation || !working || !scene || !args) return SF2_ANIM_ARGUMENT;
    if (!move) return SF2_ANIM_OK;
    PlayPlan plan;
    return play_validate(animation, scene, move, args, buffers, &plan);
}

Sf2AnimResult sf2_model_animation_play(
    Sf2ModelAnimation *animation,
    Sf2AnimWorking *working,
    const Sf2ModelAnimationScene *scene,
    const Sf2ModelAnimationMove *move,
    const Sf2ModelAnimationArgs *args,
    const Sf2PoseBuffers *buffers,
    const Sf2PoseObserver *observer,
    Sf2ModelAnimationPlayResult *result)
{
    if (!animation || !working || !scene || !args || !result) return SF2_ANIM_ARGUMENT;
    /* 4a4511a8: a NULL Move returns 0 before reading anything else. */
    if (!move) {
        *result = (Sf2ModelAnimationPlayResult){0};
        return SF2_ANIM_OK;
    }
    PlayPlan plan;
    Sf2AnimResult r = play_validate(animation, scene, move, args, buffers, &plan);
    if (r != SF2_ANIM_OK) return r;
    Sf2PoseLoop *loop = &animation->loop;
    Sf2AnimPlayer *player = &loop->player;
    const Sf2Animation *source = move->animation;
    const Sf2AnimAlignSpec *spec = move->align;
    const uint32_t start = plan.start, first_frame = plan.first_frame;
    const int empty = source->frame_count == 0u;
    const uint32_t pivot = spec->source_node;

    /* ---- No refusal past this point. ---- */
    *result = (Sf2ModelAnimationPlayResult){0};
    if (animation->priority_move && animation->priority_move != move->id &&
        animation->priority_move != move->priority_ref)
        result->priority_conflict = 1u;       /* 4a45120c: log only */
    if (player->mode) {                       /* 4a451678: channel 3, edges cleared */
        result->flushed = loop->active_count;
        r = sf2_pose_loop_end_mode_intervals(loop, buffers, observer);
        if (r != SF2_ANIM_OK) return r;
    }

    if (animation->lists_replaced && animation->move != move->id)
        loop->active_count = loop->ending_count = 0u;

    /* 4a451260: element destructors, empty views, +0x124. */
    *working = (Sf2AnimWorking){scene->storage, 0u, 0u, 0u, 0u};
    player->step.sample_index = FRAME_SENTINEL;
    uint32_t sign_byte = args->sign & 0xffu;
    uint32_t sign = sign_of(sign_byte);
    if (!sign_byte) result->sign_diagnostic = 1u;
    loop->wall.facing = (int32_t)sign;
    animation->move = move->id;
    player->first_frame = first_frame;
    player->last_frame = move->end_frame;
    player->looped = move->looped;
    /* Move-derived pose-loop fields follow +0x20. */
    player->mid_frames = move->mid_frames;
    player->physics = move->physics;
    loop->wall.no_wall_repulsion = move->no_wall_repulsion;
    loop->wall.inherit_parent = move->inherit_parent && scene->parent ? 1u : 0u;
    if (empty) {                              /* 4a451528 */
        player->playing = 0u;
        result->empty_animation = 1u;
        return SF2_ANIM_OK;
    }

    r = load_working(working, source, start, move->end_frame, scene->storage);
    if (r != SF2_ANIM_OK) return r;
    /* 4a49d830, then 4a48c444 for the first +0xc4 nodes. */
    for (uint32_t i = 0; i < scene->node_count; ++i)
        if (scene->nodes[i].flags[0]) scene->nodes[i].flags[3] = scene->nodes[i].flags[4];
    for (uint32_t i = 0; i < move->node_count; ++i)
        if (scene->nodes[i].flags[0]) scene->nodes[i].flags[3] = 0u;
    if ((int32_t)pivot >= 0) {                /* 4a4513b8 */
        animation->pivot_id = pivot;
        animation->pivot_node = pivot;
    } else {                                  /* 4a451710 */
        animation->pivot_node = SF2_MODEL_ANIM_NONE;
    }

    /* 4a44d258. */
    uint32_t anchor = move->anchor;
    uint32_t pair = (anchor == SF2_MODEL_ANIM_NONE || anchor == SF2_MODEL_ANIM_ANCHOR_MISSING) ?
        SF2_MODEL_ANIM_NONE : partner(scene->pairs, scene->pair_count, anchor);
    Sf2AnimMirror mirror = {animation->pivot_id, loop->mirrored};
    if (anchor != SF2_MODEL_ANIM_NONE && pair == SF2_MODEL_ANIM_NONE) anchor = SF2_MODEL_ANIM_NONE;
    r = sf2_anim_mirror_working(working, scene->nodes, scene->node_count, scene->pairs,
                                scene->pair_count, anchor, (int32_t)sign, &mirror);
    if (r != SF2_ANIM_OK) return r;
    if (move->anchor != SF2_MODEL_ANIM_NONE && pair == SF2_MODEL_ANIM_NONE) {
        loop->mirrored = 0u;                  /* "mirrorNodes - nodes not found" */
    } else if (anchor != SF2_MODEL_ANIM_NONE) {
        loop->mirrored = mirror.mirrored;
        if (mirror.mirrored && mirror.pivot_node != animation->pivot_id) {
            animation->pivot_id = mirror.pivot_node;
            animation->pivot_node = mirror.pivot_node;
        }
    }

    /* 4a44d520. */
    Sf2AnimAlignContext context;
    memset(&context, 0, sizeof(context));
    context.actors[0].nodes = scene->nodes;
    context.actors[0].node_count = scene->node_count;
    context.actors[0].pivot_node = animation->pivot_node == SF2_MODEL_ANIM_NONE ?
        SF2_MODEL_ANIM_NONE : animation->pivot_id;
    context.actors[0].mirrored = loop->mirrored;
    context.actors[0].alignment = animation->alignment;
    context.actors[0].wall_at_e0 = loop->wall.wall_at_e0;
    context.actors[0].wall_at_e4 = loop->wall.wall_at_e4;
    context.actors[0].present = 1u;
    if (scene->enemy) {
        context.actors[1] = *scene->enemy;
        context.actors[1].present = 1u;
    }
    if (scene->parent) {
        context.actors[2] = *scene->parent;
        context.actors[2].present = 1u;
    }
    context.facing = (int32_t)sign;
    context.reference_x = animation->reference_x;
    r = sf2_anim_align(working, spec, &context);
    if (r != SF2_ANIM_OK) return r;
    animation->alignment = context.actors[0].alignment;
    animation->reference_x = context.reference_x;

    /* 4a4513e8: +0x7e, then 0x4a44de08 or two copies of frame 2. */
    animation->seeded = (uint8_t)args->seed_history;
    const uint32_t w = working->node_count;
    Sf2Vec3 *pts = working->points;
    if (args->seed_history) {
        /* 0x4a44de08 on the ModelScene nodes (current +0xc, previous +0x18);
         * the INTEGER half of MidFrames+1, as sf2_anim_seed_history. */
        float scale = (float)(((uint32_t)(uint16_t)move->mid_frames + 1u) >> 1);
        for (uint32_t i = 0; i < w; ++i) {
            const Sf2Vec3 cur = scene->nodes[i].position, prev = scene->nodes[i].previous;
            const Sf2Vec3 delta = {(cur.x - prev.x) * scale, (cur.y - prev.y) * scale,
                                  (cur.z - prev.z) * scale};
            pts[i] = (Sf2Vec3){cur.x - delta.x, cur.y - delta.y, cur.z - delta.z};
            pts[w + i] = (Sf2Vec3){cur.x + delta.x, cur.y + delta.y, cur.z + delta.z};
        }
    } else {
        memmove(pts, pts + 2u * w, (size_t)w * sizeof(Sf2Vec3));
        memmove(pts + w, pts + 2u * w, (size_t)w * sizeof(Sf2Vec3));
    }

    /* 4a4513fc: +0x118 resized to +0xc4; retained curve 0 keeps its size. */
    if (!animation->curve_count) player->curve_samples = 0u;
    animation->curve_count = move->node_count;

    /* 4a451468. */
    player->groups = 0u;
    player->working_index = 0u;
    player->ticks = 0u;
    player->pending_end = 0u;
    player->phase_counter = -3;
    player->playing = 1u;
    player->frame_id = FRAME_SENTINEL;
    player->step.sample_index = FRAME_SENTINEL;
    player->step.offset = (Sf2Vec3){0.0f, 0.0f, 0.0f};
    const float signf = (float)(int32_t)sign;
    if (!move->keep_velocity) {               /* 4a4517c4 */
        player->step.velocity = move->velocity;
        player->step.velocity.x = player->step.velocity.x * signf;
    }
    player->step.acceleration = move->acceleration;
    player->step.acceleration.x = player->step.acceleration.x * signf;

    /* 0x4a44d034. */
    int32_t offset = (int32_t)((move->mid_frames + 1u) * (first_frame - move->first_frame));
    animation->frame_offset = offset;
    float delta = 0.0f;
    if (offset >= 1 && spec->source_type == SF2_ALIGN_NODES) {
        MirrorOutcome self = {loop->mirrored, animation->pivot_id, animation->pivot_node};
        uint32_t point;
        float a, b;
        r = offset_point(scene, &self, &point);
        if (r == SF2_ANIM_OK) r = frame_x(source, first_frame, point, &a);
        if (r == SF2_ANIM_OK) r = frame_x(source, move->first_frame, point, &b);
        if (r != SF2_ANIM_OK) return r;
        delta = a - b;
    }
    const float scaled = signf * delta;       /* VMLA: product rounded, then sum */
    const float target = animation->reference_x + scaled;
    animation->target_x = target;
    if (!animation->origin_latched) {
        animation->origin_x = target;
        player->update_count = (uint32_t)-4;
        animation->origin_move = move->id;
        animation->origin_latched = 1u;
    }

    /* 4a451504: Subject channel 0 with the Move, then +0x40 = 0. */
    if (observer && observer->on_event)
        observer->on_event(observer->context, loop, SF2_MODEL_ANIM_EVENT_PLAYED, move->id, NULL, 0);
    animation->priority_move = 0u;
    result->played = 1u;
    return SF2_ANIM_OK;
}
