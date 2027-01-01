#include "sf2/perk_modifier.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdalign.h>
#define T(s) ((Sf2ItemText){s,sizeof(s)-1})
static alignas(max_align_t) char stores[16][65536], scratch[262144], numeric[65536];
static char output[8192], second[8192];
static unsigned storage;
static Sf2PerkStringProgram program(const char *text) {
    assert(storage<16);
    Sf2PerkStringProgram p={0};Sf2PerkStringWorkspace w={stores[storage++],65536,1024,16};
    assert(sf2_perk_string_compile(&p,(Sf2ItemText){text,strlen(text)},&w)==0);return p;
}
typedef struct { unsigned frame_calls, delta_calls; uint32_t owner; int delta; } Queries;
static Sf2AnimResult query(void *opaque,uint32_t owner,const Sf2PerkStringQuery *q,char *out,size_t cap,size_t *length) {
    Queries *v=opaque;assert(owner==v->owner);
    if (q->name.length==4 && !memcmp(q->name.data,"Root",4)) return SF2_ANIM_END;
    int n;
    if (q->name.length==5 && !memcmp(q->name.data,"Frame",5)) {
        assert(!v->delta_calls);++v->frame_calls;n=snprintf(out,cap,"1");
    } else {
        assert(q->name.length==5 && !memcmp(q->name.data,"Delta",5));
        ++v->delta_calls;n=snprintf(out,cap,"%d",v->delta);
    }
    assert(n>=0 && (size_t)n<cap);*length=(size_t)n;return SF2_ANIM_OK;
}
static Sf2PerkModData data(uint32_t kind,Sf2ItemText name,Sf2ItemText ns) {
    Sf2PerkModData d={0};d.payload.kind=kind;d.payload.name=name;d.payload.namespace_name=ns;
    d.payload.player=1;d.payload.retained=kind!=4;d.owner=1;d.perk_id=77;return d;
}
int main(void) {
    uint32_t out=999;
    const char *tags[]={"ModIcon","ModAttributes","ClearMods","ModFlag","DisableInterval","AddBullets","AddMagicCharge","SetHit","SetModFrames","ApplyModEffect","ModHealthChange","Provoke","Lifesteal","ModInvisibility","SetTactic","ModVariable","SetVariable","SetCooldown","ChangeImpulse","ChangeHitEffectScale","ChangeAdditionalDamageValue"};
    for (size_t i=0;i<21;++i) { assert(sf2_perk_action_kind((Sf2ItemText){tags[i],strlen(tags[i])},&out)==0);assert(out==(i?i+2:1)); }
    out=999;assert(sf2_perk_action_kind(T("Unknown"),&out)==SF2_ANIM_END && out==999);
    assert(sf2_perk_action_kind((Sf2ItemText){NULL,1},&out)==SF2_ANIM_ARGUMENT && out==999);
    Sf2ItemText defs[]={T("DamageFactor"),T("CriticalDamage")};
    Sf2PerkParameter inputs[]={{T("CriticalDamage"),T("")},{T("DamageFactor"),T("17")},{T("DamageFactor"),T("99")},{T("Other"),T("9")}},attrs[2];
    memset(attrs,0xa5,sizeof attrs);Sf2PerkParameter before[2];memcpy(before,attrs,sizeof attrs);
    Sf2PerkModRequest request={.tag=T("ModAttributes"),.player=T("Both"),.name=T("A"),.namespace_name=T("NS"),.frames=T(""),.attributes=inputs,.count=4};
    Sf2PerkModPayload payload={.kind=999};
    assert(sf2_perk_mod_payload(&payload,&request,defs,2,attrs,1)==SF2_ANIM_RANGE && payload.kind==999 && !memcmp(before,attrs,sizeof attrs));
    assert(sf2_perk_mod_payload(&payload,&request,defs,2,attrs,2)==0 && payload.kind==3 && payload.player==0 && payload.retained==1 && payload.attribute_count==2 && attrs[0].value.data==inputs[1].value.data && !attrs[1].value.length);
    request.tag=T("UnknownAction");payload.kind=999;
    assert(sf2_perk_mod_payload(&payload,&request,defs,2,attrs,2)==SF2_ANIM_END && payload.kind==999);
    request.tag=T("ModIcon");payload.kind=999;
    assert(sf2_perk_mod_payload(&payload,&request,defs,2,attrs,2)==0 && payload.kind==1 && payload.retained==1 && payload.attribute_count==0);
    assert(sf2_perk_action_integer(T("1e+06"),numeric,sizeof numeric,&out)==0 && out==1);
    assert(sf2_perk_action_integer(T("0.75"),numeric,sizeof numeric,&out)==0 && out==0);
    assert(sf2_perk_action_integer(T("-17suffix"),numeric,sizeof numeric,&out)==0 && out==0xffffffefu);
    assert(sf2_perk_action_integer(T("(-2147483648.9)"),numeric,sizeof numeric,&out)==0 && out==0x80000000u);
    out=999;assert(sf2_perk_action_integer(T("(-1e+06)"),numeric,sizeof numeric,&out)==SF2_ANIM_FORMAT && out==999);
    assert(sf2_perk_action_integer(T(""),numeric,sizeof numeric,&out)==SF2_ANIM_FORMAT && out==999);
    Queries queries={.owner=1,.delta=17};
    Sf2PerkConditionRuntime expressions={.resolve=query,.resolve_context=&queries,
        .workspace={scratch,sizeof scratch,1024,16},.first_output=output,.second_output=second,
        .output_capacity=sizeof output,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkNamedNumber values[2][8]={0};uint32_t damage[2][4]={0};
    Sf2PerkModActor actors[2]={
        {.enemy=1,.is_player=1,.attributes=values[0],.capacity=8,.damage_perks=damage[0],.damage_capacity=4},
        {.enemy=0,.is_player=1,.attributes=values[1],.capacity=8,.damage_perks=damage[1],.damage_capacity=4}};
    Sf2PerkModRecord *active[8]={0},*refs[2][8]={0};
    Sf2PerkModState state={active,0,8};
    Sf2PerkModNamespace entries[2]={{{0},{refs[0],0,8}},{{0},{refs[1],0,8}}};
    Sf2PerkModNamespaces namespaces={entries,0,2};
    Sf2PerkModRuntime runtime={.expressions=&expressions,.actors=actors,.actor_count=2,.namespaces=&namespaces,.range_bits=0x42d80000};
    Sf2PerkModAttribute attribute={T("DamageFactor"),program("?Delta[]")};
    Sf2PerkModData a=data(3,T("A"),T("NS")),b=data(5,T("B"),T("NS"));
    a.payload.frames=b.payload.frames=T("?Frame[]");a.frames=program("?Frame[]");b.frames=program("?Frame[]");
    a.attributes=&attribute;a.payload.attribute_count=1;b.payload.player=2;
    Sf2PerkModData *batch[]={&a,&b};Sf2PerkModRecord records[2];
    assert(sf2_perk_mod_batch(&state,records,batch,2,0,1,&runtime)==0 && queries.frame_calls==2 && queries.delta_calls==1);
    assert(state.count==2 && records[1].target==1 && actors[0].count==1 && values[0][0].bits==17 && actors[1].damage_count==1 && damage[1][0]==77 && actors[0].damage_count==0 && namespaces.count==1 && entries[0].values.count==2);
    queries.delta=7;
    assert(sf2_perk_mod_attributes(&records[0],&runtime,1)==0 && values[0][0].bits==10); /* reevaluate */
    /* Clear targets local records even with Both and a missing namespace. */
    Sf2PerkModData clear=data(4,T("A"),T("Missing"));clear.payload.player=0;Sf2PerkModData *clear_batch[]={&clear};Sf2PerkModRecord clear_record;
    queries.delta_calls=0;
    assert(sf2_perk_mod_batch(&state,&clear_record,clear_batch,1,0,1,&runtime)==0 && values[0][0].bits==3 && state.count==1 && state.records[0]==&records[1]);
    assert(namespaces.count==2 && entries[1].values.count==0 && entries[0].values.count==2 && refs[0][0]==&records[0]);
    runtime.fight_present=1;records[1].expired=1;uint32_t old_frames=records[1].frames;
    assert(sf2_perk_mod_sweep(&state,&runtime)==SF2_ANIM_UNSUPPORTED && state.count==1 && records[1].frames==old_frames);
    runtime.fight_present=0;queries.delta_calls=0;
    assert(sf2_perk_mod_sweep(&state,&runtime)==0 && !state.count);
    /* Fixed end, shifted middle skipped, stale last record undone twice. */
    Sf2PerkModData literal_data=data(3,T("Literal"),T(""));
    literal_data.payload.frames=T("1");literal_data.frames=program("1");
    Sf2PerkModAttribute constant={T("DamageFactor"),program("5")};literal_data.attributes=&constant;literal_data.payload.attribute_count=1;
    Sf2PerkModRecord timed[3];
    for (size_t i=0;i<3;++i) { timed[i]=(Sf2PerkModRecord){&literal_data,0,0,0,0x3f800000,1};active[i]=&timed[i]; }
    state.count=3;values[0][0].bits=15;
    assert(sf2_perk_mod_tick(&state,&runtime)==0 && state.count==1 && active[0]==&timed[1] && values[0][0].bits==0 && timed[0].elapsed_bits==0x40000000 && timed[1].elapsed_bits==0x3f800000 && timed[2].elapsed_bits==0x40400000);
    timed[1].elapsed_bits=0x7fc12345;uint32_t old_value=values[0][0].bits;
    assert(sf2_perk_mod_tick(&state,&runtime)==0 && state.count==1 && values[0][0].bits==old_value); /* unordered doesn't expire */
    /* Earlier attribute writes and stats survive a later expression error. */
    Sf2PerkModAttribute pair[]={constant,{T("CriticalDamage"),program("")}};
    literal_data.attributes=pair;literal_data.payload.attribute_count=2;
    Sf2PerkModRecord partial={&literal_data,0,0,0,0,0};
    assert(sf2_perk_mod_attributes(&partial,&runtime,0)==SF2_ANIM_FORMAT && values[0][0].bits==old_value+5 && actors[0].damage_count==1);
    /* Capacity and alias cycles refuse unsafe storage access. */
    Sf2PerkModAspect cycle[]={ {T("DamageFactor"),T("Other"),0x461c4000},{T("Other"),T("DamageFactor"),0x461c4000} };
    runtime.aspects=cycle;runtime.aspect_count=2;literal_data.payload.attribute_count=1;old_value=values[0][0].bits;
    assert(sf2_perk_mod_attributes(&partial,&runtime,0)==SF2_ANIM_RANGE && values[0][0].bits==old_value);
    runtime.aspects=NULL;runtime.aspect_count=0;actors[0].attributes=NULL;
    assert(sf2_perk_mod_attributes(&partial,&runtime,0)==SF2_ANIM_ARGUMENT);
    actors[0].attributes=values[0];actors[0].count=0;actors[0].capacity=0;
    assert(sf2_perk_mod_attributes(&partial,&runtime,0)==SF2_ANIM_RANGE);
    out=999;Sf2PerkModAspect aspect={T("X"),T("Y"),0x7fc12345};
    assert(sf2_perk_mod_transform(&aspect,3000,19,0x42d80000,10,&out)==0 && out==0);
    puts("PASS modifier safety: ordered payload/Frames, reevaluated undo, retained namespaces, fixed-end timer, NaN, late errors and borrowed capacity");
}
