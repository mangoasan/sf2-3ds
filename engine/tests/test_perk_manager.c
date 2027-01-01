#include <assert.h>
#include <string.h>
#include "sf2/perk_manager.h"

static Sf2ItemText txt(const char *s) { return (Sf2ItemText){s, strlen(s)}; }

int main(void) {
    /* Null / invalid argument rejection */
    assert(sf2_perk_manager_init(NULL, NULL) == SF2_ANIM_ARGUMENT);
    assert(sf2_perk_manager_observer_attach(NULL, NULL) == SF2_ANIM_ARGUMENT);
    assert(sf2_perk_manager_observer_detach(NULL, NULL) == SF2_ANIM_ARGUMENT);
    assert(sf2_perk_manager_add_actor(NULL, 0, NULL, 0) == SF2_ANIM_ARGUMENT);
    assert(sf2_perk_manager_remove_actor(NULL, 0) == SF2_ANIM_ARGUMENT);
    assert(sf2_perk_manager_clear_actors(NULL) == SF2_ANIM_ARGUMENT);
    assert(sf2_perk_manager_reset_actors(NULL, NULL, NULL, NULL, 0) == SF2_ANIM_ARGUMENT);
    assert(sf2_perk_manager_enable_all(NULL) == SF2_ANIM_ARGUMENT);
    assert(sf2_perk_manager_deliver(NULL, NULL, 0, 1, 1, NULL) == SF2_ANIM_ARGUMENT);
    assert(sf2_perk_manager_update(NULL, NULL) == SF2_ANIM_ARGUMENT);
    assert(sf2_perk_manager_end_frame(NULL, NULL) == SF2_ANIM_ARGUMENT);
    assert(sf2_perk_manager_disable_perks(NULL, NULL, 0, NULL, 0) == SF2_ANIM_ARGUMENT);
    assert(sf2_perk_manager_reset(NULL, NULL) == SF2_ANIM_ARGUMENT);
    assert(sf2_perk_manager_active_descriptions(NULL, 0, NULL, 0, NULL) == SF2_ANIM_ARGUMENT);
    assert(sf2_perk_manager_retired_descriptions(NULL, 0, NULL, 0, NULL) == SF2_ANIM_ARGUMENT);

    /* Minimal valid manager + fight setup */
    Sf2PerkNamespaceEntry ns_entries[16];
    Sf2PerkEventNamespace ev_ns = {ns_entries, 0, 16};
    Sf2PerkPredicateActor pactors[2] = {{1, 2, 0}, {0, 1, 0}};
    Sf2PerkModRecord *retired_ptrs[16];
    Sf2ItemText local_names[16], ns_names[32];
    Sf2PerkModifierNamespace ns_views[8];
    Sf2PerkModParent parents[2] = {{1, 0}, {2, 1}};
    Sf2PerkModFight fight = {
        .event_namespace = &ev_ns,
        .actors = pactors, .actor_count = 2,
        .retired = {retired_ptrs, 0, 16},
        .local_names = local_names, .local_capacity = 16,
        .namespace_names = ns_names, .namespace_capacity = 32,
        .namespace_views = ns_views, .namespace_view_capacity = 8,
        .parents = parents, .parent_count = 2,
    };

    Sf2PerkAssoc assoc_buf[4][8];
    Sf2PerkModPerkState *state_ptr_buf[4][8];
    const Sf2PerkDefTrigger *bucket_buf[4][SF2_PERK_EVENT_BUCKET_COUNT][16];
    Sf2PerkActorEntry entry_pool[4];
    for (size_t i = 0; i < 4; ++i) {
        entry_pool[i].actor = 0;
        entry_pool[i].assocs = assoc_buf[i];
        entry_pool[i].assoc_count = 0;
        entry_pool[i].assoc_capacity = 8;
        entry_pool[i].states = state_ptr_buf[i];
        entry_pool[i].state_count = 0;
        entry_pool[i].state_capacity = 8;
        for (size_t b = 0; b < SF2_PERK_EVENT_BUCKET_COUNT; ++b) {
            entry_pool[i].buckets[b] = (Sf2PerkTriggerBucket){bucket_buf[i][b], 0, 16};
        }
    }
    Sf2PerkActorEntry *active_actors[4];
    Sf2PerkModRecord *st_act[4][16], *st_pend[4][16];
    Sf2PerkModRecord st_pool[4][16];
    Sf2ItemText st_old[4][16];
    Sf2PerkModPerkState ps_storage[4];
    Sf2PerkModPerkState *state_pool[4];
    for (size_t i = 0; i < 4; ++i) {
        ps_storage[i] = (Sf2PerkModPerkState){
            .active = {st_act[i], 0, 16},
            .pending = {st_pend[i], 0, 16},
            .pool = st_pool[i], .used = 0, .capacity = 16,
            .old_names = st_old[i], .old_count = 0, .old_capacity = 16,
        };
        state_pool[i] = &ps_storage[i];
    }
    Sf2PerkObserver obs_buf[4];
    Sf2PerkManager mgr = {
        .actors = active_actors, .actor_capacity = 4,
        .entry_pool = entry_pool, .entry_capacity = 4,
        .state_pool = state_pool, .state_capacity = 4,
        .observers = obs_buf, .observer_capacity = 4,
    };

    assert(sf2_perk_manager_init(&mgr, &fight) == SF2_ANIM_OK);
    assert(fight.manager_context == &mgr);
    assert(fight.manager_deliver != NULL);
    assert(fight.manager_find_state != NULL);

    /* Observer attach/dedup/detach/unsupported/range */
    Sf2PerkFightQueueItem q_pool[4];
    Sf2PerkFightQueueItem *q_items[8];
    uint32_t actor_ids[2] = {101, 202};
    uint32_t last_pres[2] = {0, 0};
    Sf2ItemText last_names[2] = {{0}, {0}};
    Sf2PerkFightEventQueue fq = {
        .pool = q_pool, .pool_capacity = 4,
        .queue = q_items, .queue_capacity = 8,
        .actor_ids = actor_ids,
        .last_expired_present = last_pres,
        .last_expired_names = last_names,
        .actor_count = 2,
    };
    Sf2PerkObserver bad_obs = {.kind = 99, .identity = 1, .target_queue = &fq};
    assert(sf2_perk_manager_observer_attach(&mgr, &bad_obs) == SF2_ANIM_UNSUPPORTED);
    Sf2PerkObserver obs1 = {.kind = SF2_PERK_OBSERVER_FIGHT_MOD_EXPIRES, .identity = 1, .target_queue = &fq};
    Sf2PerkObserver obs2 = {.kind = SF2_PERK_OBSERVER_FIGHT_MOD_EXPIRES, .identity = 2, .target_queue = &fq};
    assert(sf2_perk_manager_observer_attach(&mgr, &obs1) == SF2_ANIM_OK);
    assert(sf2_perk_manager_observer_attach(&mgr, &obs1) == SF2_ANIM_OK); /* deduplicated */
    assert(mgr.observer_count == 1);
    assert(sf2_perk_manager_observer_attach(&mgr, &obs2) == SF2_ANIM_OK);
    assert(mgr.observer_count == 2);
    assert(sf2_perk_manager_observer_detach(&mgr, &obs1) == SF2_ANIM_OK);
    assert(mgr.observer_count == 1 && mgr.observers[0].identity == 2);
    assert(sf2_perk_manager_observer_attach(&mgr, &obs1) == SF2_ANIM_OK);
    assert(mgr.observer_count == 2 && mgr.observers[1].identity == 1);

    /* Indexing with duplicate events, multi-code trigger, zero-event trigger, NULL perk */
    Sf2PerkPredicate evs_dup[3] = {
        {.kind = SF2_PERK_EVENT_CODE, .player = 1, .value = 4},
        {.kind = SF2_PERK_EVENT_CODE, .player = 1, .value = 4},
        {.kind = SF2_PERK_EVENT_STAGE, .player = 2, .value = 1, .parameter = 1},
    };
    Sf2PerkEventFilter exp_filter = {.parent_perk = 1};
    Sf2PerkPredicate evs_exp[1] = {
        {.kind = SF2_PERK_EVENT_MOD_EXPIRES, .player = 0, .value = 11, .filter = &exp_filter},
    };
    Sf2PerkModData flag_data = {
        .payload = {.kind = 5, .player = 1, .retained = 1, .tag = txt("ModFlag"), .name = txt("FlagA"), .namespace_name = txt("NS")},
        .owner = 0, .perk_id = 11, .perk_identity = 1, .perk_name = txt("PerkOne"),
    };
    Sf2PerkModData *acts1[1] = {&flag_data};
    Sf2PerkDefTrigger trigs1[2] = {
        {.perk_identity = 1, .name = txt("T1"), .events = evs_dup, .event_count = 3, .actions = acts1, .action_count = 1},
        {.perk_identity = 1, .name = txt("NoEv"), .events = NULL, .event_count = 0, .actions = acts1, .action_count = 1},
    };
    Sf2PerkDef perk1 = {.perk_identity = 1, .name = txt("PerkOne"), .triggers = trigs1, .trigger_count = 2};
    Sf2PerkDef null_perk = {.perk_identity = 0};
    Sf2PerkDefTrigger trigs2[1] = {
        {.perk_identity = 2, .name = txt("T2"), .events = evs_exp, .event_count = 1},
    };
    Sf2PerkDef perk2 = {.perk_identity = 2, .name = txt("PerkTwo"), .triggers = trigs2, .trigger_count = 1};
    const Sf2PerkDef *list0[3] = {&perk1, &null_perk, &perk2};
    assert(sf2_perk_manager_add_actor(&mgr, 0, list0, 3) == SF2_ANIM_OK);
    assert(mgr.actor_count == 1);
    assert(mgr.actors[0]->assoc_count == 2); /* NULL perk skipped */
    assert(mgr.actors[0]->buckets[3].count == 1); /* code 4 indexed ONCE despite duplicate events */
    assert(mgr.actors[0]->buckets[0].count == 1); /* code 1 indexed */
    assert(mgr.actors[0]->buckets[10].count == 1); /* code 11 indexed */

    /* Runtime with ModFlag + forced caller + disablePerks + descriptions + end_frame + reset */
    Sf2PerkModActor mactors[2] = {{1, 1, NULL, 0, 0, NULL, 0, 0}, {0, 0, NULL, 0, 0, NULL, 0, 0}};
    Sf2PerkModRecord *ns_rec_buf[4][16];
    Sf2PerkModNamespace mod_ns_entries[4];
    for (size_t i = 0; i < 4; ++i) mod_ns_entries[i] = (Sf2PerkModNamespace){{0}, {ns_rec_buf[i], 0, 16}};
    Sf2PerkModNamespaces mod_ns = {mod_ns_entries, 0, 4};
    Sf2PerkStartEntry start_entries[4] = {{txt("PerkOne"), 3}};
    Sf2PerkStarts starts = {start_entries, 1, 4};
    Sf2PerkConditionRuntime expr = {.starts = &starts};
    Sf2PerkModRuntime rt = {
        .expressions = &expr,
        .actors = mactors, .actor_count = 2,
        .namespaces = &mod_ns,
        .fight_present = 1, .fight = &fight,
    };

    /* Forced trigger runs NoEv synchronously, skipping Events */
    assert(sf2_perk_manager_deliver(&mgr, &rt, 0, 0, 0, &trigs1[1]) == SF2_ANIM_OK);
    assert(mgr.actors[0]->state_count == 1);
    assert(mgr.actors[0]->states[0]->active.count == 1);

    /* Active descriptions (4a6fda74): third_text == action tag ("ModFlag") */
    Sf2PerkModDescription descs[4];
    size_t dcount = 0;
    assert(sf2_perk_manager_active_descriptions(&mgr, 0, descs, 4, &dcount) == SF2_ANIM_OK);
    assert(dcount == 1);
    assert(descs[0].perk_name.length == 7 && memcmp(descs[0].perk_name.data, "PerkOne", 7) == 0);
    assert(descs[0].action_name.length == 5 && memcmp(descs[0].action_name.data, "FlagA", 5) == 0);
    assert(descs[0].third_text.length == 7 && memcmp(descs[0].third_text.data, "ModFlag", 7) == 0);
    assert(sf2_perk_manager_active_descriptions(&mgr, 0, descs, 0, &dcount) == SF2_ANIM_RANGE);

    /* disablePerks with empty perks tolerates unknown actor */
    assert(sf2_perk_manager_disable_perks(&mgr, &rt, 99, NULL, 0) == SF2_ANIM_OK);
    uint32_t pids[1] = {1};
    assert(sf2_perk_manager_disable_perks(&mgr, &rt, 99, pids, 1) == SF2_ANIM_RANGE);

    /* disablePerks on actor 0 removes FlagA -> fires ModExpires -> notifies BOTH observers */
    assert(sf2_perk_manager_disable_perks(&mgr, &rt, 0, pids, 1) == SF2_ANIM_OK);
    assert(mgr.actors[0]->assocs[0].enabled == 0);
    assert(mgr.actors[0]->states[0]->active.count == 0);
    assert(fq.queue_count == 2);
    assert(fq.pool_count == 2);
    assert(fq.queue[0]->event_code == 15 && fq.queue[0]->actor_id == 101);
    assert(fq.queue[0]->data_present == 1 && fq.queue[0]->data_text.length == 5);

    /* Retired descriptions (4a6fc408): third_text == action_name ("FlagA") */
    assert(sf2_perk_manager_retired_descriptions(&mgr, 0, descs, 4, &dcount) == SF2_ANIM_OK);
    assert(dcount == 1);
    assert(descs[0].third_text.length == 5 && memcmp(descs[0].third_text.data, "FlagA", 5) == 0);

    /* Pool reuse after marking slot 0 free */
    fq.pool[0].pool_in_use = 0;
    assert(sf2_perk_manager_enable_all(&mgr) == SF2_ANIM_OK);
    assert(mgr.actors[0]->assocs[0].enabled == 1);
    assert(sf2_perk_manager_observer_detach(&mgr, &obs2) == SF2_ANIM_OK);
    assert(sf2_perk_manager_deliver(&mgr, &rt, 0, 11, 1, &trigs1[1]) == SF2_ANIM_OK);
    assert(fq.pool_count == 2 && fq.queue_count == 3 && fq.queue[2] == &fq.pool[0]);

    /* End-frame cleanup clears old_names and nulls ModExpires */
    assert(sf2_perk_manager_end_frame(&mgr, &rt) == SF2_ANIM_OK);
    assert(mgr.actors[0]->states[0]->old_count == 0);

    /* Reset clears PerkStart cache and removes active modifiers */
    assert(sf2_perk_manager_reset(&mgr, &rt) == SF2_ANIM_OK);
    assert(starts.count == 0);
    assert(mgr.actors[0]->states[0]->active.count == 0);

    /* Reject null emitter when Fight observer is attached */
    assert(sf2_perk_manager_deliver(&mgr, &rt, UINT32_MAX, 11, 1, NULL) == SF2_ANIM_RANGE);

    /* Remove and clear actors */
    assert(sf2_perk_manager_remove_actor(&mgr, 0) == SF2_ANIM_OK);
    assert(mgr.actor_count == 0);
    assert(sf2_perk_manager_clear_actors(&mgr) == SF2_ANIM_OK);
    return 0;
}
