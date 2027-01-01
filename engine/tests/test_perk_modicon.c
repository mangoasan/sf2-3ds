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
    /* 1. Parser: kind 1, retained=1, 0 attributes, exact Image/Stack/ShowExpiration/ExpirationVer. */
    Sf2PerkParameter p_full[]={
        {T("image"),T("wrong")},
        {T("Image"),T("EnchantmentFrenzy_Blue")},
        {T("Stack"),T("FrenzyStack")},
        {T("ShowExpiration"),T("true")},
        {T("ExpirationVer"),T("-0x10")},
    };
    Sf2PerkModPayload payload={.kind=999};
    Sf2PerkModRequest req={.tag=T("ModIcon"),.player=T("Enemy"),.name=T("Icon"),.namespace_name=T("NS"),.frames=T("3"),
        .attributes=p_full,.count=5};
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,NULL,0));
    assert(payload.kind==1 && payload.player==2 && payload.retained==1 && payload.attribute_count==0);
    assert(payload.icon_image.length==22 && !memcmp(payload.icon_image.data,"EnchantmentFrenzy_Blue",22));
    assert(payload.icon_stack.length==11 && !memcmp(payload.icon_stack.data,"FrenzyStack",11));
    assert(payload.icon_show_expiration==1u && payload.icon_expiration_ver==0xfffffff0u);

    /* Exact pugixml as_bool: 1/t/T/y/Y -> 1; everything else (including " 1", "2", "", "0", "false") -> 0. */
    const char *truthy[]={"1","1abc","t","true","T","TRUE","y","yes","Y","YES"};
    for (size_t i=0;i<sizeof truthy/sizeof truthy[0];++i) {
        uint32_t v=99;
        assert(!sf2_perk_xml_bool((Sf2ItemText){truthy[i],strlen(truthy[i])},&v) && v==1u);
    }
    const char *falsy[]={"","0","2"," 1"," t","f","false","F","n","no","N","+1","-1"};
    for (size_t i=0;i<sizeof falsy/sizeof falsy[0];++i) {
        uint32_t v=99;
        assert(!sf2_perk_xml_bool((Sf2ItemText){falsy[i],strlen(falsy[i])},&v) && v==0u);
    }

    /* Absent attributes default to "", "", 0, 0. */
    req=(Sf2PerkModRequest){.tag=T("ModIcon"),.player=T("Both")};
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,NULL,0));
    assert(payload.kind==1 && payload.player==0 && payload.retained==1 && !payload.icon_image.length && !payload.icon_stack.length && !payload.icon_show_expiration && !payload.icon_expiration_ver);

    /* 2. Live runtime: PerkStart decrement + consumable use on apply ONLY, path resolution,
     * NULL panels/Fight=0 no-op, real 4a3f6888 first-match remove (active=0, fading=1), ModExpires! */
    Sf2PerkModActor actors[2]={{.enemy=1,.is_player=0x101u},{.enemy=0,.is_player=0x100u}};
    Sf2PerkStartEntry start_entries[4]={{T("OwnerPerk"),5u}};
    Sf2PerkStarts starts={start_entries,1,4};
    Sf2PerkStartEntry acct_entries[4]={{T("OwnerPerk"),9u}};
    Sf2PerkStartAccount acct={acct_entries,1};
    Sf2PerkModConsumable flags[1]={{T("OwnerPerk"),1u}};
    Sf2PerkModUse uses[8]={0};
    Sf2PerkModStartUsage usage={.flags=flags,.flag_count=1,.player_result_present=1,.time=321u,.uses=uses,.count=0,.capacity=8};
    uint32_t rng=12345u;
    Sf2PerkConditionRuntime expr={.owner=0,.starts=&starts,.start_account=&acct,.random_state=&rng,
        .workspace={scratch,sizeof scratch,1024,16},.first_output=first,.second_output=second,
        .output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};

    Sf2PerkIcon p_icons[4]={0},e_icons[4]={0};
    Sf2PerkIconAdd p_adds[8]={0},e_adds[8]={0};
    char p_buf[512]={0},e_buf[512]={0};
    Sf2PerkIconPanel p_panel={.icons=p_icons,.count=0,.capacity=4,.adds=p_adds,.add_count=0,.add_capacity=8,.path_buffer=p_buf,.path_used=0,.path_capacity=sizeof p_buf};
    Sf2PerkIconPanel e_panel={.icons=e_icons,.count=0,.capacity=4,.adds=e_adds,.add_count=0,.add_capacity=8,.path_buffer=e_buf,.path_used=0,.path_capacity=sizeof e_buf};
    Sf2PerkModEffects fx={&p_panel,&e_panel};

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
        .retired={ret_refs,0,16},.local_names=local_names,.namespace_names=ns_names,
        .local_capacity=16,.namespace_capacity=64,.namespace_views=ns_views,.namespace_view_capacity=8,.parents=parents,.parent_count=1};
    Sf2PerkModRuntime runtime={.expressions=&expr,.actors=actors,.actor_count=2,.namespaces=&namespaces,
        .fight_present=1,.fight=&fight,.start_usage=&usage,.effects=&fx};

    /* Apply two ModIcons: default icon on Me (Image="") and explicit Image on Enemy. */
    Sf2PerkModData d_me={
        .payload={.kind=1,.player=1,.retained=1,.tag=T("ModIcon"),.name=T("IconMe"),.namespace_name=T("NS"),.frames=T("1"),.icon_stack=T("StkA"),.icon_show_expiration=1u,.icon_expiration_ver=2u},
        .owner=0,.perk_id=77,.frames=program("1"),.perk_identity=1,.perk_name=T("OwnerPerk"),
        .perk_icon_dir=T("image/skills/"),.perk_default_icon=T("image/skills/IconAvenger.png"),
    };
    Sf2PerkModData d_en={
        .payload={.kind=1,.player=2,.retained=1,.tag=T("ModIcon"),.name=T("IconEn"),.frames=T("2"),.icon_image=T("EnchantmentStun_Red"),.icon_stack=T(""),.icon_show_expiration=0u,.icon_expiration_ver=0u},
        .owner=0,.perk_id=77,.frames=program("2"),.perk_identity=1,.perk_name=T("OwnerPerk"),
        .perk_icon_dir=T("image/skills/"),.perk_default_icon=T("image/skills/IconAvenger.png"),
    };
    Sf2PerkModRecord recs[6];
    Sf2PerkModData *batch[]={&d_me,&d_en};
    assert(!sf2_perk_mod_batch(&ps0.active,recs,batch,2,0,0,&runtime));
    assert(ps0.active.count==2 && ns_entries[0].values.count==1);
    /* PerkStart decremented TWICE (5 -> 3) and 2 consumable uses appended! */
    assert(start_entries[0].count==3u && usage.count==2u && uses[0].perk_id==77u && uses[0].time==321u);
    assert(p_panel.add_count==1 && p_adds[0].record==&recs[0]);
    assert(p_adds[0].icon_path.length==28 && !memcmp(p_adds[0].icon_path.data,"image/skills/IconAvenger.png",28));
    assert(p_adds[0].stack.length==4 && !memcmp(p_adds[0].stack.data,"StkA",4) && p_adds[0].show_expiration==1u && p_adds[0].expiration_ver==2u);
    assert(e_panel.add_count==1 && e_adds[0].record==&recs[1]);
    assert(e_adds[0].icon_path.length==36 && !memcmp(e_adds[0].icon_path.data,"image/skills/EnchantmentStun_Red.png",36));

    /* Wire duplicate icon widgets pointing to recs[0] on player panel + one on enemy panel for real 4a3f6888 removal! */
    p_icons[0]=(Sf2PerkIcon){.record=&recs[0],.pulse_count=0u,.active=1u,.fading=0u};
    p_icons[1]=(Sf2PerkIcon){.record=&recs[0],.pulse_count=0u,.active=1u,.fading=0u};
    p_panel.count=2;
    e_icons[0]=(Sf2PerkIcon){.record=&recs[1],.pulse_count=0u,.active=1u,.fading=0u};
    e_panel.count=1;

    /* Tick 1 (elapsed 0->1), Tick 2 (d_me expires -> 4a3f6888 sets ONLY FIRST matching p_icons[0] active=0, fading=1! NO PerkStart!). */
    assert(!sf2_perk_mod_tick(&ps0.active,&runtime));
    assert(!sf2_perk_mod_tick(&ps0.active,&runtime));
    assert(p_icons[0].active==0u && p_icons[0].fading==1u);
    assert(p_icons[1].active==1u && p_icons[1].fading==0u); /* first-match-only! */
    assert(start_entries[0].count==3u && usage.count==2u); /* undo did NOT call PerkStart! */
    assert(fight.retired.count==1 && ps0.active.count==1);

    /* Fight=0 tolerates NULL effects and Player="Both" (no PerkStart decrement either). */
    runtime.fight_present=0;runtime.effects=NULL;
    Sf2PerkModData d_both=d_me;d_both.payload.player=0;
    Sf2PerkModData *b_both[]={&d_both};
    assert(!sf2_perk_mod_batch(&ps0.active,&recs[2],b_both,1,0,0,&runtime));
    assert(start_entries[0].count==3u && usage.count==2u);

    /* Fight=1 + Player="Both": PerkStart commits BEFORE SF2_ANIM_RANGE on NULL target! */
    runtime.fight_present=1;runtime.effects=&fx;
    assert(sf2_perk_mod_batch(&ps0.active,&recs[3],b_both,1,0,0,&runtime)==SF2_ANIM_RANGE);
    assert(start_entries[0].count==2u && usage.count==3u);

    puts("test_perk_modicon OK");
    return 0;
}
