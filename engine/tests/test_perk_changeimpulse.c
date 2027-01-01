#include "sf2/perk_modifier.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdalign.h>
#define T(s) ((Sf2ItemText){s,sizeof(s)-1})
static alignas(max_align_t) char store[6][65536],scratch[262144],numeric[65536];
static char first[8192],second[8192];static unsigned used;
static Sf2PerkStringProgram program(const char *text) {
    assert(used<6);Sf2PerkStringProgram p={0};Sf2PerkStringWorkspace w={store[used++],65536,1024,16};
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
    Sf2PerkParameter input[]={{T("MultiplierX"),T("-0")},{T("MultiplierY"),T("0x1.8p2")},
        {T("MultiplierZ"),T("nan(123456789abcde)")},{T("MultiplierX"),T("999")}};
    Sf2PerkModRequest req={.tag=T("ChangeImpulse"),.player=T("Enemy"),.name=T("I"),.namespace_name=T("NS"),
        .frames=T("?Variable[A]+1"),.attributes=input,.count=4,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkModData impulse={.owner=1,.perk_identity=9};
    assert(!sf2_perk_mod_payload(&impulse.payload,&req,NULL,0,NULL,0));
    assert(impulse.payload.kind==20 && !impulse.payload.retained && !impulse.payload.attribute_count);
    assert(impulse.payload.impulse_bits[0]==0x80000000 && impulse.payload.impulse_bits[1]==0x40c00000 && impulse.payload.impulse_bits[2]==0x7fd1a2b3);
    Sf2PerkModPayload saved=impulse.payload;req.numeric_size=5; /* X/Y parse first, Z then fails: no payload publication. */
    assert(sf2_perk_mod_payload(&impulse.payload,&req,NULL,0,NULL,0)==SF2_ANIM_RANGE && !memcmp(&saved,&impulse.payload,sizeof saved));
    req.numeric_scratch=NULL;req.numeric_size=0;
    assert(sf2_perk_mod_payload(&impulse.payload,&req,NULL,0,NULL,0)==SF2_ANIM_ARGUMENT && !memcmp(&saved,&impulse.payload,sizeof saved));
    req.attributes=NULL;req.count=0;assert(!sf2_perk_mod_payload(&impulse.payload,&req,NULL,0,NULL,0));
    assert(!(impulse.payload.impulse_bits[0]|impulse.payload.impulse_bits[1]|impulse.payload.impulse_bits[2]));
    input[0]=(Sf2PerkParameter){T("X"),T("7")};req.attributes=input;req.count=1;
    assert(!sf2_perk_mod_payload(&impulse.payload,&req,NULL,0,NULL,0) && !impulse.payload.impulse_bits[0]);
    impulse.payload=saved;impulse.frames=program("?Variable[A]+1");
    Sf2PerkModData other=impulse;other.payload.player=1;other.frames=program("?Variable[A]+2");
    other.payload.impulse_bits[0]=0x7fc12345;other.payload.impulse_bits[1]=0xff800000;other.payload.impulse_bits[2]=0x80000001;
    Sf2PerkModData assign={.owner=0,.perk_identity=9,.payload={.kind=18,.player=1,.name=T("A"),.attribute_count=3}};
    Sf2PerkModAttribute attrs[]={{T("Value"),program("7")},{T("MinValue"),program("")},{T("MaxValue"),program("")}};assign.attributes=attrs;
    Sf2PerkNamedNumber va[2]={{T("A"),0x40000000}},vb[2]={{T("A"),0x42c80000}};
    Sf2PerkModVariables variables[2]={{va,1,2},{vb,1,2}};
    Sf2PerkModActor actors[2]={{.enemy=1},{.enemy=0}};Sf2PerkImpulse models[2]={{{11,12,13}},{{21,22,23}}};
    Sf2PerkConditionRuntime expr={.resolve=resolve,.workspace={scratch,sizeof scratch,1024,16},.first_output=first,.second_output=second,
        .output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkModParent parent={9,0};Sf2PerkModFight fight={.parents=&parent,.parent_count=1};
    Sf2PerkModRuntime runtime={.expressions=&expr,.actors=actors,.actor_count=2,.fight=&fight,.variables=variables,.impulses=models};expr.resolve_context=&runtime;
    Sf2PerkModRecord records[3],*refs[4];Sf2PerkModState active={refs,0,4};Sf2PerkModData *batch[]={&assign,&impulse,&other};
    assert(!sf2_perk_mod_batch(&active,records,batch,3,0,1,&runtime));
    assert(records[1].frames==3 && records[2].frames==4 && va[0].bits==0x40e00000); /* owner=0 even Fight=NULL; all Frames before body */
    assert(!memcmp(models[1].bits,impulse.payload.impulse_bits,12) && !memcmp(models[0].bits,other.payload.impulse_bits,12));
    assert(!active.count && !sf2_perk_mod_tick(&active,&runtime) && !sf2_perk_mod_sweep(&active,&runtime));
    assert(!memcmp(models[1].bits,impulse.payload.impulse_bits,12)); /* no own undo or expiration */
    /* Invalid second target keeps first setter and prior assignment. */
    other.payload.player=0;batch[0]=&impulse;batch[1]=&other;memset(models,0,sizeof models);
    assert(sf2_perk_mod_batch(&active,records,batch,2,0,1,&runtime)==SF2_ANIM_RANGE);
    assert(!memcmp(models[1].bits,impulse.payload.impulse_bits,12) && !models[0].bits[0]);
    runtime.impulses=NULL;batch[0]=&assign;batch[1]=&impulse;va[0].bits=0;
    assert(sf2_perk_mod_batch(&active,records,batch,2,0,1,&runtime)==SF2_ANIM_UNSUPPORTED && va[0].bits==0x40e00000);
    uint32_t value=123;char tiny[2];
    assert(sf2_perk_xml_float(T("1.25"),tiny,sizeof tiny,&value)==SF2_ANIM_RANGE && value==123);
    assert(!sf2_perk_xml_float(T(""),NULL,0,&value) && !value);
    assert(!sf2_perk_xml_float(T("?Variable[A]"),numeric,sizeof numeric,&value) && !value); /* parse, not expression */
    assert(!sf2_perk_xml_float(T("nan"),numeric,sizeof numeric,&value) && value==0xffc00000);
    assert(!sf2_perk_xml_float(T("-nan"),numeric,sizeof numeric,&value) && value==0x7fc00000);
    assert(!sf2_perk_xml_float(T("nan(10000000000000)"),numeric,sizeof numeric,&value) && value==0x7fc00000);
    /* An explicitly supplied active record still takes the original reset
     * branch, without changing its parsed nonretained flag. */
    runtime.impulses=models;records[0]=(Sf2PerkModRecord){&impulse,1,0,1,0,99};refs[0]=&records[0];active.count=1;
    assert(!sf2_perk_mod_sweep(&active,&runtime) && !active.count && records[0].frames==8);
    assert(models[1].bits[0]==0x3f800000 && models[1].bits[1]==0x3f800000 && models[1].bits[2]==0x3f800000);
    runtime.impulses=NULL;refs[0]=&records[0];active.count=1;records[0].frames=99;
    assert(sf2_perk_mod_sweep(&active,&runtime)==SF2_ANIM_UNSUPPORTED && active.count==1 && records[0].frames==8);
    puts("PASS ChangeImpulse safety: atomic parser, first exact attributes, live owner/queue, raw setter, explicit reset and partial runtime errors");
}
