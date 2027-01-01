#include "sf2/perk_trigger.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
int main(void) {
    Sf2PerkPredicateActor actors[] = {{1,2,165},{0,3,0}};
    Sf2PerkPredicateEvent event = {3,0,0,2,1,{NULL,0}};
    Sf2ItemText names[] = {{"Icon",4},{"",0}};
    Sf2PerkPredicateContext context = {actors,2,0,&event,names,2,NULL,NULL};
    Sf2PerkPredicate p = {0}; uint32_t out=999;
    assert(sf2_perk_trigger_events(NULL,0,&context,&out)==0 && out==0);
    assert(sf2_perk_trigger_conditions(NULL,0,&context,&out)==0 && out==1);
    p.kind=SF2_PERK_CONDITION_AREA;p.player=1;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==165 && p.selected==0);
    p.invert=1;
    assert(sf2_perk_trigger_conditions(&p,1,&context,&out)==0 && out==1);
    assert(sf2_perk_predicate_result(256,1)==1);
    assert(sf2_perk_predicate_result(257,1)==0);
    assert(sf2_perk_predicate_result(165,1)==164);
    p.player=2;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==0 && p.selected==1);
    p.player=0;p.selected=999;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==0 && p.selected==999);
    p.player=1;context.me=99;out=999;
    assert(sf2_perk_predicate_run(&p,&context,&out)==SF2_ANIM_RANGE && out==999);
    context.me=0;p.kind=SF2_PERK_CONDITION_MOD;p.name=names[0];
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1);
    p.name=(Sf2ItemText){NULL,1};out=999;
    assert(sf2_perk_predicate_run(&p,&context,&out)==SF2_ANIM_ARGUMENT && out==999);
    Sf2PerkNamespaceEntry entries[8] = {0};
    Sf2PerkEventNamespace map = {entries,0,8};
    context.event_namespace=&map;
    p.kind=SF2_PERK_EVENT_FRAME;p.value=2;p.parameter=3;event.code=2;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1 && map.count==1);
    assert(entries[0].key.length==9 && !memcmp(entries[0].key.data,"StepFrame",9));
    entries[0].kind=SF2_PERK_NS_WORD;entries[0].word=0x80000000u;p.parameter=0xffffffffu;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1);
    p.parameter=3;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==0);
    p.parameter=0x80000000u;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1);
    p.kind=SF2_PERK_EVENT_ANIMATION;p.value=9;event.code=9;out=999;
    assert(sf2_perk_predicate_run(&p,&context,&out)==SF2_ANIM_ARGUMENT && out==999);
    Sf2PerkEventFilter filter = {{NULL,0},{NULL,0},0xffffffffu,0xffffffffu,0xffffffffu,0xbf800000u,0xbf800000u,1};
    p.filter=&filter;p.name=(Sf2ItemText){NULL,0};
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1 && map.count==2);
    p.name=(Sf2ItemText){"Attack",6};
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==0);
    Sf2ItemText templates[]={{"Attack",6}};
    Sf2PerkEventAnimation animation={{"UpperCut",8},templates,1};
    entries[1].kind=SF2_PERK_NS_ANIMATION;entries[1].animation=&animation;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1);
    map.capacity=map.count;p.kind=SF2_PERK_EVENT_HIT;p.value=7;event.code=7;out=999;
    assert(sf2_perk_predicate_run(&p,&context,&out)==SF2_ANIM_RANGE && out==999);
    map.capacity=8;
    assert(sf2_perk_predicate_run(&p,&context,&out)==SF2_ANIM_ARGUMENT && out==999 && map.count==3);
    assert(entries[2].key.length==7 && !memcmp(entries[2].key.data,"Defense",7));
    /* The original dereferences all five required payload pointers before
       testing filters. Safe C rejects the absent one and retains the insert. */
    entries[2].kind=SF2_PERK_NS_TEXT;entries[2].text=(Sf2ItemText){"Body",4};
    p.name=entries[2].text;
    const char *keys[]={"Critical","Shock","Block","Damage"};
    for (size_t i=0;i<4;++i) {
        entries[i+3].key=(Sf2ItemText){keys[i],strlen(keys[i])};
        entries[i+3].kind=i==3?SF2_PERK_NS_FLOAT:SF2_PERK_NS_BYTE;
        entries[i+3].word=i==3?0x40000000u:165;
    }
    map.count=7;filter.damage_min_bits=0x40000000u;filter.damage_max_bits=0x40000000u;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1);
    entries[6].word=0x7fc12345u;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1);
    filter.damage_min_bits=filter.damage_max_bits=0xbf800000u;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1);
    filter.shock=1;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==0);
    p.kind=SF2_PERK_EVENT_MOD_EXPIRES;filter.namespace_name=(Sf2ItemText){"NS",2};
    event.namespace_name=filter.namespace_name;event.code=99;event.target=1;p.player=1;
    map.count=0;
    entries[0]=(Sf2PerkNamespaceEntry){{"ModExpires",10},SF2_PERK_NS_TEXT,0,{"Icon",4},NULL};
    entries[1]=(Sf2PerkNamespaceEntry){{"ParentPerk",10},SF2_PERK_NS_PERK,1,{NULL,0},NULL};
    map.count=2;p.name=entries[0].text;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1);
    filter.namespace_name=(Sf2ItemText){NULL,0};
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==0);
    map.count=9;filter.namespace_name=event.namespace_name;out=999;
    assert(sf2_perk_predicate_run(&p,&context,&out)==SF2_ANIM_ARGUMENT && out==999);
    p.kind=SF2_PERK_CONDITION_OPERATOR;p.value=1;p.children=&p;p.count=1;
    assert(sf2_perk_predicate_run(&p,&context,&out)==SF2_ANIM_ARGUMENT && out==999);
    p.children=NULL;p.count=0;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==0);
    p.value=0;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1);
    p.kind=SF2_PERK_EVENT_FRAME;p.value=2;p.parameter=3;event.code=2;event.target=0;context.event_namespace=NULL;out=999;
    assert(sf2_perk_predicate_run(&p,&context,&out)==SF2_ANIM_ARGUMENT && out==999);
    p.kind=999;p.player=0;
    assert(sf2_perk_predicate_run(&p,&context,&out)==SF2_ANIM_UNSUPPORTED && out==999);
    assert(sf2_perk_predicate_run(NULL,&context,&out)==SF2_ANIM_ARGUMENT);
    assert(sf2_perk_trigger_conditions(NULL,1,&context,&out)==SF2_ANIM_ARGUMENT);
    puts("PASS Trigger memory, raw-byte inversion, bounds, unsupported paths and cycle/depth safety");
    return 0;
}
