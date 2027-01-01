#include "sf2/item.h"

static uint32_t hash(Sf2ItemText text)
{
    uint32_t value = 0;
    for (size_t i = 0; i < text.length; ++i)
        value = value * 5 + (uint8_t)text.data[i];
    return value;
}

Sf2AnimResult sf2_item_base_init(Sf2ItemBase *out, const Sf2ItemInput *input,
                               uint32_t device, uint32_t china)
{
    if (!out || !input) return SF2_ANIM_ARGUMENT;
    if (device > SF2_ITEM_DEVICE_WINMOBILE) return SF2_ANIM_UNSUPPORTED;
    for (size_t i = 0; i < SF2_ITEM_INPUT_COUNT; ++i)
        if (!input->fields[i].data && input->fields[i].length) return SF2_ANIM_ARGUMENT;
    Sf2ItemBase result;
    for (size_t i = 0; i < 6; ++i) result.fields[i] = input->fields[i];
    result.fields[6] = (Sf2ItemText){NULL,0};
    if (china) result.fields[6] = input->fields[SF2_ITEM_CHINESE_ID];
    else if (device) result.fields[6] = input->fields[SF2_ITEM_IPHONE_ID + device - 1];
    result.name_hash = hash(result.fields[0]);
    result.subtype_hash = hash(result.fields[2]);
    *out = result;
    return SF2_ANIM_OK;
}
