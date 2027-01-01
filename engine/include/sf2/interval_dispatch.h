#ifndef SF2_INTERVAL_DISPATCH_H
#define SF2_INTERVAL_DISPATCH_H

#include "sf2/interval.h"

typedef enum {
    SF2_INTERVAL_CLEAR_ATTACKS = 0, SF2_INTERVAL_BIND_ATTACK = 1,
    SF2_INTERVAL_NOTIFY_BEGIN = 2, SF2_INTERVAL_NOTIFY_END = 3
} Sf2IntervalOperation;

typedef struct { uint32_t operation, interval_index; } Sf2IntervalCommand;

#ifdef __cplusplus
extern "C" {
#endif

/* Side-effect order from FUN_4a44e40c, represented as commands. active and
 * ending must be the ordered outputs of sf2_intervals_select for this frame.
 * First command always clears attacking parts (index UINT32_MAX), followed
 * by bind/begin commands for active intervals and end commands for endings.
 * Uses the original signed max for begin notifications, preserving the
 * difference from selection's unsigned lower clipping.
 * No deduplication, listener calls or heap allocation. A caller executes
 * commands in order; listener mutation/reentrancy is not covered here.
 * Buffers must not overlap. On failure output and count remain unchanged. */
Sf2AnimResult sf2_interval_dispatch_plan(const Sf2Interval *intervals, uint32_t count,
    uint32_t first, uint32_t frame, const uint32_t *active, uint32_t active_count,
    const uint32_t *ending, uint32_t ending_count,
    Sf2IntervalCommand *output, size_t capacity, size_t *output_count);

#ifdef __cplusplus
}
#endif
#endif
