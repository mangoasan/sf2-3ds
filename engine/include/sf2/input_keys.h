#ifndef SF2_INPUT_KEYS_H
#define SF2_INPUT_KEYS_H

#include "sf2/animation.h"

/* Borrowed lists, not guest STL layouts. Tap/Hold/Release preserve duplicates.
 * Caller keeps all storage alive. Scratch must not overlap lists or outputs.
 * Lists may alias each other for the in-place mirror operation. */
typedef struct { uint32_t *values; uint32_t count; } Sf2KeyList;
typedef struct {
    Sf2KeyList tap, hold, release;
    uint32_t disjoint; /* original KeyInfo +0x3c, NOT the +0x40 gate */
} Sf2KeyInfo;
typedef struct {
    Sf2KeyInfo direct, mirrored;
    uint8_t negate;
    uint8_t reserved[3];
} Sf2ConditionKeys;
typedef struct {
    const Sf2KeyInfo *keys;
    int32_t direction; /* original ModelConditions +0x84 */
    uint8_t orientation_at_40; /* current KeyInfo +0x40 */
    uint8_t check_enabled; /* ModelConditions +0xa8 */
    uint8_t reserved[2];
} Sf2KeyContext;

#ifdef __cplusplus
extern "C" {
#endif

/* 4a44c258: only a negative direction swaps 2<->8, 3<->7, 4<->6.
 * In-place, hold then tap then release, preserving aliases/order. */
Sf2AnimResult sf2_keys_mirror(Sf2KeyInfo *keys, int32_t direction);
/* 4a44c448: tap count==1 or any tap/hold overlap -> disjoint=0. */
Sf2AnimResult sf2_keys_finalize(Sf2KeyInfo *keys);
/* 4a44c658/4a44c4fc: each required occurrence consumes one available slot.
 * Extra available keys are allowed; order within each list is irrelevant.
 * Scratch needs max(available list counts) bytes; output unchanged on error. */
Sf2AnimResult sf2_keys_match(const Sf2KeyInfo *required,
    const Sf2KeyInfo *available, uint8_t *scratch, size_t capacity,
    uint32_t *matched);
/* Complete 4a45c438 predicate. This is NOT the full Move selector or an
 * input-history producer. Disabled checking bypasses matching, then Not. */
Sf2AnimResult sf2_condition_keys_eval(const Sf2ConditionKeys *condition,
    const Sf2KeyContext *context, uint8_t *scratch, size_t capacity,
    uint32_t *matched);

#ifdef __cplusplus
}
#endif
#endif
