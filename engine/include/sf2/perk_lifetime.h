#ifndef SF2_PERK_LIFETIME_H
#define SF2_PERK_LIFETIME_H

#include "sf2/animation.h"

typedef struct { uint32_t *objects; uint32_t count; } Sf2PerkRegistry;
typedef struct { uint32_t object, specialized; } Sf2PerkReference;
typedef struct {
    Sf2PerkReference *perks;
    uint32_t perk_count;
    const Sf2PerkReference *applied;
    uint32_t applied_count;
} Sf2PerkItemPerks;
typedef void (*Sf2PerkDestroy)(void *context, uint32_t object);

#ifdef __cplusplus
extern "C" {
#endif

/* Global registry 4a90d294, independent of definition cache and Item references.
 * IDs are caller-defined stable handles, never original guest pointers.
 * Remove the first matching handle, preserving order (4a6dab78); absent is END.
 * No allocation or destruction. */
Sf2AnimResult sf2_perk_registry_remove(Sf2PerkRegistry *registry, uint32_t object);

/* Reverse global teardown (4a6dab00 -> 4a6dc038). Remove each handle before
 * invoking its typed destructor callback; dispose shared definitions and
 * private instances alike. Zero entries remain during callbacks and the
 * final registry count is cleared after the sweep, like original nulls.
 * Callback must not mutate registry/storage or reenter these lifetime APIs.
 * Full Trigger/modifier object destruction belongs to the callback. */
Sf2AnimResult sf2_perk_registry_clear(Sf2PerkRegistry *registry,
    Sf2PerkDestroy destroy, void *context);

/* Item 4a2539a0, NOT destruction of every pointer in Perks/Enchantments.
 * Applied (+0x28) entries remove their first occurrence in Perks (+0x10).
 * Only applied entries whose object has +0xdc != 0 are destroyed; unregister
 * before callback. Clear applied_count AFTER all callbacks. Enchantments and
 * descriptor storage are outside this function. Stable lists/flags required.
 * Duplicate private applied handles, conflicting flags, invalid spans or
 * missing destructor fail before mutation. Caller must keep borrowed Item
 * aliases alive only until their owning applied object is released; this API
 * introduces no reference counting or deep copying. */
Sf2AnimResult sf2_perk_item_release_applied(Sf2PerkItemPerks *item,
    Sf2PerkRegistry *registry, Sf2PerkDestroy destroy, void *context);

#ifdef __cplusplus
}
#endif
#endif
