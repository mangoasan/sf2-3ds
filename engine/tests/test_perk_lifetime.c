#include "sf2/perk_lifetime.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static uint32_t seen[4], calls;
static void destroyed(void *context, uint32_t object)
{
    Sf2PerkRegistry *registry=context;
    for (uint32_t i=0;i<registry->count;++i) assert(registry->objects[i]!=object);
    seen[calls++]=object;
}
int main(void)
{
    uint32_t objects[]={1,2,3}; Sf2PerkRegistry registry={objects,3};
    Sf2PerkReference refs[]={{1,0},{2,1},{2,1},{3,0}};
    Sf2PerkReference applied[]={{2,1},{1,0}};
    Sf2PerkItemPerks item={refs,4,applied,2};
    assert(sf2_perk_item_release_applied(&item,&registry,destroyed,&registry)==SF2_ANIM_OK);
    assert(calls==1 && seen[0]==2 && item.perk_count==2 && !item.applied_count);
    assert(refs[0].object==2 && refs[1].object==3 && registry.count==2);
    assert(sf2_perk_registry_clear(&registry,destroyed,&registry)==SF2_ANIM_OK);
    assert(!registry.count && calls==3 && seen[1]==3 && seen[2]==1);
    uint32_t duplicate[]={7,7};registry=(Sf2PerkRegistry){duplicate,2};
    assert(sf2_perk_registry_clear(&registry,destroyed,&registry)==SF2_ANIM_UNSUPPORTED && registry.count==2);
    assert(sf2_perk_registry_remove(&registry,7)==SF2_ANIM_OK && registry.count==1);
    assert(sf2_perk_registry_remove(&registry,8)==SF2_ANIM_END && registry.count==1);
    assert(sf2_perk_registry_clear(&registry,NULL,NULL)==SF2_ANIM_ARGUMENT && registry.count==1);
    Sf2PerkReference bad[]={{9,1},{9,1}};item=(Sf2PerkItemPerks){NULL,0,bad,2};
    assert(sf2_perk_item_release_applied(&item,&registry,destroyed,&registry)==SF2_ANIM_UNSUPPORTED);
    assert(item.applied_count==2 && registry.count==1 && calls==3);
    Sf2PerkReference mismatch={7,0};item=(Sf2PerkItemPerks){&mismatch,1,bad,1};bad[0]=(Sf2PerkReference){7,1};
    assert(sf2_perk_item_release_applied(&item,&registry,destroyed,&registry)==SF2_ANIM_UNSUPPORTED);
    assert(item.perk_count==1 && item.applied_count==1);
    registry=(Sf2PerkRegistry){NULL,1};
    assert(sf2_perk_registry_remove(&registry,1)==SF2_ANIM_ARGUMENT);
    registry.count=0;assert(sf2_perk_registry_clear(&registry,NULL,NULL)==SF2_ANIM_OK);
    uint32_t nulls[]={0,0};registry=(Sf2PerkRegistry){nulls,2};
    assert(sf2_perk_registry_clear(&registry,NULL,NULL)==SF2_ANIM_OK && !registry.count);
    puts("PASS: Perk registry/applied ownership safety and aliases");
    return 0;
}
