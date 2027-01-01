#include "sf2/interval.h"
#include <assert.h>
#include <stdio.h>

int main(void)
{
    const Sf2Interval rows[] = {{1,3,4,0}, {0,5,5,1}};
    uint32_t active[2] = {99,99}, ending[2] = {88,88}, a = 77, e = 66;
    assert(sf2_intervals_select(rows,2,0,5,2,NULL,0,active,1,&a,ending,2,&e) == SF2_ANIM_RANGE);
    assert(active[0] == 99 && ending[0] == 88 && a == 77 && e == 66);
    assert(sf2_intervals_select(rows,2,0,256,2,NULL,0,active,2,&a,ending,2,&e) == SF2_ANIM_RANGE);
    assert(sf2_intervals_select(NULL,2,0,5,2,NULL,0,active,2,&a,ending,2,&e) == SF2_ANIM_ARGUMENT);
    assert(sf2_intervals_select(rows,2,0,5,2,NULL,1,active,2,&a,ending,2,&e) == SF2_ANIM_ARGUMENT);
    assert(sf2_intervals_select(rows,2,0,5,2,NULL,0,NULL,2,&a,ending,2,&e) == SF2_ANIM_ARGUMENT);
    assert(sf2_intervals_select(NULL,0,0,5,2,NULL,0,NULL,0,&a,NULL,0,&e) == SF2_ANIM_OK);
    assert(a == 0 && e == 0);
    puts("intervals: capacities, missing buffers and empty lists passed");
    return 0;
}
