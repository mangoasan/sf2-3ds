#include "sf2/animation_step.h"

_Static_assert(sizeof(Sf2AnimAlignSpec) == 56, "normalized alignment specification");

static Sf2AnimActorView *actor(Sf2AnimAlignContext *context, uint32_t selector)
{
    return context->actors + (selector < 2 ? 0 : selector - 1);
}

static Sf2Vec3 add(Sf2Vec3 a, Sf2Vec3 b)
{
    return (Sf2Vec3){a.x + b.x, a.y + b.y, a.z + b.z};
}

static Sf2Vec3 subtract(Sf2Vec3 a, Sf2Vec3 b)
{
    return (Sf2Vec3){a.x - b.x, a.y - b.y, a.z - b.z};
}

static uint32_t selected_node(uint32_t base, uint32_t mirrored, const Sf2AnimActorView *view)
{
    return view->mirrored && mirrored <= INT32_MAX ? mirrored : base;
}

/* The point of the animation: a node it has no curve for (FireSplashMiddle asks its 4 for MassBomb-MacroNode1, the fifth of the model) is
 * told to the log, 0x4a1d5570, and the first one is taken (0x4a44d660, 0x4a44d98c). */
Sf2AnimResult sf2_anim_align(Sf2AnimWorking *working, const Sf2AnimAlignSpec *spec,
                            Sf2AnimAlignContext *context)
{
    if (!working || !spec || !context || (!working->points && working->node_count))
        return SF2_ANIM_ARGUMENT;
    if ((context->facing != 1 && context->facing != -1) || !context->actors[0].present ||
        (uint64_t)working->frame_count * working->node_count > SIZE_MAX / sizeof(Sf2Vec3))
        return SF2_ANIM_RANGE;
    if (spec->source_player > 3 || spec->target_player > 3 || spec->source_type > 4 ||
        spec->target_type > 4 || spec->axis_mask > 7) return SF2_ANIM_UNSUPPORTED;
    Sf2AnimActorView *self = context->actors, *source = actor(context, spec->source_player);
    Sf2AnimActorView *target = actor(context, spec->target_player);
    if (!target->present) target = self; /* The original target-side fallback. */
    Sf2Vec3 pivot = {0}, position = {0};
    const Sf2Vec3 *first = NULL;
    if (spec->source_type == SF2_ALIGN_NODES || spec->source_type == SF2_ALIGN_PIVOT ||
        spec->shift_model_node != UINT32_MAX) {
        if (working->frame_count < 3 || !working->node_count) return SF2_ANIM_RANGE;
        first = working->points + (size_t)working->node_count * 2;
    }
    switch (spec->source_type) {
    case SF2_ALIGN_NODES: {
        if (!source->present) return SF2_ANIM_RANGE;
        uint32_t index = selected_node(spec->source_node, spec->source_mirror_node, source);
        pivot = first[index < working->node_count ? index : 0u];
        break;
    }
    case SF2_ALIGN_WALL:
        pivot.x = -(((context->facing == 1) == (spec->source_wall_back != 0)) ?
                    self->wall_at_e0 : self->wall_at_e4);
        break;
    case SF2_ALIGN_PIVOT:
        pivot = first[self->pivot_node < working->node_count ? self->pivot_node : 0u];
        break;
    default: break; /* NONE / ANIMATION both start at the original zero vector. */
    }
    switch (spec->target_type) {
    case SF2_ALIGN_NODES: {
        uint32_t index = selected_node(spec->target_node, spec->target_mirror_node, target);
        if (!target->nodes || index >= target->node_count) return SF2_ANIM_RANGE;
        position = target->nodes[index].position;
        break;
    }
    case SF2_ALIGN_WALL:
        position.x = ((context->facing == 1) == (spec->target_wall_back != 0)) ?
                      self->wall_at_e0 : self->wall_at_e4;
        break;
    case SF2_ALIGN_ANIMATION:
        position = target->alignment;
        break;
    case SF2_ALIGN_PIVOT:
        if (target->pivot_node != UINT32_MAX) {
            if (!target->nodes || target->pivot_node >= target->node_count) return SF2_ANIM_RANGE;
            position = target->nodes[target->pivot_node].position;
        }
        break;
    default: break;
    }
    position.y = position.y + spec->shift_y;
    position.x = position.x + (float)context->facing * spec->shift_x;
    Sf2Vec3 translation = subtract(position, pivot);
    Sf2Vec3 applied = {spec->axis_mask & 1 ? translation.x : 0,
                       spec->axis_mask & 2 ? translation.y : 0,
                       spec->axis_mask & 4 ? translation.z : 0};
    Sf2Vec3 model_current_shift = {0}, model_previous_shift = {0};
    if (spec->shift_model_node != UINT32_MAX) {
        uint32_t index = spec->shift_model_node;
        if (!self->nodes || index >= self->node_count || index >= working->node_count) return SF2_ANIM_RANGE;
        Sf2Vec3 reference = add(first[index], applied);
        model_current_shift = subtract(reference, self->nodes[index].position);
        model_previous_shift = subtract(reference, self->nodes[index].previous);
    }
    context->reference_x = position.x;
    self->alignment = translation;
    size_t count = (size_t)working->node_count * working->frame_count;
    for (size_t i = 0; i < count; ++i) working->points[i] = add(working->points[i], applied);
    if (spec->shift_model_node != UINT32_MAX) {
        for (uint32_t i = 0; i < self->node_count; ++i) {
            self->nodes[i].position = add(self->nodes[i].position, model_current_shift);
            self->nodes[i].previous = add(self->nodes[i].previous, model_previous_shift);
        }
    }
    return SF2_ANIM_OK;
}
