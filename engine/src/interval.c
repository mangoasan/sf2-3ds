#include "sf2/interval.h"

static uint32_t membership(const Sf2Interval *interval, uint32_t first,
                             uint32_t last, uint32_t frame,
                             const uint32_t *suppressed, uint32_t suppressed_count)
{
    for (uint32_t i = 0; i < suppressed_count; ++i)
        if (suppressed[i] == interval->type) return 0;
    uint32_t start = (uint32_t)interval->start;
    if (start < first) start = first;
    int32_t end = interval->end;
    if ((int32_t)last <= end) end = (int32_t)last;
    if ((int32_t)start <= (int32_t)frame && (int32_t)frame <= end) return 1;
    if (frame - 1u == (uint32_t)end) return 2;
    return 0;
}

Sf2AnimResult sf2_intervals_select(const Sf2Interval *intervals, uint32_t count,
    uint32_t first, uint32_t last, uint32_t frame,
    const uint32_t *suppressed, uint32_t suppressed_count,
    uint32_t *active, size_t active_capacity, uint32_t *active_count,
    uint32_t *ending, size_t ending_capacity, uint32_t *ending_count)
{
    if ((!intervals && count) || (!suppressed && suppressed_count) || !active_count || !ending_count)
        return SF2_ANIM_ARGUMENT;
    if (last > UINT8_MAX) return SF2_ANIM_RANGE;
    uint32_t active_needed = 0, ending_needed = 0;
    for (uint32_t i = 0; i < count; ++i) {
        uint32_t kind = membership(intervals + i, first, last, frame, suppressed, suppressed_count);
        active_needed += kind == 1; ending_needed += kind == 2;
    }
    if (active_capacity < active_needed || ending_capacity < ending_needed) return SF2_ANIM_RANGE;
    if ((!active && active_needed) || (!ending && ending_needed)) return SF2_ANIM_ARGUMENT;
    uint32_t a = 0, e = 0;
    for (uint32_t i = 0; i < count; ++i) {
        uint32_t kind = membership(intervals + i, first, last, frame, suppressed, suppressed_count);
        if (kind == 1) active[a++] = i;
        if (kind == 2) ending[e++] = i;
    }
    *active_count = a; *ending_count = e;
    return SF2_ANIM_OK;
}
