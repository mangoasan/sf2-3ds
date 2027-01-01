/* Test-only live views of mutable attributes for actual C query handlers. */
#include "sf2/perk_modifier.h"
#include "sf2/perk_manager.h"
#include "sf2/perk_rating.h"
#include "sf2/perk_handlers.h"
#include "sf2/fight_zoom.h"
#include "sf2/fight_shake.h"
#if UINTPTR_MAX == UINT32_MAX
/* Explicit offsets used by the independent Python ARM-memory adapter. */
_Static_assert(sizeof(Sf2FightShakePayload)==24,"ARM shake payload layout");
_Static_assert(offsetof(Sf2FightShakePayload,effect_time)==4,"ARM shake effect time");
_Static_assert(sizeof(Sf2FightShakeBar)==1,"ARM shake bar layout");
_Static_assert(sizeof(Sf2FightShakeHud)==8,"ARM shake HUD layout");
_Static_assert(sizeof(Sf2FightShakeTarget)==8,"ARM shake target layout");
_Static_assert(offsetof(Sf2FightShakeTarget,simulation_enabled)==4,"ARM shake simulation byte");
_Static_assert(sizeof(Sf2FightShakeState)==32,"ARM shake state layout");
_Static_assert(offsetof(Sf2FightShakeState,pause_active)==4,"ARM shake pause active");
_Static_assert(offsetof(Sf2FightShakeState,effect_active)==12,"ARM shake effect active");
_Static_assert(offsetof(Sf2FightShakeState,effect_total_bits)==20,"ARM shake effect total");
_Static_assert(offsetof(Sf2FightShakeState,start_listeners)==24,"ARM shake listeners");
_Static_assert(offsetof(Sf2FightShakeState,start_listener_count)==28,"ARM shake listener count");
_Static_assert(sizeof(Sf2FightZoomPoint)==8,"ARM zoom point layout");
_Static_assert(sizeof(Sf2FightZoomInfo)==4,"ARM zoom info layout");
_Static_assert(sizeof(Sf2FightZoomSettings)==4,"ARM zoom settings layout");
_Static_assert(sizeof(Sf2FightZoomModel)==24,"ARM zoom model layout");
_Static_assert(offsetof(Sf2FightZoomModel,info)==12,"ARM zoom info pointer");
_Static_assert(offsetof(Sf2FightZoomModel,first)==16,"ARM zoom endpoint pointer");
_Static_assert(sizeof(Sf2FightZoomPayload)==20,"ARM zoom payload layout");
_Static_assert(sizeof(Sf2FightZoomState)==32,"ARM zoom state layout");
_Static_assert(offsetof(Sf2FightZoomState,words)==4,"ARM zoom payload words");
_Static_assert(offsetof(Sf2FightZoomState,active)==24,"ARM zoom active byte");
_Static_assert(offsetof(Sf2FightZoomState,initial_time)==28,"ARM zoom initial time");
_Static_assert(sizeof(Sf2PerkCooldownIndicator)==12,"ARM cooldown indicator layout");
_Static_assert(sizeof(Sf2FightCooldownHud)==20,"ARM Fight cooldown HUD bindings layout");
_Static_assert(sizeof(Sf2FightCooldownMessage)==16,"ARM Fight cooldown message layout");
_Static_assert(offsetof(Sf2FightCooldownMessage,duration)==8,"ARM Fight cooldown duration layout");
_Static_assert(sizeof(Sf2PerkModPayload)==168,"ARM payload layout");
_Static_assert(offsetof(Sf2PerkModPayload,additional_damage_bits)==80,"ARM Value layout");
_Static_assert(offsetof(Sf2PerkModPayload,interval_name)==84,"ARM interval name layout");
_Static_assert(offsetof(Sf2PerkModPayload,interval_type)==92,"ARM interval type layout");
_Static_assert(offsetof(Sf2PerkModPayload,hit_flags)==100,"ARM SetHit flags layout");
_Static_assert(offsetof(Sf2PerkModPayload,bullet_type)==116,"ARM AddBullets type layout");
_Static_assert(offsetof(Sf2PerkModPayload,provoke_trigger)==124,"ARM Provoke trigger layout");
_Static_assert(offsetof(Sf2PerkModPayload,lifesteal_damage_part_bits)==132,"ARM Lifesteal DamagePart layout");
_Static_assert(offsetof(Sf2PerkModPayload,health_change_bits)==136,"ARM ModHealthChange PerFrameValue layout");
_Static_assert(offsetof(Sf2PerkModPayload,effect_type)==140,"ARM ApplyModEffect Type layout");
_Static_assert(offsetof(Sf2PerkModPayload,icon_image)==144,"ARM ModIcon Image layout");
_Static_assert(offsetof(Sf2PerkModPayload,icon_stack)==152,"ARM ModIcon Stack layout");
_Static_assert(offsetof(Sf2PerkModPayload,icon_show_expiration)==160,"ARM ModIcon ShowExpiration layout");
_Static_assert(offsetof(Sf2PerkModPayload,icon_expiration_ver)==164,"ARM ModIcon ExpirationVer layout");
_Static_assert(sizeof(Sf2PerkModData)==232,"ARM action data layout");
_Static_assert(offsetof(Sf2PerkModData,owner)==168,"ARM owner layout");
_Static_assert(offsetof(Sf2PerkModData,perk_id)==172,"ARM perk id layout");
_Static_assert(offsetof(Sf2PerkModData,frames)==176,"ARM Frames layout");
_Static_assert(offsetof(Sf2PerkModData,attributes)==188,"ARM attribute layout");
_Static_assert(offsetof(Sf2PerkModData,perk_identity)==192,"ARM identity layout");
_Static_assert(offsetof(Sf2PerkModData,set_frames)==196,"ARM embedded Frames layout");
_Static_assert(offsetof(Sf2PerkModData,perk_name)==208,"ARM Perk name layout");
_Static_assert(offsetof(Sf2PerkModData,perk_icon_dir)==216,"ARM Perk icon_dir layout");
_Static_assert(offsetof(Sf2PerkModData,perk_default_icon)==224,"ARM Perk default_icon layout");
_Static_assert(sizeof(Sf2PerkHitFields)==24,"ARM Hit fields layout");
_Static_assert(sizeof(Sf2PerkMagicActor)==16,"ARM Magic actor layout");
_Static_assert(offsetof(Sf2PerkMagicActor,magic_spends)==12,"ARM Magic spends layout");
_Static_assert(sizeof(Sf2PerkMagicListener)==8,"ARM Magic listener layout");
_Static_assert(sizeof(Sf2PerkMagic)==16,"ARM Magic context layout");
_Static_assert(sizeof(Sf2PerkVisibilitySprite)==16,"ARM Visibility sprite layout");
_Static_assert(sizeof(Sf2PerkVisibilityPart)==12,"ARM Visibility part layout");
_Static_assert(sizeof(Sf2PerkVisibilityEntry)==16,"ARM Visibility entry layout");
_Static_assert(sizeof(Sf2PerkVisibility)==8,"ARM Visibility context layout");
_Static_assert(sizeof(Sf2PerkTacticEntry)==12,"ARM Tactic entry layout");
_Static_assert(offsetof(Sf2PerkTacticEntry,handle)==8,"ARM Tactic handle layout");
_Static_assert(sizeof(Sf2PerkTactics)==20,"ARM Tactics context layout");
_Static_assert(offsetof(Sf2PerkTactics,fallback_handle)==8,"ARM Tactics fallback layout");
_Static_assert(offsetof(Sf2PerkTactics,actor_tactics)==12,"ARM Tactics actors layout");
_Static_assert(offsetof(Sf2PerkTactics,actor_count)==16,"ARM Tactics actor count layout");
_Static_assert(sizeof(Sf2PerkProvokeTrigger)==28,"ARM Provoke trigger entry layout");
_Static_assert(offsetof(Sf2PerkProvokeTrigger,name)==4,"ARM Provoke trigger name layout");
_Static_assert(offsetof(Sf2PerkProvokeTrigger,conditions)==12,"ARM Provoke trigger conditions layout");
_Static_assert(offsetof(Sf2PerkProvokeTrigger,actions)==20,"ARM Provoke trigger actions layout");
_Static_assert(sizeof(Sf2PerkProvoke)==40,"ARM Provoke context layout");
_Static_assert(offsetof(Sf2PerkProvoke,actor_entries)==8,"ARM Provoke actors layout");
_Static_assert(offsetof(Sf2PerkProvoke,extra_states)==16,"ARM Provoke extra states layout");
_Static_assert(offsetof(Sf2PerkProvoke,matched)==28,"ARM Provoke matched scratch layout");
_Static_assert(sizeof(Sf2PerkHealthActor)==20,"ARM Health actor layout");
_Static_assert(offsetof(Sf2PerkHealthActor,damage_converter_bits)==12,"ARM Health converter layout");
_Static_assert(offsetof(Sf2PerkHealthActor,hit_player)==16,"ARM Health hit_player layout");
_Static_assert(sizeof(Sf2PerkHealth)==12,"ARM Health context layout");
_Static_assert(offsetof(Sf2PerkHealth,fight_type)==8,"ARM Health fight_type layout");
_Static_assert(sizeof(Sf2PerkIcon)==16,"ARM Icon widget layout");
_Static_assert(offsetof(Sf2PerkIcon,pulse_count)==4,"ARM Icon pulse_count layout");
_Static_assert(offsetof(Sf2PerkIcon,active)==8,"ARM Icon active layout");
_Static_assert(offsetof(Sf2PerkIcon,fading)==12,"ARM Icon fading layout");
_Static_assert(sizeof(Sf2PerkIconAdd)==28,"ARM Icon add handoff layout");
_Static_assert(offsetof(Sf2PerkIconAdd,icon_path)==4,"ARM Icon add path layout");
_Static_assert(offsetof(Sf2PerkIconAdd,stack)==12,"ARM Icon add stack layout");
_Static_assert(offsetof(Sf2PerkIconAdd,show_expiration)==20,"ARM Icon add show layout");
_Static_assert(offsetof(Sf2PerkIconAdd,expiration_ver)==24,"ARM Icon add ver layout");
_Static_assert(sizeof(Sf2PerkIconPanel)==36,"ARM Icon panel layout");
_Static_assert(offsetof(Sf2PerkIconPanel,adds)==12,"ARM Icon panel adds layout");
_Static_assert(offsetof(Sf2PerkIconPanel,path_buffer)==24,"ARM Icon panel path_buffer layout");
_Static_assert(sizeof(Sf2PerkModEffects)==8,"ARM ModEffects context layout");
_Static_assert(offsetof(Sf2PerkModEffects,enemy_panel)==4,"ARM ModEffects enemy panel layout");
_Static_assert(sizeof(Sf2PerkModRuntime)==104,"ARM modifier runtime layout");
_Static_assert(offsetof(Sf2PerkModRuntime,additional_damage_values)==64,"ARM model field binding layout");
_Static_assert(offsetof(Sf2PerkModRuntime,intervals)==68,"ARM live intervals layout");
_Static_assert(offsetof(Sf2PerkModRuntime,hits)==72,"ARM live Hit fields layout");
_Static_assert(offsetof(Sf2PerkModRuntime,hit_actor)==76,"ARM live Hit actor layout");
_Static_assert(offsetof(Sf2PerkModRuntime,magic)==80,"ARM live Magic binding layout");
_Static_assert(offsetof(Sf2PerkModRuntime,visibility)==84,"ARM live Visibility binding layout");
_Static_assert(offsetof(Sf2PerkModRuntime,tactics)==88,"ARM live Tactics binding layout");
_Static_assert(offsetof(Sf2PerkModRuntime,provoke)==92,"ARM live Provoke binding layout");
_Static_assert(offsetof(Sf2PerkModRuntime,health)==96,"ARM live Health binding layout");
_Static_assert(offsetof(Sf2PerkModRuntime,effects)==100,"ARM live ModEffects binding layout");
_Static_assert(sizeof(Sf2PerkConditionRuntime)==84,"ARM condition runtime layout");
_Static_assert(offsetof(Sf2PerkConditionRuntime,live_intervals)==72,"ARM condition intervals layout");
_Static_assert(offsetof(Sf2PerkConditionRuntime,live_magic)==76,"ARM condition magic layout");
_Static_assert(offsetof(Sf2PerkConditionRuntime,live_health)==80,"ARM condition health layout");
_Static_assert(sizeof(Sf2PerkModFight)==88,"ARM Fight layout");
_Static_assert(offsetof(Sf2PerkModFight,parents)==64,"ARM Fight parents layout");
_Static_assert(offsetof(Sf2PerkModFight,depth)==72,"ARM Fight depth layout");
_Static_assert(offsetof(Sf2PerkModFight,manager_context)==76,"ARM Fight manager_context layout");
_Static_assert(sizeof(Sf2PerkDefTrigger)==36,"ARM DefTrigger layout");
_Static_assert(sizeof(Sf2PerkDef)==20,"ARM PerkDef layout");
_Static_assert(sizeof(Sf2PerkAssoc)==8,"ARM Assoc layout");
_Static_assert(sizeof(Sf2PerkTriggerBucket)==12,"ARM TriggerBucket layout");
_Static_assert(sizeof(Sf2PerkActorEntry)==184,"ARM ActorEntry layout");
_Static_assert(offsetof(Sf2PerkActorEntry,buckets)==28,"ARM ActorEntry buckets layout");
_Static_assert(sizeof(Sf2PerkFightQueueItem)==32,"ARM FightQueueItem layout");
_Static_assert(sizeof(Sf2PerkFightEventQueue)==40,"ARM FightEventQueue layout");
_Static_assert(sizeof(Sf2PerkObserver)==12,"ARM Observer layout");
_Static_assert(sizeof(Sf2PerkModDescription)==24,"ARM ModDescription layout");
_Static_assert(sizeof(Sf2PerkManager)==52,"ARM PerkManager layout");
_Static_assert(sizeof(Sf2PerkRatingAttrShift)==12,"ARM RatingAttrShift layout");
_Static_assert(sizeof(Sf2PerkRatingDefenseRule)==28,"ARM RatingDefenseRule layout");
_Static_assert(sizeof(Sf2PerkRatingDamageRule)==56,"ARM RatingDamageRule layout");
_Static_assert(sizeof(Sf2PerkRatingAspectCurve)==12,"ARM RatingAspectCurve layout");
_Static_assert(sizeof(Sf2PerkRatingAlignFormula)==28,"ARM RatingAlignFormula layout");
_Static_assert(sizeof(Sf2PerkRatingMagicEntry)==20,"ARM RatingMagicEntry layout");
_Static_assert(sizeof(Sf2PerkRatingSettings)==64,"ARM RatingSettings layout");
_Static_assert(offsetof(Sf2PerkRatingSettings,aspect)==12,"ARM RatingSettings aspect layout");
_Static_assert(offsetof(Sf2PerkRatingSettings,perk_aspect_parameter)==24,"ARM RatingSettings aspect param layout");
_Static_assert(offsetof(Sf2PerkRatingSettings,rules)==32,"ARM RatingSettings rules layout");
_Static_assert(sizeof(Sf2PerkRatingEntry)==36,"ARM RatingEntry layout");
_Static_assert(sizeof(Sf2PerkRatingParam)==16,"ARM RatingParam layout");
_Static_assert(sizeof(Sf2PerkRatingPerk)==36,"ARM RatingPerk layout");
_Static_assert(sizeof(Sf2PerkRatingItem)==44,"ARM RatingItem layout");
_Static_assert(sizeof(Sf2PerkRatingAlignRule)==16,"ARM RatingAlignRule layout");
_Static_assert(sizeof(Sf2PerkRatingIntAttr)==12,"ARM RatingIntAttr layout");
_Static_assert(sizeof(Sf2PerkRatingModel)==60,"ARM RatingModel layout");
_Static_assert(offsetof(Sf2PerkRatingModel,items)==20,"ARM RatingModel items layout");
_Static_assert(offsetof(Sf2PerkRatingModel,disabled_tags)==52,"ARM RatingModel disabled_tags layout");
_Static_assert(sizeof(Sf2PerkRatingEnv)==8,"ARM RatingEnv layout");
_Static_assert(sizeof(Sf2PerkRatingWorkspace)==40,"ARM RatingWorkspace layout");
_Static_assert(sizeof(Sf2PerkRatingAlignOutput)==16,"ARM RatingAlignOutput layout");
_Static_assert(offsetof(Sf2PerkManager,fight)==48,"ARM PerkManager fight layout");
#endif
typedef struct { Sf2PerkModRuntime *runtime;Sf2PerkHandlers *handlers; } Binding;
Sf2AnimResult sf2_test_modifier_resolve(void *opaque,uint32_t owner,
    const Sf2PerkStringQuery *q,char *out,size_t capacity,size_t *length) {
    Binding *b=opaque;if (!b || !b->runtime || !b->handlers || !b->handlers->base) return SF2_ANIM_ARGUMENT;
    Sf2PerkModRuntime *r=b->runtime;Sf2PerkContext *ctx=b->handlers->base;
    /* Caller owns this mutable array. Refresh current views, never answers. */
    Sf2PerkActorQueries *actors=(Sf2PerkActorQueries *)ctx->queries.actors;
    if (r->actor_count!=ctx->queries.actor_count) return SF2_ANIM_RANGE;
    for (size_t i=0;i<r->actor_count;++i) {
        if (r->actors[i].count>UINT32_MAX) return SF2_ANIM_RANGE;
        actors[i].attributes=r->actors[i].attributes;actors[i].attribute_count=(uint32_t)r->actors[i].count;
        if (r->variables) {
            if (r->variables[i].count>UINT32_MAX) return SF2_ANIM_RANGE;
            actors[i].variables=r->variables[i].values;actors[i].variable_count=(uint32_t)r->variables[i].count;
        }
    }
    if (r->hits && r->hit_actor<r->actor_count && ctx->hit.present) {
        ctx->hit.damage=r->hits[r->hit_actor].damage_bits;
        ctx->hit.block=r->hits[r->hit_actor].block;
        ctx->hit.critical=r->hits[r->hit_actor].critical;
        ctx->hit.shock=r->hits[r->hit_actor].shock;
    }
    if (r->magic && r->magic->actors && r->magic->actor_count==r->actor_count && ctx->queries.numbers.actors && ctx->queries.numbers.actor_count==r->actor_count) {
        Sf2PerkActorNumbers *nums=(Sf2PerkActorNumbers *)ctx->queries.numbers.actors;
        for (size_t i=0;i<r->actor_count;++i) {
            nums[i].magic_charge_bits=r->magic->actors[i].charge_bits;
            nums[i].magic_bullet=r->magic->actors[i].magic_bullet;
        }
    }
    if (r->health && r->health->actors && r->health->actor_count==r->actor_count && ctx->queries.numbers.actors && ctx->queries.numbers.actor_count==r->actor_count) {
        Sf2PerkActorNumbers *nums=(Sf2PerkActorNumbers *)ctx->queries.numbers.actors;
        for (size_t i=0;i<r->actor_count;++i) {
            nums[i].health_bits=r->health->actors[i].health_bits;
            nums[i].damage_converter_bits=r->health->actors[i].damage_converter_bits;
        }
    }
    ctx->queries.numbers.me=owner;ctx->random_state=*r->expressions->random_state;
    Sf2AnimResult status=sf2_perk_handlers_resolve(b->handlers,q,out,capacity,length);
    *r->expressions->random_state=ctx->random_state;
    return status;
}
