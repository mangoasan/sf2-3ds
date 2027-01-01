#ifndef SF2_MODEL_ASSETS_H
#define SF2_MODEL_ASSETS_H

#include "sf2/item_resolve.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Asset order from 4a6d8310: nonempty Model fields in Skeleton, Weapon, Armor,
 * Helm slots, then every extra item in source order (even empty Model names).
 * Ranged/Magic/Raid slots are not automatically appended by this function.
 * Indices address already resolved immutable item views; full ModelInfo,
 * modified attributes, scene loading and ownership are caller dependencies.
 * Duplicate references retained; no writes on invalid indices/capacity. */
Sf2AnimResult sf2_model_assets_plan(const Sf2ResolvedItem *items, uint32_t count,
    const Sf2ItemEquipment *equipment, const uint32_t *extra, uint32_t extra_count,
    uint32_t *indices, size_t capacity, size_t *output_count);

/* Original default path 4a6d80e4: assets/models/ + exact Model bytes + .xml.
 * length excludes terminating NUL. Atomic failure; buffers must not overlap.
 * Empty name intentionally produces assets/models/.xml for the extra path. */
Sf2AnimResult sf2_model_asset_path(Sf2ItemText model, char *output, size_t capacity,
                                 size_t *length);

#ifdef __cplusplus
}
#endif
#endif
