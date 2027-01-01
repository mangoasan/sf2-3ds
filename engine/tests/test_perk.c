#include "sf2/perk.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

#define TEXT(s) {s, sizeof(s)-1}
int main(void)
{
    Sf2PerkParameter base[] = {{TEXT("Chance"),TEXT(".2")},{TEXT("Frames"),TEXT("300")}};
    Sf2PerkParameter incoming[] = {{TEXT("Frames"),TEXT("")},{TEXT("Extra"),TEXT("_Unknown")}};
    Sf2PerkDefinition defs[] = {{TEXT("same"),7,1,base,2},{TEXT("same"),9,0,NULL,0}};
    Sf2PerkRequest request = {TEXT("same"),1,1,incoming,2};
    Sf2PerkInstancePlan plan, saved;
    Sf2PerkParameter parameters[3], before[3];
    memset(&plan,0xa5,sizeof(plan)); saved=plan;
    memset(parameters,0xa5,sizeof(parameters)); memcpy(before,parameters,sizeof(before));
    assert(sf2_perk_instance_plan(&plan,defs,2,&request,parameters,2)==SF2_ANIM_RANGE);
    assert(!memcmp(&plan,&saved,sizeof(plan)) && !memcmp(parameters,before,sizeof(before)));
    assert(sf2_perk_instance_plan(&plan,defs,2,&request,parameters,3)==SF2_ANIM_OK);
    assert(plan.definition_index==0 && plan.id==7 && plan.specialized==1 && plan.request_rating==0 && plan.parameter_count==3);
    assert(parameters[1].value.length==0 && parameters[2].value.length==8);
    request.name=(Sf2ItemText){"same ",5};saved=plan;
    assert(sf2_perk_instance_plan(&plan,defs,2,&request,parameters,3)==SF2_ANIM_END);
    assert(!memcmp(&plan,&saved,sizeof(plan)));
    request.name=(Sf2ItemText){"same",4};incoming[1].name=incoming[0].name;
    assert(sf2_perk_instance_plan(&plan,defs,2,&request,parameters,3)==SF2_ANIM_UNSUPPORTED);
    incoming[1].name=(Sf2ItemText){NULL,1};
    assert(sf2_perk_instance_plan(&plan,defs,2,&request,parameters,3)==SF2_ANIM_ARGUMENT);
    request.parameters=NULL;request.parameter_count=0;request.has_set=0;request.has_rating=0;
    assert(sf2_perk_instance_plan(&plan,defs+1,1,&request,NULL,0)==SF2_ANIM_OK);
    assert(!plan.specialized && !plan.parameter_count);
    request.has_set=1;
    assert(sf2_perk_instance_plan(&plan,defs+1,1,&request,NULL,0)==SF2_ANIM_OK && plan.specialized);
    request.has_rating=1;
    assert(sf2_perk_instance_plan(&plan,defs+1,1,&request,NULL,0)==SF2_ANIM_OK && plan.request_rating);
    puts("PASS: Perk instance planning boundaries/ownership spans");
    return 0;
}
