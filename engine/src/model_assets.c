#include "sf2/model_assets.h"
#include <string.h>

Sf2AnimResult sf2_model_assets_plan(const Sf2ResolvedItem *items, uint32_t count,
    const Sf2ItemEquipment *equipment, const uint32_t *extra, uint32_t extra_count,
    uint32_t *indices, size_t capacity, size_t *output_count)
{
    if ((!items && count) || !equipment || (!extra && extra_count) || !output_count) return SF2_ANIM_ARGUMENT;
    uint64_t needed=extra_count;
    for (uint32_t i=0; i<4; ++i) {
        uint32_t index=equipment->indices[i];
        if (index==UINT32_MAX) continue;
        if (index>=count) return SF2_ANIM_RANGE;
        Sf2ItemText model=items[index].fields[3];
        if (!model.data && model.length) return SF2_ANIM_ARGUMENT;
        needed += (uint32_t)(model.length != 0);
    }
    for (uint32_t i=0; i<extra_count; ++i)
        if (extra[i]>=count) return SF2_ANIM_RANGE;
    if (needed>capacity) return SF2_ANIM_RANGE;
    if (needed && !indices) return SF2_ANIM_ARGUMENT;
    size_t position=0;
    for (uint32_t i=0; i<4; ++i) {
        uint32_t index=equipment->indices[i];
        if (index!=UINT32_MAX && items[index].fields[3].length) indices[position++]=index;
    }
    for (uint32_t i=0; i<extra_count; ++i) indices[position++]=extra[i];
    *output_count=position;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_model_asset_path(Sf2ItemText model, char *output, size_t capacity, size_t *length)
{
    static const char prefix[]="assets/models/", suffix[]=".xml";
    if ((!model.data && model.length) || !output || !length) return SF2_ANIM_ARGUMENT;
    if (model.length>SIZE_MAX-sizeof(prefix)-sizeof(suffix)+1) return SF2_ANIM_RANGE;
    size_t size=sizeof(prefix)-1+model.length+sizeof(suffix);
    if (size>capacity) return SF2_ANIM_RANGE;
    memcpy(output,prefix,sizeof(prefix)-1);
    if (model.length) memcpy(output+sizeof(prefix)-1,model.data,model.length);
    memcpy(output+sizeof(prefix)-1+model.length,suffix,sizeof(suffix));
    *length=size-1;
    return SF2_ANIM_OK;
}
