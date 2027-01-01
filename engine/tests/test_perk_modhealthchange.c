#include "sf2/perk_modifier.h"
#include "sf2/perk_handlers.h"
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
static uint32_t fbits(float f) { uint32_t x;memcpy(&x,&f,4);return x; }
int main(void) {
    /* 1. Parser: kind 12, retained=1, 0 attributes, exact PerFrameValue float, independent Frames/Name/Namespace/Player. */
    char num_buf[64];
    Sf2PerkParameter inputs[]={{T("perframevalue"),T("9.0")},{T("Value"),T("7.0")},{T("PerFrameValue"),T("-12.5")},{T("PerFrameValue"),T("0.9")}};
    Sf2PerkModPayload payload={.kind=999};
    Sf2PerkModRequest req={.tag=T("ModHealthChange"),.player=T("Enemy"),.name=T("Bleed"),.namespace_name=T("NS"),.frames=T("2"),
        .attributes=inputs,.count=4,.numeric_scratch=num_buf,.numeric_size=sizeof num_buf};
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,NULL,0));
    assert(payload.kind==12 && payload.player==2 && payload.retained==1 && payload.attribute_count==0);
    assert(payload.health_change_bits==fbits(-12.5f));
    assert(payload.name.length==5 && !memcmp(payload.name.data,"Bleed",5));

    /* Missing and empty PerFrameValue -> +0.0f without scratch. */
    Sf2PerkParameter empty_attr[]={{T("PerFrameValue"),T("")}};
    req=(Sf2PerkModRequest){.tag=T("ModHealthChange"),.player=T("Me"),.attributes=empty_attr,.count=1};
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,NULL,0));
    assert(payload.kind==12 && payload.player==1 && payload.retained==1 && payload.health_change_bits==0u);

    /* Original NaN grammar + atomic failure on missing/short scratch. */
    Sf2PerkParameter nan_attr[]={{T("PerFrameValue"),T("nan")}};
    req=(Sf2PerkModRequest){.tag=T("ModHealthChange"),.player=T("Me"),.attributes=nan_attr,.count=1,.numeric_scratch=num_buf,.numeric_size=sizeof num_buf};
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,NULL,0));
    assert(payload.health_change_bits==0xffc00000u);

    Sf2PerkModPayload saved=payload;
    req.numeric_scratch=NULL;req.numeric_size=0;
    assert(sf2_perk_mod_payload(&payload,&req,NULL,0,NULL,0)==SF2_ANIM_ARGUMENT && !memcmp(&saved,&payload,sizeof saved));
    req.numeric_scratch=num_buf;req.numeric_size=3;
    assert(sf2_perk_mod_payload(&payload,&req,NULL,0,NULL,0)==SF2_ANIM_RANGE && !memcmp(&saved,&payload,sizeof saved));

    /* 2. Runtime fixtures */
    uint32_t stats0[4]={0},stats1[4]={0};
    Sf2PerkModActor actors[2]={{.enemy=1,.is_player=1,.damage_perks=stats0,.damage_capacity=4},{.enemy=0,.is_player=0,.damage_perks=stats1,.damage_capacity=4}};
    Sf2PerkHealthActor hactors[2]={
        {.health_bits=fbits(50.0f),.max_health_bits=fbits(100.0f),.is_dead=165u,.damage_converter_bits=fbits(2.0f),.hit_player=0u},
        {.health_bits=fbits(30.0f),.max_health_bits=fbits(100.0f),.is_dead=0u,.damage_converter_bits=fbits(2.0f),.hit_player=1u},
    };
    Sf2PerkHealth health={.actors=hactors,.actor_count=2,.fight_type=1u};
    uint32_t rng=12345u;
    Sf2PerkConditionActor cactors[2]={{.parent=UINT32_MAX,.health_bits=fbits(1.0f),.is_player=1},{.parent=UINT32_MAX,.health_bits=fbits(1.0f),.is_player=0}};
    Sf2PerkConditionRuntime expr={.actors=cactors,.actor_count=2,.owner=0,.random_state=&rng,
        .workspace={scratch,sizeof scratch,1024,16},.first_output=first,.second_output=second,
        .output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkModRecord *active0[16],*pend0[16],pool0[16],*ns_refs[4][16],*ret_refs[16];
    Sf2PerkModNamespace ns_entries[4]={{T("NS"),{ns_refs[0],0,16}},{{0},{ns_refs[1],0,16}},{{0},{ns_refs[2],0,16}},{{0},{ns_refs[3],0,16}}};
    Sf2PerkModNamespaces namespaces={ns_entries,1,4};
    Sf2PerkNamespaceEntry ev_entries[16]={0};
    Sf2PerkEventNamespace ev_ns={ev_entries,0,16};
    Sf2PerkPredicateActor pactors[2]={{1,0,0},{0,0,0}};
    Sf2ItemText old0[16],local_names[16],ns_names[64];
    Sf2PerkModifierNamespace ns_views[8];
    Sf2PerkModPerkState ps0={.owner=0,.perk_identity=1,.enabled=1,.active={active0,0,16},.pending={pend0,0,16},
        .pool=pool0,.capacity=16,.old_names=old0,.old_capacity=16};
    Sf2PerkModPerkState *states[]={&ps0};
    Sf2PerkModParent parents[]={{1,0}};

    /* ModExpires handler checking live <Health> after the final expiring tick of ModHealthChange! */
    Sf2PerkEventFilter ev_filter={.namespace_name=T("NS"),.parent_perk=1};
    Sf2PerkPredicate ev_exp={.kind=SF2_PERK_EVENT_MOD_EXPIRES,.player=1,.value=11,.name=T("Regen"),.filter=&ev_filter};
    Sf2PerkConditionData hcond_data={.first=program("69"),.second=program("71"),.min_absent=0,.max_absent=0};
    Sf2PerkPredicate hcond={.kind=SF2_PERK_CONDITION_HEALTH,.player=1,.condition=&hcond_data};
    Sf2PerkModData d_after={.payload={.kind=5,.player=1,.retained=1,.tag=T("ModFlag"),.name=T("Saw70"),.frames=T("2")},
        .owner=0,.perk_id=77,.frames=program("2"),.perk_identity=1};
    Sf2PerkModData *exp_acts[]={&d_after};
    Sf2PerkModTrigger trigs[]={{.state=&ps0,.event_mask=(1u<<11),.events=&ev_exp,.event_count=1,.conditions=&hcond,.condition_count=1,.actions=exp_acts,.action_count=1}};
    Sf2PerkModFight fight={.event_namespace=&ev_ns,.actors=pactors,.actor_count=2,.states=states,.state_count=1,
        .triggers=trigs,.trigger_count=1,.retired={ret_refs,0,16},.local_names=local_names,.namespace_names=ns_names,
        .local_capacity=16,.namespace_capacity=64,.namespace_views=ns_views,.namespace_view_capacity=8,.parents=parents,.parent_count=1};
    Sf2PerkModRuntime runtime={.expressions=&expr,.actors=actors,.actor_count=2,.namespaces=&namespaces,
        .fight_present=1,.fight=&fight,.health=&health};

    /* 3. Apply registers retained ModHealthChange WITHOUT modifying HP! */
    Sf2PerkModData d_regen={.payload={.kind=12,.player=1,.retained=1,.tag=T("ModHealthChange"),.name=T("Regen"),.namespace_name=T("NS"),.frames=T("1"),.health_change_bits=fbits(10.0f)},
        .owner=0,.perk_id=77,.frames=program("1"),.perk_identity=1};
    Sf2PerkModData d_perm={.payload={.kind=12,.player=2,.retained=1,.tag=T("ModHealthChange"),.name=T("PermBleed"),.health_change_bits=fbits(-20.0f)},
        .owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModRecord recs[4];
    Sf2PerkModData *batch[]={&d_regen,&d_perm};
    assert(!sf2_perk_mod_batch(&ps0.active,recs,batch,2,0,0,&runtime));
    assert(ps0.active.count==2 && ns_entries[0].values.count==1);
    assert(hactors[0].health_bits==fbits(50.0f) && hactors[1].health_bits==fbits(30.0f)); /* Apply did NOT change HP! */

    /* Tick 1: d_regen (+10 -> 60, elapsed 0->1, not expired yet), d_perm (-20 -> 10, frames==0 stays forever). */
    assert(!sf2_perk_mod_tick(&ps0.active,&runtime));
    assert(hactors[0].health_bits==fbits(60.0f) && hactors[0].is_dead==165u);
    assert(hactors[1].health_bits==fbits(10.0f) && hactors[1].is_dead==0u);
    assert(ps0.active.count==2);

    /* Tick 2: d_regen (+10 -> 70 BEFORE expiring!) -> expires -> ModExpires sees HP=70 -> applies Saw70!
     * Note: d_regen was at index 0, so erasing index 0 shifts d_perm to index 0 and Saw70 is appended at index 1,
     * so captured-end index 1 visits Saw70 (not d_perm) on tick 2! */
    assert(!sf2_perk_mod_tick(&ps0.active,&runtime));
    assert(hactors[0].health_bits==fbits(70.0f) && fight.retired.count==1);
    assert(ps0.active.count==2 && ps0.active.records[0]->data==&d_perm && ps0.active.records[1]->data==&d_after);

    /* Tick 3: d_perm (-20 -> clamped +0.0f, is_dead = 1!). */
    assert(!sf2_perk_mod_tick(&ps0.active,&runtime));
    assert(hactors[1].health_bits==0u && hactors[1].is_dead==1u);

    /* ClearMods + sweep removes d_perm WITHOUT ticking HP again! */
    hactors[1].health_bits=fbits(25.0f);hactors[1].is_dead=0u;
    Sf2PerkModData d_clear={.payload={.kind=4,.player=1,.retained=0,.tag=T("ClearMods"),.name=T("PermBleed")},
        .owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModData *cbatch[]={&d_clear};
    assert(!sf2_perk_mod_batch(&ps0.active,&recs[2],cbatch,1,0,0,&runtime));
    assert(hactors[1].health_bits==fbits(25.0f) && hactors[1].is_dead==0u && ps0.active.count==1);

    /* Fight=0 tick skips 4a40ab44 even if health==NULL. */
    runtime.fight_present=0;runtime.health=NULL;
    assert(!sf2_perk_mod_batch(&ps0.active,&recs[3],&batch[1],1,0,0,&runtime));
    assert(!sf2_perk_mod_tick(&ps0.active,&runtime));

    puts("test_perk_modhealthchange OK");
    return 0;
}
