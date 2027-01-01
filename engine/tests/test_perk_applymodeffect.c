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
int main(void) {
    /* 1. Parser: kind 11, retained=0, 0 attributes, exact Type=="Pulse" -> 1, else 0. */
    Sf2PerkParameter p_pulse[]={{T("type"),T("Pulse")},{T("Type"),T("Pulse")},{T("Type"),T("Other")}};
    Sf2PerkModPayload payload={.kind=999};
    Sf2PerkModRequest req={.tag=T("ApplyModEffect"),.player=T("Enemy"),.name=T("Icon"),.namespace_name=T("NS"),.frames=T("3"),
        .attributes=p_pulse,.count=3};
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,NULL,0));
    assert(payload.kind==11 && payload.player==2 && payload.retained==0 && payload.attribute_count==0 && payload.effect_type==1u);
    assert(payload.name.length==4 && !memcmp(payload.name.data,"Icon",4));
    assert(payload.namespace_name.length==2 && !memcmp(payload.namespace_name.data,"NS",2));

    /* Case-sensitive, no whitespace trimming, first exact Type wins. */
    const char *non_pulse[]={"","pulse","PULSE","Pulse "," Pulse","Fade","Pulse2","Pul"};
    for (size_t i=0;i<sizeof non_pulse/sizeof non_pulse[0];++i) {
        Sf2PerkParameter a[]={{T("Type"),{non_pulse[i],strlen(non_pulse[i])}},{T("Type"),T("Pulse")}};
        req=(Sf2PerkModRequest){.tag=T("ApplyModEffect"),.player=T("Me"),.name=T("Icon"),.attributes=a,.count=2};
        assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,NULL,0));
        assert(payload.kind==11 && payload.retained==0 && payload.effect_type==0u);
    }
    req=(Sf2PerkModRequest){.tag=T("ApplyModEffect"),.player=T("Both")};
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,NULL,0));
    assert(payload.kind==11 && payload.player==0 && payload.retained==0 && payload.name.length==0 && payload.effect_type==0u);

    /* 2. Direct sf2_perk_mod_effect_apply: Fight=0, isPlayer raw byte, NULL panels, duplicates, wrap, error checks. */
    Sf2PerkModActor actors[2]={{.enemy=1,.is_player=0x101u},{.enemy=0,.is_player=0x100u}};
    Sf2PerkModRecord dummy0={0},dummy1={0},other={0};
    Sf2PerkIcon p_icons[3]={{.record=&dummy0,.pulse_count=0xffffffffu},{.record=&dummy1,.pulse_count=5u},{.record=&dummy0,.pulse_count=10u}};
    Sf2PerkIcon e_icons[2]={{.record=&dummy0,.pulse_count=7u},{.record=&dummy1,.pulse_count=2u}};
    Sf2PerkIconPanel p_panel={.icons=p_icons,.count=3,.capacity=3},e_panel={.icons=e_icons,.count=2,.capacity=2};
    Sf2PerkModEffects fx={&p_panel,&e_panel};

    /* Fight=0 tolerates NULL effects and UINT32_MAX target. */
    assert(!sf2_perk_mod_effect_apply(NULL,actors,2,0,UINT32_MAX,&dummy0,1u));
    assert(p_icons[0].pulse_count==0xffffffffu && p_icons[2].pulse_count==10u);

    /* Non-matching record leaves all icons untouched. */
    assert(!sf2_perk_mod_effect_apply(&fx,actors,2,1,0,&other,1u));
    assert(p_icons[0].pulse_count==0xffffffffu && p_icons[1].pulse_count==5u && p_icons[2].pulse_count==10u);

    /* Fight=1, target=0 (raw low8 is_player=1 -> player_panel): increments BOTH icons matching dummy0 with wrap! */
    assert(!sf2_perk_mod_effect_apply(&fx,actors,2,1,0,&dummy0,1u));
    assert(p_icons[0].pulse_count==0u && p_icons[1].pulse_count==5u && p_icons[2].pulse_count==11u);
    assert(e_icons[0].pulse_count==7u && e_icons[1].pulse_count==2u);

    /* Fight=1, target=1 (raw low8 is_player=0 -> enemy_panel): increments enemy icon matching dummy1. */
    assert(!sf2_perk_mod_effect_apply(&fx,actors,2,1,1,&dummy1,1u));
    assert(e_icons[0].pulse_count==7u && e_icons[1].pulse_count==3u);

    /* effect_type != 1 leaves pulse_count untouched; NULL panel is a safe no-op. */
    assert(!sf2_perk_mod_effect_apply(&fx,actors,2,1,0,&dummy0,0u));
    assert(p_icons[0].pulse_count==0u && p_icons[2].pulse_count==11u);
    Sf2PerkModEffects null_fx={NULL,NULL};
    assert(!sf2_perk_mod_effect_apply(&null_fx,actors,2,1,0,&dummy0,1u));
    assert(!sf2_perk_mod_effect_apply(&null_fx,actors,2,1,1,&dummy1,1u));
    assert(sf2_perk_mod_effect_apply(NULL,actors,2,1,0,&dummy0,1u)==SF2_ANIM_UNSUPPORTED);
    assert(sf2_perk_mod_effect_apply(&fx,actors,2,1,UINT32_MAX,&dummy0,1u)==SF2_ANIM_RANGE);

    /* 3. Runtime batch: local multi-match across targets, non-empty Namespace first-match-only + no-Fight insert,
     * empty Name exact match, ClearMods same-batch ordering, and partial-error preservation. */
    uint32_t rng=12345u;
    Sf2PerkConditionRuntime expr={.owner=0,.random_state=&rng,
        .workspace={scratch,sizeof scratch,1024,16},.first_output=first,.second_output=second,
        .output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkModRecord *active0[16],*ns_refs[4][16];
    Sf2PerkModState state={active0,0,16};
    Sf2PerkModNamespace ns_entries[4]={{T("NS"),{ns_refs[0],0,16}},{{0},{ns_refs[1],0,16}},{{0},{ns_refs[2],0,16}},{{0},{ns_refs[3],0,16}}};
    Sf2PerkModNamespaces namespaces={ns_entries,1,4};
    Sf2PerkModRuntime runtime={.expressions=&expr,.actors=actors,.actor_count=2,.namespaces=&namespaces,
        .fight_present=1,.effects=&fx};

    Sf2PerkModData d_flag_me={.payload={.kind=5,.player=1,.retained=1,.tag=T("ModFlag"),.name=T("Icon"),.namespace_name=T("NS")},.owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModData d_flag_en={.payload={.kind=5,.player=2,.retained=1,.tag=T("ModFlag"),.name=T("Icon"),.namespace_name=T("NS")},.owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModData d_flag_empty={.payload={.kind=5,.player=1,.retained=1,.tag=T("ModFlag"),.name=T("")},.owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModData d_flag_both={.payload={.kind=5,.player=0,.retained=1,.tag=T("ModFlag"),.name=T("Bad")},.owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModRecord recs[12];
    Sf2PerkModData *setup_batch[]={&d_flag_me,&d_flag_en,&d_flag_empty};
    assert(!sf2_perk_mod_batch(&state,recs,setup_batch,3,0,0,&runtime));
    assert(state.count==3 && ns_entries[0].values.count==2);

    /* Wire icon panels to the real active ModRecords recs[0..2]. */
    Sf2PerkIcon live_p[3]={{.record=&recs[0],.pulse_count=0u},{.record=&recs[2],.pulse_count=0u},{.record=&recs[0],.pulse_count=10u}};
    Sf2PerkIcon live_e[2]={{.record=&recs[1],.pulse_count=0u},{.record=&recs[0],.pulse_count=99u}};
    p_panel=(Sf2PerkIconPanel){.icons=live_p,.count=3,.capacity=3};
    e_panel=(Sf2PerkIconPanel){.icons=live_e,.count=2,.capacity=2};

    /* Empty Namespace: ApplyModEffect(Name="Icon", Player="Both") pulses BOTH recs[0] (Me->player_panel x2) AND recs[1] (Enemy->enemy_panel x1)! */
    Sf2PerkModData d_fx_local={.payload={.kind=11,.player=0,.retained=0,.tag=T("ApplyModEffect"),.name=T("Icon"),.effect_type=1u},.owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModData *b1[]={&d_fx_local};
    assert(!sf2_perk_mod_batch(&state,&recs[3],b1,1,0,0,&runtime));
    assert(live_p[0].pulse_count==1u && live_p[1].pulse_count==0u && live_p[2].pulse_count==11u);
    assert(live_e[0].pulse_count==1u && live_e[1].pulse_count==99u);
    assert(state.count==3); /* nonretained */

    /* Non-empty Namespace="NS": pulses ONLY the FIRST match recs[0] in NS, NOT recs[1]! */
    Sf2PerkModData d_fx_ns={.payload={.kind=11,.player=2,.retained=0,.tag=T("ApplyModEffect"),.name=T("Icon"),.namespace_name=T("NS"),.effect_type=1u},.owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModData *b2[]={&d_fx_ns};
    assert(!sf2_perk_mod_batch(&state,&recs[4],b2,1,0,0,&runtime));
    assert(live_p[0].pulse_count==2u && live_p[2].pulse_count==12u && live_e[0].pulse_count==1u);

    /* Non-empty Namespace miss inserts empty key EVEN when Fight==0, and does NOT fall back to local! */
    runtime.fight_present=0;runtime.effects=NULL;
    Sf2PerkModData d_fx_miss={.payload={.kind=11,.player=1,.retained=0,.tag=T("ApplyModEffect"),.name=T("Icon"),.namespace_name=T("NewNS"),.effect_type=1u},.owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModData *b3[]={&d_fx_miss};
    assert(!sf2_perk_mod_batch(&state,&recs[5],b3,1,0,0,&runtime));
    assert(namespaces.count==2 && ns_entries[1].name.length==5 && !memcmp(ns_entries[1].name.data,"NewNS",5) && ns_entries[1].values.count==0);

    /* Empty Name="" matches ONLY empty-named recs[2], NOT Icon! */
    runtime.fight_present=1;runtime.effects=&fx;
    Sf2PerkModData d_fx_empty={.payload={.kind=11,.player=1,.retained=0,.tag=T("ApplyModEffect"),.name=T(""),.effect_type=1u},.owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModData *b4[]={&d_fx_empty};
    assert(!sf2_perk_mod_batch(&state,&recs[6],b4,1,0,0,&runtime));
    assert(live_p[0].pulse_count==2u && live_p[1].pulse_count==1u && live_e[0].pulse_count==1u);

    /* Earlier writes survive a late error on a second matching record with target==UINT32_MAX. */
    Sf2PerkModData d_good_bad={.payload={.kind=5,.player=1,.retained=1,.tag=T("ModFlag"),.name=T("Bad")},.owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModData *b5[]={&d_good_bad,&d_flag_both};
    assert(!sf2_perk_mod_batch(&state,&recs[7],b5,2,0,0,&runtime));
    Sf2PerkIcon bad_p[1]={{.record=&recs[7],.pulse_count=4u}};
    p_panel=(Sf2PerkIconPanel){.icons=bad_p,.count=1,.capacity=1};
    Sf2PerkModData d_fx_bad={.payload={.kind=11,.player=1,.retained=0,.tag=T("ApplyModEffect"),.name=T("Bad"),.effect_type=1u},.owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModData *b6[]={&d_fx_bad};
    assert(sf2_perk_mod_batch(&state,&recs[9],b6,1,0,0,&runtime)==SF2_ANIM_RANGE);
    assert(bad_p[0].pulse_count==5u); /* recs[7] write survived recs[8]'s error */

    /* Explicit removal of a provided ApplyModEffect record reevaluates base Frames with no icon undo. */
    Sf2PerkModData d_fx_rem={.payload={.kind=11,.player=1,.retained=0,.tag=T("ApplyModEffect"),.name=T("Bad"),.frames=T("7"),.effect_type=1u},
        .owner=0,.perk_id=77,.frames=program("7"),.perk_identity=1};
    recs[10]=(Sf2PerkModRecord){&d_fx_rem,1u,0u,0u,0u,0u};
    state.records[state.count++]=&recs[10];
    runtime.fight_present=0;
    assert(!sf2_perk_mod_sweep(&state,&runtime));
    assert(recs[10].frames==7u && bad_p[0].pulse_count==5u);

    puts("test_perk_applymodeffect OK");
    return 0;
}
