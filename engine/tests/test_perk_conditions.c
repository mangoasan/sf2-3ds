#include "sf2/perk_trigger.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdalign.h>
static alignas(max_align_t) char stores[4][65536], scratch[262144], numeric[65536];
static char first[8192], second[8192];
typedef struct { const char *name; unsigned calls; } EmptyQuery;
static Sf2AnimResult empty_query(void *opaque, const Sf2PerkStringQuery *q,
    char *out, size_t capacity, size_t *length) {
    EmptyQuery *state=opaque;
    (void)out;(void)capacity;(void)length;
    assert(q->kind==1 && q->name.length==strlen(state->name) &&
        (!q->name.length || !memcmp(q->name.data,state->name,q->name.length)) &&
        !q->property.length && !q->argument_count && !q->value.length);
    ++state->calls;
    return SF2_ANIM_END;
}
static void compile(Sf2PerkStringProgram *p, const char *text, size_t i) {
    Sf2PerkStringWorkspace w={stores[i],sizeof stores[i],1024,16};
    assert(sf2_perk_string_compile(p,(Sf2ItemText){text,strlen(text)},&w)==0);
}
int main(void) {
    Sf2PerkPredicateActor actors[]={{1,2,165},{0,3,255}};
    Sf2PerkConditionActor numbers[2]={{.parent=UINT32_MAX,.health_bits=0x7fc12345u,.combo=2},
                                   {.parent=UINT32_MAX,.combo=0xffffffffu,.is_player=165}};
    Sf2PerkModifierNamespace namespaces[2]={0};
    Sf2PerkModifierNamespaces map={namespaces,0,2};
    Sf2PerkStartEntry starts[]={{{"Owner",5},1}};
    Sf2PerkStarts start_map={starts,1,1};
    uint32_t state=1,out=999;
    Sf2PerkConditionRuntime runtime={.actors=numbers,.actor_count=2,.owner=1,
        .random_state=&state,.namespaces=&map,.starts=&start_map,
        .workspace={scratch,sizeof scratch,1024,16},.first_output=first,.second_output=second,
        .output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkPredicateContext context={.actors=actors,.actor_count=2,.me=0,.conditions=&runtime};
    Sf2PerkConditionData data={.min_absent=0,.max_absent=0};
    compile(&data.first,"1",0);compile(&data.second,"2",1);
    Sf2PerkPredicate p={.kind=SF2_PERK_CONDITION_HEALTH,.player=1,.condition=&data};
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1); /* NaN passes */
    numbers[0].health_bits=0;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==0);
    p.kind=SF2_PERK_CONDITION_COMBO;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1);
    numbers[0].parent=1;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==0); /* root Combo */
    numbers[1].parent=0;out=999;
    assert(sf2_perk_predicate_run(&p,&context,&out)==SF2_ANIM_RANGE && out==999);
    numbers[1].parent=UINT32_MAX;numbers[0].parent=UINT32_MAX;
    p.kind=SF2_PERK_CONDITION_MOD;p.player=0;p.selected=77;p.name=(Sf2ItemText){"Icon",4};
    data.namespace_name=(Sf2ItemText){"NS",2};
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==0 && map.count==1 && p.selected==77);
    Sf2ItemText mods[]={{"Icon",4}};namespaces[0].mods=mods;namespaces[0].count=1;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1 && p.selected==77);
    data.namespace_name=(Sf2ItemText){"Other",5};map.capacity=1;out=999;
    assert(sf2_perk_predicate_run(&p,&context,&out)==SF2_ANIM_RANGE && out==999);
    p.kind=SF2_PERK_CONDITION_START;p.name=(Sf2ItemText){"Owner",5};
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==165 && p.selected==77);
    numbers[1].player_info=1;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1);
    p.name=(Sf2ItemText){"Missing",7};out=999;
    assert(sf2_perk_predicate_run(&p,&context,&out)==SF2_ANIM_UNSUPPORTED && out==999 && start_map.count==1);
    Sf2PerkStartEntry cache[4]={0}, account_entries[]={{{"Owner",5},0xffffffffu},{{"Missing",7},3}};
    Sf2PerkStartAccount account={account_entries,2};
    start_map=(Sf2PerkStarts){cache,0,4};runtime.start_account=&account;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1 && start_map.count==1 && cache[0].count==3);
    account_entries[1].count=0;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1 && start_map.count==1); /* cached value */
    p.name=(Sf2ItemText){"Owner",5};
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==0 && start_map.count==2 && cache[1].count==0xffffffffu);
    p.name=(Sf2ItemText){"Absent",6};
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==0 && start_map.count==3 && cache[2].count==0);
    start_map.capacity=start_map.count;p.name=(Sf2ItemText){"Full",4};out=999;
    assert(sf2_perk_predicate_run(&p,&context,&out)==SF2_ANIM_RANGE && out==999 && start_map.count==3);
    start_map.capacity=4;account.entries=NULL;out=999;
    assert(sf2_perk_predicate_run(&p,&context,&out)==SF2_ANIM_ARGUMENT && out==999 && start_map.count==3);
    account.entries=account_entries;
    p.kind=SF2_PERK_CONDITION_RANDOM;p.player=0;p.name=(Sf2ItemText){0};
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1 && state!=1 && p.selected==77);
    uint32_t previous=state;
    Sf2PerkPredicate list[]={p,p};list[0].invert=1;
    assert(sf2_perk_trigger_conditions(list,2,&context,&out)==0 && out==0 && state!=previous);
    uint32_t after=state;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0);
    assert(state!=after);
    /* Invalid second program follows first execution but does not publish
       converted min/max or the predicate result. */
    p.kind=SF2_PERK_CONDITION_HEALTH;p.player=1;
    data.second=(Sf2PerkStringProgram){0};data.min_bits=123;out=999;
    assert(sf2_perk_predicate_run(&p,&context,&out)!=0 && out==999 && data.min_bits==123);
    p.kind=SF2_PERK_CONDITION_RANDOM;compile(&data.first,"",2);out=999;
    uint32_t unchanged=state;
    assert(sf2_perk_predicate_run(&p,&context,&out)==SF2_ANIM_FORMAT && out==999 && state==unchanged);
    Sf2PerkPredicate load_then_error[]={
        {.kind=SF2_PERK_CONDITION_START,.name={"New",3},.condition=&data},
        {.kind=SF2_PERK_CONDITION_RANDOM,.player=1,.condition=&data}};
    account_entries[0]=(Sf2PerkStartEntry){{"New",3},1};out=999;
    assert(sf2_perk_trigger_conditions(load_then_error,2,&context,&out)==SF2_ANIM_FORMAT && out==999 &&
           start_map.count==4 && cache[3].count==1 && state==unchanged);
    Sf2PerkPredicate sequence[]={
        {.kind=SF2_PERK_CONDITION_MOD,.player=1,.name={"Icon",4},.condition=&data},
        {.kind=SF2_PERK_CONDITION_RANDOM,.player=1,.condition=&data}};
    data.namespace_name=(Sf2ItemText){"New",3};map.count=0;map.capacity=2;
    context.mods=mods;context.mod_count=1;out=999;
    assert(sf2_perk_trigger_conditions(sequence,2,&context,&out)==SF2_ANIM_FORMAT &&
           out==999 && map.count==1 && sequence[0].selected==0 && state==unchanged);
    p.kind=SF2_PERK_CONDITION_INTERVAL;p.name=(Sf2ItemText){"A",1};p.value=5;
    Sf2PerkConditionInterval intervals[]={{{"A",1},4},{{"B",1},5}};
    numbers[0].intervals=intervals;numbers[0].interval_count=2;
    assert(sf2_perk_predicate_run(&p,&context,&out)==0 && out==1);
    Sf2PerkConditionItem invalid_item={{NULL,1},{NULL,0},{NULL,0}};
    p.kind=SF2_PERK_CONDITION_ITEM;p.name=(Sf2ItemText){NULL,0};
    data.type=data.subtype=(Sf2ItemText){NULL,0};
    numbers[0].items=&invalid_item;numbers[0].item_count=1;out=999;
    assert(sf2_perk_predicate_run(&p,&context,&out)==SF2_ANIM_ARGUMENT && out==999);
    Sf2PerkStringProgram empty={0};
    Sf2PerkStringWorkspace storage={stores[3],sizeof stores[3],1024,16};
    EmptyQuery query={"",0};size_t length=999;
    assert(sf2_perk_string_init(&empty,&storage)==0);
    assert(sf2_perk_string_run(&empty,empty_query,&query,&runtime.workspace,first,sizeof first,&length)==0 &&
        query.calls==1 && length==0);
    assert(sf2_perk_string_compile(&empty,(Sf2ItemText){"",0},&storage)==0);
    query=(EmptyQuery){"Root",0};
    assert(sf2_perk_string_run(&empty,empty_query,&query,&runtime.workspace,first,sizeof first,&length)==0 &&
        query.calls==1 && length==0);
    sf2_perk_string_release(&empty);assert(!empty.root);
    Sf2PerkEventAnimation invalid_animation={{NULL,1},NULL,0};
    numbers[0].animation=&invalid_animation;p.kind=SF2_PERK_CONDITION_ANIMATION;
    assert(sf2_perk_predicate_run(&p,&context,&out)==SF2_ANIM_ARGUMENT && out==999);
    puts("PASS Conditions safety, raw PerkStart, namespace priority, NaN, root Combo, random side effects and atomic outputs");
}
