#include "sf2/perk_modifier.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdalign.h>
#define T(s) ((Sf2ItemText){s,sizeof(s)-1})
static alignas(max_align_t) char stores[32][65536],scratch[262144],numeric[65536];
static char first[8192],second[8192],order[128];
static unsigned used,queries;
static Sf2PerkStringProgram program(const char *text) {
    assert(used<32);Sf2PerkStringProgram p={0};
    Sf2PerkStringWorkspace w={stores[used++],65536,1024,16};
    assert(!sf2_perk_string_compile(&p,(Sf2ItemText){text,strlen(text)},&w));return p;
}
static Sf2AnimResult resolve(void *opaque,uint32_t owner,const Sf2PerkStringQuery *q,char *out,size_t cap,size_t *length) {
    Sf2PerkModRuntime *r=opaque;
    Sf2PerkActorNumbers numbers[2]={{.enemy=1,.parent=UINT32_MAX},{.enemy=0,.parent=UINT32_MAX}};
    Sf2PerkActorQueries actors[2]={0};
    for (unsigned i=0;i<2;++i) { actors[i].variables=r->variables[i].values;actors[i].variable_count=(uint32_t)r->variables[i].count; }
    Sf2PerkQueries context={.numbers={.actors=numbers,.actor_count=2,.me=owner},.actors=actors,.actor_count=2};
    if (q->name.length==8 && !memcmp(q->name.data,"Variable",8)) {
        assert(owner==0 && q->argument_count && queries<sizeof order);
        order[queries++]=q->arguments[0].data[0];
    }
    return sf2_perk_queries_resolve(&context,q,out,cap,length);
}
int main(void) {
    Sf2PerkParameter input[]={{T("Value"),T("?Variable[A]")},{T("MinValue"),T("?Variable[L]")},
        {T("MaxValue"),T("?Variable[H]")},{T("MinValue"),T("999")}},values[3];
    Sf2PerkModRequest request={.tag=T("SetVariable"),.name=T("A"),.player=T("Enemy"),
        .frames=T("?Variable[A]"),.attributes=input,.count=4};
    Sf2PerkModData a={.owner=1,.perk_identity=9},b;
    memset(values,0xa5,sizeof values);Sf2PerkParameter saved[3];memcpy(saved,values,sizeof values);
    assert(sf2_perk_mod_payload(&a.payload,&request,NULL,0,values,2)==SF2_ANIM_RANGE);
    assert(!memcmp(saved,values,sizeof values) && !a.payload.kind);
    assert(!sf2_perk_mod_payload(&a.payload,&request,NULL,0,values,3));
    assert(a.payload.kind==18 && !a.payload.retained && a.payload.bound_flags==3 && a.payload.attribute_count==3);
    assert(values[1].value.length==12 && !memcmp(values[1].value.data,"?Variable[L]",12));
    Sf2PerkModAttribute attributes[]={{T("Value"),program("?Variable[A]")},
        {T("MinValue"),program("?Variable[L]")},{T("MaxValue"),program("?Variable[H]")}};
    a.attributes=attributes;a.frames=program("?Variable[A]");
    b=a;b.payload.player=1;b.payload.bound_flags=0;b.frames=program("?Variable[A]");
    Sf2PerkModAttribute other[]={{T("Value"),program("?Variable[A]+1")},
        {T("MinValue"),program("")},{T("MaxValue"),program("")}};b.attributes=other;
    Sf2PerkNamedNumber v0[4]={{T("A"),0x41200000},{T("L"),0x41a00000},{T("H"),0x41700000}},v1[4]={{T("A"),0}};
    Sf2PerkModVariables variables[2]={{v0,3,4},{v1,1,4}};
    Sf2PerkModActor actors[2]={{.enemy=1,.is_player=1},{.enemy=0,.is_player=1}};
    Sf2PerkConditionRuntime expressions={.resolve=resolve,.workspace={scratch,sizeof scratch,1024,16},
        .first_output=first,.second_output=second,.output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkModParent parent={9,0};Sf2PerkModFight fight={.parents=&parent,.parent_count=1};
    Sf2PerkModRuntime runtime={.expressions=&expressions,.actors=actors,.actor_count=2,.fight_present=1,.fight=&fight,.variables=variables};
    expressions.resolve_context=&runtime;
    Sf2PerkModRecord *refs[6],records[3];Sf2PerkModState state={refs,0,6};Sf2PerkModData *batch[]={&a,&b,&a};
    assert(!sf2_perk_mod_batch(&state,records,batch,3,0,1,&runtime));
    assert(!state.count && records[0].frames==10 && records[1].frames==10 && records[2].frames==10);
    assert(v0[0].bits==0x41300000 && v1[0].bits==0x41700000); /* live owner=11; reversed 20..15 clamps to 15 */
    assert(queries==10 && !memcmp(order,"AAAALHAALH",10));
    /* Nonretained SetVariable creates no timer/undo/ModExpires references. */
    unsigned before=queries;assert(!sf2_perk_mod_tick(&state,&runtime) && !sf2_perk_mod_sweep(&state,&runtime));
    assert(queries==before && v0[0].bits==0x41300000 && v1[0].bits==0x41700000);
    /* All expressions run before a full-map insertion fails; prior writes
     * remain committed. Overwriting an existing full-map key still works. */
    variables[0].capacity=variables[0].count;b.payload.name=T("New");v1[0].bits=0;before=queries;
    assert(sf2_perk_mod_batch(&state,records,batch,2,0,1,&runtime)==SF2_ANIM_RANGE);
    assert(!state.count && v1[0].bits==0x41700000 && variables[0].count==3 && queries==before+6);
    b.payload.name=T("A");batch[0]=&b;assert(!sf2_perk_mod_batch(&state,records,batch,1,0,1,&runtime));
    assert(v0[0].bits==0x41400000);
    /* Empty enabled MinValue fails after Value, before MaxValue and write;
     * disabling that same parsed empty program succeeds. */
    b.payload.bound_flags=3;before=queries;uint32_t old=v0[0].bits;
    assert(sf2_perk_mod_batch(&state,records,batch,1,0,1,&runtime)==SF2_ANIM_FORMAT);
    assert(v0[0].bits==old && queries==before+2);
    b.payload.bound_flags=0;assert(!sf2_perk_mod_batch(&state,records,batch,1,0,1,&runtime));
    /* Null target and absent maps are rejected after ordered evaluation. */
    a.payload.player=0;batch[0]=&a;before=queries;
    assert(sf2_perk_mod_batch(&state,records,batch,1,0,1,&runtime)==SF2_ANIM_RANGE && queries==before+4);
    a.payload.player=1;runtime.variables=NULL;expressions.resolve=NULL;
    attributes[0].expression=program("2");attributes[1].expression=program("3");attributes[2].expression=program("1");a.payload.frames=T("");
    assert(sf2_perk_mod_batch(&state,records,batch,1,0,1,&runtime)==SF2_ANIM_UNSUPPORTED);
    runtime.variables=variables;
    /* Presence controls flags; all three entries exist even when absent.
     * Min/Max are ignored aliases; empty MinValue is enabled. */
    request.attributes=NULL;request.count=0;
    assert(!sf2_perk_mod_payload(&a.payload,&request,NULL,0,values,3));
    assert(!a.payload.bound_flags && a.payload.attribute_count==3 && !values[0].value.length && !values[1].value.length && !values[2].value.length);
    input[0]=(Sf2PerkParameter){T("MinValue"),T("")};request.attributes=input;request.count=1;
    assert(!sf2_perk_mod_payload(&a.payload,&request,NULL,0,values,3) && a.payload.bound_flags==1);
    input[0].name=T("Min");assert(!sf2_perk_mod_payload(&a.payload,&request,NULL,0,values,3) && !a.payload.bound_flags);
    puts("PASS SetVariable safety: ordered independent bounds, live queries, nonretained assignment, capacity and partial errors");
}
