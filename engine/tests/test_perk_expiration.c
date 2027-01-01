#include "sf2/perk_modifier.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdalign.h>
#define T(s) ((Sf2ItemText){s,sizeof(s)-1})
static alignas(max_align_t) char storage[4][65536],scratch[262144],numeric[65536];
static char out[8192],other[8192];
static unsigned used;
static Sf2PerkStringProgram program(const char *text) {
    Sf2PerkStringProgram p={0};assert(used<4);
    Sf2PerkStringWorkspace w={storage[used++],65536,1024,16};
    assert(!sf2_perk_string_compile(&p,(Sf2ItemText){text,strlen(text)},&w));return p;
}
static Sf2PerkModData data(unsigned kind,Sf2ItemText name,Sf2ItemText ns) {
    Sf2PerkModData d={0};d.payload.kind=kind;d.payload.retained=kind!=4;d.payload.player=1;
    d.payload.name=name;d.payload.namespace_name=ns;d.perk_id=77;d.perk_identity=101;return d;
}
int main(void) {
    Sf2PerkConditionRuntime e={.workspace={scratch,sizeof scratch,1024,16},.first_output=out,.second_output=other,.output_capacity=sizeof out,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkNamedNumber attributes[8]={{T("DamageFactor"),0}};uint32_t stats[8]={0};
    Sf2PerkModActor actor={.enemy=0,.is_player=1,.attributes=attributes,.count=1,.capacity=8,.damage_perks=stats,.damage_capacity=8};
    Sf2PerkPredicateActor predicate_actor={0,2,0};
    Sf2PerkModRecord *active[16]={0},*pending[16]={0},pool[16],*retired[16]={0},*ns_refs[2][16]={0};Sf2ItemText old[16],local[16],names[32];
    Sf2PerkModPerkState state={.perk_identity=101,.enabled=165,.active={active,0,16},.pending={pending,0,16},.pool=pool,.capacity=16,.old_names=old,.old_capacity=16};
    Sf2PerkModPerkState *states[]={&state};
    Sf2PerkModNamespace namespaces[]={{{0},{ns_refs[0],0,16}},{{0},{ns_refs[1],0,16}}};Sf2PerkModNamespaces mods={namespaces,0,2};
    Sf2PerkNamespaceEntry entries[8]={{.key=T("ModExpires"),.kind=SF2_PERK_NS_TEXT,.text=T("Before")}};Sf2PerkEventNamespace event_namespace={entries,1,8};
    Sf2PerkModifierNamespace views[4];
    Sf2PerkModData first=data(5,T("A"),T("NS")),nested=data(5,T("B"),T("Other")),clear=data(4,T("B"),T("")),after=data(3,T("After"),T(""));
    Sf2PerkModAttribute delta={T("DamageFactor"),program("13")};after.payload.attribute_count=1;after.attributes=&delta;
    Sf2PerkEventFilter filter_a={.parent_perk=101},filter_b={.namespace_name=T("Other"),.parent_perk=101};
    Sf2PerkPredicate event_a={.kind=SF2_PERK_EVENT_MOD_EXPIRES,.player=1,.value=11,.name=T("A"),.filter=&filter_a};
    Sf2PerkPredicate event_b={.kind=SF2_PERK_EVENT_MOD_EXPIRES,.player=2,.value=11,.name=T("B"),.filter=&filter_b};
    Sf2PerkModData *nested_actions[]={&nested,&clear},*after_actions[]={&after};
    Sf2PerkModTrigger triggers[]={
        {.state=&state,.event_mask=1u<<11,.events=&event_a,.event_count=1,.actions=nested_actions,.action_count=2},
        {.state=&state,.event_mask=1u<<11,.events=&event_b,.event_count=1,.actions=after_actions,.action_count=1}};
    Sf2PerkModParent parent={101,0};
    Sf2PerkModFight fight={.parents=&parent,.parent_count=1,.event_namespace=&event_namespace,.actors=&predicate_actor,.actor_count=1,.states=states,.state_count=1,.triggers=triggers,.trigger_count=2,.retired={retired,0,16},.local_names=local,.namespace_names=names,.local_capacity=16,.namespace_capacity=32,.namespace_views=views,.namespace_view_capacity=4};
    Sf2PerkModRuntime runtime={.expressions=&e,.actors=&actor,.actor_count=1,.namespaces=&mods,.fight_present=1,.fight=&fight};
    Sf2PerkModRecord seed;Sf2PerkModData *batch[]={&first};
    assert(!sf2_perk_mod_batch(&state.active,&seed,batch,1,0,0,&runtime));seed.expired=1;
    assert(!sf2_perk_mod_sweep(&state.active,&runtime));
    assert(attributes[0].bits==13 && state.active.count==1 && state.active.records[0]->data==&after);
    assert(fight.retired.count==2 && retired[0]->data==&nested && retired[1]==&seed); /* nested completes first */
    assert(state.old_count==2 && old[0].length==6 && !memcmp(old[0].data,"Before",6) && old[1].length==1 && *old[1].data=='A');
    assert(mods.count==2 && !namespaces[0].values.count && !namespaces[1].values.count);
    assert(entries[0].kind==SF2_PERK_NS_TEXT && entries[0].text.length==1 && *entries[0].text.data=='B');
    assert(!state.pending.count && !fight.depth && e.owner==0 && !e.namespaces);
    /* A later retirement-capacity error preserves undo, local/namespace erase,
     * namespace replacement and actual delivery. No rollback is introduced. */
    Sf2PerkModData late=data(3,T("Late"),T("NS"));late.payload.attribute_count=1;late.attributes=&delta;
    Sf2PerkModData *late_batch[]={&late};Sf2PerkModRecord late_record;
    assert(!sf2_perk_mod_batch(&state.active,&late_record,late_batch,1,0,0,&runtime) && attributes[0].bits==26);
    late_record.expired=1;fight.retired.capacity=fight.retired.count;
    assert(sf2_perk_mod_sweep(&state.active,&runtime)==SF2_ANIM_RANGE && attributes[0].bits==13 && state.active.count==1 && !namespaces[0].values.count);
    assert(entries[0].text.length==4 && !memcmp(entries[0].text.data,"Late",4) && state.old_count==3 && !fight.depth);
    /* Missing Fight setup rejects BEFORE undo, as the previous API promised. */
    runtime.fight=NULL;active[0]->expired=1;
    assert(sf2_perk_mod_sweep(&state.active,&runtime)==SF2_ANIM_UNSUPPORTED && attributes[0].bits==13 && state.active.count==1);
    runtime.fight=&fight;fight.depth=32;
    assert(sf2_perk_mod_deliver(&runtime,0,11)==SF2_ANIM_RANGE && fight.depth==32);
    fight.depth=0;fight.actor_count=0;
    assert(sf2_perk_mod_deliver(&runtime,0,11)==SF2_ANIM_ARGUMENT);
    fight.actor_count=1;fight.trigger_count=0;fight.namespace_capacity=0;
    assert(!sf2_perk_mod_deliver(&runtime,0,11)); /* actual empty candidate pass */
    assert(sf2_perk_mod_deliver(&runtime,0,2)==SF2_ANIM_UNSUPPORTED);
    fight.namespace_capacity=32;fight.trigger_count=2;runtime.fight_present=0;
    assert(sf2_perk_mod_deliver(&runtime,0,11)==SF2_ANIM_ARGUMENT);
    puts("PASS expiration safety: real nested effects, retirement order, live namespace erase, late errors, borrowed lifetime and bounded delivery");
}
