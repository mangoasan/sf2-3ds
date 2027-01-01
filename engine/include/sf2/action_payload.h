#ifndef SF2_ACTION_PAYLOAD_H
#define SF2_ACTION_PAYLOAD_H

#include "sf2/action.h"

typedef struct {
    Sf2ActionBase base;
    uint32_t bullet_type, value; /* signed int32 value stored as bits */
} Sf2ActionAddBullets;

#ifdef __cplusplus
extern "C" {
#endif

/* Classification from factory 4a4582ac and subclass constructors. This does
 * not construct arbitrary subclasses; TryOnEnd and Delete both have type 1.
 * Exact case-sensitive tag bytes; no write on an unknown tag. */
Sf2AnimResult sf2_action_type_for_tag(const char *tag, size_t length, uint32_t *type);

/* 4a45221c with parsed Type/Value and explicit environment flag 4a90ca34.
 * MagicBullet=0, RaidChargeBullet=1. Unknown types rejected before writing;
 * original logs and leaves the field uninitialized for such inputs. */
Sf2AnimResult sf2_action_add_bullets_init(Sf2ActionAddBullets *out,
    const Sf2ActionBase *base, uint32_t bullet_type, uint32_t value,
    uint32_t disabled);

#ifdef __cplusplus
}
#endif
#endif
