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
    /* 1. Parser: kind 8, retained=0, always emits 1 {"Value", text} attribute (empty when absent). */
    Sf2PerkParameter attrs[2]={0};
    Sf2PerkModPayload payload={.kind=999};
    Sf2PerkModRequest req={.tag=T("AddMagicCharge")};
    Sf2PerkModPayload saved=payload;
    assert(sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,0)==SF2_ANIM_RANGE && !memcmp(&saved,&payload,sizeof saved));
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,1));
    assert(payload.kind==8 && payload.player==1 && !payload.retained && payload.attribute_count==1);
    assert(attrs[0].name.length==5 && !memcmp(attrs[0].name.data,"Value",5) && !attrs[0].value.length);

    Sf2PerkParameter inputs[]={{T("value"),T("0.9")},{T("Charge"),T("0.8")},{T("Value"),T("0.05")},{T("Value"),T("0.5")}};
    req.player=T("Enemy");req.name=T("MC");req.namespace_name=T("NS");req.frames=T("2");req.attributes=inputs;req.count=4;
    assert(!sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,1));
    assert(payload.kind==8 && payload.player==2 && !payload.retained && payload.attribute_count==1);
    assert(attrs[0].value.data==inputs[2].value.data && attrs[0].value.length==4);

    saved=payload;inputs[2].value=(Sf2ItemText){NULL,1};
    assert(sf2_perk_mod_payload(&payload,&req,NULL,0,attrs,1)==SF2_ANIM_ARGUMENT && !memcmp(&saved,&payload,sizeof saved));

    /* 2. Direct sf2_perk_magic_charge_apply: clamps, -0/NaN, signed >1 clamp, parent chain, isPlayer byte, 97..100 visual clamp. */
    Sf2PerkModActor actors[2]={{.enemy=1,.is_player=1},{.enemy=0,.is_player=256}};
    Sf2PerkMagicActor magics[2]={{UINT32_MAX,0x3f70a3d7u,0u,0u},{UINT32_MAX,0x3f000000u,0u,0u}}; /* 0.94f, 0.5f */
    Sf2PerkCooldownIndicator inds[2]={{0x41200000u,0x41980000u,0x42140000u},{0x41a00000u,0x41a80000u,0x42200000u}};
    Sf2PerkMagicListener listeners[2]={{0,&inds[0]},{0,&inds[1]}};
    Sf2PerkMagic magic={.actors=magics,.actor_count=2,.listeners=listeners,.listener_count=2};

    /* 0.94 + 0.05 = 0.99 -> pct=99.0 in (97, 100) -> visual clamp to 97.0 (0x42c20000)! rate untouched! */
    assert(!sf2_perk_magic_charge_apply(&magic,actors,2,0,0x3d4ccccdu));
    assert(magics[0].magic_bullet==0u && magics[0].charge_bits==0x3f7d70a4u);
    assert(inds[0].rate_bits==0x41980000u && inds[0].target_bits==0x42c20000u);
    assert(inds[1].rate_bits==0x41a80000u && inds[1].target_bits==0x42c20000u);

    /* +0.05 -> 1.0 -> magic_bullet=1, charge=0, notify 1.0 -> target=100.0 (0x42c80000)! */
    assert(!sf2_perk_magic_charge_apply(&magic,actors,2,0,0x3d4ccccdu));
    assert(magics[0].magic_bullet==1u && magics[0].charge_bits==0u);
    assert(inds[0].target_bits==0x42c80000u && inds[1].target_bits==0x42c80000u);

    /* When magic_bullet != 0, 4a496d3c does not modify charge; signed >1 clamps magic_bullet to 1. */
    magics[0].charge_bits=0x3f400000u;magics[0].magic_bullet=3u;
    assert(!sf2_perk_magic_charge_apply(&magic,actors,2,0,0x3f000000u));
    assert(magics[0].charge_bits==0x3f400000u && magics[0].magic_bullet==1u && inds[0].target_bits==0x42c80000u);

    /* Negative magic_bullet (-2) is NOT clamped, notifies 1.0f. */
    magics[0].charge_bits=0x3f000000u;magics[0].magic_bullet=0xfffffffeu;inds[0].target_bits=0u;
    assert(!sf2_perk_magic_charge_apply(&magic,actors,2,0,0x3f000000u));
    assert(magics[0].charge_bits==0x3f000000u && magics[0].magic_bullet==0xfffffffeu && inds[0].target_bits==0x42c80000u);

    /* -0.0 + -0.0 preserves -0.0 in charge AND target! */
    magics[0].charge_bits=0x80000000u;magics[0].magic_bullet=0u;inds[0].target_bits=0x42c80000u;
    assert(!sf2_perk_magic_charge_apply(&magic,actors,2,0,0x80000000u));
    assert(magics[0].charge_bits==0x80000000u && magics[0].magic_bullet==0u && inds[0].target_bits==0x80000000u);

    /* NaN preserves NaN (does NOT increment magic_bullet because VCMPE/BLT skips NaN). */
    magics[0].charge_bits=0x3f000000u;magics[0].magic_bullet=0u;
    assert(!sf2_perk_magic_charge_apply(&magic,actors,2,0,0x7fc00000u));
    assert((magics[0].charge_bits&0x7f800000u)==0x7f800000u && (magics[0].charge_bits&0x007fffffu)!=0u && magics[0].magic_bullet==0u);
    assert((inds[0].target_bits&0x7f800000u)==0x7f800000u && (inds[0].target_bits&0x007fffffu)!=0u);

    /* is_player=256 (low8==0) skips notification even with listener on actor 1. */
    Sf2PerkMagicListener l1={1,&inds[1]};
    magic.listeners=&l1;magic.listener_count=1;
    inds[1].target_bits=0x42140000u;magics[1].charge_bits=0x3e800000u;magics[1].magic_bullet=0u;
    assert(!sf2_perk_magic_charge_apply(&magic,actors,2,1,0x3e800000u));
    assert(magics[1].charge_bits==0x3f000000u && inds[1].target_bits==0x42140000u);

    /* Parent chain: target=1 -> parent=0. 4a496d3c updates child 1, 4a496e1c normalizes & notifies root 0! */
    magic.listeners=listeners;magic.listener_count=2;
    magics[0]=(Sf2PerkMagicActor){UINT32_MAX,0x3f800000u,0u,0u};
    magics[1]=(Sf2PerkMagicActor){0u,0x3e800000u,0u,0u};
    inds[0].target_bits=0u;
    assert(!sf2_perk_magic_charge_apply(&magic,actors,2,1,0x3e800000u));
    assert(magics[1].charge_bits==0x3f000000u && magics[1].magic_bullet==0u);
    assert(magics[0].charge_bits==0u && magics[0].magic_bullet==1u && inds[0].target_bits==0x42c80000u);

    /* Parent cycle and bad targets safely rejected BEFORE mutation. */
    magics[0].parent=1u;magics[1].parent=0u;magics[1].charge_bits=0x3e800000u;
    assert(sf2_perk_magic_charge_apply(&magic,actors,2,1,0x3e800000u)==SF2_ANIM_RANGE && magics[1].charge_bits==0x3e800000u);
    magics[0].parent=UINT32_MAX;magics[1].parent=UINT32_MAX;
    assert(sf2_perk_magic_charge_apply(NULL,actors,2,0,0)==SF2_ANIM_UNSUPPORTED);
    assert(sf2_perk_magic_charge_apply(&magic,actors,2,UINT32_MAX,0)==SF2_ANIM_RANGE);

    /* Late listener NULL error preserves earlier charge/bullet writes and earlier listeners. */
    Sf2PerkMagicListener bad_listeners[2]={{0,&inds[0]},{0,NULL}};
    magic.listeners=bad_listeners;magic.listener_count=2;
    magics[0]=(Sf2PerkMagicActor){UINT32_MAX,0x3e800000u,0u,0u};inds[0].target_bits=0u;
    assert(sf2_perk_magic_charge_apply(&magic,actors,2,0,0x3e800000u)==SF2_ANIM_ARGUMENT);
    assert(magics[0].charge_bits==0x3f000000u && inds[0].target_bits==0x42480000u); /* 50.0f */

    /* 3. Batch runtime: live MagicCharge/MagicBullet queries, unsafe RPN refused safely, Player=Both evaluates Value before target error. */
    magic.listeners=listeners;magic.listener_count=1;
    magics[0]=(Sf2PerkMagicActor){UINT32_MAX,0x3e800000u,0u,0u}; /* 0.25f */
    magics[1]=(Sf2PerkMagicActor){UINT32_MAX,0x3f000000u,0u,0u}; /* 0.50f */
    uint32_t random_state=12345u;
    Sf2PerkNamedNumber v0[4]={{T("Step"),0x3e800000u}},v1[4]={0};
    Sf2PerkModVariables variables[2]={{v0,1,4},{v1,0,4}};
    Sf2PerkActorNumbers numbers[2]={{.enemy=1,.parent=UINT32_MAX,.magic_charge_bits=0x3e800000u},{.enemy=0,.parent=UINT32_MAX,.magic_charge_bits=0x3f000000u}};
    Sf2PerkActorQueries qactors[2]={0};
    Sf2PerkContext ctx={.queries={.numbers={.actors=numbers,.actor_count=2},.actors=qactors,.actor_count=2,.fight_present=1}};
    Sf2PerkConditionRuntime expr={.resolve=resolve,.random_state=&random_state,.workspace={scratch,sizeof scratch,1024,16},
        .first_output=first,.second_output=second,.output_capacity=sizeof first,.numeric_scratch=numeric,.numeric_size=sizeof numeric};
    Sf2PerkModParent parents[2]={{1,0},{2,1}};
    Sf2PerkModFight fight={.parents=parents,.parent_count=2};
    Sf2PerkModRuntime runtime={.expressions=&expr,.actors=actors,.actor_count=2,.fight_present=0,.fight=&fight,.variables=variables,.magic=&magic,.hit_actor=UINT32_MAX};
    LiveCtx live={&runtime,&ctx};expr.resolve_context=&live;

    Sf2PerkModAttribute a1[1]={{T("Value"),program("?PlayerParameter[Me].MagicCharge+0.5")}};
    Sf2PerkModAttribute a2[1]={{T("Value"),program("?PlayerParameter[Me].MagicCharge")}};
    Sf2PerkModData d1={.payload={.kind=8,.player=1,.retained=0,.tag=T("AddMagicCharge"),.frames=T("3"),.attribute_count=1},
        .owner=0,.perk_id=77,.frames=program("3"),.attributes=a1,.perk_identity=1};
    Sf2PerkModData d2={.payload={.kind=18,.player=1,.retained=0,.tag=T("SetVariable"),.name=T("SeenCharge"),.attribute_count=3},
        .owner=0,.perk_id=77,.perk_identity=1};
    Sf2PerkModAttribute sv[3]={{T("Value"),program("?PlayerParameter[Me].MagicCharge")},{T("MinValue"),program("")},{T("MaxValue"),program("")}};
    d2.attributes=sv;
    Sf2PerkModRecord recs[4],*active_refs[4];Sf2PerkModState active={active_refs,0,4};
    Sf2PerkModData *batch[]={&d1,&d2};
    /* 0.25 + (0.25 + 0.5) = 1.0 -> magic_bullet=1, charge=0! Then SetVariable reads live MagicCharge == 0! */
    assert(!sf2_perk_mod_batch(&active,recs,batch,2,0,1,&runtime));
    assert(!active.count && recs[0].frames==3u && magics[0].magic_bullet==1u && magics[0].charge_bits==0u);
    assert(inds[0].target_bits==0x42c80000u && variables[0].count==2 && v0[1].bits==0u);

    /* Unsafe empty Value refuses with SF2_ANIM_FORMAT without touching magic or indicator. */
    Sf2PerkModAttribute bad_val[1]={{T("Value"),program("")}};
    Sf2PerkModData d_bad={.payload={.kind=8,.player=1,.retained=0,.tag=T("AddMagicCharge"),.attribute_count=1},
        .owner=0,.perk_id=77,.attributes=bad_val,.perk_identity=1};
    Sf2PerkModData *bad_batch[]={&d_bad};
    magics[0]=(Sf2PerkMagicActor){UINT32_MAX,0x3f000000u,0u,0u};inds[0].target_bits=0x41200000u;
    assert(sf2_perk_mod_batch(&active,recs,bad_batch,1,0,1,&runtime)==SF2_ANIM_FORMAT);
    assert(magics[0].charge_bits==0x3f000000u && inds[0].target_bits==0x41200000u);

    /* Player="Both" (null target) still evaluates Value (advancing PRNG) before returning SF2_ANIM_RANGE! */
    Sf2PerkModAttribute rng_val[1]={{T("Value"),program("?UniformFloatRandom[]")}};
    Sf2PerkModData d_both={.payload={.kind=8,.player=0,.retained=0,.tag=T("AddMagicCharge"),.attribute_count=1},
        .owner=0,.perk_id=77,.attributes=rng_val,.perk_identity=1};
    Sf2PerkModData *both_batch[]={&d_both};
    uint32_t old_rng=random_state;
    assert(sf2_perk_mod_batch(&active,recs,both_batch,1,0,1,&runtime)==SF2_ANIM_RANGE && random_state!=old_rng);

    /* Unused variable a2 silencer */
    (void)a2;
    puts("PASS AddMagicCharge safety: parser, clamps, -0/NaN, parent chain, isPlayer, 97..100 visual clamp, live queries, late errors");
}
