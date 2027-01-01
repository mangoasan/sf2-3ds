#include "sf2/perk_modifier.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdalign.h>
#define T(s) ((Sf2ItemText){s,sizeof(s)-1})
static alignas(max_align_t) char store[5][65536],scratch[262144],numeric[65536];
static char first[8192],second[8192];static unsigned used;
static Sf2PerkStringProgram program(const char *text) {
    assert(used<5);Sf2PerkStringProgram p={0};Sf2PerkStringWorkspace w={store[used++],65536,1024,16};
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
    Sf2PerkParameter input[]={{T("Scale"),T("nan(123456789abcde)")},{T("Scale"),T("999")}};
    Sf2PerkModRequest req={.tag=T("ChangeHitEffectScale"),.player=T("Enemy"),.name=T("Scale"),.namespace_name=T("NS"),
        .frames=T("?Variable[A]+1"),.attributes=input,.count=2,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkModData scale={.owner=1,.perk_identity=9};
    assert(!sf2_perk_mod_payload(&scale.payload,&req,NULL,0,NULL,0));
    assert(scale.payload.kind==21 && !scale.payload.retained && !scale.payload.attribute_count && scale.payload.hit_effect_scale_bits==0x7fd1a2b3);
    Sf2PerkModPayload saved=scale.payload;req.numeric_size=5;
    assert(sf2_perk_mod_payload(&scale.payload,&req,NULL,0,NULL,0)==SF2_ANIM_RANGE && !memcmp(&saved,&scale.payload,sizeof saved));
    req.numeric_scratch=NULL;req.numeric_size=0;
    assert(sf2_perk_mod_payload(&scale.payload,&req,NULL,0,NULL,0)==SF2_ANIM_ARGUMENT && !memcmp(&saved,&scale.payload,sizeof saved));
    input[0].value=(Sf2ItemText){NULL,1};
    assert(sf2_perk_mod_payload(&scale.payload,&req,NULL,0,NULL,0)==SF2_ANIM_ARGUMENT && !memcmp(&saved,&scale.payload,sizeof saved));
    input[0].value=T("");
    assert(!sf2_perk_mod_payload(&scale.payload,&req,NULL,0,NULL,0) && !scale.payload.hit_effect_scale_bits);
    req.attributes=NULL;req.count=0;
    assert(!sf2_perk_mod_payload(&scale.payload,&req,NULL,0,NULL,0) && !scale.payload.hit_effect_scale_bits);
    input[0]=(Sf2PerkParameter){T("scale"),T("7")};req.attributes=input;req.count=1;
    assert(!sf2_perk_mod_payload(&scale.payload,&req,NULL,0,NULL,0) && !scale.payload.hit_effect_scale_bits);
    scale.payload=saved;scale.frames=program("?Variable[A]+1");
    Sf2PerkModData other=scale;other.payload.player=1;other.frames=program("?Variable[A]+2");
    other.payload.hit_effect_scale_bits=0x80000000;
    Sf2PerkModData assign={.owner=0,.perk_identity=9,.payload={.kind=18,.player=1,.name=T("A"),.attribute_count=3}};
    Sf2PerkModAttribute attrs[]={{T("Value"),program("7")},{T("MinValue"),program("")},{T("MaxValue"),program("")}};assign.attributes=attrs;
    Sf2PerkNamedNumber va[2]={{T("A"),0x40000000}},vb[2]={{T("A"),0x42c80000}};
    Sf2PerkModVariables variables[2]={{va,1,2},{vb,1,2}};
    Sf2PerkModActor actors[2]={{.enemy=1},{.enemy=0}};uint32_t models[2]={11,22};
    Sf2PerkConditionRuntime expr={.resolve=resolve,.workspace={scratch,sizeof scratch,1024,16},.first_output=first,.second_output=second,
        .output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkModParent parent={9,0};Sf2PerkModFight fight={.parents=&parent,.parent_count=1};
    Sf2PerkModRuntime runtime={.expressions=&expr,.actors=actors,.actor_count=2,.fight=&fight,.variables=variables,.hit_effect_scales=models};expr.resolve_context=&runtime;
    Sf2PerkModRecord records[3],*refs[4];Sf2PerkModState active={refs,0,4};Sf2PerkModData *batch[]={&assign,&scale,&other};
    assert(!sf2_perk_mod_batch(&active,records,batch,3,0,1,&runtime));
    assert(records[1].frames==3 && records[2].frames==4 && va[0].bits==0x40e00000); /* all Frames before assignment; live shared owner at Fight=NULL */
    assert(models[1]==scale.payload.hit_effect_scale_bits && models[0]==0x80000000);
    assert(!active.count && !sf2_perk_mod_tick(&active,&runtime) && !sf2_perk_mod_sweep(&active,&runtime));
    assert(models[1]==scale.payload.hit_effect_scale_bits); /* no own undo/retention */
    other.payload.player=0;batch[0]=&scale;batch[1]=&other;memset(models,0,sizeof models);
    assert(sf2_perk_mod_batch(&active,records,batch,2,0,1,&runtime)==SF2_ANIM_RANGE);
    assert(models[1]==scale.payload.hit_effect_scale_bits && !models[0]); /* prior setter survives */
    runtime.hit_effect_scales=NULL;batch[0]=&assign;batch[1]=&scale;va[0].bits=0;
    assert(sf2_perk_mod_batch(&active,records,batch,2,0,1,&runtime)==SF2_ANIM_UNSUPPORTED && va[0].bits==0x40e00000);
    runtime.hit_effect_scales=models;records[0]=(Sf2PerkModRecord){&scale,1,0,1,0,99};refs[0]=&records[0];active.count=1;
    assert(!sf2_perk_mod_sweep(&active,&runtime) && !active.count && records[0].frames==8);
    assert(models[1]==0x3f800000 && !models[0]); /* explicit indexed removal resets, never restores prior Scale */
    runtime.hit_effect_scales=NULL;refs[0]=&records[0];active.count=1;records[0].frames=99;
    assert(sf2_perk_mod_sweep(&active,&runtime)==SF2_ANIM_UNSUPPORTED && active.count==1 && records[0].frames==8);
    records[0].target=UINT32_MAX;runtime.hit_effect_scales=models;
    assert(sf2_perk_mod_sweep(&active,&runtime)==SF2_ANIM_RANGE && active.count==1 && records[0].frames==8);
    puts("PASS ChangeHitEffectScale safety: atomic/exact parser, independent live Frames, nonretained raw target setter/reset and preserved earlier effects");
}
