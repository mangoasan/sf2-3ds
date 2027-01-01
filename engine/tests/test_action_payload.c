#include "sf2/action_payload.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void)
{
    uint32_t type = 123;
    assert(sf2_action_type_for_tag("Sound!",5,&type) == SF2_ANIM_OK && type == 2);
    type = 123;
    assert(sf2_action_type_for_tag("Sound!",6,&type) == SF2_ANIM_UNSUPPORTED && type == 123);
    assert(sf2_action_type_for_tag("sound",5,&type) == SF2_ANIM_UNSUPPORTED && type == 123);
    assert(sf2_action_type_for_tag("Sound\0x",7,&type) == SF2_ANIM_UNSUPPORTED && type == 123);
    assert(sf2_action_type_for_tag(NULL,0,&type) == SF2_ANIM_ARGUMENT);
    Sf2ActionBase base = {1,0,7};
    Sf2ActionAddBullets out, saved;
    memset(&out,0xa5,sizeof(out)); saved=out;
    assert(sf2_action_add_bullets_init(&out,&base,2,UINT32_MAX,0) == SF2_ANIM_UNSUPPORTED);
    assert(memcmp(&out,&saved,sizeof(out)) == 0);
    assert(sf2_action_add_bullets_init(&out,&base,1,UINT32_MAX,0) == SF2_ANIM_OK);
    assert(out.value == UINT32_MAX && out.bullet_type == 1 && out.base.value == 7);
    assert(sf2_action_add_bullets_init(&out,&base,0,UINT32_MAX,1) == SF2_ANIM_OK && out.value == 0);
    puts("Action classification and payload atomic errors: PASS");
    return 0;
}
