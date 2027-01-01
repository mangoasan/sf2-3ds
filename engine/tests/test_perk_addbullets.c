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
    if (r->magic && r->magic->actors && r->magic->actor_count==r->actor_count && ctx->queries.numbers.actors) {
        Sf2PerkActorNumbers *nums=(Sf2PerkActorNumbers *)ctx->queries.numbers.actors;
        for (size_t i=0;i<r->actor_count;++i) {
            nums[i].magic_charge_bits=r->magic->actors[i].charge_bits;
            nums[i].magic_bullet=r->magic->actors[i].magic_bullet;
        }
    }
    ctx->queries.numbers.me=owner;
    ctx->random_state=*r->expressions->random_state;
    Sf2AnimResult s=sf2_perk_context_resolve(ctx,q,out,cap,length);
    *r->expressions->random_state=ctx->random_state;
    return s;
}
int main(void) {
    /* 1. Parser: kind 7, retained=0, exact BulletType (empty when absent), unconditional {"Value", text}. */
    Sf2PerkParameter attrs[2]={0};
    Sf2PerkModPayload payload={.kind=999};
    Sf2PerkModRequest req={.tag=T("AddBullets")};
    Sf2PerkModPayload saved=payload;
    assert(sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,0)==SF2_ANIM_RANGE && !memcmp(&saved,&payload,sizeof saved));
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,1));
    assert(payload.kind==7 && payload.player==1 && !payload.retained && payload.attribute_count==1);
    assert(!payload.bullet_type.length);
    assert(attrs[0].name.length==5 && !memcmp(attrs[0].name.data,"Value",5) && !attrs[0].value.length);

    /* Exact BulletType and Value; wrong-case / aliases ignored; first duplicate wins. */
    Sf2PerkParameter inputs[]={
        {T("Type"),T("MagicBullet")},{T("bulletType"),T("MagicBullet")},
        {T("BulletType"),T("MagicBullet")},{T("BulletType"),T("RaidChargeBullet")},
        {T("value"),T("9")},{T("Count"),T("8")},
        {T("Value"),T("-1")},{T("Value"),T("5")},
    };
    req.player=T("Enemy");req.name=T("AB");req.namespace_name=T("NS");req.frames=T("3");req.attributes=inputs;req.count=8;
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,1));
    assert(payload.kind==7 && payload.player==2 && !payload.retained && payload.attribute_count==1);
    assert(payload.bullet_type.data==inputs[2].value.data && payload.bullet_type.length==11);
    assert(attrs[0].value.data==inputs[6].value.data && attrs[0].value.length==2);

    saved=payload;inputs[2].value=(Sf2ItemText){NULL,1};
    assert(sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,1)==SF2_ANIM_ARGUMENT && !memcmp(&saved,&payload,sizeof saved));

    /* 2. Direct sf2_perk_add_bullets_apply: MagicBullet vs non-MagicBullet, spends wrap, signed clamp, parent chain, isPlayer, 97..100 clamp. */
    Sf2PerkModActor actors[2]={{.enemy=1,.is_player=1},{.enemy=0,.is_player=256}};
    Sf2PerkMagicActor magics[2]={{UINT32_MAX,0x3f7c28f6u,0u,0u},{UINT32_MAX,0x3f000000u,1u,5u}}; /* 0.985f, 0.5f */
    Sf2PerkCooldownIndicator inds[2]={{0x41200000u,0x41980000u,0x42140000u},{0x41a00000u,0x41a80000u,0x42200000u}};
    Sf2PerkMagicListener listeners[2]={{0,&inds[0]},{0,&inds[1]}};
    Sf2PerkMagic magic={.actors=magics,.actor_count=2,.listeners=listeners,.listener_count=2};

    /* Non-MagicBullet (RaidChargeBullet, empty, wrong case, trailing space) is a no-op AND tolerates NULL magic & NULL target! */
    assert(!sf2_perk_add_bullets_apply(NULL,NULL,0,UINT32_MAX,T("RaidChargeBullet"),1u));
    assert(!sf2_perk_add_bullets_apply(NULL,NULL,0,UINT32_MAX,T(""),0xffffffffu));
    assert(!sf2_perk_add_bullets_apply(&magic,actors,2,UINT32_MAX,T("magicbullet"),1u));
    assert(!sf2_perk_add_bullets_apply(&magic,actors,2,0,T("MagicBullet "),1u));
    assert(magics[0].magic_bullet==0u && magics[0].magic_spends==0u && inds[0].target_bits==0x42140000u);
    assert(sf2_perk_add_bullets_apply(&magic,actors,2,0,(Sf2ItemText){NULL,1},1u)==SF2_ANIM_ARGUMENT);

    /* MagicBullet +0 on charge=0.985f: spends unchanged, bullet=0, notifies 98.5 -> 97.0f visual clamp, rate untouched! */
    assert(!sf2_perk_add_bullets_apply(&magic,actors,2,0,T("MagicBullet"),0u));
    assert(magics[0].magic_bullet==0u && magics[0].magic_spends==0u && magics[0].charge_bits==0x3f7c28f6u);
    assert(inds[0].rate_bits==0x41980000u && inds[0].target_bits==0x42c20000u && inds[1].target_bits==0x42c20000u);

    /* MagicBullet +3 -> 4a496dd0 writes 3, 4a496e1c clamps signed >1 -> 1, notifies 1.0 -> 100.0f! */
    assert(!sf2_perk_add_bullets_apply(&magic,actors,2,0,T("MagicBullet"),3u));
    assert(magics[0].magic_bullet==1u && magics[0].magic_spends==0u && inds[0].target_bits==0x42c80000u);

    /* MagicBullet -1 (0xffffffff): increments magic_spends (0->1), bullet 1->0, notifies charge 0.985 -> 97.0f! */
    assert(!sf2_perk_add_bullets_apply(&magic,actors,2,0,T("MagicBullet"),0xffffffffu));
    assert(magics[0].magic_bullet==0u && magics[0].magic_spends==1u && inds[0].target_bits==0x42c20000u);

    /* Negative count (-2) is NOT clamped by 4a496e1c; magic_spends wraps 0xffffffff -> 0; notifies 1.0f because count != 0! */
    magics[0].magic_spends=0xffffffffu;magics[0].charge_bits=0x3e800000u;inds[0].target_bits=0u;
    assert(!sf2_perk_add_bullets_apply(&magic,actors,2,0,T("MagicBullet"),0xfffffffeu));
    assert(magics[0].magic_bullet==0xfffffffeu && magics[0].magic_spends==0u && inds[0].target_bits==0x42c80000u);

    /* Signed overflow: 0x7fffffff + 1 -> 0x80000000 (signed negative -> NOT clamped!). */
    magics[0].magic_bullet=0x7fffffffu;magics[0].magic_spends=10u;
    assert(!sf2_perk_add_bullets_apply(&magic,actors,2,0,T("MagicBullet"),1u));
    assert(magics[0].magic_bullet==0x80000000u && magics[0].magic_spends==10u);

    /* Negative count -1 with charge >= 1.0f: 4a496dd0 writes 0xffffffff, 4a496e1c increments to 0 & resets charge=+0, notifies +0! */
    magics[0]=(Sf2PerkMagicActor){UINT32_MAX,0x3f800000u,0u,3u};inds[0].target_bits=0x42c80000u;
    assert(!sf2_perk_add_bullets_apply(&magic,actors,2,0,T("MagicBullet"),0xffffffffu));
    assert(magics[0].magic_bullet==0u && magics[0].magic_spends==4u && magics[0].charge_bits==0u && inds[0].target_bits==0u);

    /* Parent chain: target=1 -> parent=0. 4a496dd0 mutates child 1 (bullet & spends, NO clamp on child!), 4a496e1c normalizes & notifies root 0! */
    magics[0]=(Sf2PerkMagicActor){UINT32_MAX,0x3f800000u,0u,7u};
    magics[1]=(Sf2PerkMagicActor){0u,0x3e800000u,2u,9u};
    inds[0].target_bits=0u;
    assert(!sf2_perk_add_bullets_apply(&magic,actors,2,1,T("MagicBullet"),0xffffffffu));
    assert(magics[1].magic_bullet==1u && magics[1].magic_spends==10u && magics[1].charge_bits==0x3e800000u);
    assert(magics[0].magic_bullet==1u && magics[0].magic_spends==7u && magics[0].charge_bits==0u && inds[0].target_bits==0x42c80000u);

    /* is_player=256 (low8==0) skips notification even with listener on actor 1. */
    Sf2PerkMagicListener l1={1,&inds[1]};
    magic.listeners=&l1;magic.listener_count=1;
    magics[1]=(Sf2PerkMagicActor){UINT32_MAX,0x3f000000u,0u,0u};inds[1].target_bits=0x42140000u;
    assert(!sf2_perk_add_bullets_apply(&magic,actors,2,1,T("MagicBullet"),1u));
    assert(magics[1].magic_bullet==1u && inds[1].target_bits==0x42140000u);

    /* Parent cycle / out-of-range / NULL magic rejected BEFORE mutation. */
    magic.listeners=listeners;magic.listener_count=2;
    magics[0].parent=1u;magics[1].parent=0u;magics[1].magic_bullet=4u;magics[1].magic_spends=2u;
    assert(sf2_perk_add_bullets_apply(&magic,actors,2,1,T("MagicBullet"),0xffffffffu)==SF2_ANIM_RANGE && magics[1].magic_bullet==4u && magics[1].magic_spends==2u);
    magics[0].parent=UINT32_MAX;magics[1].parent=UINT32_MAX;
    assert(sf2_perk_add_bullets_apply(NULL,actors,2,0,T("MagicBullet"),1u)==SF2_ANIM_UNSUPPORTED);
    assert(sf2_perk_add_bullets_apply(&magic,actors,2,UINT32_MAX,T("MagicBullet"),1u)==SF2_ANIM_RANGE);

    /* Late listener NULL error preserves earlier bullet/spends writes and earlier listeners. */
    Sf2PerkMagicListener bad_listeners[2]={{0,&inds[0]},{0,NULL}};
    magic.listeners=bad_listeners;magic.listener_count=2;
    magics[0]=(Sf2PerkMagicActor){UINT32_MAX,0x3f000000u,1u,2u};inds[0].target_bits=0u;
    assert(sf2_perk_add_bullets_apply(&magic,actors,2,0,T("MagicBullet"),0xffffffffu)==SF2_ANIM_ARGUMENT);
    assert(magics[0].magic_bullet==0u && magics[0].magic_spends==3u && inds[0].target_bits==0x42480000u);

    /* 3. Batch runtime: live MagicBullet queries, RaidChargeBullet+Both runs Value & succeeds, MagicBullet+Both runs Value then SF2_ANIM_RANGE, unsafe RPN refused even for RaidChargeBullet. */
    magic.listeners=listeners;magic.listener_count=1;
    magics[0]=(Sf2PerkMagicActor){UINT32_MAX,0x3e800000u,0u,0u};
    magics[1]=(Sf2PerkMagicActor){UINT32_MAX,0x3f000000u,1u,0u};
    uint32_t random_state=12345u;
    Sf2PerkNamedNumber v0[4]={{T("Step"),0x40000000u}},v1[4]={0};
    Sf2PerkModVariables variables[2]={{v0,1,4},{v1,0,4}};
    Sf2PerkActorNumbers numbers[2]={{.enemy=1,.parent=UINT32_MAX,.magic_charge_bits=0x3e800000u},{.enemy=0,.parent=UINT32_MAX,.magic_charge_bits=0x3f000000u,.magic_bullet=1u}};
    Sf2PerkActorQueries qactors[2]={0};
    Sf2PerkContext ctx={.queries={.numbers={.actors=numbers,.actor_count=2},.actors=qactors,.actor_count=2,.fight_present=1}};
    Sf2PerkConditionRuntime expr={.resolve=resolve,.random_state=&random_state,.workspace={scratch,sizeof scratch,1024,16},
        .first_output=first,.second_output=second,.output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkModParent parents[2]={{1,0},{2,1}};
    Sf2PerkModFight fight={.parents=parents,.parent_count=2};
    Sf2PerkModRuntime runtime={.expressions=&expr,.actors=actors,.actor_count=2,.fight_present=0,.fight=&fight,.variables=variables,.magic=&magic,.hit_actor=UINT32_MAX};
    LiveCtx live={&runtime,&ctx};expr.resolve_context=&live;

    Sf2PerkModAttribute a1[1]={{T("Value"),program("?PlayerParameter[Me].MagicBullet+1")}};
    Sf2PerkModData d1={.payload={.kind=7,.player=1,.retained=0,.tag=T("AddBullets"),.frames=T("4"),.attribute_count=1,.bullet_type=T("MagicBullet")},
        .owner=0,.perk_id=77,.frames=program("4"),.attributes=a1,.perk_identity=1};
    Sf2PerkModAttribute sv[3]={{T("Value"),program("?PlayerParameter[Me].MagicBullet")},{T("MinValue"),program("")},{T("MaxValue"),program("")}};
    Sf2PerkModData d2={.payload={.kind=18,.player=1,.retained=0,.tag=T("SetVariable"),.name=T("SeenBullet"),.attribute_count=3},
        .owner=0,.perk_id=77,.attributes=sv,.perk_identity=1};
    Sf2PerkModRecord recs[4],*active_refs[4];Sf2PerkModState active={active_refs,0,4};
    Sf2PerkModData *batch[]={&d1,&d2};
    assert(!sf2_perk_mod_batch(&active,recs,batch,2,0,1,&runtime));
    assert(!active.count && recs[0].frames==4u && magics[0].magic_bullet==1u && inds[0].target_bits==0x42c80000u);
    assert(variables[0].count==2 && v0[1].bits==0x3f800000u);

    /* RaidChargeBullet + Player=Both (NULL target): evaluates Value (advances PRNG!) and succeeds! */
    Sf2PerkModAttribute rng_val[1]={{T("Value"),program("?UniformFloatRandom[]")}};
    Sf2PerkModData d_raid_both={.payload={.kind=7,.player=0,.retained=0,.tag=T("AddBullets"),.attribute_count=1,.bullet_type=T("RaidChargeBullet")},
        .owner=0,.perk_id=77,.attributes=rng_val,.perk_identity=1};
    Sf2PerkModData *raid_batch[]={&d_raid_both};
    uint32_t old_rng=random_state;
    assert(!sf2_perk_mod_batch(&active,recs,raid_batch,1,0,1,&runtime) && random_state!=old_rng);

    /* MagicBullet + Player=Both (NULL target): evaluates Value (advances PRNG!) then returns SF2_ANIM_RANGE! */
    Sf2PerkModData d_magic_both={.payload={.kind=7,.player=0,.retained=0,.tag=T("AddBullets"),.attribute_count=1,.bullet_type=T("MagicBullet")},
        .owner=0,.perk_id=77,.attributes=rng_val,.perk_identity=1};
    Sf2PerkModData *magic_both_batch[]={&d_magic_both};
    old_rng=random_state;
    assert(sf2_perk_mod_batch(&active,recs,magic_both_batch,1,0,1,&runtime)==SF2_ANIM_RANGE && random_state!=old_rng);

    /* Unsafe zero-fallback RPN Value ("", "abc", "0x10") refuses with SF2_ANIM_FORMAT EVEN for RaidChargeBullet! */
    const char *bad_vals[]={"","abc","0x10","(1/)"};
    for (size_t i=0;i<4;++i) {
        Sf2PerkModAttribute bv[1]={{T("Value"),program(bad_vals[i])}};
        Sf2PerkModData db={.payload={.kind=7,.player=1,.retained=0,.tag=T("AddBullets"),.attribute_count=1,.bullet_type=T("RaidChargeBullet")},
            .owner=0,.perk_id=77,.attributes=bv,.perk_identity=1};
        Sf2PerkModData *bb[]={&db};
        assert(sf2_perk_mod_batch(&active,recs,bb,1,0,1,&runtime)==SF2_ANIM_FORMAT);
    }

    puts("PASS AddBullets safety: parser, MagicBullet vs Raid/unknown, spends wrap, signed clamp, parent chain, isPlayer, 97..100 visual clamp, live queries, late errors");
}
