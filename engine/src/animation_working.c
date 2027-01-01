#include "sf2/animation.h"
#include <string.h>

Sf2AnimResult sf2_anim_prepare_new(Sf2AnimWorking *out, const Sf2Animation *animation,
                                 uint32_t first, uint32_t last,
                                 Sf2Vec3 *storage, size_t capacity)
{
    Sf2AnimFrame frame;
    Sf2AnimCursor cursor;
    uint32_t nodes;
    uint64_t frames, points;
    if (!out) return SF2_ANIM_ARGUMENT;
    memset(out, 0, sizeof(*out));
    if (!animation || !animation->data) return SF2_ANIM_ARGUMENT;
    if (first > last || last >= animation->frame_count || last > UINT8_MAX) return SF2_ANIM_RANGE;
    if (sf2_anim_frame(animation, first, &frame) != SF2_ANIM_OK) return SF2_ANIM_RANGE;
    nodes = frame.point_count;
    frames = (uint64_t)last - first + 3;
    points = frames * nodes;
    if (frames > UINT32_MAX || points > SIZE_MAX / sizeof(Sf2Vec3)) return SF2_ANIM_RANGE;
    if (!storage && points) return SF2_ANIM_ARGUMENT;
    if (capacity < points) return SF2_ANIM_RANGE;
    sf2_anim_cursor(&cursor, animation);
    while (sf2_anim_next(&cursor, &frame) == SF2_ANIM_OK && cursor.index <= last + 1)
        if (cursor.index > first && frame.point_count != nodes) return SF2_ANIM_FORMAT;
    if (nodes) memset(storage, 0, (size_t)nodes * 2 * sizeof(Sf2Vec3));
    sf2_anim_cursor(&cursor, animation);
    while (sf2_anim_next(&cursor, &frame) == SF2_ANIM_OK && cursor.index <= last + 1) {
        if (cursor.index <= first) continue;
        size_t offset = (size_t)(cursor.index - first + 1) * nodes;
        for (uint32_t i = 0; i < nodes; ++i)
            sf2_anim_point(&frame, i, storage + offset + i);
    }
    out->points = storage;
    out->frame_count = (uint32_t)frames;
    out->node_count = nodes;
    out->source_first = first;
    out->source_last = last;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_anim_curve(const Sf2Vec3 *a, const Sf2Vec3 *b, const Sf2Vec3 *c,
                            uint32_t samples, Sf2Vec3 *out, size_t capacity)
{
    if (!a || !b || !c || !out) return SF2_ANIM_ARGUMENT;
    if (!samples || capacity < samples) return SF2_ANIM_RANGE;
    float n = (float)samples;
    float step = 1.0f / n;
    float initial = -step / n;
    float twice_step = step + step;
    float delta = -initial - initial;
    const Sf2Vec3 half_a = {a->x + (b->x - a->x) * 0.5f,
                           a->y + (b->y - a->y) * 0.5f,
                           a->z + (b->z - a->z) * 0.5f};
    const Sf2Vec3 half_b = {b->x + (c->x - b->x) * 0.5f,
                           b->y + (c->y - b->y) * 0.5f,
                           b->z + (c->z - b->z) * 0.5f};
    float weight_a = 1.0f, weight_b = 0.0f, weight_c = 0.0f;
    for (uint32_t i = 0; i < samples; ++i) {
        initial = initial + delta;
        weight_b = weight_b + ((twice_step - initial) - initial);
        weight_a = weight_a - (twice_step - initial);
        weight_c = weight_c + initial;
        out[i].x = (weight_b * b->x + weight_a * half_a.x) + weight_c * half_b.x;
        out[i].y = (weight_b * b->y + weight_a * half_a.y) + weight_c * half_b.y;
        out[i].z = (weight_b * b->z + weight_a * half_a.z) + weight_c * half_b.z;
    }
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_anim_seed_history(Sf2AnimWorking *working,
                                   const Sf2Vec3 *current, const Sf2Vec3 *previous,
                                   size_t pose_count, uint16_t mid_frames)
{
    if (!working || (!working->points && working->node_count) ||
        (!current && working->node_count) || (!previous && working->node_count))
        return SF2_ANIM_ARGUMENT;
    if (working->frame_count < 2 || pose_count < working->node_count) return SF2_ANIM_RANGE;
    /* Original converts this INTEGER half to float; (mid_frames+1)/2.0f
     * would be wrong for even MidFrames, including the common value 2. */
    float scale = (float)(((uint32_t)mid_frames + 1) >> 1);
    for (uint32_t i = 0; i < working->node_count; ++i) {
        const Sf2Vec3 delta = {(current[i].x - previous[i].x) * scale,
                              (current[i].y - previous[i].y) * scale,
                              (current[i].z - previous[i].z) * scale};
        working->points[i] = (Sf2Vec3){current[i].x - delta.x, current[i].y - delta.y,
                                     current[i].z - delta.z};
        working->points[working->node_count + i] =
            (Sf2Vec3){current[i].x + delta.x, current[i].y + delta.y, current[i].z + delta.z};
    }
    return SF2_ANIM_OK;
}
