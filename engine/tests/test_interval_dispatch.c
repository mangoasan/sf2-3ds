#include "sf2/interval_dispatch.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void)
{
    Sf2Interval intervals[] = {{2,5,4,1},{-1,4,0,2},{2,2,5,3}};
    const uint32_t active[] = {0,1}, ending[] = {2};
    Sf2IntervalCommand output[8], sentinel[8];
    memset(sentinel,0xa5,sizeof(sentinel));memcpy(output,sentinel,sizeof(output));
    size_t count = 99;
    assert(sf2_interval_dispatch_plan(intervals,3,2,2,active,2,ending,1,output,4,&count)==SF2_ANIM_RANGE);
    assert(count==99 && !memcmp(output,sentinel,sizeof(output)));
    assert(sf2_interval_dispatch_plan(intervals,3,2,2,active,2,ending,1,output,8,&count)==SF2_ANIM_OK);
    const Sf2IntervalCommand expected[] = {{0,UINT32_MAX},{1,0},{2,0},{2,1},{3,2}};
    assert(count==5 && !memcmp(output,expected,sizeof(expected)));
    // End notifications follow every active bind/begin, regardless of index.
    uint32_t invalid[] = {3};memcpy(output,sentinel,sizeof(output));count=99;
    assert(sf2_interval_dispatch_plan(intervals,3,2,2,active,2,invalid,1,output,8,&count)==SF2_ANIM_RANGE);
    assert(count==99 && !memcmp(output,sentinel,sizeof(output)));
    assert(sf2_interval_dispatch_plan(intervals,3,2,2,NULL,1,NULL,0,output,8,&count)==SF2_ANIM_ARGUMENT);
    assert(sf2_interval_dispatch_plan(NULL,1,2,2,NULL,0,NULL,0,output,8,&count)==SF2_ANIM_ARGUMENT);
    assert(sf2_interval_dispatch_plan(NULL,0,2,2,NULL,0,NULL,0,NULL,1,&count)==SF2_ANIM_ARGUMENT);
    assert(sf2_interval_dispatch_plan(NULL,0,2,2,NULL,0,NULL,0,output,8,NULL)==SF2_ANIM_ARGUMENT);
    assert(sf2_interval_dispatch_plan(NULL,0,2,2,NULL,0,NULL,0,output,8,&count)==SF2_ANIM_OK);
    assert(count==1 && output[0].operation==0 && output[0].interval_index==UINT32_MAX);
    // Signed max: first=-2, interval.start=-1 begins at UINT32_MAX.
    uint32_t one=1;
    assert(sf2_interval_dispatch_plan(intervals,3,0xfffffffeu,UINT32_MAX,&one,1,NULL,0,output,8,&count)==SF2_ANIM_OK);
    assert(count==2 && output[1].operation==SF2_INTERVAL_NOTIFY_BEGIN && output[1].interval_index==1);
    puts("interval dispatch: atomic capacity/index checks, signed start, clear and event order passed");
    return 0;
}
