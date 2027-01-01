#include "sf2/perk_modifier.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdalign.h>
#define T(s) ((Sf2ItemText){s,sizeof(s)-1})
static alignas(max_align_t) char store[3][65536],scratch[262144],numeric[65536];
static char first[8192],second[8192];static unsigned used;
static Sf2PerkStringProgram program(const char *text) {
    assert(used<3);Sf2PerkStringProgram p={0};Sf2PerkStringWorkspace w={store[used++],65536,1024,16};
    assert(!sf2_perk_string_compile(&p,(Sf2ItemText){text,strlen(text)},&w));return p;
}
static Sf2AnimResult resolve(void *opaque,uint32_t owner,const Sf2PerkStringQuery *q,char *out,size_t cap,size_t *length) {
    Sf2PerkModRuntime *r=opaque;
    Sf2PerkActorNumbers numbers[2]={{.enemy=1,.parent=UINT32_MAX},{.enemy=0,.parent=UINT32_MAX}};
    Sf2PerkActorQueries actors[2]={0};
    for (unsigned i=0;i<2;++i) { actors[i].variables=r->variables[i].values;actors[i].variable_count=(uint32_t)r->variables[i].count; }
    Sf2PerkQueries ctx={.numbers={.actors=numbers,.actor_count=2,.me=owner},.actors=actors,.actor_count=2};
    return sf2_perk_queries_resolve(&ctx,q,out,cap,length);
}
int main(void) {
    Sf2PerkParameter input[]={{T("IntervalName"),T("Alpha")},{T("IntervalType"),T("Unknown")},{T("IntervalType"),T("Attack")}};
    Sf2PerkModRequest req={.tag=T("DisableInterval"),.attributes=input,.count=3};
    Sf2PerkModData disable={.owner=1,.perk_identity=9};
    assert(!sf2_perk_mod_payload(&disable.payload,&req,NULL,0,NULL,0));
    assert(disable.payload.kind==6 && !disable.payload.retained && !disable.payload.attribute_count);
    assert(disable.payload.interval_name.data==input[0].value.data && disable.payload.interval_type.length==7);
    Sf2PerkModPayload saved=disable.payload;input[0].value=(Sf2ItemText){NULL,1};
    assert(sf2_perk_mod_payload(&disable.payload,&req,NULL,0,NULL,0)==SF2_ANIM_ARGUMENT && !memcmp(&saved,&disable.payload,sizeof saved));
    req.attributes=NULL;req.count=0;assert(!sf2_perk_mod_payload(&disable.payload,&req,NULL,0,NULL,0));
    assert(!disable.payload.interval_name.length && !disable.payload.interval_type.length);
    Sf2PerkConditionInterval a={T("Alpha"),4},b={T("Beta"),5},z={T("Other"),0};
    const Sf2PerkConditionInterval *refs[4]={&a,&b,&a,NULL};Sf2PerkLiveIntervals live={refs,3,4};
    assert(!sf2_perk_disable_interval(&live,T("Beta"),T("Attack")) && !live.count);
    assert(refs[0]==&a && refs[1]==&a && refs[2]==&a); /* stale-tail revisit erases Beta too */
    refs[0]=&a;refs[1]=&a;refs[2]=&b;live.count=3;
    assert(!sf2_perk_disable_interval(&live,T("Alpha"),T("")) && live.count==2);
    assert(refs[0]==&a && refs[1]==&b && refs[2]==&b); /* skipped shifted Alpha remains */
    refs[0]=&a;refs[1]=&z;live.count=2;
    assert(!sf2_perk_disable_interval(&live,T("Alpha"),T("Unknown")) && live.count==1 && refs[0]==&a);
    assert(!sf2_perk_disable_interval(NULL,T(""),T("")));
    assert(sf2_perk_disable_interval(NULL,T("Alpha"),T(""))==SF2_ANIM_UNSUPPORTED);
    live.count=5;assert(sf2_perk_disable_interval(&live,T("Alpha"),T(""))==SF2_ANIM_RANGE);
    refs[0]=&a;refs[1]=&b;refs[2]=NULL;live.count=3;
    assert(sf2_perk_disable_interval(&live,T(""),T("Attack"))==SF2_ANIM_ARGUMENT && live.count==2 && refs[0]==&b); /* earlier erase survives */
    Sf2PerkModActor actors[2]={{.enemy=1},{.enemy=0}};
    Sf2PerkNamedNumber va[1]={{T("A"),0x40000000}},vb[1]={{T("A"),0x42c80000}};
    Sf2PerkModVariables variables[2]={{va,1,1},{vb,1,1}};
    Sf2PerkConditionRuntime expr={.resolve=resolve,.workspace={scratch,sizeof scratch,1024,16},.first_output=first,.second_output=second,
        .output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkModParent parent={9,0};Sf2PerkModFight fight={.parents=&parent,.parent_count=1};
    Sf2PerkModRuntime runtime={.expressions=&expr,.actors=actors,.actor_count=2,.fight=&fight,.variables=variables};expr.resolve_context=&runtime;
    disable.payload=saved;disable.payload.frames=T("?Variable[A]+1");disable.frames=program("?Variable[A]+1");
    disable.payload.player=1;disable.payload.interval_type=T("Attack");
    Sf2PerkModData assign={.owner=0,.perk_identity=9,.payload={.kind=18,.player=1,.name=T("A"),.attribute_count=3}};
    /* Disabled bounds have independent programs in the parser tests. This
     * safety test never evaluates them; its Value is a real compiled tree. */
    Sf2PerkModAttribute attrs[3]={{.name=T("Value"),.expression=program("7")}};assign.attributes=attrs;
    Sf2PerkModRecord records[3],*active_refs[4];Sf2PerkModState active={active_refs,0,4};
    const Sf2PerkConditionInterval *other_refs[2]={&b,NULL};
    Sf2PerkLiveIntervals vectors[2]={{refs,3,4},{other_refs,1,2}};runtime.intervals=vectors;
    refs[0]=&a;refs[1]=&b;refs[2]=&a;
    Sf2PerkModData *batch[]={&assign,&disable};
    assert(!sf2_perk_mod_batch(&active,records,batch,2,0,1,&runtime));
    assert(records[1].frames==3 && va[0].bits==0x40e00000 && !active.count && !vectors[0].count && vectors[1].count==1);
    /* The provided parent table applies at Fight=NULL, and every base Frames
     * runs before Value changes the variable. A late missing playback keeps
     * previous Actions and query effects. */
    runtime.intervals=NULL;va[0].bits=0;
    assert(sf2_perk_mod_batch(&active,records,batch,2,0,1,&runtime)==SF2_ANIM_UNSUPPORTED && va[0].bits==0x40e00000);
    disable.payload.player=0;assert(sf2_perk_mod_batch(&active,records,batch+1,1,0,1,&runtime)==SF2_ANIM_RANGE);
    disable.payload.interval_type=T("");disable.payload.interval_name=T("");
    assert(!sf2_perk_mod_batch(&active,records,batch+1,1,0,1,&runtime)); /* null target no-op after real Frames */
    /* Explicit indexed removal reevaluates Frames but does not undo erasure.
     * Parsed retained byte stays zero, even with Fight-present setup. */
    disable.payload.player=1;runtime.intervals=vectors;records[0]=(Sf2PerkModRecord){&disable,1,0,0,0,99};active_refs[0]=&records[0];active.count=1;
    assert(!sf2_perk_mod_sweep(&active,&runtime) && !active.count && records[0].frames==8 && !vectors[0].count);
    Sf2PerkConditionActor ca[2]={{.intervals=&a,.interval_count=1},{0}};expr.actors=ca;expr.actor_count=2;expr.live_intervals=vectors;
    Sf2PerkPredicateActor pa[2]={{1,0,0},{0,0,0}};
    Sf2PerkConditionData condition_data={0};
    Sf2PerkPredicate predicate={.kind=SF2_PERK_CONDITION_INTERVAL,.player=1,.name=T("Alpha"),.value=4,.condition=&condition_data};
    Sf2PerkPredicateContext context={.actors=pa,.actor_count=2,.me=0,.conditions=&expr};uint32_t result=99;
    assert(!sf2_perk_trigger_conditions(&predicate,1,&context,&result) && !result);
    expr.live_intervals=NULL;assert(!sf2_perk_trigger_conditions(&predicate,1,&context,&result) && result==1);
    puts("PASS DisableInterval safety: exact atomic parser, old-end erase, live Conditions, shared owner/Frames, nonretention, null no-op and preserved earlier effects");
}
