#ifndef SF2_INTERVAL_H
#define SF2_INTERVAL_H

#include "sf2/animation.h"

/* Base fields from IntervalAnimation. Attack-specific damage and edge
 * metadata are separate and are NOT represented by this selection view. */
typedef struct {
    int32_t start, end;
    uint32_t type, id;
} Sf2Interval;

typedef enum {
    SF2_INTERVAL_NAMED = 0, SF2_INTERVAL_UNSTABLE = 1,
    SF2_INTERVAL_UNINTERRUPT = 2, SF2_INTERVAL_SELF_UNINTERRUPT = 3,
    SF2_INTERVAL_ATTACK = 4, SF2_INTERVAL_BLOCK = 5,
    SF2_INTERVAL_INVULNERABLE = 6, SF2_INTERVAL_INVISIBLE = 7
} Sf2IntervalType;

#ifdef __cplusplus
extern "C" {
#endif

/* FUN_4a46a290: inclusive active windows and one-frame ending windows.
 * Preserves source order, Move clipping and type suppression. Outputs are
 * source indices, replacing original pointers without changing selection.
 * Last is the original 8-bit Move.EndFrame; values >255 are rejected.
 * Lists must not overlap input or each other. Failure leaves lists intact. */
Sf2AnimResult sf2_intervals_select(const Sf2Interval *intervals, uint32_t count,
    uint32_t first, uint32_t last, uint32_t frame,
    const uint32_t *suppressed_types, uint32_t suppressed_count,
    uint32_t *active, size_t active_capacity, uint32_t *active_count,
    uint32_t *ending, size_t ending_capacity, uint32_t *ending_count);

#ifdef __cplusplus
}
#endif
#endif
