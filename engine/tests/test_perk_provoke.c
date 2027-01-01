#include "sf2/perk_modifier.h"
#include "sf2/perk_context.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdalign.h>
#define T(s) ((Sf2ItemText){s,sizeof(s)-1})
static alignas(max_align_t) char store[16][65536],scratch[262144],numeric[65536];
static char first[8192],second[8192];
static unsigned used;
static Sf2PerkStringProgram program(const char *text) {
    assert(used<16);
    Sf2PerkStringProgram p={0};
    Sf2PerkStringWorkspace w={store[used++],65536,1024,16};
    assert(!sf2_perk_string_compile(&p,(Sf2ItemText){text,strlen(text)},&w));
    return p;
}
int main(void) {
    /* 1. Parser: kind 13, retained=0, 0 attributes, exact Trigger, independent Name/Namespace/Frames/Player. */
    Sf2PerkParameter inputs[]={{T("trigger"),T("wrong")},{T("Trigger"),T("Slave")},{T("Trigger"),T("Second")},{T("Name"),T("OuterName")}},attrs[2]={0};
    Sf2PerkModPayload payload={.kind=999};
    Sf2PerkModRequest req={.tag=T("Provoke"),.player=T("Me"),.name=T("OuterName"),.namespace_name=T("NS"),.frames=T("3"),.attributes=inputs,.count=4};
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,0));
    assert(payload.kind==13 && payload.player==1 && payload.retained==0 && payload.attribute_count==0);
    assert(payload.name.length==9 && !memcmp(payload.name.data,"OuterName",9));
    assert(payload.provoke_trigger.length==5 && !memcmp(payload.provoke_trigger.data,"Slave",5));

    /* Missing Trigger -> empty provoke_trigger; Player="Both" -> 0 */
    Sf2PerkParameter other[]={{T("Target"),T("Slave")},{T("TRIGGER"),T("Slave")}};
    req=(Sf2PerkModRequest){.tag=T("Provoke"),.player=T("Both"),.attributes=other,.count=2};
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,0));
    assert(payload.kind==13 && payload.player==0 && payload.retained==0 && payload.provoke_trigger.length==0);

    /* Atomic failure on invalid input */
    Sf2PerkModPayload saved=payload;
    Sf2PerkParameter bad[]={{T("Trigger"),(Sf2ItemText){NULL,1}}};
    req.attributes=bad;req.count=1;
    assert(sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,0)==SF2_ANIM_ARGUMENT && !memcmp(&saved,&payload,sizeof saved));

    /* 2. Runtime fixtures */
    Sf2PerkModActor actors[2]={{.enemy=1,.is_player=1},{.enemy=0,.is_player=0}};
    uint32_t rng=12345u;
    Sf2PerkConditionActor cactors[2]={{.parent=UINT32_MAX,.is_player=1},{.parent=UINT32_MAX,.is_player=0}};
    Sf2PerkConditionRuntime expr={.actors=cactors,.actor_count=2,.owner=0,.random_state=&rng,
        .workspace={scratch,sizeof scratch,1024,16},.first_output=first,.second_output=second,
        .output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkModRecord *active0[16],*pend0[16],pool0[16];
    Sf2PerkModRecord *active_ex[16],*pend_ex[16],pool_ex[16];
    Sf2PerkModRecord *ns_refs[4][16],*ret_refs[16];
    Sf2PerkModNamespace ns_entries[4]={
        {T("NS"),{ns_refs[0],0,16}},
        {{0},{ns_refs[1],0,16}},
        {{0},{ns_refs[2],0,16}},
        {{0},{ns_refs[3],0,16}}
    };
    Sf2PerkModNamespaces namespaces={ns_entries,1,4};
    Sf2PerkNamespaceEntry ev_entries[16]={0};
    Sf2PerkEventNamespace ev_ns={ev_entries,0,16};
    Sf2PerkPredicateActor pactors[2]={{1,0,0},{0,0,0}};
    Sf2ItemText old0[16],old_ex[16],local_names[16],ns_names[64];
    Sf2PerkModifierNamespace ns_views[8];
    Sf2PerkModPerkState ps0={.owner=0,.perk_identity=1,.enabled=0, /* deliberately disabled! Provoke ignores enabled */
        .active={active0,0,16},.pending={pend0,0,16},.pool=pool0,.capacity=16,.old_names=old0,.old_capacity=16};
    Sf2PerkModPerkState ps_extra={.active={active_ex,0,16},.pending={pend_ex,0,16},.pool=pool_ex,.capacity=16,.old_names=old_ex,.old_capacity=16};
    Sf2PerkModPerkState *states[]={&ps0};
    Sf2PerkModPerkState *extras[]={&ps_extra};
    Sf2PerkModParent parents[]={{1,1}}; /* parent owner = 1 != target 0: Provoke must NOT overwrite! */
    Sf2PerkModFight fight={.event_namespace=&ev_ns,.actors=pactors,.actor_count=2,.states=states,.state_count=1,
        .retired={ret_refs,0,16},.local_names=local_names,.namespace_names=ns_names,.local_capacity=16,.namespace_capacity=64,
        .namespace_views=ns_views,.namespace_view_capacity=8,.parents=parents,.parent_count=1};

    Sf2PerkHitFields hits[2]={{0},{0}};
    Sf2PerkModData d_flag={.payload={.kind=5,.player=1,.retained=1,.tag=T("ModFlag"),.name=T("Done"),.frames=T("2")},
        .owner=0,.perk_id=77,.frames=program("2"),.perk_identity=1};
    Sf2PerkModData d_hit={.payload={.kind=9,.player=1,.retained=0,.tag=T("SetHit"),.hit_flags={1u,0xffffffffu,0xffffffffu,0xffffffffu}},
        .owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModData *slave_acts[]={&d_flag,&d_hit};
    Sf2PerkConditionData cond_ns_data={.namespace_name=T("InsertedNS")};
    Sf2PerkPredicate cond_ns={.kind=SF2_PERK_CONDITION_MOD,.invert=1,.player=1,.name=T("Absent"),.condition=&cond_ns_data};
    Sf2PerkProvokeTrigger ptrigs[4]={
        /* Trigger 0: same perk_identity=1, name="Slave", cond checks missing namespace (inserts InsertedNS!) */
        {.perk_identity=1,.name=T("Slave"),.conditions=&cond_ns,.condition_count=1,.actions=slave_acts,.action_count=2},
        /* Trigger 1: different perk_identity=2, same name="Slave" -> must be ignored! */
        {.perk_identity=2,.name=T("Slave"),.conditions=NULL,.condition_count=0,.actions=slave_acts,.action_count=2},
        /* Trigger 2: empty trigger (action_count=0) for testing dynamic PerkState creation without sweep */
        {.perk_identity=1,.name=T("EmptyAct"),.conditions=NULL,.condition_count=0,.actions=NULL,.action_count=0},
        /* Trigger 3: self-provoking loop for recursion depth limit */
        {.perk_identity=1,.name=T("Loop"),.conditions=NULL,.condition_count=0,.actions=NULL,.action_count=1},
    };
    Sf2PerkModData d_loop={.payload={.kind=13,.player=1,.retained=0,.tag=T("Provoke"),.provoke_trigger=T("Loop")},
        .owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModData *loop_acts[]={&d_loop};
    ptrigs[3].actions=loop_acts;

    uint32_t reg_actors[]={0u,1u};
    const Sf2PerkProvokeTrigger *matched[32];
    Sf2PerkProvoke provoke={.triggers=ptrigs,.trigger_count=4,.actor_entries=reg_actors,.actor_entry_count=2,
        .extra_states=extras,.extra_count=0,.extra_capacity=1,.matched=matched,.matched_used=0,.matched_capacity=32};
    Sf2PerkModRuntime runtime={.expressions=&expr,.actors=actors,.actor_count=2,.namespaces=&namespaces,
        .fight_present=0,.fight=&fight,.hits=hits,.hit_actor=UINT32_MAX,.provoke=NULL};

    /* 3. Fight=0: Provoke is a no-op (even with provoke==NULL and Player="Both"), base Frames still runs. */
    Sf2PerkModData d_prov_me={.payload={.kind=13,.player=1,.retained=0,.tag=T("Provoke"),.frames=T("4"),.provoke_trigger=T("Slave")},
        .owner=0,.perk_id=77,.frames=program("4"),.perk_identity=1};
    Sf2PerkModData d_prov_both={.payload={.kind=13,.player=0,.retained=0,.tag=T("Provoke"),.provoke_trigger=T("Slave")},
        .owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModRecord recs[4];
    Sf2PerkModData *b0[]={&d_prov_me,&d_prov_both};
    assert(!sf2_perk_mod_batch(&ps0.active,recs,b0,2,0,1,&runtime));
    assert(recs[0].frames==4u && ps0.active.count==0 && hits[0].critical==0 && namespaces.count==1);

    /* 4. Fight=1 with provoke==NULL -> SF2_ANIM_UNSUPPORTED */
    runtime.fight_present=1;
    assert(sf2_perk_mod_batch(&ps0.active,recs,b0,1,0,1,&runtime)==SF2_ANIM_UNSUPPORTED);

    /* 5. Fight=1 with provoke: runs even though ps0.enabled==0, preserves parent->owner==1,
     * inserts InsertedNS, sets source=provoke.target (0, NOT outer source 1!) for SetHit! */
    runtime.provoke=&provoke;
    assert(!sf2_perk_mod_batch(&ps0.active,recs,b0,1,0,1,&runtime));
    assert(ps0.active.count==1 && ps0.active.records[0]->data==&d_flag && ps0.active.records[0]->source==0u && ps0.active.records[0]->target==0u);
    assert(hits[0].critical==1u && hits[1].critical==0u); /* SetHit mutated source=0, NOT outer source=1! */
    assert(parents[0].owner==1u); /* parent->owner untouched! */
    assert(namespaces.count==2 && ns_entries[1].name.length==10 && !memcmp(ns_entries[1].name.data,"InsertedNS",10));
    assert(fight.depth==0u && provoke.matched_used==0u);

    /* 6. Player="Both" (target=UINT32_MAX): Phase 1 Conditions run (ModExists tolerates NULL me), Phase 2 skips 4a700298 */
    Sf2PerkModData *b_both[]={&d_prov_both};
    assert(!sf2_perk_mod_batch(&ps0.active,recs,b_both,1,0,1,&runtime));
    assert(ps0.active.count==1 && provoke.extra_count==0u);

    /* 7. Dynamic PerkState creation in 4a700298 when target=1 is in actor_entries without a PerkState,
     * even when action_count==0! */
    Sf2PerkModData d_prov_enemy_empty={.payload={.kind=13,.player=2,.retained=0,.tag=T("Provoke"),.provoke_trigger=T("EmptyAct")},
        .owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModData *b_ex[]={&d_prov_enemy_empty};
    assert(!sf2_perk_mod_batch(&ps0.active,recs,b_ex,1,0,0,&runtime));
    assert(provoke.extra_count==1u && ps_extra.owner==1u && ps_extra.perk_identity==1u && ps_extra.enabled==1u && ps_extra.active.count==0u);

    /* Subsequent Provoke targeting Enemy now finds ps_extra and puts its retained ModFlag there! */
    Sf2PerkModData d_prov_enemy={.payload={.kind=13,.player=2,.retained=0,.tag=T("Provoke"),.provoke_trigger=T("Slave")},
        .owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModData *b_ex2[]={&d_prov_enemy};
    assert(!sf2_perk_mod_batch(&ps0.active,recs,b_ex2,1,0,0,&runtime));
    assert(provoke.extra_count==1u && ps_extra.active.count==1u && hits[1].critical==1u);

    /* 8. Self-provoking infinite loop hits depth limit (32) safely and restores depth/matched_used! */
    Sf2PerkModData *b_loop[]={&d_loop};
    assert(sf2_perk_mod_batch(&ps0.active,recs,b_loop,1,0,0,&runtime)==SF2_ANIM_RANGE);
    assert(fight.depth==0u && provoke.matched_used==0u);

    /* 9. Explicit removal (case 0xd): reevaluates optional base Frames, no undo, no Provoke, no ModExpires */
    Sf2PerkModRecord explicit_rec={.data=&d_prov_me,.expired=1,.source=1,.target=0,.elapsed_bits=0,.frames=99};
    ps0.active.records[ps0.active.count++]=&explicit_rec;
    assert(!sf2_perk_mod_sweep(&ps0.active,&runtime));
    assert(ps0.active.count==1u && explicit_rec.frames==4u && fight.retired.count==0u);

    puts("PASS Provoke safety: parser, Fight=0/1, disabled state, owner preservation, source=target, Player=Both, dynamic PerkState, depth limit, explicit removal");
}
