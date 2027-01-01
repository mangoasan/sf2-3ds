#ifndef SF2_ITEM_RESOLVE_H
#define SF2_ITEM_RESOLVE_H

#include "sf2/item.h"

/* Text/hash subset of a resolved, cloned base ItemInfo (0x240 guest bytes).
 * CopyParent selectors belong only to the derived request ItemInfo. */
typedef struct {
    Sf2ItemText fields[5]; /* Name, Type, SubType, Model, platform ID */
    uint32_t name_hash, subtype_hash;
} Sf2ResolvedItem;
enum { SF2_ITEM_SLOT_SKELETON, SF2_ITEM_SLOT_WEAPON, SF2_ITEM_SLOT_ARMOR,
       SF2_ITEM_SLOT_HELM, SF2_ITEM_SLOT_RANGED, SF2_ITEM_SLOT_MAGIC,
       SF2_ITEM_SLOT_RAID_CHARGE, SF2_ITEM_SLOT_RAID_POTION, SF2_ITEM_SLOT_COUNT };
typedef struct { uint32_t indices[SF2_ITEM_SLOT_COUNT]; } Sf2ItemEquipment;
typedef struct {
    uint32_t from_parent, source_index;
    Sf2ResolvedItem item;
} Sf2ItemResolution;

#ifdef __cplusplus
extern "C" {
#endif

/* Defined text selection/overlay from 4a495e28/4a267390/4a258eac and the
 * 4a701d24/4a6d3a98 equipment-slot getters. A nonempty Name takes priority;
 * catalog lookup returns the first exact match. Otherwise CopyParentType
 * selects a slot (subtype matters only for RaidConsumable).
 * Clone the selected text/hash fields, then override nonempty Type/SubType;
 * original overlay DOES NOT recompute subtype_hash. This API returns borrowed
 * text and identity; complete cloning, attributes, registry and ownership are
 * not implemented. All indices refer to the supplied immutable source pool.
 * END means absent selection; errors and END leave output unchanged. The
 * original null dereference for a missing named item is safely rejected. */
Sf2AnimResult sf2_item_resolve(Sf2ItemResolution *out, const Sf2ItemBase *request,
    const Sf2ResolvedItem *sources, uint32_t source_count,
    const Sf2ItemEquipment *parent);

#ifdef __cplusplus
}
#endif
#endif
