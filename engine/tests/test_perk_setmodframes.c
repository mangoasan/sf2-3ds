#include "sf2/perk_modifier.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdalign.h>
#define T(s) ((Sf2ItemText){s,sizeof(s)-1})
static alignas(max_align_t) char stores[8][65536],scratch[262144],numeric[65536];
static char first[8192],second[8192];
static unsigned storage,calls;
static Sf2PerkStringProgram program(const char *s) {
    Sf2PerkStringProgram p={0};Sf2PerkStringWorkspace w={stores[storage++],65536,1024,16};
    assert(!sf2_perk_string_compile(&p,(Sf2ItemText){s,strlen(s)},&w));return p;
}
static Sf2AnimResult query(void *ctx,uint32_t owner,const Sf2PerkStringQuery *q,char *out,size_t capacity,size_t *length) {
    (void)ctx;assert(owner==1);
    if (q->name.length==4 && !memcmp(q->name.data,"Root",4)) return SF2_ANIM_END;
    assert(q->name.length==3 && !memcmp(q->name.data,"Seq",3));
    ++calls;const char *value=calls%3==2?"ignored":calls%3==1?"11":"33";
    assert(strlen(value)<capacity);strcpy(out,value);*length=strlen(value);return SF2_ANIM_OK;
}
int main(void) {
    Sf2PerkModRequest request={.tag=T("SetModFrames"),.player=T("Both"),.name=T("A"),.namespace_name=T("NS"),.frames=T("?Seq[]")};
    Sf2PerkModData set={.owner=0,.perk_id=77,.perk_identity=99,.perk_name=T("Owner")};
    assert(!sf2_perk_mod_payload(&set.payload,&request,NULL,0,NULL,0));
    assert(set.payload.kind==10 && !set.payload.retained && !set.payload.player);
    set.frames=program("?Seq[]");set.set_frames=program("?Seq[]");
    Sf2PerkConditionRuntime expressions={.resolve=query,.workspace={scratch,sizeof scratch,1024,16},.first_output=first,.second_output=second,.output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkStartEntry cache_entries[4]={0},account_entries[]={{T("Owner"),0}};
    Sf2PerkStarts cache={cache_entries,0,4};Sf2PerkStartAccount account={account_entries,1};expressions.starts=&cache;expressions.start_account=&account;
    Sf2PerkModConsumable flags[]={{T("Owner"),165}};Sf2PerkModUse uses[4]={0};
    Sf2PerkModStartUsage usage={flags,1,1,0xffffffffu,uses,0,4};
    Sf2PerkModActor actors[2]={{.enemy=1},{.enemy=0,.is_player=165}};
    Sf2PerkModParent parent={99,1};Sf2PerkModFight fight={.parents=&parent,.parent_count=1};
    Sf2PerkModData data[3]={0};data[0].payload.name=T("A");data[1].payload.name=T("Other");data[2].payload.name=T("");
    for (unsigned i=0;i<3;++i) { data[i].payload.kind=5;data[i].payload.retained=1; }
    Sf2PerkModRecord records[4]={{&data[0],0,0,1,0x7fc12345,100},{&data[1],0,0,1,0x7f800000,100},{&data[2],0,0,1,0x80000000,100},{&data[0],0,1,0,0xff800000,100}};
    Sf2PerkModRecord *local[]={&records[0],&records[1],&records[2]},*ns[]={&records[3],&records[0]};
    Sf2PerkModState state={local,3,3};Sf2PerkModNamespace entries[]={{T("NS"),{ns,2,2}}};Sf2PerkModNamespaces namespaces={entries,1,1};
    Sf2PerkModRuntime runtime={.expressions=&expressions,.actors=actors,.actor_count=2,.namespaces=&namespaces,.fight_present=1,.fight=&fight,.start_usage=&usage};
    Sf2PerkModData *batch[]={&set};Sf2PerkModRecord temp;
    assert(!sf2_perk_mod_batch(&state,&temp,batch,1,0,0,&runtime));
    assert(calls==3 && cache.count==1 && cache_entries[0].count==0xffffffffu && usage.count==1 && uses[0].perk_id==77 && uses[0].time==0xffffffffu);
    assert(records[0].frames==33 && records[3].frames==33 && !records[0].elapsed_bits && !records[3].elapsed_bits && records[1].elapsed_bits==0x7f800000 && records[2].elapsed_bits==0x80000000 && state.count==3);
    /* Account/cache mutations survive missing usage projection and late errors. */
    runtime.start_usage=NULL;calls=0;records[0].frames=99;
    assert(sf2_perk_mod_batch(&state,&temp,batch,1,0,0,&runtime)==SF2_ANIM_UNSUPPORTED && calls==1 && cache_entries[0].count==0xfffffffeu && records[0].frames==99);
    runtime.start_usage=&usage;usage.capacity=usage.count;calls=0;
    assert(sf2_perk_mod_batch(&state,&temp,batch,1,0,0,&runtime)==SF2_ANIM_RANGE && calls==1 && cache_entries[0].count==0xfffffffdu && records[0].frames==99);
    usage.capacity=4;set.payload.namespace_name=T("Missing");calls=0;
    assert(sf2_perk_mod_batch(&state,&temp,batch,1,0,0,&runtime)==SF2_ANIM_RANGE && calls==3 && records[0].frames==33 && usage.count==2);
    /* Empty Name is exact, and nonpositive Frames still reset elapsed. */
    set.payload.namespace_name=T("");set.payload.name=T("");set.payload.frames=T("0");set.frames=program("0");set.set_frames=program("0");
    runtime.fight_present=0;records[0].elapsed_bits=0x80000000;records[2].elapsed_bits=0x7fc12345;
    assert(!sf2_perk_mod_batch(&state,&temp,batch,1,0,0,&runtime));
    assert(!records[2].frames && !records[2].elapsed_bits && records[0].frames==33 && records[0].elapsed_bits==0x80000000 && cache_entries[0].count==0xfffffffcu);
    assert(!sf2_perk_mod_tick(&state,&runtime) && state.count==2); /* Other Inf expires; no Fight setup needed. */
    /* Absent/empty embedded program executes but unsafe numeric fallback fails. */
    set.payload.frames=T("");set.set_frames=program("");uint32_t saved=records[0].frames;
    assert(sf2_perk_mod_batch(&state,&temp,batch,1,0,0,&runtime)==SF2_ANIM_FORMAT && records[0].frames==saved);
    /* A shared parent owner stays current even while Fight is unavailable. */
    set.payload.frames=T("?Seq[]");set.frames=program("?Seq[]");set.set_frames=program("?Seq[]");calls=0;
    assert(!sf2_perk_mod_batch(&state,&temp,batch,1,0,0,&runtime) && calls==3);
    puts("PASS SetModFrames safety: independent repeated programs, current owner, accounting, exact names, elapsed, timer and partial errors");
}
