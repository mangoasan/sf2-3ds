#include "sf2/animation_step.h"

_Static_assert(sizeof(Sf2AnimStep) == 52, "step state layout");

Sf2AnimResult sf2_anim_apply_step(Sf2SceneNode *nodes, uint32_t node_count,
                                 const Sf2Vec3 *curves, uint32_t samples,
                                 Sf2AnimStep *state, uint32_t current_factor,
                                 uint32_t skip_shocked)
{
    if (!nodes || !curves || !state) return SF2_ANIM_ARGUMENT;
    if (!node_count || !samples || !current_factor || state->sample_index >= samples ||
        (uint64_t)node_count * samples > SIZE_MAX / sizeof(Sf2Vec3)) return SF2_ANIM_RANGE;
    if (skip_shocked && skip_shocked != SF2_ANIM_SKIP_SHOCKED_BODY) {
        for (uint32_t i = 0; i < node_count; ++i)
            if (nodes[i].source_kind == SF2_MACRO_NODE) return SF2_ANIM_UNSUPPORTED;
    }
    Sf2Vec3 velocity = state->velocity;
    if (state->inverse_factor != 1.0f) {
        velocity.x *= state->inverse_factor;
        velocity.y *= state->inverse_factor;
        velocity.z *= state->inverse_factor;
    }
    state->offset.x += velocity.x;
    state->offset.y += velocity.y;
    state->offset.z += velocity.z;
    for (uint32_t i = 0; i < node_count; ++i) {
        if (skip_shocked && nodes[i].flags[8]) continue;
        const Sf2Vec3 point = curves[(size_t)i * samples + state->sample_index];
        nodes[i].previous = nodes[i].position;
        nodes[i].position = (Sf2Vec3){point.x + state->offset.x,
                                    point.y + state->offset.y, point.z + state->offset.z};
        nodes[i].flags[11] = 1;
    }
    uint32_t last = samples - 1;
    if (state->sample_index == last) {
        state->sample_index = samples;
    } else {
        uint32_t advance = state->timing_factor < 2 ? 1 : state->timing_factor / current_factor;
        uint32_t index = state->sample_index + advance;
        state->sample_index = index > last ? last : index;
    }
    state->phase_boundary = (uint8_t)(state->timing_factor <= state->sample_index);
    Sf2Vec3 acceleration = state->acceleration;
    if (state->inverse_factor != 1.0f) {
        acceleration.x *= state->inverse_factor;
        acceleration.y *= state->inverse_factor;
        acceleration.z *= state->inverse_factor;
    }
    state->velocity.x += acceleration.x;
    state->velocity.y += acceleration.y;
    state->velocity.z += acceleration.z;
    return SF2_ANIM_OK;
}
