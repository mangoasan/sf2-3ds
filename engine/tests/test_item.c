#include "sf2/item.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void)
{
    Sf2ItemInput input = {0};
    Sf2ItemBase out, saved;
    memset(&out,0xa5,sizeof(out));saved=out;
    input.fields[SF2_ITEM_NAME]=(Sf2ItemText){NULL,1};
    assert(sf2_item_base_init(&out,&input,0,0) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&out,&saved,sizeof(out)) == 0);
    input.fields[SF2_ITEM_NAME]=(Sf2ItemText){"abc!",3};
    input.fields[SF2_ITEM_ANDROID_ID]=(Sf2ItemText){"android",7};
    input.fields[SF2_ITEM_CHINESE_ID]=(Sf2ItemText){"china",5};
    assert(sf2_item_base_init(&out,&input,5,0) == SF2_ANIM_UNSUPPORTED);
    assert(memcmp(&out,&saved,sizeof(out)) == 0);
    assert(sf2_item_base_init(&out,&input,SF2_ITEM_DEVICE_ANDROID,0) == SF2_ANIM_OK);
    assert(out.name_hash == 97u*25+98u*5+99 && out.fields[0].length == 3 && out.fields[6].length == 7);
    assert(sf2_item_base_init(&out,&input,SF2_ITEM_DEVICE_IPHONE,1) == SF2_ANIM_OK && out.fields[6].length == 5);
    assert(sf2_item_base_init(&out,&input,SF2_ITEM_DEVICE_OTHER,0) == SF2_ANIM_OK && out.fields[6].length == 0);
    puts("Item text subset: spans, platform priority and atomic rejection passed");
    return 0;
}
