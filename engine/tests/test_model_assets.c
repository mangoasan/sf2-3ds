#include "sf2/model_assets.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void)
{
    Sf2ResolvedItem items[2]={0};items[1].fields[3]=(Sf2ItemText){"Body",4};
    Sf2ItemEquipment eq;
    for(size_t i=0;i<8;++i)eq.indices[i]=UINT32_MAX;
    eq.indices[0]=1;eq.indices[1]=0;eq.indices[4]=1;
    uint32_t extra[]={0,1,0},out[4]={99,99,99,99};size_t count=77;
    assert(sf2_model_assets_plan(items,2,&eq,extra,3,out,3,&count)==SF2_ANIM_RANGE && count==77 && out[0]==99);
    assert(sf2_model_assets_plan(items,2,&eq,extra,3,out,4,&count)==SF2_ANIM_OK && count==4);
    assert(out[0]==1 && out[1]==0 && out[2]==1 && out[3]==0);
    char path[64];memset(path,'!',sizeof(path));size_t length=77;
    assert(sf2_model_asset_path((Sf2ItemText){NULL,0},path,5,&length)==SF2_ANIM_RANGE && length==77 && path[0]=='!');
    assert(sf2_model_asset_path((Sf2ItemText){NULL,0},path,sizeof(path),&length)==SF2_ANIM_OK);
    assert(strcmp(path,"assets/models/.xml")==0 && length==18);
    assert(sf2_model_asset_path((Sf2ItemText){"x",SIZE_MAX},path,sizeof(path),&length)==SF2_ANIM_RANGE);
    puts("Model assets: source order, empty extras, duplicate references and atomic errors passed");
    return 0;
}
