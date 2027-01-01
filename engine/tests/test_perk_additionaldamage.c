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
    Sf2PerkParameter input[]={{T("Value"),T("nan(123456789abcde)")},{T("Value"),T("999")}};
    Sf2PerkModRequest req={.tag=T("ChangeAdditionalDamageValue"),.player=T("Enemy"),.name=T("Damage"),.namespace_name=T("NS"),
        .frames=T("?Variable[A]+1"),.attributes=input,.count=2,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkModData damage={.owner=1,.perk_id=77,.perk_identity=9};
    assert(!sf2_perk_mod_payload(&damage.payload,&req,NULL,0,NULL,0));
    assert(damage.payload.kind==22 && damage.payload.retained==1 && !damage.payload.attribute_count && damage.payload.additional_damage_bits==0x7fd1a2b3);
    Sf2PerkModPayload saved=damage.payload;req.numeric_size=5;
    assert(sf2_perk_mod_payload(&damage.payload,&req,NULL,0,NULL,0)==SF2_ANIM_RANGE && !memcmp(&saved,&damage.payload,sizeof saved));
    req.numeric_scratch=NULL;req.numeric_size=0;
    assert(sf2_perk_mod_payload(&damage.payload,&req,NULL,0,NULL,0)==SF2_ANIM_ARGUMENT && !memcmp(&saved,&damage.payload,sizeof saved));
    input[0].value=(Sf2ItemText){NULL,1};
    assert(sf2_perk_mod_payload(&damage.payload,&req,NULL,0,NULL,0)==SF2_ANIM_ARGUMENT && !memcmp(&saved,&damage.payload,sizeof saved));
    input[0].value=T("");
    assert(!sf2_perk_mod_payload(&damage.payload,&req,NULL,0,NULL,0) && !damage.payload.additional_damage_bits);
    req.attributes=NULL;req.count=0;
    assert(!sf2_perk_mod_payload(&damage.payload,&req,NULL,0,NULL,0) && !damage.payload.additional_damage_bits);
    input[0]=(Sf2PerkParameter){T("value"),T("7")};req.attributes=input;req.count=1;
    assert(!sf2_perk_mod_payload(&damage.payload,&req,NULL,0,NULL,0) && !damage.payload.additional_damage_bits);
    damage.payload=saved;damage.frames=program("?Variable[A]+1");
    Sf2PerkModData other=damage;other.payload.player=1;other.frames=program("?Variable[A]+2");
    other.payload.additional_damage_bits=0x80000000;
    Sf2PerkModData assign={.owner=0,.perk_identity=9,.payload={.kind=18,.player=1,.name=T("A"),.attribute_count=3}};
    Sf2PerkModAttribute attrs[]={{T("Value"),program("7")},{T("MinValue"),program("")},{T("MaxValue"),program("")}};assign.attributes=attrs;
    Sf2PerkNamedNumber va[2]={{T("A"),0x40000000}},vb[2]={{T("A"),0x42c80000}};
    Sf2PerkModVariables variables[2]={{va,1,2},{vb,1,2}};
    uint32_t stats[2][2]={{10},{20}};
    Sf2PerkModActor actors[2]={{.enemy=1,.is_player=165,.damage_perks=stats[0],.damage_count=1,.damage_capacity=2},
        {.enemy=0,.is_player=0,.damage_perks=stats[1],.damage_count=1,.damage_capacity=2}};
    uint32_t models[2]={11,22};
    Sf2PerkConditionRuntime expr={.resolve=resolve,.workspace={scratch,sizeof scratch,1024,16},.first_output=first,.second_output=second,
        .output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkModParent parent={9,0};Sf2PerkModFight fight={.parents=&parent,.parent_count=1};
    Sf2PerkModRecord *nsrefs[8];Sf2PerkModNamespace entry={.values={nsrefs,0,8}};Sf2PerkModNamespaces namespaces={&entry,0,1};
    Sf2PerkModRuntime runtime={.expressions=&expr,.actors=actors,.actor_count=2,.fight=&fight,.variables=variables,
        .namespaces=&namespaces,.additional_damage_values=models};expr.resolve_context=&runtime;
    Sf2PerkModRecord records[3],*refs[4];Sf2PerkModState active={refs,0,4};Sf2PerkModData *batch[]={&assign,&damage,&other};
    assert(!sf2_perk_mod_batch(&active,records,batch,3,0,1,&runtime));
    assert(records[1].frames==3 && records[2].frames==4 && va[0].bits==0x40e00000); /* Frames before bodies; current parent owner at Fight=NULL */
    assert(models[1]==saved.additional_damage_bits && models[0]==0x80000000 && active.count==2);
    assert(actors[0].damage_count==1 && actors[1].damage_count==2 && stats[1][1]==77); /* source, unique statistical ID */
    assert(namespaces.count==1 && entry.values.count==2 && nsrefs[0]==&records[1] && nsrefs[1]==&records[2]);
    records[1].expired=1;
    assert(!sf2_perk_mod_sweep(&active,&runtime) && active.count==1 && records[1].frames==8);
    assert(models[1]==0 && models[0]==0x80000000 && entry.values.count==2 && actors[1].damage_count==2);
    records[2].elapsed_bits=0x40800000;
    assert(!sf2_perk_mod_tick(&active,&runtime) && !active.count && !models[0] && records[2].frames==9 && records[2].elapsed_bits==0x40a00000);
    assert(entry.values.count==2 && actors[1].damage_count==2); /* no-Fight Namespace references and statistics remain borrowed */
    Sf2PerkModRecord later[2];batch[0]=&damage;batch[1]=&other;other.payload.player=0;
    assert(sf2_perk_mod_batch(&active,later,batch,2,0,1,&runtime)==SF2_ANIM_RANGE);
    assert(models[1]==saved.additional_damage_bits && active.count==1); /* previous raw setter/retention survives */
    active.count=0;runtime.additional_damage_values=NULL;batch[0]=&assign;batch[1]=&damage;va[0].bits=0;
    assert(sf2_perk_mod_batch(&active,later,batch,2,0,1,&runtime)==SF2_ANIM_UNSUPPORTED && va[0].bits==0x40e00000);
    runtime.additional_damage_values=models;batch[0]=&damage;
    actors[1].damage_count=1;actors[1].damage_capacity=1;models[1]=99;
    assert(sf2_perk_mod_batch(&active,later,batch,1,0,1,&runtime)==SF2_ANIM_RANGE && models[1]==saved.additional_damage_bits && !active.count);
    parent.owner=1; /* no statistic access when current owner is not a player */
    assert(!sf2_perk_mod_batch(&active,later,batch,1,0,1,&runtime) && active.count==1 && actors[1].damage_count==1);
    later[0].expired=1;runtime.additional_damage_values=NULL;
    assert(sf2_perk_mod_sweep(&active,&runtime)==SF2_ANIM_UNSUPPORTED && active.count==1 && later[0].frames==101);
    runtime.additional_damage_values=models;later[0].target=UINT32_MAX;
    assert(sf2_perk_mod_sweep(&active,&runtime)==SF2_ANIM_RANGE && active.count==1 && later[0].frames==101);
    puts("PASS ChangeAdditionalDamageValue safety: atomic parser, live Frames, raw setter before statistics, unique source ID, retained reset/timer and preserved earlier effects");
}
