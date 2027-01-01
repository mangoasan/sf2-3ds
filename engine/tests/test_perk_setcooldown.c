#include "sf2/perk_modifier.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdalign.h>
#define T(s) ((Sf2ItemText){s,sizeof(s)-1})
static alignas(max_align_t) char storage[4][65536],scratch[262144],numeric[65536];
static char first[8192],second[8192];
static unsigned used;
static Sf2PerkStringProgram program(const char *text) {
    assert(used<4);Sf2PerkStringProgram p={0};Sf2PerkStringWorkspace w={storage[used++],65536,1024,16};
    assert(!sf2_perk_string_compile(&p,(Sf2ItemText){text,strlen(text)},&w));return p;
}
static Sf2AnimResult resolve(void *opaque,uint32_t owner,const Sf2PerkStringQuery *q,char *out,size_t cap,size_t *length) {
    Sf2PerkModRuntime *r=opaque;
    Sf2PerkActorNumbers numbers[2]={{.enemy=1,.parent=UINT32_MAX},{.enemy=0,.parent=UINT32_MAX}};
    Sf2PerkActorQueries actors[2]={0};
    for (unsigned i=0;i<2;++i) { actors[i].variables=r->variables[i].values;actors[i].variable_count=(uint32_t)r->variables[i].count; }
    Sf2PerkQueries context={.numbers={.actors=numbers,.actor_count=2,.me=owner},.actors=actors,.actor_count=2};
    return sf2_perk_queries_resolve(&context,q,out,cap,length);
}
int main(void) {
    Sf2PerkParameter params[]={{T("Button"),T("Punch")},{T("Button"),T("Kick")}};
    Sf2PerkModRequest request={.tag=T("SetCooldown"),.player=T("Enemy"),.frames=T("?Variable[A]+1"),.attributes=params,.count=2};
    Sf2PerkModData cooldown={.owner=1,.perk_identity=9};
    assert(!sf2_perk_mod_payload(&cooldown.payload,&request,NULL,0,NULL,0));
    assert(cooldown.payload.kind==19 && !cooldown.payload.retained && !cooldown.payload.attribute_count && !cooldown.payload.cooldown_frames);
    assert(cooldown.payload.cooldown_button.length==5 && !memcmp(cooldown.payload.cooldown_button.data,"Punch",5));
    cooldown.frames=program("?Variable[A]+1");
    Sf2PerkModData assign={.owner=0,.perk_identity=9,.payload={.kind=18,.player=1,.attribute_count=3,.name=T("A")}};
    Sf2PerkModAttribute attrs[3]={{T("Value"),program("7")},{T("MinValue"),program("")},{T("MaxValue"),program("")}};assign.attributes=attrs;
    Sf2PerkNamedNumber va[2]={{T("A"),0x40000000}},vb[2]={{T("A"),0x42c80000}};
    Sf2PerkModVariables variables[2]={{va,1,2},{vb,1,2}};
    Sf2PerkModActor actors[2]={{.enemy=1},{.enemy=0}};
    Sf2PerkCooldownActor models[2]={0};models[1].slots[0]=(Sf2PerkCooldownSlot){165,0x7fc12345,99};
    Sf2PerkCooldownIndicator view[4]={{0xc0700000,0x12345678,0x87654321}},other[4]={{0x7fc12345,55,66}};
    Sf2PerkCooldownListener listeners[]={{1,view},{1,other}};Sf2ItemText misses[2];
    Sf2PerkCooldown fields={models,2,misses,0,2,listeners,2};
    Sf2PerkConditionRuntime expressions={.resolve=resolve,.workspace={scratch,sizeof scratch,1024,16},.first_output=first,.second_output=second,
        .output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkModParent parent={9,0};Sf2PerkModFight fight={.parents=&parent,.parent_count=1};
    Sf2PerkModRuntime runtime={.expressions=&expressions,.actors=actors,.actor_count=2,.fight=&fight,.variables=variables,.cooldown=&fields};expressions.resolve_context=&runtime;
    Sf2PerkModData *batch[]={&assign,&cooldown,&cooldown};Sf2PerkModRecord records[3],*refs[3];Sf2PerkModState active={refs,0,3};
    assert(!sf2_perk_mod_batch(&active,records,batch,3,0,0,&runtime));
    assert(records[1].frames==3 && records[2].frames==3 && va[0].bits==0x40e00000); /* all base Frames precede assignment */
    assert(models[1].slots[0].active==1 && !models[1].slots[0].elapsed_bits && models[1].slots[0].frames==1); /* payload=0, not computed base=3 */
    assert(view[0].rate_bits==0x40400000 && !view[0].target_bits && !other[0].rate_bits && !other[0].target_bits);
    assert(!active.count && !sf2_perk_mod_tick(&active,&runtime)); /* no own retention/expiration/undo */
    /* Button lookup effects persist, exact bytes and empty keys included.
     * Full map still admits existing keys and all predefined names. */
    assert(!sf2_perk_cooldown_apply(&fields,UINT32_MAX,T("Punch "),2));
    assert(!sf2_perk_cooldown_apply(&fields,UINT32_MAX,T(""),2));
    assert(fields.miss_count==2 && sf2_perk_cooldown_apply(&fields,0,T("New"),2)==SF2_ANIM_RANGE);
    assert(!sf2_perk_cooldown_apply(&fields,UINT32_MAX,T("Punch "),2));
    assert(!sf2_perk_cooldown_apply(&fields,UINT32_MAX,T("Magic"),2));
    assert(!sf2_perk_cooldown_apply(&fields,UINT32_MAX,T("Up"),2));
    /* A real earlier listener effect and reset survive a later missing
     * indicator binding. Installation must not happen after the failure. */
    listeners[1].indicators=NULL;models[1].slots[0]=(Sf2PerkCooldownSlot){255,0x80000000,99};view[0].rate_bits=123;view[0].target_bits=456;
    assert(sf2_perk_cooldown_apply(&fields,1,T("Punch"),17)==SF2_ANIM_ARGUMENT);
    assert(!models[1].slots[0].active && !models[1].slots[0].elapsed_bits && models[1].slots[0].frames==99);
    assert(view[0].rate_bits==0x40400000 && !view[0].target_bits);
    assert(sf2_perk_cooldown_apply(&fields,UINT32_MAX,T("Punch"),1)==SF2_ANIM_RANGE);
    /* Missing context fails after prior action and all queue expressions. */
    runtime.cooldown=NULL;va[0].bits=0;assert(sf2_perk_mod_batch(&active,records,batch,2,0,0,&runtime)==SF2_ANIM_UNSUPPORTED);
    assert(va[0].bits==0x40e00000 && records[1].frames==1);
    uint32_t value=99;assert(!sf2_perk_cooldown_integer(T("+0x10"),&value) && !value);
    assert(!sf2_perk_cooldown_integer(T(" -0x80000001tail"),&value) && value==0x80000000);
    assert(!sf2_perk_cooldown_integer(T("999999999999999999999"),&value) && value==0x7fffffff);
    /* Payload publication remains atomic for invalid borrowed spans. */
    Sf2PerkModPayload saved=cooldown.payload;params[0].value=(Sf2ItemText){NULL,1};
    assert(sf2_perk_mod_payload(&cooldown.payload,&request,NULL,0,NULL,0)==SF2_ANIM_ARGUMENT && !memcmp(&saved,&cooldown.payload,sizeof saved));
    puts("PASS SetCooldown safety: live queue/owner, distinct integer payload, listeners, map capacity, retained effects on errors");
}
