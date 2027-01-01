#include "sf2/interval_dispatch.h"

static int begins(const Sf2Interval *interval, uint32_t first, uint32_t frame)
{
    int32_t start = (int32_t)first;
    if (start < interval->start) start = interval->start;
    return (uint32_t)start == frame;
}

Sf2AnimResult sf2_interval_dispatch_plan(const Sf2Interval *intervals, uint32_t count,
    uint32_t first, uint32_t frame, const uint32_t *active, uint32_t active_count,
    const uint32_t *ending, uint32_t ending_count,
    Sf2IntervalCommand *output, size_t capacity, size_t *output_count)
{
    if ((!intervals && count) || (!active && active_count) ||
        (!ending && ending_count) || !output_count) return SF2_ANIM_ARGUMENT;
    uint64_t needed = 1;
    for (uint32_t i = 0; i < active_count; ++i) {
        if (active[i] >= count) return SF2_ANIM_RANGE;
        const Sf2Interval *interval = intervals + active[i];
        needed += (uint32_t)(interval->type == SF2_INTERVAL_ATTACK);
        needed += (uint32_t)begins(interval, first, frame);
    }
    for (uint32_t i = 0; i < ending_count; ++i)
        if (ending[i] >= count) return SF2_ANIM_RANGE;
    needed += ending_count;
    if (needed > capacity) return SF2_ANIM_RANGE;
    if (!output) return SF2_ANIM_ARGUMENT;
    size_t position = 0;
    output[position++] = (Sf2IntervalCommand){SF2_INTERVAL_CLEAR_ATTACKS, UINT32_MAX};
    for (uint32_t i = 0; i < active_count; ++i) {
        uint32_t index = active[i];
        const Sf2Interval *interval = intervals + index;
        if (interval->type == SF2_INTERVAL_ATTACK)
            output[position++] = (Sf2IntervalCommand){SF2_INTERVAL_BIND_ATTACK, index};
        if (begins(interval, first, frame))
            output[position++] = (Sf2IntervalCommand){SF2_INTERVAL_NOTIFY_BEGIN, index};
    }
    for (uint32_t i = 0; i < ending_count; ++i)
        output[position++] = (Sf2IntervalCommand){SF2_INTERVAL_NOTIFY_END, ending[i]};
    *output_count = position;
    return SF2_ANIM_OK;
}
