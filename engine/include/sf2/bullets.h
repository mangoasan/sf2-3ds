#ifndef SF2_BULLETS_H
#define SF2_BULLETS_H

#include "sf2/action_payload.h"

/* Defined subset of Model +620, info+8d, +6ec..+6f4 and +684/+688.
 * Parent indices replace guest pointers. UINT32_MAX denotes a root model.
 * Float payloads stay as bits, including signed zero and NaN. */
typedef struct {
    uint32_t parent, notify_enabled, magic_fraction_bits;
    uint32_t magic_count, raid_count, magic_spends, raid_spends;
} Sf2BulletModel;
typedef struct { uint32_t kind, fraction_bits, value_08, value_0c; } Sf2BulletEvent;
typedef void (*Sf2BulletNotify)(void *context, uint32_t model_index,
                               uint32_t event, const Sf2BulletEvent *payload);
typedef void (*Sf2BulletDiagnostic)(void *context, uint32_t model_index,
                                   uint32_t magic_count);

#ifdef __cplusplus
extern "C" {
#endif

/* Model handlers 4a4970fc/4a496e1c/4a497054. Payload callbacks are synchronous
 * and borrowed. Listeners may mutate these defined fields; each subsequent
 * original read is retained, including the two raid refreshes and reload after
 * event 12. Callback-owned storage and parent graph must remain valid/alive.
 * Initial invalid indices/cycles/types are rejected before changing state.
 * This is the original counter/notification subset, not projectile creation,
 * regeneration timing or a complete ModelObject implementation. */
Sf2AnimResult sf2_bullets_apply(Sf2BulletModel *models, uint32_t model_count,
    uint32_t model_index, const Sf2ActionAddBullets *action,
    Sf2BulletNotify notify, Sf2BulletDiagnostic diagnostic, void *context);

#ifdef __cplusplus
}
#endif
#endif
