#include "sf2/perk_modifier.h"
#include "sf2/perk_context.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdalign.h>
#define T(s) ((Sf2ItemText){s,sizeof(s)-1})
static alignas(max_align_t) char store[8][65536],scratch[262144],numeric[65536];
static char first[8192],second[8192];
static unsigned used;
static Sf2PerkStringProgram program(const char *text) {
    assert(used<8);
    Sf2PerkStringProgram p={0};
    Sf2PerkStringWorkspace w={store[used++],65536,1024,16};
    assert(!sf2_perk_string_compile(&p,(Sf2ItemText){text,strlen(text)},&w));
    return p;
}
typedef struct { Sf2PerkModRuntime *runtime; Sf2PerkContext *ctx; } LiveCtx;
static Sf2AnimResult resolve(void *opaque,uint32_t owner,const Sf2PerkStringQuery *q,char *out,size_t cap,size_t *length) {
    LiveCtx *b=opaque;
    Sf2PerkModRuntime *r=b->runtime;
    Sf2PerkContext *ctx=b->ctx;
    Sf2PerkActorQueries *actors=(Sf2PerkActorQueries *)ctx->queries.actors;
    for (size_t i=0;i<r->actor_count;++i) {
        actors[i].attributes=r->actors[i].attributes;
        actors[i].attribute_count=(uint32_t)r->actors[i].count;
        if (r->variables) {
            actors[i].variables=r->variables[i].values;
            actors[i].variable_count=(uint32_t)r->variables[i].count;
        }
    }
    if (r->hits && r->hit_actor<r->actor_count && ctx->hit.present) {
        ctx->hit.damage=r->hits[r->hit_actor].damage_bits;
        ctx->hit.block=r->hits[r->hit_actor].block;
        ctx->hit.critical=r->hits[r->hit_actor].critical;
        ctx->hit.shock=r->hits[r->hit_actor].shock;
    }
    ctx->queries.numbers.me=owner;
    ctx->random_state=*r->expressions->random_state;
    Sf2AnimResult s=sf2_perk_context_resolve(ctx,q,out,cap,length);
    *r->expressions->random_state=ctx->random_state;
    return s;
}
int main(void) {
    /* 1. Parser: absent=-1, present empty=0, hex/saturation, optional Damage, atomic errors. */
    Sf2PerkParameter attrs[2]={0};
    Sf2PerkModPayload payload={.kind=999};
    Sf2PerkModRequest req={.tag=T("SetHit")};
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,0));
    assert(payload.kind==9 && !payload.retained && !payload.attribute_count);
    assert(payload.hit_flags[0]==0xffffffffu && payload.hit_flags[1]==0xffffffffu && payload.hit_flags[2]==0xffffffffu && payload.hit_flags[3]==0xffffffffu);

    Sf2PerkParameter empties[]={{T("Critical"),T("")},{T("Block"),T("   ")},{T("Shock"),T("abc")},{T("Disarm"),T("+0x10")},{T("Damage"),T("")}};
    req.attributes=empties;req.count=5;
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,0));
    assert(!payload.attribute_count && !payload.hit_flags[0] && !payload.hit_flags[1] && !payload.hit_flags[2] && !payload.hit_flags[3]);

    Sf2PerkParameter full[]={{T("Critical"),T("0x10")},{T("Critical"),T("0")},{T("Block"),T("-0x10")},{T("Shock"),T("2147483648")},{T("Disarm"),T("-2147483649")},{T("Damage"),T("?Hit[].Damage+1")},{T("Damage"),T("99")}};
    req.attributes=full;req.count=7;
    Sf2PerkModPayload saved=payload;
    assert(sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,0)==SF2_ANIM_RANGE && !memcmp(&saved,&payload,sizeof saved));
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,1));
    assert(payload.attribute_count==1 && attrs[0].value.data==full[5].value.data);
    assert(payload.hit_flags[0]==16u && payload.hit_flags[1]==0xfffffff0u && payload.hit_flags[2]==0x7fffffffu && payload.hit_flags[3]==0x80000000u);

    saved=payload;full[0].value=(Sf2ItemText){NULL,1};
    assert(sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,1)==SF2_ANIM_ARGUMENT && !memcmp(&saved,&payload,sizeof saved));

    /* 2. Live source mutation, independent owner/incoming/source, null target, double conversion, live Hit/Namespace, statistics. */
    uint32_t random_state=12345u;
    uint32_t stat0[4]={0},stat1[4]={0};
    Sf2PerkModActor actors[2]={{.enemy=1,.is_player=256,.damage_perks=stat0,.damage_capacity=4},{.enemy=0,.is_player=165,.damage_perks=stat1,.damage_capacity=4}};
    Sf2PerkNamedNumber v0[2]={{T("A"),0x40000000}},v1[2]={{T("A"),0x40a00000}};
    Sf2PerkModVariables variables[2]={{v0,1,2},{v1,1,2}};
    Sf2PerkHitFields hits[2]={{0x3f800000u,0x40000000u,0xa5u,0x5au,0xffu,0x11u},{0x40800000u,0x40a00000u,0x01u,0x00u,0x00u,0x00u}};
    Sf2PerkActorNumbers numbers[2]={{.enemy=1,.parent=UINT32_MAX},{.enemy=0,.parent=UINT32_MAX}};
    Sf2PerkActorQueries qactors[2]={0};
    Sf2PerkContext ctx={.queries={.numbers={.actors=numbers,.actor_count=2},.actors=qactors,.actor_count=2,.fight_present=1},
        .hit={.present=1,.player=1,.enemy=0,.block=1,.critical=0,.shock=0,.damage=0x40800000u,.base_damage=0x41200000u,.block_attribute=10,.critical_attribute=20,.block_scale=0x3dcccccd,.critical_scale=0x3dcccccd}};
    Sf2PerkConditionRuntime expr={.resolve=resolve,.random_state=&random_state,.workspace={scratch,sizeof scratch,1024,16},
        .first_output=first,.second_output=second,.output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkNamespaceEntry ns_entries[8]={
        {.key=T("Critical"),.kind=SF2_PERK_NS_BYTE,.word=0},
        {.key=T("Shock"),.kind=SF2_PERK_NS_BYTE,.word=0},
        {.key=T("Block"),.kind=SF2_PERK_NS_BYTE,.word=1},
        {.key=T("Damage"),.kind=SF2_PERK_NS_FLOAT,.word=0x40800000u},
        {.key=T("Defense"),.kind=SF2_PERK_NS_TEXT,.text=T("Body")}
    };
    Sf2PerkEventNamespace ens={ns_entries,5,8};
    Sf2PerkModParent parents[2]={{1,1},{2,0}};
    Sf2PerkModFight fight={.event_namespace=&ens,.parents=parents,.parent_count=2};
    Sf2PerkModRuntime runtime={.expressions=&expr,.actors=actors,.actor_count=2,.fight_present=1,.fight=&fight,.variables=variables,.hits=hits,.hit_actor=1};
    LiveCtx live={&runtime,&ctx};expr.resolve_context=&live;

    /* SetHit with Player="Both" (null target), source=1, owner=1 (is_player=165):
     * Critical=1, Block=0, Shock=-5 (untouched), Disarm=2, Damage="?Hit[].Damage+?Hit[].Critical"
     * Critical/Block are written BEFORE Damage evaluates, so ?Hit[].Critical is 1!
     * Hit.Damage was 4.0 -> 4.0 + 1 = 5.0 (0x40a00000) written to both raw_damage_bits and damage_bits! */
    Sf2PerkModAttribute dmg_attr[1]={{.name=T("Damage"),.expression=program("?Hit[].Damage+?Hit[].Critical")}};
    Sf2PerkModData sh1={.payload={.kind=9,.player=0,.retained=0,.tag=T("SetHit"),.frames=T("?Variable[A]+1"),.attribute_count=1,.hit_flags={1u,0u,0xfffffffbu,2u}},
        .owner=0,.perk_id=77,.frames=program("?Variable[A]+1"),.attributes=dmg_attr,.perk_identity=1};
    /* Second SetHit in same batch: Critical=0 excludes statistics; Damage="-nan" canonicalizes to 0x7fc00000. */
    Sf2PerkModAttribute nan_attr[1]={{.name=T("Damage"),.expression=program("-nan")}};
    Sf2PerkModData sh2={.payload={.kind=9,.player=1,.retained=0,.tag=T("SetHit"),.attribute_count=1,.hit_flags={0u,0xffffffffu,0xffffffffu,0xffffffffu}},
        .owner=1,.perk_id=88,.attributes=nan_attr,.perk_identity=1};
    Sf2PerkModRecord recs[4],*active_refs[4];Sf2PerkModState active={active_refs,0,4};
    Sf2PerkModData *batch1[]={&sh1};
    assert(!sf2_perk_mod_batch(&active,recs,batch1,1,0,1,&runtime));
    assert(!active.count && recs[0].frames==6);
    assert(hits[1].critical==1 && hits[1].block==0 && hits[1].shock==0 && hits[1].disarm==1);
    assert(hits[1].raw_damage_bits==0x40a00000u && hits[1].damage_bits==0x40a00000u);
    assert(hits[0].critical==0x5au && hits[0].damage_bits==0x3f800000u); /* incoming untouched */
    assert(actors[1].damage_count==1 && stat1[0]==77u && !actors[0].damage_count);
    /* Live Fight.Namespace reflected source=1 (hit_actor=1) without inserting extra keys. */
    assert(ens.count==5 && ns_entries[0].word==1 && ns_entries[2].word==0 && ns_entries[3].word==0x40a00000u);

    /* Now run sh2 (Critical=0 -> NO stats for perk_id 88, Critical->0, Damage->0x7fc00000). */
    Sf2PerkModData *batch2[]={&sh2};
    assert(!sf2_perk_mod_batch(&active,recs,batch2,1,0,1,&runtime));
    assert(hits[1].critical==0 && hits[1].raw_damage_bits==0x7fc00000u && hits[1].damage_bits==0x7fc00000u);
    assert(actors[1].damage_count==1 && stat1[0]==77u);
    assert(ns_entries[0].word==0 && ns_entries[3].word==0x7fc00000u);

    /* Critical absent (-1) with owner=1 (is_player=165) DOES append perk_id=91; owner=0 (is_player=256) does NOT. */
    Sf2PerkModData sh_absent={.payload={.kind=9,.player=1,.retained=0,.tag=T("SetHit"),.hit_flags={0xffffffffu,0xffffffffu,0xffffffffu,0xffffffffu}},
        .owner=1,.perk_id=91,.perk_identity=1};
    Sf2PerkModData *batch3[]={&sh_absent};
    assert(!sf2_perk_mod_batch(&active,recs,batch3,1,0,1,&runtime));
    assert(actors[1].damage_count==2 && stat1[1]==91u);
    sh_absent.perk_id=92;sh_absent.perk_identity=2; /* owner=0 -> is_player=256 -> low8=0 -> no append */
    assert(!sf2_perk_mod_batch(&active,recs,batch3,1,0,1,&runtime));
    assert(actors[1].damage_count==2);

    /* Explicit indexed sweep reevaluates Frames, does NOT undo Hit fields or stats. */
    runtime.fight_present=0;
    recs[0]=(Sf2PerkModRecord){&sh1,1,1,0,0,99};active_refs[0]=&recs[0];active.count=1;
    assert(!sf2_perk_mod_sweep(&active,&runtime) && !active.count && recs[0].frames==6);
    assert(hits[1].critical==0 && hits[1].damage_bits==0x7fc00000u && actors[1].damage_count==2);
    runtime.fight_present=1;

    /* Late error: bad Damage RPN preserves earlier flag writes; NULL hits returns UNSUPPORTED. */
    Sf2PerkModAttribute bad_attr[1]={{.name=T("Damage"),.expression=program("abc")}};
    Sf2PerkModData sh_bad={.payload={.kind=9,.player=1,.retained=0,.tag=T("SetHit"),.attribute_count=1,.hit_flags={1u,1u,1u,0u}},
        .owner=1,.perk_id=93,.attributes=bad_attr,.perk_identity=1};
    Sf2PerkModData *batch_bad[]={&sh_bad};
    assert(sf2_perk_mod_batch(&active,recs,batch_bad,1,0,1,&runtime)==SF2_ANIM_FORMAT);
    assert(hits[1].critical==1 && hits[1].block==1 && hits[1].shock==1 && hits[1].disarm==0);
    assert(ns_entries[0].word==1 && ns_entries[1].word==1 && ns_entries[2].word==1);
    assert(actors[1].damage_count==2); /* stats not reached after Damage error */

    runtime.hits=NULL;
    assert(sf2_perk_mod_batch(&active,recs,batch3,1,0,1,&runtime)==SF2_ANIM_UNSUPPORTED);

    /* 3. Real HitPreCrit/HitPostCrit/PostHit delivery via sf2_perk_mod_deliver. */
    runtime.hits=hits;hits[1]=(Sf2PerkHitFields){0x41200000u,0x41200000u,1u,0u,0u,0u};
    ns_entries[0].word=0;ns_entries[1].word=0;ns_entries[2].word=1;ns_entries[3].word=0x41200000u;
    Sf2PerkPredicateActor pactors[2]={{1,0,0},{0,0,0}};
    Sf2PerkModRecord pool0[8],pool1[8],*a0[8],*p0[8],*a1[8],*p1[8],*ret[8];
    Sf2ItemText old0[4],old1[4],ln[8],nn[8];
    Sf2PerkModifierNamespace nv[4];
    Sf2PerkModNamespace ns_map[4]={0};Sf2PerkModNamespaces namespaces={ns_map,0,4};runtime.namespaces=&namespaces;
    Sf2PerkModPerkState ps0={.owner=0,.perk_identity=2,.enabled=1,.active={a0,0,8},.pending={p0,0,8},.pool=pool0,.capacity=8,.old_names=old0,.old_capacity=4};
    Sf2PerkModPerkState ps1={.owner=1,.perk_identity=1,.enabled=1,.active={a1,0,8},.pending={p1,0,8},.pool=pool1,.capacity=8,.old_names=old1,.old_capacity=4};
    Sf2PerkModPerkState *states[]={&ps0,&ps1};
    Sf2PerkEventFilter hf={.block=1,.critical=0xffffffffu,.shock=0xffffffffu,.damage_min_bits=0xbf800000u,.damage_max_bits=0xbf800000u};
    Sf2PerkPredicate ev_pre={.kind=SF2_PERK_EVENT_HIT,.player=2,.value=5,.filter=&hf};
    Sf2PerkEventFilter hf2={.block=0,.critical=1,.shock=0xffffffffu,.damage_min_bits=0x41a00000u,.damage_max_bits=0xbf800000u};
    Sf2PerkPredicate ev_post={.kind=SF2_PERK_EVENT_HIT,.player=1,.value=6,.filter=&hf2};
    Sf2PerkModAttribute mul_attr[1]={{.name=T("Damage"),.expression=program("?Hit[].Damage*3")}};
    Sf2PerkModData sh_deliv={.payload={.kind=9,.player=1,.retained=0,.tag=T("SetHit"),.attribute_count=1,.hit_flags={1u,0u,0xffffffffu,0xffffffffu}},
        .owner=0,.perk_id=77,.attributes=mul_attr,.perk_identity=2};
    Sf2PerkModData sh_post={.payload={.kind=9,.player=1,.retained=0,.tag=T("SetHit"),.hit_flags={0xffffffffu,0xffffffffu,1u,1u}},
        .owner=1,.perk_id=99,.perk_identity=1};
    Sf2PerkModData *act_pre[]={&sh_deliv},*act_post[]={&sh_post};
    Sf2PerkModTrigger triggers[2]={
        {.state=&ps0,.event_mask=1u<<5,.events=&ev_pre,.event_count=1,.actions=act_pre,.action_count=1},
        {.state=&ps1,.event_mask=1u<<6,.events=&ev_post,.event_count=1,.actions=act_post,.action_count=1}
    };
    fight=(Sf2PerkModFight){.event_namespace=&ens,.actors=pactors,.actor_count=2,.states=states,.state_count=2,
        .triggers=triggers,.trigger_count=2,.retired={ret,0,8},.local_names=ln,.namespace_names=nn,
        .local_capacity=8,.namespace_capacity=8,.namespace_views=nv,.namespace_view_capacity=4,.parents=parents,.parent_count=2};
    /* Fire HitPreCrit (code=5) with emitter=1: Trigger 0 (owner=0, Player=Enemy) matches Block=1, mutates source=1 Hit -> Critical=1, Block=0, Damage=30. */
    assert(!sf2_perk_mod_deliver(&runtime,1,5));
    assert(hits[1].critical==1 && hits[1].block==0 && hits[1].damage_bits==0x41f00000u && hits[1].raw_damage_bits==0x41f00000u);
    /* Fire HitPostCrit (code=6) with emitter=1: Trigger 1 matches updated Block=0, Critical=1, Damage>=20 -> sets Shock=1, Disarm=1 and appends perk_id=99. */
    assert(!sf2_perk_mod_deliver(&runtime,1,6));
    assert(hits[1].shock==1 && hits[1].disarm==1 && actors[1].damage_count==3 && stat1[2]==99u);
    assert(sf2_perk_mod_deliver(&runtime,1,2)==SF2_ANIM_UNSUPPORTED);
    puts("PASS SetHit safety: atomic parser, absent vs empty, source writes, double conversion, statistics, live Hit/Namespace, Hit delivery and late errors");
}
