#include "sf2/item_resolve.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void)
{
    Sf2ResolvedItem sources[2] = {{{{"same",4},{"Magic",5},{"old",3},{"model",5},{NULL,0}},9,17}};
    sources[1]=sources[0];sources[1].name_hash=27;
    Sf2ItemBase request = {0};request.fields[0]=(Sf2ItemText){"same",4};request.fields[2]=(Sf2ItemText){"new",3};
    Sf2ItemResolution out,saved;
    assert(sf2_item_resolve(&out,&request,sources,2,NULL) == SF2_ANIM_OK);
    assert(out.source_index == 0 && out.item.name_hash == 9 && out.item.subtype_hash == 17);
    assert(out.item.fields[2].length == 3 && out.item.fields[2].data[0] == 'n');
    saved=out;request.fields[0]=(Sf2ItemText){"absent",6};
    assert(sf2_item_resolve(&out,&request,sources,2,NULL) == SF2_ANIM_END);
    assert(memcmp(&saved,&out,sizeof(out)) == 0);
    request.fields[0]=(Sf2ItemText){NULL,0};request.fields[4]=(Sf2ItemText){"Weapon",6};
    Sf2ItemEquipment parent;
    for (size_t i=0;i<8;++i)parent.indices[i]=UINT32_MAX;
    parent.indices[SF2_ITEM_SLOT_WEAPON]=2;
    assert(sf2_item_resolve(&out,&request,sources,2,&parent) == SF2_ANIM_RANGE);
    assert(memcmp(&saved,&out,sizeof(out)) == 0);
    parent.indices[SF2_ITEM_SLOT_WEAPON]=1;
    assert(sf2_item_resolve(&out,&request,sources,2,&parent) == SF2_ANIM_OK && out.from_parent == 1 && out.source_index == 1);
    puts("Item resolution: duplicate priority, overlay hashes, missing and range rejection passed");
    return 0;
}
