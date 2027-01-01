#include "sf2/perk_modifier.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdalign.h>
#define T(s) ((Sf2ItemText){s,sizeof(s)-1})
static alignas(max_align_t) char stores[12][65536],scratch[262144],numeric[65536];
static char first[8192],second[8192];
static unsigned used,queries;
static Sf2PerkStringProgram program(const char *text) {
    Sf2PerkStringProgram p={0};Sf2PerkStringWorkspace w={stores[used++],65536,1024,16};
    assert(!sf2_perk_string_compile(&p,(Sf2ItemText){text,strlen(text)},&w));return p;
}
static Sf2AnimResult resolve(void *opaque,uint32_t owner,const Sf2PerkStringQuery *q,char *out,size_t cap,size_t *length) {
    Sf2PerkModRuntime *r=opaque;
    Sf2PerkActorNumbers numbers[2]={{.enemy=1,.parent=UINT32_MAX},{.enemy=0,.parent=UINT32_MAX}};
    Sf2PerkActorQueries actors[2]={0};
    for (unsigned i=0;i<2;++i) { actors[i].variables=r->variables[i].values;actors[i].variable_count=(uint32_t)r->variables[i].count; }
    Sf2PerkQueries context={.numbers={.actors=numbers,.actor_count=2,.me=owner},.actors=actors,.actor_count=2};
    if (q->name.length==8 && !memcmp(q->name.data,"Variable",8)) ++queries;
    return sf2_perk_queries_resolve(&context,q,out,cap,length);
}
int main(void) {
    Sf2PerkParameter input[]={{T("Value"),T("?Variable[A]+1")},{T("Value"),T("999")}},value;
    Sf2PerkModRequest request={.tag=T("ModVariable"),.name=T("A"),.player=T("Enemy"),.frames=T("?Variable[A]"),.attributes=input,.count=2};
    Sf2PerkModData a={.owner=1,.perk_identity=9},b={.owner=1,.perk_identity=9};
    assert(sf2_perk_mod_payload(&a.payload,&request,NULL,0,NULL,0)==SF2_ANIM_RANGE);
    assert(!sf2_perk_mod_payload(&a.payload,&request,NULL,0,&value,1));
    assert(a.payload.kind==17 && a.payload.retained==1 && a.payload.player==2 && a.payload.attribute_count==1 && value.value.length==14);
    Sf2PerkModAttribute attr={T("Value"),program("?Variable[A]+1")};a.attributes=&attr;a.frames=program("?Variable[A]");
    b=a;b.payload.player=1;b.payload.name=T("B");b.payload.frames=T("?Variable[A]");b.frames=program("?Variable[A]");
    Sf2PerkModAttribute battr={T("Value"),program("?Variable[A]+2")};b.attributes=&battr;
    Sf2PerkNamedNumber v0[4]={{T("A"),0x41200000}},v1[4]={{T("A"),0x41f00000}};
    Sf2PerkModVariables variables[2]={{v0,1,4},{v1,1,4}};
    Sf2PerkModActor actors[2]={{.enemy=1,.is_player=1},{.enemy=0,.is_player=1}};
    Sf2PerkConditionRuntime expressions={.resolve=resolve,.workspace={scratch,sizeof scratch,1024,16},.first_output=first,.second_output=second,.output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkModParent parent={9,0};Sf2PerkModFight fight={.parents=&parent,.parent_count=1};
    Sf2PerkModRuntime runtime={.expressions=&expressions,.actors=actors,.actor_count=2,.fight_present=1,.fight=&fight,.variables=variables};expressions.resolve_context=&runtime;
    Sf2PerkModRecord *refs[12];Sf2PerkModState state={refs,0,12};Sf2PerkModRecord records[3];Sf2PerkModData *batch[]={&a,&b,&a};
    assert(!sf2_perk_mod_batch(&state,records,batch,3,0,1,&runtime));
    assert(state.count==3 && records[0].frames==10 && records[1].frames==10 && records[2].frames==10);
    assert(v1[0].bits==0x41300000 && v0[1].bits==0x41400000 && variables[0].count==2); /* assign 11, insert 12 */
    assert(queries==6); /* all three base Frames, then all three Values */
    /* Expiration reruns Frames with CURRENT shared owner, never Value/undo. */
    runtime.fight_present=0;parent.owner=1;unsigned before=queries;for (unsigned i=0;i<3;++i) records[i].expired=1;
    assert(!sf2_perk_mod_sweep(&state,&runtime) && !state.count && queries==before+3);
    assert(records[0].frames==11 && records[1].frames==11 && v1[0].bits==0x41300000 && v0[1].bits==0x41400000);
    /* Capacity failure occurs after expressions, preserving previous writes. */
    parent.owner=0;b.payload.name=T("C");variables[0].capacity=variables[0].count;
    v1[0].bits=0;before=queries;
    assert(sf2_perk_mod_batch(&state,records,batch,2,0,1,&runtime)==SF2_ANIM_RANGE);
    assert(state.count==1 && v1[0].bits==0x41300000 && variables[0].count==2 && queries==before+4);
    /* In-place overwrite succeeds at full capacity; source is separate. */
    b.payload.name=T("A");batch[0]=&b;before=queries;
    assert(!sf2_perk_mod_batch(&state,records+1,batch,1,0,1,&runtime) && v0[0].bits==0x41400000 && queries==before+2);
    /* A malformed or null target is rejected AFTER actual evaluation. */
    a.payload.player=0;batch[0]=&a;before=queries;
    assert(sf2_perk_mod_batch(&state,records+2,batch,1,0,1,&runtime)==SF2_ANIM_RANGE && queries==before+2);
    a.payload.player=1;Sf2PerkModVariables *saved=runtime.variables;runtime.variables=NULL;expressions.resolve=NULL;
    attr.expression=program("7");a.payload.frames=T("");
    assert(sf2_perk_mod_batch(&state,records+2,batch,1,0,1,&runtime)==SF2_ANIM_UNSUPPORTED);
    runtime.variables=saved;
    /* No base program for absent Frames; absent Value still has a Root and
     * safely fails numeric fallback instead of committing an invented zero. */
    request.frames=T("");request.attributes=NULL;request.count=0;request.name=T("");
    assert(!sf2_perk_mod_payload(&a.payload,&request,NULL,0,&value,1) && !value.value.length && a.payload.attribute_count==1);
    attr.expression=program("");before=(unsigned)variables[1].count;
    assert(sf2_perk_mod_batch(&state,records+2,batch,1,0,1,&runtime)==SF2_ANIM_FORMAT && variables[1].count==before);
    uint32_t out=123;
    assert(sf2_perk_action_float(T(""),numeric,sizeof numeric,&out)==SF2_ANIM_FORMAT && out==123);
    assert(sf2_perk_action_float(T("123"),numeric,3,&out)==SF2_ANIM_RANGE && out==123);
    assert(!sf2_perk_action_float(T("1e+06"),numeric,sizeof numeric,&out) && out==0x49742400);
    assert(!sf2_perk_action_float(T("1+2"),numeric,sizeof numeric,&out) && out==0x3f800000);
    puts("PASS ModVariable safety: live queries, target/owner, queue order, no Value undo, partial errors and bounded maps");
}
