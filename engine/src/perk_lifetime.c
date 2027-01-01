#include "sf2/perk_lifetime.h"

static Sf2AnimResult registry_valid(const Sf2PerkRegistry *registry)
{
    return !registry || (!registry->objects && registry->count) ? SF2_ANIM_ARGUMENT : SF2_ANIM_OK;
}

Sf2AnimResult sf2_perk_registry_remove(Sf2PerkRegistry *registry, uint32_t object)
{
    Sf2AnimResult status = registry_valid(registry);
    if (status != SF2_ANIM_OK) return status;
    for (uint32_t i = 0; i < registry->count; ++i) {
        if (registry->objects[i] != object) continue;
        for (uint32_t j = i + 1; j < registry->count; ++j)
            registry->objects[j - 1] = registry->objects[j];
        --registry->count;
        return SF2_ANIM_OK;
    }
    return SF2_ANIM_END;
}

Sf2AnimResult sf2_perk_registry_clear(Sf2PerkRegistry *registry,
    Sf2PerkDestroy destroy, void *context)
{
    Sf2AnimResult status = registry_valid(registry);
    if (status != SF2_ANIM_OK) return status;
    for (uint32_t i = 0; i < registry->count; ++i) {
        if (registry->objects[i] && !destroy) return SF2_ANIM_ARGUMENT;
        for (uint32_t j = 0; j < i; ++j)
            if (registry->objects[i] && registry->objects[i] == registry->objects[j])
                return SF2_ANIM_UNSUPPORTED;
    }
    uint32_t cursor = registry->count;
    while (cursor) {
        uint32_t object = registry->objects[--cursor];
        if (object) {
            (void)sf2_perk_registry_remove(registry, object);
            destroy(context, object);
        }
    }
    registry->count = 0;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_perk_item_release_applied(Sf2PerkItemPerks *item,
    Sf2PerkRegistry *registry, Sf2PerkDestroy destroy, void *context)
{
    Sf2AnimResult status = registry_valid(registry);
    if (status != SF2_ANIM_OK) return status;
    if (!item || (!item->perks && item->perk_count) || (!item->applied && item->applied_count))
        return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0; i < item->applied_count; ++i) {
        Sf2PerkReference ref = item->applied[i];
        if (!ref.object || ref.specialized > 1) return SF2_ANIM_UNSUPPORTED;
        if (ref.specialized && !destroy) return SF2_ANIM_ARGUMENT;
        for (uint32_t j = 0; j < i; ++j) {
            if (ref.object != item->applied[j].object) continue;
            if (ref.specialized || ref.specialized != item->applied[j].specialized)
                return SF2_ANIM_UNSUPPORTED;
        }
        for (uint32_t j = 0; j < item->perk_count; ++j)
            if (ref.object == item->perks[j].object && ref.specialized != item->perks[j].specialized)
                return SF2_ANIM_UNSUPPORTED;
    }
    for (uint32_t i = 0; i < item->applied_count; ++i) {
        Sf2PerkReference ref = item->applied[i];
        for (uint32_t j = 0; j < item->perk_count; ++j) {
            if (item->perks[j].object != ref.object) continue;
            for (uint32_t k = j + 1; k < item->perk_count; ++k)
                item->perks[k - 1] = item->perks[k];
            --item->perk_count;
            break;
        }
        if (ref.specialized) {
            (void)sf2_perk_registry_remove(registry, ref.object);
            destroy(context, ref.object);
        }
    }
    item->applied_count = 0;
    return SF2_ANIM_OK;
}
