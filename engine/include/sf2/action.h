#ifndef SF2_ACTION_H
#define SF2_ACTION_H

#include "sf2/animation.h"

/* Portable scheduling fields, not the original C++ Action allocation.
 * XML presence and enum conversion are resolved by the asset preparer. */
typedef struct { uint32_t player, kind, value; } Sf2ActionBase;
typedef struct {
    uint32_t first_frame, working_index, physics;
    uint32_t frame_changed, phase_boundary; /* playback +0x52 / +0x53 */
} Sf2ActionGate;

typedef void (*Sf2ActionNotify)(void *context, uint32_t event,
                               const uint32_t *indices, uint32_t count);
typedef void (*Sf2ActionExecute)(void *action, void *model);
typedef struct { void *action; Sf2ActionExecute execute; } Sf2ActionExecutor;

#ifdef __cplusplus
extern "C" {
#endif

void sf2_action_base_init(Sf2ActionBase *action, uint32_t player,
                         uint32_t has_frame, uint32_t frame, uint32_t event);
uint32_t sf2_action_matches_frame(const Sf2ActionBase *action, uint32_t frame);
uint32_t sf2_action_source_frame(const Sf2ActionGate *gate);

/* FUN_4a44eff8: both flags must be nonzero; consume frame_changed even for
 * an empty list/no matches. Select exact frame actions in source order,
 * then synchronously notify 4 once with a borrowed temporary index vector.
 * Named events never match here. Clear happens before the callback, allowing
 * reentry with the consumed gate. A listener may rearm it; no post-call clear.
 * Caller owns scratch and must keep rows/scratch alive through notification.
 * Buffers, gate and selected_count must not overlap. On argument/capacity
 * failure all outputs and the gate are unchanged (a safety addition).
 * This does not execute Action payloads or the actor's event-4 listener. */
Sf2AnimResult sf2_actions_dispatch(Sf2ActionGate *gate,
    const Sf2ActionBase *actions, uint32_t count,
    uint32_t *scratch, size_t capacity, uint32_t *selected_count,
    Sf2ActionNotify notify, void *context);

/* Model listener FUN_4a49446c: call Action vtable+8 in the selected order.
 * Native function/context pairs replace guest virtual pointers. The selected
 * vector and executor storage must remain alive through all calls. Callbacks
 * may change a later action's context; deleting/reallocating storage is outside
 * this API. Invalid indices/callbacks are rejected before the first call. */
Sf2AnimResult sf2_actions_execute(const Sf2ActionExecutor *actions, uint32_t count,
    const uint32_t *indices, uint32_t selected_count, void *model);

#ifdef __cplusplus
}
#endif
#endif
