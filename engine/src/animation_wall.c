#include "sf2/animation_step.h"

Sf2AnimResult sf2_anim_correct_walls(Sf2AnimWorking *w, uint32_t index,
                                    uint32_t pivot, Sf2AnimWall *s)
{
    if (!w || !s || !w->points) return SF2_ANIM_ARGUMENT;
    if (!w->frame_count || !w->node_count || pivot >= w->node_count ||
        (uint64_t)w->frame_count * w->node_count > SIZE_MAX / sizeof(Sf2Vec3)) return SF2_ANIM_RANGE;
    uint64_t next = (uint64_t)index + 2;
    if (next >= w->frame_count) { s->shift = 0; return SF2_ANIM_OK; }
    float delta = s->inherit_parent ? s->parent_shift : 0.0f;
    if (!s->inherit_parent) {
        if (s->no_wall_repulsion) return SF2_ANIM_OK;
        int32_t margin0 = s->facing == -1 ? s->margin_at_d0 : s->margin_at_d4;
        int32_t margin1 = s->facing == 1 ? s->margin_at_d0 : s->margin_at_d4;
        float x = w->points[(size_t)next * w->node_count + pivot].x;
        float boundary = (float)margin0 + s->wall_at_e0;
        if (boundary <= x) {
            boundary = s->wall_at_e4 - (float)margin1;
            if (x <= boundary) { s->shift = 0; return SF2_ANIM_OK; }
        }
        delta = x - boundary;
        s->shift = delta;
        if (delta == 0.0f) return SF2_ANIM_OK;
    }
    uint64_t end = (uint64_t)index + 4;
    if (end > w->frame_count) end = w->frame_count;
    for (size_t frame = (size_t)next; frame < end; ++frame)
        for (uint32_t i = 0; i < w->node_count; ++i)
            w->points[frame * w->node_count + i].x -= delta;
    return SF2_ANIM_OK;
}
