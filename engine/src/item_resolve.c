#include "sf2/item_resolve.h"
#include <string.h>

static int valid(Sf2ItemText text) { return text.data || !text.length; }
static int equal(Sf2ItemText a, Sf2ItemText b)
{
    return a.length == b.length && (!a.length || memcmp(a.data,b.data,a.length) == 0);
}
static int named(Sf2ItemText text, const char *name, size_t length)
{
    return equal(text,(Sf2ItemText){name,length});
}
static uint32_t slot(Sf2ItemText type, Sf2ItemText subtype)
{
    if (named(type,"Skeleton",8)) return SF2_ITEM_SLOT_SKELETON;
    if (named(type,"Weapon",6)) return SF2_ITEM_SLOT_WEAPON;
    if (named(type,"Armor",5)) return SF2_ITEM_SLOT_ARMOR;
    if (named(type,"Helm",4)) return SF2_ITEM_SLOT_HELM;
    if (named(type,"Ranged",6)) return SF2_ITEM_SLOT_RANGED;
    if (named(type,"Magic",5)) return SF2_ITEM_SLOT_MAGIC;
    if (named(type,"RaidConsumable",14)) {
        if (named(subtype,"RaidCharge",10)) return SF2_ITEM_SLOT_RAID_CHARGE;
        if (named(subtype,"RaidPotion",10)) return SF2_ITEM_SLOT_RAID_POTION;
    }
    return UINT32_MAX;
}

Sf2AnimResult sf2_item_resolve(Sf2ItemResolution *out, const Sf2ItemBase *request,
    const Sf2ResolvedItem *sources, uint32_t count, const Sf2ItemEquipment *parent)
{
    if (!out || !request || (!sources && count)) return SF2_ANIM_ARGUMENT;
    for (size_t i = 0; i < 7; ++i)
        if (!valid(request->fields[i])) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0; i < count; ++i)
        for (size_t j = 0; j < 5; ++j)
            if (!valid(sources[i].fields[j])) return SF2_ANIM_ARGUMENT;
    uint32_t selected = UINT32_MAX, from_parent = 0;
    if (request->fields[SF2_ITEM_NAME].length) {
        for (uint32_t i = 0; i < count; ++i)
            if (equal(request->fields[SF2_ITEM_NAME],sources[i].fields[0])) { selected = i; break; }
    } else if (request->fields[SF2_ITEM_COPY_TYPE].length && parent) {
        uint32_t which = slot(request->fields[SF2_ITEM_COPY_TYPE],request->fields[SF2_ITEM_COPY_SUBTYPE]);
        if (which != UINT32_MAX) selected = parent->indices[which];
        from_parent = 1;
    }
    if (selected == UINT32_MAX) return SF2_ANIM_END;
    if (selected >= count) return SF2_ANIM_RANGE;
    Sf2ItemResolution result = {from_parent,selected,sources[selected]};
    if (request->fields[SF2_ITEM_TYPE].length) result.item.fields[1] = request->fields[SF2_ITEM_TYPE];
    if (request->fields[SF2_ITEM_SUBTYPE].length) result.item.fields[2] = request->fields[SF2_ITEM_SUBTYPE];
    *out = result;
    return SF2_ANIM_OK;
}
