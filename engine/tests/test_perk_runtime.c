#include "sf2/perk_expression.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

#define TEXT(s) {s, sizeof(s)-1}
int main(void)
{
    Sf2PerkParameter base[] = {{TEXT("B"),TEXT("old")}};
    Sf2PerkParameter map[] = {{TEXT("z"),TEXT("last")},{TEXT("B"),TEXT("")},
        {TEXT("a"),TEXT("lower")},{TEXT("A"),TEXT("upper")}};
    Sf2PerkDefinition def = {TEXT("base"),9,1,base,1};
    Sf2PerkRequest req = {TEXT("base"),0,1,map,4};
    Sf2PerkInstancePlan plan, saved;
    Sf2PerkParameter result[4], before[4];
    memset(&plan,0xa5,sizeof(plan)); saved=plan;
    memset(result,0xa5,sizeof(result)); memcpy(before,result,sizeof(result));
    assert(sf2_perk_map_instance_plan(&plan,&def,1,&req,result,3)==SF2_ANIM_RANGE);
    assert(!memcmp(&plan,&saved,sizeof(plan)) && !memcmp(result,before,sizeof(result)));
    assert(sf2_perk_map_instance_plan(&plan,&def,1,&req,result,4)==SF2_ANIM_OK);
    assert(plan.specialized && !plan.request_rating && plan.parameter_count==4);
    assert(result[0].name.data[0]=='B' && !result[0].value.length);
    assert(result[1].name.data[0]=='A' && result[2].name.data[0]=='a' && result[3].name.data[0]=='z');
    req.parameter_count=0;req.parameters=NULL;req.has_rating=0;
    assert(sf2_perk_map_instance_plan(&plan,&def,1,&req,result,4)==SF2_ANIM_OK && plan.specialized);
    Sf2ItemText value = TEXT("_missing");
    assert(sf2_perk_rating_parameter(&value,value,NULL,0)==SF2_ANIM_OK && value.length==7);
    Sf2ItemText old=value;
    assert(sf2_perk_rating_parameter(&value,(Sf2ItemText){NULL,0},NULL,0)==SF2_ANIM_UNSUPPORTED);
    assert(value.data==old.data && value.length==old.length);
    char output[64], scratch[512]; size_t length=999;
    memset(output,0xa5,sizeof(output)); char saved_output[64]; memcpy(saved_output,output,64);
    Sf2PerkParameter params[]={{TEXT("A"),TEXT("_B")},{TEXT("B"),TEXT("2")}};
    Sf2ItemText expression=TEXT("_A + _B");
    assert(sf2_perk_expand_expression(expression,params,2,output,3,&length,scratch,sizeof(scratch))==SF2_ANIM_RANGE);
    assert(length==999 && !memcmp(output,saved_output,64));
    assert(sf2_perk_expand_expression(expression,params,2,output,64,&length,scratch,sizeof(scratch))==SF2_ANIM_OK);
    assert(!strcmp(output,"2+_B") && length==4);
    expression=(Sf2ItemText)TEXT("?Root[_A].Value+\"_B has spaces\"");
    assert(sf2_perk_expand_expression(expression,params,2,output,64,&length,scratch,sizeof(scratch))==SF2_ANIM_OK);
    assert(!strcmp(output,"?Root[_B].Value+\"_Bhasspaces\""));
    expression=(Sf2ItemText)TEXT("_B+_A");
    params[1].name=params[0].name;
    assert(sf2_perk_expand_expression(expression,params,2,output,64,&length,scratch,sizeof(scratch))==SF2_ANIM_UNSUPPORTED);
    params[1].name=(Sf2ItemText)TEXT("B");
    const Sf2ItemText invalid[] = {{NULL,1},TEXT("\"unterminated"),TEXT("\\escaped"),TEXT("\xc3\xa9")};
    for (size_t i=0;i<sizeof(invalid)/sizeof(invalid[0]);++i) {
        memcpy(saved_output,output,64); size_t previous=length;
        assert(sf2_perk_expand_expression(invalid[i],params,2,output,64,&length,scratch,sizeof(scratch))!=SF2_ANIM_OK);
        assert(length==previous && !memcmp(output,saved_output,64));
    }
    expression=(Sf2ItemText){NULL,0};
    assert(sf2_perk_expand_expression(expression,NULL,0,output,1,&length,scratch,2)==SF2_ANIM_OK);
    assert(length==0 && output[0]==0);
    puts("PASS: Perk map/expression/rating boundaries, atomic errors and injected tokens");
    return 0;
}
