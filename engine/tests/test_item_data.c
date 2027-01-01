#include "sf2/item_data.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void)
{
    Sf2ItemDataInput input={0};Sf2ItemData out,saved;
    Sf2ItemAttribute source[]={{0,7},{2,UINT32_MAX}}, attributes[2],saved_attributes[2];
    memset(&out,0xa5,sizeof(out));saved=out;
    memset(attributes,0xa5,sizeof(attributes));memcpy(saved_attributes,attributes,sizeof(attributes));
    assert(sf2_item_data_init(&out,&input,0,0,source,2,3,attributes,1)==SF2_ANIM_RANGE);
    assert(memcmp(&out,&saved,sizeof(out))==0 && memcmp(attributes,saved_attributes,sizeof(attributes))==0);
    input.number_present=1u<<SF2_ITEM_IN_PRICE_DIGITS;input.numbers[0]=19;
    assert(sf2_item_data_init(&out,&input,0,0,source,2,3,attributes,2)==SF2_ANIM_UNSUPPORTED);
    assert(memcmp(&out,&saved,sizeof(out))==0);
    input.number_present=0; /* Absent digits ignore unused value. */
    assert(sf2_item_data_init(&out,&input,0,0,source,2,3,attributes,2)==SF2_ANIM_OK);
    assert(out.numbers[SF2_ITEM_OUT_SHOP_VISIBLE]==1 && !(out.numbers_defined&(1u<<SF2_ITEM_OUT_SHOP_SECONDARY)));
    assert(out.attribute_count==2 && attributes[1].value==UINT32_MAX);
    source[1].id=0;saved=out;
    assert(sf2_item_data_init(&out,&input,0,0,source,2,3,attributes,2)==SF2_ANIM_RANGE && memcmp(&out,&saved,sizeof(out))==0);
    puts("Item flat data: atomic capacity/type failures, attribute IDs and undefined fields passed");
    return 0;
}
