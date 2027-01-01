#ifndef SF2_PERK_MANAGER_H
#define SF2_PERK_MANAGER_H
#include "sf2/perk_modifier.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Complete PerkManager lifecycle, trigger indexing (0x4a701660 / 0x4a6fc1fc /
 * 0x4a6fc05c / 0x4a6da8b4 / 0x4a6fb330 / 0x4a6faf58 / 0x4a6fb000 / 0x4a6fc3c4
 * / 0x4a6fb3e4), normal & forced 0x4a700814 delivery across all 13 event codes
 * with use_namespace flag, real ModExpires observer dispatch (0x4a6fd0a8 ->
 * 0x4a202560 -> 0x4a407634 -> 0x4a4863b8 -> 0x4a485d74), frame update
 * (0x4a7011a0), end-of-frame cleanup (0x4a6fd048 / 0x4a6fcf84), disablePerks
 * (0x4a701208 / 0x4a4076a4), resetAll (0x4a701338 / 0x4a6fbef8) and
 * active/retired modifier description queries (0x4a6fda74 / 0x4a6fc408).
 *
 * All backing storage, definitions, triggers, actions and strings are
 * caller-owned and borrowed. Zero dynamic heap allocation. */

#define SF2_PERK_EVENT_BUCKET_COUNT 13u /* event codes 1..13 (0x4a6fb330) */
#define SF2_PERK_OBSERVER_FIGHT_MOD_EXPIRES 1u /* 0x4a407634 -> 0x4a4863b8 */

/* One Trigger belonging to a Perk definition (Perk+0xcc..+0xd0). */
typedef struct {
    uint32_t perk_identity;
    Sf2ItemText name;
    Sf2PerkPredicate *events;
    size_t event_count;
    Sf2PerkPredicate *conditions;
    size_t condition_count;
    Sf2PerkModData *const *actions;
    size_t action_count;
} Sf2PerkDefTrigger;

/* One Perk attached to an actor's ModelInfo (+0x160..+0x164).
 * perk_identity == 0 represents a NULL Perk* slot (skipped by 0x4a6fc05c). */
typedef struct {
    uint32_t perk_identity;
    Sf2ItemText name;
    const Sf2PerkDefTrigger *triggers;
    size_t trigger_count;
} Sf2PerkDef;

/* One Perk association entry in ActorEntry+0x10..+0x14 ({Perk*, enabled}). */
typedef struct {
    uint32_t perk_identity;
    uint32_t enabled;
} Sf2PerkAssoc;

/* One indexed bucket of Trigger pointers for a single event code (1..13). */
typedef struct {
    const Sf2PerkDefTrigger **triggers;
    size_t count, capacity;
} Sf2PerkTriggerBucket;

/* One registered actor entry in PerkManager+0x1c..+0x20 (0xc4 bytes in ARM).
 * Caller supplies preallocated backing arrays inside each entry slot. */
typedef struct {
    uint32_t actor;
    Sf2PerkAssoc *assocs;
    size_t assoc_count, assoc_capacity;
    Sf2PerkModPerkState **states;
    size_t state_count, state_capacity;
    Sf2PerkTriggerBucket buckets[SF2_PERK_EVENT_BUCKET_COUNT];
} Sf2PerkActorEntry;

/* One 20-byte Fight combat event queue entry populated by real Fight observer
 * 0x4a407634 -> 0x4a4863b8 -> 0x4a485d74:
 *   pool_in_use: pool occupancy flag in Fight+0x188 (4a485d74)
 *   actor: *(emitter + 0x14c)
 *   actor_id: *(actor + 0x150)
 *   data_present / data_text: *(emitter + 0x154) = ModExpires string ptr
 *   flag: param_4 (0 for 0x4a407634)
 *   event_code: 0xf (15) for ModExpires */
typedef struct {
    uint32_t pool_in_use;
    uint32_t actor;
    uint32_t actor_id;
    uint32_t data_present;
    Sf2ItemText data_text;
    uint32_t flag;
    uint32_t event_code;
} Sf2PerkFightQueueItem;

/* Live Fight combat event queue (Fight+0x140/+0x148/+0x188) and per-actor
 * emitter+0x154 / actor+0x150 field bindings for 0x4a407634. */
typedef struct {
    Sf2PerkFightQueueItem *pool;
    size_t pool_count, pool_capacity;
    Sf2PerkFightQueueItem **queue;
    size_t queue_count, queue_capacity;
    const uint32_t *actor_ids;
    uint32_t *last_expired_present;
    Sf2ItemText *last_expired_names;
    size_t actor_count;
} Sf2PerkFightEventQueue;

/* One observer attached to PerkManager channel 0xb (ModExpires) via 4a2025c4.
 * Deduplicated/removed by (kind, identity, target_queue) per 4a20205c/4a202224. */
typedef struct {
    uint32_t kind;
    uint32_t identity;
    Sf2PerkFightEventQueue *target_queue;
} Sf2PerkObserver;

/* One modifier description returned by 0x4a6fda74 (active) or 0x4a6fc408 (retired).
 * 0x4a6fda74 sets third_text = action XML tag (+0x28); 0x4a6fc408 sets third_text = action name (+0x1c). */
typedef struct {
    Sf2ItemText perk_name;
    Sf2ItemText action_name;
    Sf2ItemText third_text;
} Sf2PerkModDescription;

/* Full PerkManager instance (0x4a701660). */
typedef struct Sf2PerkManager {
    Sf2PerkActorEntry **actors;
    size_t actor_count, actor_capacity;
    Sf2PerkActorEntry *entry_pool;
    size_t entry_used, entry_capacity;
    Sf2PerkModPerkState **state_pool;
    size_t state_used, state_capacity;
    Sf2PerkObserver *observers;
    size_t observer_count, observer_capacity;
    Sf2PerkModFight *fight;
} Sf2PerkManager;

/* 0x4a701660: reset manager/fight state, clear event namespace, and bind mgr to fight. */
Sf2AnimResult sf2_perk_manager_init(Sf2PerkManager *mgr, Sf2PerkModFight *fight);
/* 0x4a2025c4 / 0x4a20205c: attach deduplicated channel-0xb observer in order. */
Sf2AnimResult sf2_perk_manager_observer_attach(Sf2PerkManager *mgr, const Sf2PerkObserver *obs);
/* 0x4a202508 / 0x4a202224: detach first matching channel-0xb observer preserving order. */
Sf2AnimResult sf2_perk_manager_observer_detach(Sf2PerkManager *mgr, const Sf2PerkObserver *obs);
/* 0x4a6fc1fc -> 0x4a6faf58 + 0x4a6fc05c + 0x4a6da8b4: replace actor entry and index all 13 event buckets. */
Sf2AnimResult sf2_perk_manager_add_actor(Sf2PerkManager *mgr, uint32_t actor,
    const Sf2PerkDef *const *perks, size_t perk_count);
/* 0x4a6faf58: remove first actor entry without running modifier undo or ModExpires. */
Sf2AnimResult sf2_perk_manager_remove_actor(Sf2PerkManager *mgr, uint32_t actor);
/* 0x4a6fb000: clear all actor entries without running modifier undo or ModExpires. */
Sf2AnimResult sf2_perk_manager_clear_actors(Sf2PerkManager *mgr);
/* 0x4a6fc3c4: clear all actors then register each actor in order. */
Sf2AnimResult sf2_perk_manager_reset_actors(Sf2PerkManager *mgr, const uint32_t *actors,
    const Sf2PerkDef *const *const *perk_lists, const size_t *perk_counts, size_t count);
/* 0x4a6fb3e4: set enabled=1 on every Perk association across all registered actors. */
Sf2AnimResult sf2_perk_manager_enable_all(Sf2PerkManager *mgr);
/* 0x4a700814: complete normal (forced_trigger == NULL) and forced (forced_trigger != NULL)
 * delivery with 0x4a6fd0a8 observer notification, unconditional Namespace lookup,
 * all 13 event buckets, use_namespace flag, dynamic PerkState creation, and
 * normal-only 0x4a700238 flush. */
Sf2AnimResult sf2_perk_manager_deliver(Sf2PerkManager *mgr, Sf2PerkModRuntime *runtime,
    uint32_t emitter, uint32_t code, uint32_t use_namespace,
    const Sf2PerkDefTrigger *forced_trigger);
/* 0x4a7011a0: clear Fight retired queue (0x4a6fb054) then tick every PerkState (0x4a7010d8). */
Sf2AnimResult sf2_perk_manager_update(Sf2PerkManager *mgr, Sf2PerkModRuntime *runtime);
/* 0x4a6fd048 -> 0x4a6fcf84: clear state->old_names and null Fight["ModExpires"] per state. */
Sf2AnimResult sf2_perk_manager_end_frame(Sf2PerkManager *mgr, Sf2PerkModRuntime *runtime);
/* 0x4a701208 / 0x4a4076a4: for each perk in perk_identities on actor, remove all active
 * modifiers (0x4a700c34 while non-empty) BEFORE setting first matching assoc->enabled = 0. */
Sf2AnimResult sf2_perk_manager_disable_perks(Sf2PerkManager *mgr, Sf2PerkModRuntime *runtime,
    uint32_t actor, const uint32_t *perk_identities, size_t perk_count);
/* 0x4a701338 -> 0x4a6fbef8 + 0x4a700c34: clear PerkStart cache, then remove all active
 * modifiers across every registered actor and PerkState without changing enabled flags. */
Sf2AnimResult sf2_perk_manager_reset(Sf2PerkManager *mgr, Sf2PerkModRuntime *runtime);
/* 0x4a6fda74: collect {perk_name, action_name, action_tag} for active records targeting target_actor. */
Sf2AnimResult sf2_perk_manager_active_descriptions(const Sf2PerkManager *mgr,
    uint32_t target_actor, Sf2PerkModDescription *out, size_t capacity, size_t *out_count);
/* 0x4a6fc408: collect {perk_name, action_name, action_name} for retired records targeting target_actor. */
Sf2AnimResult sf2_perk_manager_retired_descriptions(const Sf2PerkManager *mgr,
    uint32_t target_actor, Sf2PerkModDescription *out, size_t capacity, size_t *out_count);

#ifdef __cplusplus
}
#endif
#endif
