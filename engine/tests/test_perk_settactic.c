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
    /* 1. Parser: kind 16, retained=0, 0 attributes, exact Name, ignores unknown attributes. */
    Sf2PerkParameter inputs[]={{T("Tactic"),T("Shogun")},{T("Value"),T("1")}},attrs[2]={0};
    Sf2PerkModPayload payload={.kind=999};
    Sf2PerkModRequest req={.tag=T("SetTactic"),.name=T("Shogun_Aggressive"),.attributes=inputs,.count=2};
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,0));
    assert(payload.kind==16 && payload.player==1 && payload.retained==0 && payload.attribute_count==0);
    assert(payload.name.length==17 && !memcmp(payload.name.data,"Shogun_Aggressive",17));

    req.player=T("Enemy");req.namespace_name=T("NS");req.frames=T("5");req.name=T("");
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,0));
    assert(payload.kind==16 && payload.player==2 && payload.retained==0 && payload.attribute_count==0 && payload.name.length==0);

    Sf2PerkModPayload saved=payload;
    req.frames=(Sf2ItemText){NULL,1};
    assert(sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,0)==SF2_ANIM_ARGUMENT && !memcmp(&saved,&payload,sizeof saved));

    /* 2. Direct sf2_perk_tactic_apply: linear first-match, duplicates, case sensitivity,
     * empty name, embedded NUL strlen behavior, fallback_handle 0 vs nonzero, handle=0 no-op,
     * NULL tactics UNSUPPORTED, out-of-range / UINT32_MAX RANGE. */
    Sf2PerkTacticEntry entries[]={
        {T("Standard"),1},
        {T("Lynx_Ranged"),5},
        {T("Shogun"),6},
        {T("Shogun_Aggressive"),7},
        {T("Titan_Aggressive"),8},
        {T("Lynx_Invisible"),12},
        {T("Titan_Aggressive"),13}, /* duplicate: first match (handle 8) must win! */
        {T("ZeroHandle"),0},        /* matching handle==0 must NOT overwrite! */
        {T(""),99},                 /* explicit empty tactic name */
    };
    uint32_t actor_tactics[2]={100u,200u};
    Sf2PerkTactics tactics={entries,sizeof entries/sizeof entries[0],0u,actor_tactics,2};

    /* NULL tactics -> SF2_ANIM_UNSUPPORTED */
    assert(sf2_perk_tactic_apply(NULL,0,T("Shogun"))==SF2_ANIM_UNSUPPORTED);
    /* Invalid text -> SF2_ANIM_ARGUMENT */
    assert(sf2_perk_tactic_apply(&tactics,0,(Sf2ItemText){NULL,1})==SF2_ANIM_ARGUMENT);
    /* NULL target (UINT32_MAX) / out-of-range -> SF2_ANIM_RANGE */
    assert(sf2_perk_tactic_apply(&tactics,UINT32_MAX,T("Shogun"))==SF2_ANIM_RANGE);
    assert(sf2_perk_tactic_apply(&tactics,2,T("Shogun"))==SF2_ANIM_RANGE);
    assert(actor_tactics[0]==100u && actor_tactics[1]==200u);

    /* Exact match updates target only */
    assert(!sf2_perk_tactic_apply(&tactics,0,T("Shogun_Aggressive")));
    assert(actor_tactics[0]==7u && actor_tactics[1]==200u);

    /* Duplicate name resolves to FIRST entry (8, not 13) */
    assert(!sf2_perk_tactic_apply(&tactics,1,T("Titan_Aggressive")));
    assert(actor_tactics[0]==7u && actor_tactics[1]==8u);

    /* Case-sensitive miss with fallback=0 preserves prior tactic */
    assert(!sf2_perk_tactic_apply(&tactics,0,T("shogun")));
    assert(!sf2_perk_tactic_apply(&tactics,0,T("Shogun ")));
    assert(!sf2_perk_tactic_apply(&tactics,0,T("Unknown")));
    assert(actor_tactics[0]==7u);

    /* Match with handle==0 skips write (strne) and preserves prior tactic */
    assert(!sf2_perk_tactic_apply(&tactics,0,T("ZeroHandle")));
    assert(actor_tactics[0]==7u);

    /* Embedded NUL truncates at first NUL, matching 4a42dcf4 strlen */
    static const char with_nul[]={'S','h','o','g','u','n','\0','X'};
    assert(!sf2_perk_tactic_apply(&tactics,0,(Sf2ItemText){with_nul,sizeof with_nul}));
    assert(actor_tactics[0]==6u);

    /* Empty name matches empty entry (handle 99) when present */
    assert(!sf2_perk_tactic_apply(&tactics,0,(Sf2ItemText){NULL,0}));
    assert(actor_tactics[0]==99u);

    /* Miss with non-zero fallback_handle writes fallback */
    tactics.fallback_handle=55u;
    assert(!sf2_perk_tactic_apply(&tactics,0,T("NoSuchTactic")));
    assert(actor_tactics[0]==55u);
    tactics.fallback_handle=0u;

    /* Empty entries vector with fallback=0 is a safe no-op; with fallback!=0 writes fallback */
    Sf2PerkTactics empty_tactics={NULL,0,0u,actor_tactics,2};
    assert(!sf2_perk_tactic_apply(&empty_tactics,1,T("Shogun")));
    assert(actor_tactics[1]==8u);
    empty_tactics.fallback_handle=77u;
    assert(!sf2_perk_tactic_apply(&empty_tactics,1,T("Shogun")));
    assert(actor_tactics[1]==77u);

    /* Bad entry name returns SF2_ANIM_ARGUMENT before mutating */
    Sf2PerkTacticEntry bad_entries[]={{T("Shogun"),6},{(Sf2ItemText){NULL,1},9}};
    Sf2PerkTactics bad_tactics={bad_entries,2,0u,actor_tactics,2};
    assert(sf2_perk_tactic_apply(&bad_tactics,0,T("Shogun"))==SF2_ANIM_ARGUMENT);
    assert(actor_tactics[0]==55u);

    /* 3. Batch execution: Fight=0/1 independent, nonretained, explicit removal reevaluates Frames without undo,
     * Player=Both (UINT32_MAX) fails safely while preserving earlier batch effects. */
    actor_tactics[0]=10u;actor_tactics[1]=20u;
    Sf2PerkModActor actors[2]={{.enemy=1,.is_player=1},{.enemy=0,.is_player=0}};
    uint32_t rng=42u;
    Sf2PerkConditionRuntime expr={.random_state=&rng,.workspace={scratch,sizeof scratch,1024,16},
        .first_output=first,.second_output=second,.output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkModRecord *active_refs[8],*ns_refs[8],*ret_refs[8],pool[8];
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
    Sf2PerkModRuntime runtime={.expressions=&expr,.actors=actors,.actor_count=2,.namespaces=&namespaces,.fight_present=0,.fight=&fight,.hit_actor=UINT32_MAX,.tactics=&tactics};

    Sf2PerkModData d_me={.payload={.kind=16,.player=1,.retained=0,.tag=T("SetTactic"),.name=T("Lynx_Invisible"),.frames=T("3")},
        .owner=0,.perk_id=77,.frames=program("3"),.perk_identity=1};
    Sf2PerkModData d_enemy={.payload={.kind=16,.player=2,.retained=0,.tag=T("SetTactic"),.name=T("Shogun_Aggressive"),.frames=T("4")},
        .owner=0,.perk_id=77,.frames=program("4"),.perk_identity=1};
    Sf2PerkModData d_both={.payload={.kind=16,.player=0,.retained=0,.tag=T("SetTactic"),.name=T("Lynx_Ranged")},
        .owner=0,.perk_id=77,.perk_identity=1};

    /* Works with Fight=0! Nonretained -> ps.active stays empty, NS stays empty. */
    Sf2PerkModRecord recs[4];
    Sf2PerkModData *b1[]={&d_me,&d_enemy};
    assert(!sf2_perk_mod_batch(&ps.active,recs,b1,2,0,1,&runtime));
    assert(ps.active.count==0 && ns_entries[0].values.count==0);
    assert(actor_tactics[0]==12u && actor_tactics[1]==7u && recs[0].frames==3u && recs[1].frames==4u);

    /* Late error (Player="Both" -> UINT32_MAX) preserves earlier batch effect! */
    runtime.fight_present=1;
    Sf2PerkModData d_ok={.payload={.kind=16,.player=1,.retained=0,.tag=T("SetTactic"),.name=T("Lynx_Ranged")},
        .owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModData *b2[]={&d_ok,&d_both};
    assert(sf2_perk_mod_batch(&ps.active,recs+2,b2,2,0,1,&runtime)==SF2_ANIM_RANGE);
    assert(actor_tactics[0]==5u && actor_tactics[1]==7u);

    /* Explicit removal of a provided indexed record (case 0x10): reevaluates Frames, NO tactic undo, NO ModExpires! */
    Sf2PerkModRecord explicit_rec={.data=&d_me,.expired=1,.source=1,.target=0,.elapsed_bits=0,.frames=99};
    ps.active.records[0]=&explicit_rec;ps.active.count=1;
    assert(!sf2_perk_mod_sweep(&ps.active,&runtime));
    assert(ps.active.count==0 && explicit_rec.frames==3u && actor_tactics[0]==5u && fight.retired.count==0);

    puts("PASS SetTactic safety: parser, linear first-match, duplicates, embedded NUL, fallback 0/nonzero, handle=0 no-op, Fight=0/1, nonretained, explicit removal, late error");
}
