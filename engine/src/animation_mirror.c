#include "sf2/animation_step.h"
#include <string.h>

static uint32_t partner(const Sf2ScenePair *pairs, uint32_t count, uint32_t node)
{
    for (uint32_t i = 0; i < count; ++i) {
        if (pairs[i].first == node) return pairs[i].second;
        if (pairs[i].second == node) return pairs[i].first;
    }
    return UINT32_MAX;
}

Sf2AnimResult sf2_anim_mirror_working(Sf2AnimWorking *working,
                                     const Sf2SceneNode *nodes, uint32_t model_node_count,
                                     const Sf2ScenePair *pairs, uint32_t pair_count,
                                     uint32_t anchor, int32_t facing, Sf2AnimMirror *state)
{
    uint32_t other = UINT32_MAX;
    if (!working || !state || (!working->points && working->node_count) || (!pairs && pair_count))
        return SF2_ANIM_ARGUMENT;
    if ((facing != 1 && facing != -1) ||
        (uint64_t)working->node_count * working->frame_count > SIZE_MAX / sizeof(Sf2Vec3))
        return SF2_ANIM_RANGE;
    if (anchor != UINT32_MAX) {
        if (!nodes || working->frame_count < 3 || anchor >= working->node_count ||
            anchor >= model_node_count || state->pivot_node >= model_node_count) return SF2_ANIM_RANGE;
        other = partner(pairs, pair_count, anchor);
        if (other >= working->node_count || other >= model_node_count) return SF2_ANIM_RANGE;
    }
    if (facing == -1) {
        size_t count = (size_t)working->node_count * working->frame_count;
        for (size_t i = 0; i < count; ++i) {
            /* The bits, as memcpy would move them: a union is copied in registers, while the 3DS build
             * (-mno-unaligned-access) calls the library memcpy for every 4 bytes. */
            union { float f; uint32_t u; } bits = {working->points[i].x};
            bits.u ^= 0x80000000u;
            working->points[i].x = bits.f;
        }
    }
    if (anchor == UINT32_MAX) return SF2_ANIM_OK;
    uint32_t a = facing == -1 ? other : anchor;
    uint32_t b = facing == -1 ? anchor : other;
    const Sf2Vec3 *first = working->points + (size_t)working->node_count * 2;
    state->mirrored = (uint32_t)((nodes[b].position.x <= nodes[a].position.x) !=
                                 (first[b].x <= first[a].x));
    if (state->mirrored) {
        uint32_t pivot = partner(pairs, pair_count, state->pivot_node);
        if (pivot != UINT32_MAX) state->pivot_node = pivot;
        for (uint32_t frame = 2; frame < working->frame_count; ++frame) {
            Sf2Vec3 *points = working->points + (size_t)frame * working->node_count;
            for (uint32_t i = 0; i < pair_count; ++i) {
                a = pairs[i].first;
                b = pairs[i].second;
                if (a >= working->node_count || b >= working->node_count) continue;
                Sf2Vec3 temporary = points[a];
                points[a] = points[b];
                points[b] = temporary;
            }
        }
    }
    return SF2_ANIM_OK;
}
