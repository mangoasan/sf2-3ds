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
    /* 1. Parser: kind 14, retained=0, 0 attributes, exact DamagePart float, independent Frames/Name/Namespace/Player. */
    char num_buf[64];
    Sf2PerkParameter inputs[]={{T("damagepart"),T("9.0")},{T("Value"),T("7.0")},{T("DamagePart"),T("0.25")},{T("DamagePart"),T("0.9")}};
    Sf2PerkModPayload payload={.kind=999};
    Sf2PerkModRequest req={.tag=T("Lifesteal"),.player=T("Me"),.name=T("LS"),.namespace_name=T("NS"),.frames=T("3"),
        .attributes=inputs,.count=4,.numeric_scratch=num_buf,.numeric_size=sizeof num_buf};
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,NULL,0));
    assert(payload.kind==14 && payload.player==1 && payload.retained==0 && payload.attribute_count==0);
    assert(payload.lifesteal_damage_part_bits==fbits(0.25f));
    assert(payload.name.length==2 && !memcmp(payload.name.data,"LS",2));

    /* Missing and empty DamagePart -> +0.0f (no scratch required when empty/absent). */
    Sf2PerkParameter empty_attr[]={{T("DamagePart"),T("")}};
    req=(Sf2PerkModRequest){.tag=T("Lifesteal"),.player=T("Enemy"),.attributes=empty_attr,.count=1};
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,NULL,0));
    assert(payload.kind==14 && payload.player==2 && payload.retained==0 && payload.lifesteal_damage_part_bits==0u);

    /* Original NaN grammar: nan -> 0xffc00000, -nan -> 0x7fc00000, prefix 1+2 -> 1.0f. */
    Sf2PerkParameter nan_attr[]={{T("DamagePart"),T("nan")}};
    req=(Sf2PerkModRequest){.tag=T("Lifesteal"),.player=T("Me"),.attributes=nan_attr,.count=1,.numeric_scratch=num_buf,.numeric_size=sizeof num_buf};
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,NULL,0));
    assert(payload.lifesteal_damage_part_bits==0xffc00000u);

    Sf2PerkParameter pfx_attr[]={{T("DamagePart"),T("1+2")}};
    req.attributes=pfx_attr;
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,NULL,0));
    assert(payload.lifesteal_damage_part_bits==fbits(1.0f));

    /* Atomic failure when scratch is too small or NULL for nonempty DamagePart. */
    Sf2PerkModPayload saved=payload;
    req.numeric_scratch=NULL;req.numeric_size=0;
    assert(sf2_perk_mod_payload(&payload,&req,NULL,0,NULL,0)==SF2_ANIM_ARGUMENT && !memcmp(&saved,&payload,sizeof saved));
    req.numeric_scratch=num_buf;req.numeric_size=3;
    assert(sf2_perk_mod_payload(&payload,&req,NULL,0,NULL,0)==SF2_ANIM_RANGE && !memcmp(&saved,&payload,sizeof saved));

    /* 2. Direct sf2_perk_health_add and sf2_perk_lifesteal_apply edge cases. */
    uint32_t stats0[4]={0},stats1[4]={0};
    Sf2PerkModActor actors[2]={{.enemy=1,.is_player=1,.damage_perks=stats0,.damage_capacity=4},{.enemy=0,.is_player=0,.damage_perks=stats1,.damage_capacity=4}};
    Sf2PerkHitFields hits[2]={{.damage_bits=fbits(40.0f)},{.damage_bits=fbits(10.0f)}};
    Sf2PerkHealthActor hactors[2]={
        {.health_bits=fbits(50.0f),.max_health_bits=fbits(100.0f),.is_dead=165u,.damage_converter_bits=fbits(2.0f),.hit_player=0u},
        {.health_bits=fbits(80.0f),.max_health_bits=fbits(100.0f),.is_dead=0u,.damage_converter_bits=fbits(4.0f),.hit_player=1u},
    };
    Sf2PerkHealth health={.actors=hactors,.actor_count=2,.fight_type=0u};

    /* Fight=0: immediate no-op even with NULL health/hits and UINT32_MAX target/source. */
    assert(!sf2_perk_lifesteal_apply(NULL,actors,2,NULL,0u,UINT32_MAX,UINT32_MAX,fbits(0.5f)));

    /* Fight=1 with NULL health/hits -> SF2_ANIM_UNSUPPORTED; out-of-range target/hit_player -> SF2_ANIM_RANGE. */
    assert(sf2_perk_lifesteal_apply(NULL,actors,2,hits,1u,0u,0u,fbits(0.5f))==SF2_ANIM_UNSUPPORTED);
    assert(sf2_perk_lifesteal_apply(&health,actors,2,NULL,1u,0u,0u,fbits(0.5f))==SF2_ANIM_UNSUPPORTED);
    assert(sf2_perk_lifesteal_apply(&health,actors,2,hits,1u,0u,UINT32_MAX,fbits(0.5f))==SF2_ANIM_RANGE);

    /* Fight=1, fight_type=0 (Dojo/training): no HP change and no is_dead write. */
    assert(!sf2_perk_lifesteal_apply(&health,actors,2,hits,1u,0u,0u,fbits(0.5f)));
    assert(hactors[0].health_bits==fbits(50.0f) && hactors[0].is_dead==165u);

    /* Fight=1, fight_type=1: (0.25 * 40.0) * (conv[1]=4.0 / conv[0]=2.0) = 10.0 * 2.0 = +20.0 -> 70.0; alive preserves is_dead=165! */
    health.fight_type=1u;
    assert(!sf2_perk_lifesteal_apply(&health,actors,2,hits,1u,0u,0u,fbits(0.25f)));
    assert(hactors[0].health_bits==fbits(70.0f) && hactors[0].is_dead==165u);

    /* Clamp to max_health (100.0): +200.0 -> 100.0, preserves is_dead=165. */
    assert(!sf2_perk_lifesteal_apply(&health,actors,2,hits,1u,0u,0u,fbits(2.5f)));
    assert(hactors[0].health_bits==fbits(100.0f) && hactors[0].is_dead==165u);

    /* Negative drain clamps to +0.0f and writes is_dead=1. */
    assert(!sf2_perk_lifesteal_apply(&health,actors,2,hits,1u,0u,0u,fbits(-2.0f)));
    assert(hactors[0].health_bits==0u && hactors[0].is_dead==1u);

    /* -0.0f + -0.0f preserves -0.0f (0x80000000) and writes is_dead=1. */
    hactors[1].health_bits=0x80000000u;hactors[1].is_dead=0u;
    assert(!sf2_perk_health_add(&health,1u,0x80000000u));
    assert(hactors[1].health_bits==0x80000000u && hactors[1].is_dead==1u);

    /* NaN preserves NaN and does NOT write is_dead (ARM VCMPE movhi 0 / movls 1). */
    hactors[1].health_bits=fbits(50.0f);hactors[1].is_dead=42u;
    assert(!sf2_perk_lifesteal_apply(&health,actors,2,hits,1u,0u,1u,0xffc00000u));
    assert((hactors[1].health_bits & 0x7fffffffu) > 0x7f800000u && hactors[1].is_dead==42u);

    /* 3. Queue composition: SetHit -> Lifesteal -> Provoke with live <Health> Condition; explicit removal no-op. */
    hactors[0]=(Sf2PerkHealthActor){fbits(30.0f),fbits(100.0f),0u,fbits(2.0f),0u};
    hactors[1]=(Sf2PerkHealthActor){fbits(80.0f),fbits(100.0f),0u,fbits(2.0f),1u};
    hits[0].damage_bits=fbits(10.0f);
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
    Sf2PerkModFight fight={.event_namespace=&ev_ns,.actors=pactors,.actor_count=2,.states=states,.state_count=1,
        .retired={ret_refs,0,16},.local_names=local_names,.namespace_names=ns_names,.local_capacity=16,.namespace_capacity=64,
        .namespace_views=ns_views,.namespace_view_capacity=8,.parents=parents,.parent_count=1};

    Sf2PerkConditionData hcond_data={.first=program("50"),.second=program("60"),.min_absent=0,.max_absent=0};
    Sf2PerkPredicate hcond={.kind=SF2_PERK_CONDITION_HEALTH,.player=1,.condition=&hcond_data};
    Sf2PerkModData d_flag={.payload={.kind=5,.player=1,.retained=1,.tag=T("ModFlag"),.name=T("HealedOk"),.frames=T("2")},
        .owner=0,.perk_id=77,.frames=program("2"),.perk_identity=1};
    Sf2PerkModData *prov_acts[]={&d_flag};
    Sf2PerkProvokeTrigger ptrigs[]={{.perk_identity=1,.name=T("CheckHP"),.conditions=&hcond,.condition_count=1,.actions=prov_acts,.action_count=1}};
    uint32_t reg_actors[]={0u,1u};
    const Sf2PerkProvokeTrigger *matched[16];
    Sf2PerkProvoke provoke={.triggers=ptrigs,.trigger_count=1,.actor_entries=reg_actors,.actor_entry_count=2,
        .matched=matched,.matched_capacity=16};
    Sf2PerkModRuntime runtime={.expressions=&expr,.actors=actors,.actor_count=2,.namespaces=&namespaces,
        .fight_present=1,.fight=&fight,.hits=hits,.hit_actor=0u,.provoke=&provoke,.health=&health};

    /* SetHit Damage="50" -> Lifesteal DamagePart="0.5" (+25 -> HP 55.0) -> Provoke CheckHP (50 <= 55 <= 60 PASSES!) */
    Sf2PerkModAttribute hit_attr={T("Damage"),program("50")};
    Sf2PerkModData d_sethit={.payload={.kind=9,.player=1,.retained=0,.tag=T("SetHit"),.attribute_count=1,.hit_flags={0xffffffffu,0xffffffffu,0xffffffffu,0xffffffffu}},
        .owner=0,.perk_id=77,.attributes=&hit_attr,.perk_identity=1};
    Sf2PerkModData d_ls={.payload={.kind=14,.player=1,.retained=0,.tag=T("Lifesteal"),.frames=T("7"),.lifesteal_damage_part_bits=fbits(0.5f)},
        .owner=0,.perk_id=77,.frames=program("7"),.perk_identity=1};
    Sf2PerkModData d_prov={.payload={.kind=13,.player=1,.retained=0,.tag=T("Provoke"),.provoke_trigger=T("CheckHP")},
        .owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModRecord recs[3];
    Sf2PerkModData *batch[]={&d_sethit,&d_ls,&d_prov};
    assert(!sf2_perk_mod_batch(&ps0.active,recs,batch,3,0,0,&runtime));
    assert(recs[1].frames==7u);
    assert(hactors[0].health_bits==fbits(55.0f));
    assert(ps0.active.count==1 && ps0.active.records[0]->data==&d_flag);

    /* Explicit sweep removal of provided Lifesteal record: reevaluates Frames, no HP undo, no ModExpires. */
    Sf2PerkModRecord manual={.data=&d_ls,.expired=1,.source=0,.target=0,.elapsed_bits=0,.frames=99};
    ps0.active.records[ps0.active.count++]=&manual;
    assert(!sf2_perk_mod_sweep(&ps0.active,&runtime));
    assert(manual.frames==7u && hactors[0].health_bits==fbits(55.0f) && ps0.active.count==1 && fight.retired.count==0);

    puts("test_perk_lifesteal OK");
    return 0;
}
