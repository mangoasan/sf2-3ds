#include "sf2/perk_modifier.h"
#include "sf2/perk_context.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdalign.h>
#define T(s) ((Sf2ItemText){s,sizeof(s)-1})
static alignas(max_align_t) char store[12][65536],scratch[262144],numeric[65536];
static char first[8192],second[8192];
static unsigned used;
static Sf2PerkStringProgram program(const char *text) {
    assert(used<12);
    Sf2PerkStringProgram p={0};
    Sf2PerkStringWorkspace w={store[used++],65536,1024,16};
    assert(!sf2_perk_string_compile(&p,(Sf2ItemText){text,strlen(text)},&w));
    return p;
}
int main(void) {
    /* 1. Parser: kind 15, retained=1, 0 attributes, ignores unknown attributes. */
    Sf2PerkParameter inputs[]={{T("Value"),T("1")},{T("Visible"),T("0")}},attrs[2]={0};
    Sf2PerkModPayload payload={.kind=999};
    Sf2PerkModRequest req={.tag=T("ModInvisibility"),.name=T("Invisibility"),.attributes=inputs,.count=2};
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,0));
    assert(payload.kind==15 && payload.player==1 && payload.retained==1 && payload.attribute_count==0);
    assert(payload.name.length==12 && !memcmp(payload.name.data,"Invisibility",12));

    req.player=T("Enemy");req.namespace_name=T("NS");req.frames=T("5");
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,0));
    assert(payload.kind==15 && payload.player==2 && payload.retained==1 && payload.attribute_count==0);

    Sf2PerkModPayload saved=payload;
    req.frames=(Sf2ItemText){NULL,1};
    assert(sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,0)==SF2_ANIM_ARGUMENT && !memcmp(&saved,&payload,sizeof saved));

    /* 2. Direct sf2_perk_invisibility_apply: fight_present=0 no-op, batch_node dirty/recursive_dirty, first-match-only, NULL target no-op, late error. */
    Sf2PerkVisibilitySprite sp[6]={
        {1,0,0,0}, /* standalone */
        {1,1,0,0}, /* batch_node, not recursive_dirty -> sets recursive_dirty=1, dirty=1 */
        {1,1,0,1}, /* batch_node, already recursive_dirty=1 -> keeps dirty=0 */
        {1,0,0,0}, {1,1,0,0}, {1,0,1,0},
    };
    Sf2PerkVisibilityPart parts0[1]={{{&sp[0],&sp[1],&sp[2]}}};
    Sf2PerkVisibilityPart parts1[1]={{{&sp[3],&sp[4],&sp[5]}}};
    Sf2PerkVisibilityEntry entries[3]={
        {0,1,parts0,1},
        {0,1,parts1,1}, /* duplicate actor 0: 4a4a8b0c stops at FIRST match! */
        {UINT32_MAX,1,parts1,1}, /* sentinel: NULL target must NEVER match! */
    };
    Sf2PerkVisibility vis={entries,3};

    /* fight_present == 0: no-op, tolerates NULL visibility & NULL target! */
    assert(!sf2_perk_invisibility_apply(NULL,0,UINT32_MAX,0));
    assert(!sf2_perk_invisibility_apply(&vis,0,0,0));
    assert(entries[0].visible==1 && sp[0].visible==1 && sp[1].dirty==0);

    /* fight_present == 1 with NULL visibility -> SF2_ANIM_UNSUPPORTED. */
    assert(sf2_perk_invisibility_apply(NULL,1,0,0)==SF2_ANIM_UNSUPPORTED);

    /* NULL target (UINT32_MAX) never matches even sentinel entry! */
    assert(!sf2_perk_invisibility_apply(&vis,1,UINT32_MAX,0));
    assert(entries[2].visible==1 && sp[3].visible==1);

    /* Unmatched actor 1: clean no-op. */
    assert(!sf2_perk_invisibility_apply(&vis,1,1,0));
    assert(entries[0].visible==1 && entries[1].visible==1);

    /* Apply visible=0 to actor 0: updates FIRST entry only + CCSprite batch dirty semantics! */
    assert(!sf2_perk_invisibility_apply(&vis,1,0,0));
    assert(entries[0].visible==0 && entries[1].visible==1);
    assert(sp[0].visible==0 && sp[0].dirty==0 && sp[0].recursive_dirty==0);
    assert(sp[1].visible==0 && sp[1].dirty==1 && sp[1].recursive_dirty==1);
    assert(sp[2].visible==0 && sp[2].dirty==0 && sp[2].recursive_dirty==1);
    assert(sp[3].visible==1);

    /* Restore visible=1 to actor 0: sp[1] already has recursive_dirty=1 so dirty stays 1 (not rewritten). */
    sp[1].dirty=0;
    assert(!sf2_perk_invisibility_apply(&vis,1,0,1));
    assert(entries[0].visible==1 && sp[0].visible==1 && sp[1].visible==1 && sp[1].dirty==0 && sp[1].recursive_dirty==1);

    /* Late NULL sprite error preserves entry->visible and earlier sprite writes! */
    Sf2PerkVisibilityPart bad_part[1]={{{&sp[0],NULL,&sp[2]}}};
    entries[0].parts=bad_part;entries[0].visible=1;sp[0].visible=1;sp[2].visible=1;
    assert(sf2_perk_invisibility_apply(&vis,1,0,0)==SF2_ANIM_ARGUMENT);
    assert(entries[0].visible==0 && sp[0].visible==0 && sp[2].visible==1);
    entries[0].parts=parts0;

    /* 3. Batch + retained ClearMods / sweep / no-Fight expiration lifecycle. */
    entries[0].visible=1;sp[0].visible=1;sp[1].visible=1;sp[2].visible=1;
    Sf2PerkModActor actors[2]={{.enemy=1,.is_player=1},{.enemy=0,.is_player=0}};
    uint32_t rng=42u;
    Sf2PerkConditionRuntime expr={.random_state=&rng,.workspace={scratch,sizeof scratch,1024,16},
        .first_output=first,.second_output=second,.output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkModRecord *active_refs[8],*ns_refs[8],*ret_refs[8],pool[8];
    Sf2PerkModState active={active_refs,0,8};
    Sf2PerkModNamespace ns_entries[2]={{T("NS"),{ns_refs,0,8}},{{0},{NULL,0,0}}};
    Sf2PerkModNamespaces namespaces={ns_entries,1,2};
    Sf2PerkNamespaceEntry ev_entries[8]={0};
    Sf2PerkEventNamespace ev_ns={ev_entries,0,8};
    Sf2PerkPredicateActor pactors[2]={{1,0,0},{0,0,0}};
    Sf2ItemText old_names[8],local_names[8],ns_names[16];
    Sf2PerkModifierNamespace ns_views[4];
    Sf2PerkModPerkState ps={.owner=0,.perk_identity=1,.enabled=1,.active={active_refs,0,8},.pool=pool,.capacity=8,.old_names=old_names,.old_capacity=8};
    Sf2PerkModPerkState *states[]={&ps};
    Sf2PerkModParent parents[]={{1,0}};
    Sf2PerkModFight fight={.event_namespace=&ev_ns,.actors=pactors,.actor_count=2,.states=states,.state_count=1,
        .retired={ret_refs,0,8},.local_names=local_names,.namespace_names=ns_names,.local_capacity=8,.namespace_capacity=16,
        .namespace_views=ns_views,.namespace_view_capacity=4,.parents=parents,.parent_count=1};
    Sf2PerkModRuntime runtime={.expressions=&expr,.actors=actors,.actor_count=2,.namespaces=&namespaces,.fight_present=1,.fight=&fight,.hit_actor=UINT32_MAX,.visibility=&vis};

    Sf2PerkModData d_inv={.payload={.kind=15,.player=1,.retained=1,.tag=T("ModInvisibility"),.name=T("Invisibility"),.namespace_name=T("NS"),.frames=T("2")},
        .owner=0,.perk_id=77,.frames=program("2"),.perk_identity=1};
    Sf2PerkModData d_clr={.payload={.kind=4,.player=1,.retained=0,.tag=T("ClearMods"),.name=T("Invisibility")},
        .owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModRecord recs[4];
    Sf2PerkModData *b1[]={&d_inv};
    assert(!sf2_perk_mod_batch(&ps.active,recs,b1,1,0,1,&runtime));
    assert(ps.active.count==1 && ns_entries[0].values.count==1 && entries[0].visible==0 && sp[0].visible==0);

    /* ClearMods expires retained ModInvisibility, restores visible=1, clears local & NS, retires record! */
    Sf2PerkModData *b2[]={&d_clr};
    assert(!sf2_perk_mod_batch(&ps.active,recs+1,b2,1,0,1,&runtime));
    assert(ps.active.count==0 && ns_entries[0].values.count==0 && fight.retired.count==1);
    assert(entries[0].visible==1 && sp[0].visible==1 && sp[1].visible==1 && sp[2].visible==1);

    /* No-Fight apply + tick expiration: still retained locally/NS, does NOT touch visibility! */
    runtime.fight_present=0;runtime.visibility=NULL;entries[0].visible=1;sp[0].visible=1;
    assert(!sf2_perk_mod_batch(&ps.active,recs+2,b1,1,0,1,&runtime));
    assert(ps.active.count==1 && ns_entries[0].values.count==1 && entries[0].visible==1);
    assert(!sf2_perk_mod_tick(&ps.active,&runtime)); /* elapsed 0 -> 1 */
    assert(!sf2_perk_mod_tick(&ps.active,&runtime)); /* elapsed 1 -> 2 */
    assert(!sf2_perk_mod_tick(&ps.active,&runtime)); /* elapsed 2 >= 2 -> expires without touching visibility; NS kept! */
    assert(ps.active.count==0 && ns_entries[0].values.count==1 && entries[0].visible==1);

    (void)active;
    puts("PASS ModInvisibility safety: parser, fight_present=0/1, first-match, NULL target, CCSprite batch dirty, retained ClearMods/tick/no-Fight, late error");
}
