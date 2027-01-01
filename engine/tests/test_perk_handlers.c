#include "sf2/perk_handlers.h"
#include <assert.h>
#include <string.h>
#define T(s) {s,sizeof(s)-1}
static uint64_t utc(void *p) { ++*(unsigned *)p; return UINT64_C(0x123456789abcdef0); }
int main(void)
{
    Sf2PerkContext base={0};Sf2PerkHandlerActor actor={0};Sf2PerkActorNumbers number={0};
    base.queries.numbers.actors=&number;base.queries.numbers.actor_count=1;
    unsigned calls=0;unsigned char scratch[8192];
    Sf2PerkHandlers s={0};s.base=&base;s.actors=&actor;s.actor_count=1;
    s.numeric_scratch=scratch;s.numeric_scratch_size=sizeof scratch;s.utc=utc;s.utc_context=&calls;
    char out[128];size_t n=99;memset(out,0xa5,sizeof out);
    Sf2PerkStringQuery q={1,T("CoordX"),T(""),NULL,0,T("")};
    assert(sf2_perk_handlers_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_OK && !strcmp(out,"-10000"));
    Sf2ItemText args[]={T("Me"),T("Nodes"),T("Missing")};q.arguments=args;q.argument_count=3;
    actor.scene.cached_node=UINT32_MAX;
    memset(out,0xa5,sizeof out);n=99;
    assert(sf2_perk_handlers_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_RANGE);
    assert(n==99 && (unsigned char)out[0]==0xa5);
    Sf2PerkPositionNode nodes[]={{T("A"),{0x3f800000,0x40000000,0x40400000}}};
    actor.scene.nodes=nodes;actor.scene.node_count=1;args[2]=(Sf2ItemText)T("A");
    assert(sf2_perk_handlers_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_OK && !strcmp(out,"1.0000000000000000"));
    q.name=(Sf2ItemText)T("CoordZ");
    assert(sf2_perk_handlers_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_OK && !strcmp(out,"3.0000000000000000"));
    args[0]=(Sf2ItemText)T("Parent");args[1]=(Sf2ItemText)T("Pivot");
    assert(sf2_perk_handlers_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_RANGE);
    args[0]=(Sf2ItemText)T("Me");actor.child_position=1;
    assert(sf2_perk_handlers_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_RANGE);
    actor.child_position=0;
    args[1]=(Sf2ItemText)T("Unknown");
    Sf2ItemText names[2];char store[24];Sf2PerkObjectMisses misses={names,0,2,store,0,sizeof store};s.object_misses=&misses;
    n=99;memset(out,0xa5,sizeof out);
    assert(sf2_perk_handlers_resolve(&s,&q,out,1,&n)==SF2_ANIM_RANGE);
    assert(misses.count==1 && misses.used==8 && !memcmp(names[0].data,"Unknown",7));
    assert(n==99 && (unsigned char)out[0]==0xa5);
    assert(sf2_perk_handlers_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_OK && misses.count==1);
    args[1]=(Sf2ItemText)T("Other");misses.capacity=1;
    assert(sf2_perk_handlers_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_RANGE && misses.count==1);
    q.name=(Sf2ItemText)T("RandomAspect");q.argument_count=2;args[0]=(Sf2ItemText)T("0");args[1]=(Sf2ItemText)T("1");
    uint32_t seed=base.random_state;n=99;memset(out,0xa5,sizeof out);
    assert(sf2_perk_handlers_resolve(&s,&q,out,1,&n)==SF2_ANIM_RANGE && calls==1 && base.random_state!=seed);
    assert(n==99 && (unsigned char)out[0]==0xa5);
    args[0]=(Sf2ItemText)T("999999999999999999999999999999");
    assert(sf2_perk_handlers_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_RANGE && calls==1);
    uint32_t v=99;
    assert(sf2_perk_random_integer(NULL,0,1,&v)==SF2_ANIM_ARGUMENT && v==99);
    assert(sf2_perk_random_integer(&v,0,1,&v)==SF2_ANIM_ARGUMENT);
    q.name=(Sf2ItemText)T("Abs");q.value=(Sf2ItemText)T("-1/3");q.argument_count=0;
    s.numeric_scratch_size=0;
    assert(sf2_perk_handlers_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_RANGE);
    s.numeric_scratch_size=sizeof scratch;
    assert(sf2_perk_handlers_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_OK);
    double d=99;
    assert(sf2_perk_numeric_text((Sf2ItemText)T("no"),scratch,sizeof scratch,&d)==SF2_ANIM_FORMAT && d==99);
    return 0;
}
