#include "sf2/perk_manager.h"
#include <string.h>

static int text_valid(Sf2ItemText t) { return !t.length || t.data != NULL; }
static int is_event_kind(uint32_t k) {
    return (k >= SF2_PERK_EVENT_CODE && k <= SF2_PERK_EVENT_FRAME) ||
           (k >= SF2_PERK_EVENT_ANIMATION && k <= SF2_PERK_EVENT_MOD_EXPIRES);
}
static Sf2PerkModParent *find_parent(Sf2PerkModFight *f, uint32_t identity) {
    if (!f || (f->parent_count && !f->parents) || f->parent_count > SIZE_MAX / sizeof *f->parents)
        return NULL;
    for (size_t i = 0; i < f->parent_count; ++i)
        if (f->parents[i].identity == identity) return &f->parents[i];
    return NULL;
}
static Sf2PerkModPerkState *find_entry_state(const Sf2PerkActorEntry *e, uint32_t identity) {
    if (!e || !e->states) return NULL;
    for (size_t i = 0; i < e->state_count; ++i)
        if (e->states[i] && e->states[i]->perk_identity == identity) return e->states[i];
    return NULL;
}
static Sf2PerkModPerkState *manager_find_state_bridge(void *ctx, const Sf2PerkModState *active) {
    Sf2PerkManager *mgr = ctx;
    if (!mgr || !active || !mgr->actors) return NULL;
    for (size_t a = 0; a < mgr->actor_count; ++a) {
        Sf2PerkActorEntry *e = mgr->actors[a];
        if (!e || !e->states) continue;
        for (size_t s = 0; s < e->state_count; ++s)
            if (e->states[s] && &e->states[s]->active == active) return e->states[s];
    }
    return NULL;
}
static Sf2AnimResult manager_mod_expires_bridge(void *ctx, Sf2PerkModRuntime *runtime,
    uint32_t emitter, uint32_t code) {
    return sf2_perk_manager_deliver((Sf2PerkManager *)ctx, runtime, emitter, code, 1u, NULL);
}
static Sf2AnimResult append_rec(Sf2PerkModState *s, Sf2PerkModRecord *r) {
    if (!s || s->capacity > SIZE_MAX / sizeof *s->records || s->count > s->capacity ||
        (s->capacity && !s->records)) return SF2_ANIM_ARGUMENT;
    if (s->count == s->capacity) return SF2_ANIM_RANGE;
    s->records[s->count++] = r;
    return SF2_ANIM_OK;
}
static Sf2AnimResult claim_perk_state(Sf2PerkManager *mgr, Sf2PerkActorEntry *entry,
    uint32_t perk_identity, Sf2PerkModPerkState **out) {
    Sf2PerkModPerkState *ps = find_entry_state(entry, perk_identity);
    if (ps) { *out = ps; return SF2_ANIM_OK; }
    if (mgr->state_used > mgr->state_capacity ||
        mgr->state_capacity > SIZE_MAX / sizeof *mgr->state_pool ||
        (mgr->state_capacity && !mgr->state_pool)) return SF2_ANIM_ARGUMENT;
    if (mgr->state_used == mgr->state_capacity) return SF2_ANIM_RANGE;
    if (entry->state_count > entry->state_capacity ||
        entry->state_capacity > SIZE_MAX / sizeof *entry->states ||
        (entry->state_capacity && !entry->states)) return SF2_ANIM_ARGUMENT;
    if (entry->state_count == entry->state_capacity) return SF2_ANIM_RANGE;
    ps = mgr->state_pool[mgr->state_used++];
    if (!ps) return SF2_ANIM_ARGUMENT;
    ps->owner = entry->actor;
    ps->perk_identity = perk_identity;
    ps->enabled = 1u;
    ps->active.count = 0;
    ps->pending.count = 0;
    ps->used = 0;
    ps->old_count = 0;
    entry->states[entry->state_count++] = ps;
    *out = ps;
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_manager_init(Sf2PerkManager *mgr, Sf2PerkModFight *fight) {
    if (!mgr || !fight || !fight->event_namespace) return SF2_ANIM_ARGUMENT;
    if (mgr->actor_capacity > SIZE_MAX / sizeof *mgr->actors ||
        mgr->entry_capacity > SIZE_MAX / sizeof *mgr->entry_pool ||
        mgr->state_capacity > SIZE_MAX / sizeof *mgr->state_pool ||
        mgr->observer_capacity > SIZE_MAX / sizeof *mgr->observers) return SF2_ANIM_RANGE;
    if ((mgr->actor_capacity && !mgr->actors) ||
        (mgr->entry_capacity && !mgr->entry_pool) ||
        (mgr->state_capacity && !mgr->state_pool) ||
        (mgr->observer_capacity && !mgr->observers)) return SF2_ANIM_ARGUMENT;
    if (fight->event_namespace->capacity > SIZE_MAX / sizeof *fight->event_namespace->entries ||
        (fight->event_namespace->capacity && !fight->event_namespace->entries)) return SF2_ANIM_ARGUMENT;
    if (fight->retired.capacity > SIZE_MAX / sizeof *fight->retired.records ||
        (fight->retired.capacity && !fight->retired.records)) return SF2_ANIM_ARGUMENT;
    mgr->actor_count = 0;
    mgr->entry_used = 0;
    mgr->state_used = 0;
    mgr->observer_count = 0;
    mgr->fight = fight;
    fight->event_namespace->count = 0;
    fight->retired.count = 0;
    fight->depth = 0;
    fight->manager_context = mgr;
    fight->manager_deliver = manager_mod_expires_bridge;
    fight->manager_find_state = manager_find_state_bridge;
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_manager_observer_attach(Sf2PerkManager *mgr, const Sf2PerkObserver *obs) {
    if (!mgr || !obs) return SF2_ANIM_ARGUMENT;
    if (obs->kind != SF2_PERK_OBSERVER_FIGHT_MOD_EXPIRES) return SF2_ANIM_UNSUPPORTED;
    if (!obs->target_queue) return SF2_ANIM_ARGUMENT;
    if (mgr->observer_capacity > SIZE_MAX / sizeof *mgr->observers ||
        mgr->observer_count > mgr->observer_capacity ||
        (mgr->observer_capacity && !mgr->observers)) return SF2_ANIM_ARGUMENT;
    for (size_t i = 0; i < mgr->observer_count; ++i) {
        if (mgr->observers[i].kind == obs->kind &&
            mgr->observers[i].identity == obs->identity &&
            mgr->observers[i].target_queue == obs->target_queue) return SF2_ANIM_OK;
    }
    if (mgr->observer_count == mgr->observer_capacity) return SF2_ANIM_RANGE;
    mgr->observers[mgr->observer_count++] = *obs;
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_manager_observer_detach(Sf2PerkManager *mgr, const Sf2PerkObserver *obs) {
    if (!mgr || !obs) return SF2_ANIM_ARGUMENT;
    if (mgr->observer_capacity > SIZE_MAX / sizeof *mgr->observers ||
        mgr->observer_count > mgr->observer_capacity ||
        (mgr->observer_count && !mgr->observers)) return SF2_ANIM_ARGUMENT;
    for (size_t i = 0; i < mgr->observer_count; ++i) {
        if (mgr->observers[i].kind == obs->kind &&
            mgr->observers[i].identity == obs->identity &&
            mgr->observers[i].target_queue == obs->target_queue) {
            if (i + 1 < mgr->observer_count) {
                memmove(mgr->observers + i, mgr->observers + i + 1,
                    (mgr->observer_count - i - 1) * sizeof *mgr->observers);
            }
            --mgr->observer_count;
            return SF2_ANIM_OK;
        }
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_manager_remove_actor(Sf2PerkManager *mgr, uint32_t actor) {
    if (!mgr || mgr->actor_capacity > SIZE_MAX / sizeof *mgr->actors ||
        mgr->actor_count > mgr->actor_capacity ||
        (mgr->actor_count && !mgr->actors)) return SF2_ANIM_ARGUMENT;
    for (size_t i = 0; i < mgr->actor_count; ++i) {
        if (!mgr->actors[i]) return SF2_ANIM_ARGUMENT;
        if (mgr->actors[i]->actor == actor) {
            if (i + 1 < mgr->actor_count) {
                memmove(mgr->actors + i, mgr->actors + i + 1,
                    (mgr->actor_count - i - 1) * sizeof *mgr->actors);
            }
            --mgr->actor_count;
            return SF2_ANIM_OK;
        }
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_manager_clear_actors(Sf2PerkManager *mgr) {
    if (!mgr) return SF2_ANIM_ARGUMENT;
    mgr->actor_count = 0;
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_manager_add_actor(Sf2PerkManager *mgr, uint32_t actor,
    const Sf2PerkDef *const *perks, size_t perk_count) {
    if (!mgr || (perk_count && !perks)) return SF2_ANIM_ARGUMENT;
    if (perk_count > SIZE_MAX / sizeof *perks ||
        mgr->actor_capacity > SIZE_MAX / sizeof *mgr->actors ||
        mgr->entry_capacity > SIZE_MAX / sizeof *mgr->entry_pool) return SF2_ANIM_RANGE;
    if (mgr->actor_count > mgr->actor_capacity || mgr->entry_used > mgr->entry_capacity ||
        (mgr->actor_capacity && !mgr->actors) || (mgr->entry_capacity && !mgr->entry_pool))
        return SF2_ANIM_ARGUMENT;
    /* 0x4a6fc1fc always removes any existing ActorEntry for actor first (0x4a6faf58). */
    Sf2AnimResult status = sf2_perk_manager_remove_actor(mgr, actor);
    if (status) return status;
    if (mgr->actor_count == mgr->actor_capacity || mgr->entry_used == mgr->entry_capacity)
        return SF2_ANIM_RANGE;
    Sf2PerkActorEntry *entry = &mgr->entry_pool[mgr->entry_used++];
    if (entry->assoc_capacity > SIZE_MAX / sizeof *entry->assocs ||
        entry->state_capacity > SIZE_MAX / sizeof *entry->states) return SF2_ANIM_RANGE;
    if ((entry->assoc_capacity && !entry->assocs) ||
        (entry->state_capacity && !entry->states)) return SF2_ANIM_ARGUMENT;
    entry->actor = actor;
    entry->assoc_count = 0;
    entry->state_count = 0;
    for (uint32_t b = 0; b < SF2_PERK_EVENT_BUCKET_COUNT; ++b) {
        if (entry->buckets[b].capacity > SIZE_MAX / sizeof *entry->buckets[b].triggers)
            return SF2_ANIM_RANGE;
        if (entry->buckets[b].capacity && !entry->buckets[b].triggers) return SF2_ANIM_ARGUMENT;
        entry->buckets[b].count = 0;
    }
    mgr->actors[mgr->actor_count++] = entry;
    /* 0x4a6fc05c + 0x4a6da8b4: exact 13 event codes in original call order. */
    static const uint32_t codes[SF2_PERK_EVENT_BUCKET_COUNT] = {
        4u, 2u, 5u, 6u, 7u, 8u, 1u, 3u, 9u, 10u, 11u, 12u, 13u
    };
    for (size_t pi = 0; pi < perk_count; ++pi) {
        const Sf2PerkDef *p = perks[pi];
        if (!p || !p->perk_identity) continue;
        if (p->trigger_count > SIZE_MAX / sizeof *p->triggers ||
            (p->trigger_count && !p->triggers)) return SF2_ANIM_ARGUMENT;
        for (uint32_t ci = 0; ci < SF2_PERK_EVENT_BUCKET_COUNT; ++ci) {
            uint32_t code = codes[ci];
            Sf2PerkTriggerBucket *bucket = &entry->buckets[code - 1u];
            for (size_t ti = 0; ti < p->trigger_count; ++ti) {
                const Sf2PerkDefTrigger *t = &p->triggers[ti];
                if (t->event_count > SIZE_MAX / sizeof *t->events ||
                    (t->event_count && !t->events)) return SF2_ANIM_ARGUMENT;
                for (size_t ei = 0; ei < t->event_count; ++ei) {
                    if (is_event_kind(t->events[ei].kind) && t->events[ei].value == code) {
                        if (bucket->count == bucket->capacity) return SF2_ANIM_RANGE;
                        bucket->triggers[bucket->count++] = t;
                        break;
                    }
                }
            }
        }
        if (entry->assoc_count == entry->assoc_capacity) return SF2_ANIM_RANGE;
        entry->assocs[entry->assoc_count++] = (Sf2PerkAssoc){p->perk_identity, 1u};
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_manager_reset_actors(Sf2PerkManager *mgr, const uint32_t *actors,
    const Sf2PerkDef *const *const *perk_lists, const size_t *perk_counts, size_t count) {
    if (!mgr || (count && (!actors || !perk_lists || !perk_counts))) return SF2_ANIM_ARGUMENT;
    if (count > SIZE_MAX / sizeof *actors) return SF2_ANIM_RANGE;
    Sf2AnimResult status = sf2_perk_manager_clear_actors(mgr);
    if (status) return status;
    for (size_t i = 0; i < count; ++i) {
        status = sf2_perk_manager_add_actor(mgr, actors[i], perk_lists[i], perk_counts[i]);
        if (status) return status;
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_manager_enable_all(Sf2PerkManager *mgr) {
    if (!mgr || mgr->actor_capacity > SIZE_MAX / sizeof *mgr->actors ||
        mgr->actor_count > mgr->actor_capacity ||
        (mgr->actor_count && !mgr->actors)) return SF2_ANIM_ARGUMENT;
    for (size_t a = 0; a < mgr->actor_count; ++a) {
        Sf2PerkActorEntry *e = mgr->actors[a];
        if (!e || (e->assoc_count && !e->assocs)) return SF2_ANIM_ARGUMENT;
        for (size_t i = 0; i < e->assoc_count; ++i) e->assocs[i].enabled = 1u;
    }
    return SF2_ANIM_OK;
}
static Sf2AnimResult notify_mod_expires_observers(Sf2PerkManager *mgr, uint32_t emitter, uint32_t code) {
    if (code != 11u) return SF2_ANIM_OK;
    Sf2PerkNamespaceEntry *mod_slot = NULL;
    Sf2AnimResult status = sf2_perk_mod_event_slot(mgr->fight->event_namespace, "ModExpires", &mod_slot);
    if (status) return status;
    if (mod_slot->kind != SF2_PERK_NS_NONE &&
        (mod_slot->kind != SF2_PERK_NS_TEXT || !text_valid(mod_slot->text))) return SF2_ANIM_ARGUMENT;
    if (mgr->observer_capacity > SIZE_MAX / sizeof *mgr->observers ||
        mgr->observer_count > mgr->observer_capacity ||
        (mgr->observer_count && !mgr->observers)) return SF2_ANIM_ARGUMENT;
    uint32_t data_present = mod_slot->kind == SF2_PERK_NS_TEXT ? 1u : 0u;
    Sf2ItemText data_text = data_present ? mod_slot->text : (Sf2ItemText){0};
    for (size_t i = 0; i < mgr->observer_count; ++i) {
        const Sf2PerkObserver *obs = &mgr->observers[i];
        if (obs->kind != SF2_PERK_OBSERVER_FIGHT_MOD_EXPIRES) return SF2_ANIM_UNSUPPORTED;
        Sf2PerkFightEventQueue *q = obs->target_queue;
        if (!q || !q->actor_ids || !q->last_expired_present || !q->last_expired_names)
            return SF2_ANIM_ARGUMENT;
        if (q->pool_capacity > SIZE_MAX / sizeof *q->pool ||
            q->queue_capacity > SIZE_MAX / sizeof *q->queue ||
            q->actor_count > SIZE_MAX / sizeof *q->actor_ids) return SF2_ANIM_RANGE;
        if (q->pool_count > q->pool_capacity || q->queue_count > q->queue_capacity ||
            (q->pool_capacity && !q->pool) || (q->queue_capacity && !q->queue))
            return SF2_ANIM_ARGUMENT;
        if (emitter >= q->actor_count) return SF2_ANIM_RANGE;
        /* 0x4a407634: str r4, [emitter, #0x154] BEFORE 0x4a4863b8. */
        q->last_expired_present[emitter] = data_present;
        q->last_expired_names[emitter] = data_text;
        /* 0x4a485d74: scan pool for first entry with in_use == 0, else allocate new slot. */
        Sf2PerkFightQueueItem *item = NULL;
        for (size_t p = 0; p < q->pool_count; ++p) {
            if (!(q->pool[p].pool_in_use & 255u)) { item = &q->pool[p]; break; }
        }
        if (!item) {
            if (q->pool_count == q->pool_capacity) return SF2_ANIM_RANGE;
            item = &q->pool[q->pool_count++];
        }
        *item = (Sf2PerkFightQueueItem){
            1u, emitter, q->actor_ids[emitter], data_present, data_text, 0u, 15u
        };
        if (q->queue_count == q->queue_capacity) return SF2_ANIM_RANGE;
        q->queue[q->queue_count++] = item;
    }
    return SF2_ANIM_OK;
}
static Sf2AnimResult snapshot_local_names(Sf2PerkModFight *f, Sf2PerkModPerkState *ps, size_t *out_count) {
    *out_count = 0;
    if (!ps) return SF2_ANIM_OK;
    if (f->local_capacity > SIZE_MAX / sizeof *f->local_names ||
        ps->active.capacity > SIZE_MAX / sizeof *ps->active.records) return SF2_ANIM_RANGE;
    if (ps->active.count > ps->active.capacity ||
        (ps->active.count && !ps->active.records) ||
        ps->active.count > f->local_capacity ||
        (f->local_capacity && !f->local_names)) return SF2_ANIM_RANGE;
    for (size_t j = 0; j < ps->active.count; ++j) {
        if (!ps->active.records[j] || !ps->active.records[j]->data) return SF2_ANIM_ARGUMENT;
        f->local_names[j] = ps->active.records[j]->data->payload.name;
    }
    *out_count = ps->active.count;
    return SF2_ANIM_OK;
}
static Sf2AnimResult deliver_body(Sf2PerkManager *mgr, Sf2PerkModRuntime *r,
    uint32_t emitter, uint32_t code, uint32_t use_namespace,
    const Sf2PerkDefTrigger *forced_trigger) {
    Sf2PerkModFight *f = mgr->fight;
    Sf2PerkConditionRuntime *e = r->expressions;
    /* 0x4a700848: 0x4a6fd0a8 runs FIRST on both normal and forced calls. */
    Sf2AnimResult status = notify_mod_expires_observers(mgr, emitter, code);
    if (status) return status;
    /* 0x4a700868: ALWAYS looks up "Namespace" (inserts NONE if absent). */
    Sf2PerkNamespaceEntry *space = NULL;
    status = sf2_perk_mod_event_slot(f->event_namespace, "Namespace", &space);
    if (status) return status;
    Sf2ItemText ns = {0};
    if (space->kind == SF2_PERK_NS_TEXT) {
        ns = space->text;
        if (!text_valid(ns)) return SF2_ANIM_ARGUMENT;
    } else if (space->kind != SF2_PERK_NS_NONE) return SF2_ANIM_ARGUMENT;

    size_t actor_end = mgr->actor_count;
    for (size_t ai = 0; ai < actor_end; ++ai) {
        Sf2PerkActorEntry *entry = mgr->actors[ai];
        if (!entry || entry->actor >= r->actor_count) return SF2_ANIM_ARGUMENT;
        if (forced_trigger == NULL) {
            if (code < 1u || code > SF2_PERK_EVENT_BUCKET_COUNT) continue;
            const Sf2PerkTriggerBucket *bucket = &entry->buckets[code - 1u];
            if (bucket->count > bucket->capacity || (bucket->count && !bucket->triggers))
                return SF2_ANIM_ARGUMENT;
            size_t trig_end = bucket->count;
            uint32_t ev_stage = emitter < f->actor_count ? f->actors[emitter].stage : 0u;
            for (size_t ti = 0; ti < trig_end; ++ti) {
                const Sf2PerkDefTrigger *t = bucket->triggers[ti];
                if (!t || !t->perk_identity) return SF2_ANIM_ARGUMENT;
                /* First matching assoc in entry->assocs (0x4a7009c4..0x4a7009f4). */
                uint32_t enabled = 0u;
                for (size_t k = 0; k < entry->assoc_count; ++k) {
                    if (entry->assocs[k].perk_identity == t->perk_identity) {
                        enabled = entry->assocs[k].enabled & 255u;
                        break;
                    }
                }
                if (!enabled) continue;
                Sf2PerkModPerkState *existing = find_entry_state(entry, t->perk_identity);
                size_t local_count = 0;
                status = snapshot_local_names(f, existing, &local_count);
                if (status) return status;
                Sf2PerkModParent *parent = find_parent(f, t->perk_identity);
                if (!parent) return SF2_ANIM_ARGUMENT;
                /* 0x4a700a2c: parent Perk+0xe8 updated BEFORE Events. */
                parent->owner = entry->actor;
                Sf2PerkModifierNamespaces map;
                status = sf2_perk_mod_namespace_views(f, r, &map);
                if (status) return status;
                Sf2PerkModifierNamespaces *prev_ns = e->namespaces;
                uint32_t prev_owner = e->owner;
                const Sf2PerkLiveIntervals *prev_iv = e->live_intervals;
                const Sf2PerkMagicActor *prev_mg = e->live_magic;
                const Sf2PerkHealthActor *prev_hp = e->live_health;
                e->namespaces = &map;
                e->owner = entry->actor;
                if (r->intervals) e->live_intervals = r->intervals;
                if (r->magic && r->magic->actors && r->magic->actor_count == r->actor_count)
                    e->live_magic = r->magic->actors;
                if (r->health && r->health->actors && r->health->actor_count == r->actor_count)
                    e->live_health = r->health->actors;
                Sf2PerkPredicateEvent ev = {
                    code, emitter, entry->actor, ev_stage, use_namespace ? 1u : 0u, ns
                };
                Sf2PerkPredicateContext ctx = {
                    f->actors, f->actor_count, entry->actor, &ev,
                    f->local_names, local_count, f->event_namespace, e
                };
                uint32_t pass = 0;
                status = sf2_perk_trigger_events(t->events, t->event_count, &ctx, &pass);
                if (!status && pass)
                    status = sf2_perk_trigger_conditions(t->conditions, t->condition_count, &ctx, &pass);
                e->namespaces = prev_ns;
                e->owner = prev_owner;
                e->live_intervals = prev_iv;
                e->live_magic = prev_mg;
                e->live_health = prev_hp;
                Sf2AnimResult rec_st = sf2_perk_mod_namespace_reconcile(r, &map);
                if (status) return status;
                if (rec_st) return rec_st;
                if (!pass) continue;
                /* 0x4a6ff9f0: create PerkState if absent (even for 0 actions), queue Frames+records. */
                Sf2PerkModPerkState *ps = NULL;
                status = claim_perk_state(mgr, entry, t->perk_identity, &ps);
                if (status) return status;
                if (ps->used > ps->capacity || ps->capacity > SIZE_MAX / sizeof *ps->pool ||
                    (ps->capacity && !ps->pool) || (t->action_count && !t->actions))
                    return SF2_ANIM_ARGUMENT;
                for (size_t aj = 0; aj < t->action_count; ++aj) {
                    if (ps->used == ps->capacity) return SF2_ANIM_RANGE;
                    Sf2PerkModData *d = t->actions[aj];
                    if (!d) return SF2_ANIM_ARGUMENT;
                    d->owner = entry->actor;
                    d->perk_identity = t->perk_identity;
                    Sf2PerkModRecord *rec = &ps->pool[ps->used++];
                    status = sf2_perk_mod_prepare(rec, d, entry->actor, emitter, r);
                    if (status) return status;
                    status = append_rec(&ps->pending, rec);
                    if (status) return status;
                }
            }
        } else {
            /* Forced path (0x4a700928 -> 0x4a700aec): matches entry->actor == emitter,
             * checks first assoc enabled != 0, updates parent owner, SKIPS Events,
             * runs Conditions, and executes synchronously via 0x4a700298. */
            if (entry->actor != emitter) continue;
            if (!forced_trigger->perk_identity) return SF2_ANIM_ARGUMENT;
            uint32_t enabled = 0u;
            for (size_t k = 0; k < entry->assoc_count; ++k) {
                if (entry->assocs[k].perk_identity == forced_trigger->perk_identity) {
                    enabled = entry->assocs[k].enabled & 255u;
                    break;
                }
            }
            if (!enabled) continue;
            Sf2PerkModPerkState *existing = find_entry_state(entry, forced_trigger->perk_identity);
            size_t local_count = 0;
            status = snapshot_local_names(f, existing, &local_count);
            if (status) return status;
            Sf2PerkModParent *parent = find_parent(f, forced_trigger->perk_identity);
            if (!parent) return SF2_ANIM_ARGUMENT;
            parent->owner = entry->actor;
            Sf2PerkModifierNamespaces map;
            status = sf2_perk_mod_namespace_views(f, r, &map);
            if (status) return status;
            Sf2PerkModifierNamespaces *prev_ns = e->namespaces;
            uint32_t prev_owner = e->owner;
            const Sf2PerkLiveIntervals *prev_iv = e->live_intervals;
            const Sf2PerkMagicActor *prev_mg = e->live_magic;
            const Sf2PerkHealthActor *prev_hp = e->live_health;
            e->namespaces = &map;
            e->owner = entry->actor;
            if (r->intervals) e->live_intervals = r->intervals;
            if (r->magic && r->magic->actors && r->magic->actor_count == r->actor_count)
                e->live_magic = r->magic->actors;
            if (r->health && r->health->actors && r->health->actor_count == r->actor_count)
                e->live_health = r->health->actors;
            Sf2PerkPredicateContext ctx = {
                f->actors, f->actor_count, entry->actor, NULL,
                f->local_names, local_count, f->event_namespace, e
            };
            uint32_t pass = 0;
            status = sf2_perk_trigger_conditions(forced_trigger->conditions,
                forced_trigger->condition_count, &ctx, &pass);
            e->namespaces = prev_ns;
            e->owner = prev_owner;
            e->live_intervals = prev_iv;
            e->live_magic = prev_mg;
            e->live_health = prev_hp;
            Sf2AnimResult rec_st = sf2_perk_mod_namespace_reconcile(r, &map);
            if (status) return status;
            if (rec_st) return rec_st;
            if (!pass) continue;
            /* 0x4a700298: claim PerkState even when action_count == 0; execute synchronously. */
            Sf2PerkModPerkState *ps = NULL;
            status = claim_perk_state(mgr, entry, forced_trigger->perk_identity, &ps);
            if (status) return status;
            if (!forced_trigger->action_count) continue;
            if (ps->used > ps->capacity || ps->capacity > SIZE_MAX / sizeof *ps->pool ||
                (ps->capacity && !ps->pool) || !forced_trigger->actions) return SF2_ANIM_ARGUMENT;
            size_t base = ps->used;
            for (size_t aj = 0; aj < forced_trigger->action_count; ++aj) {
                if (ps->used == ps->capacity) return SF2_ANIM_RANGE;
                Sf2PerkModData *d = forced_trigger->actions[aj];
                if (!d) return SF2_ANIM_ARGUMENT;
                d->owner = entry->actor;
                d->perk_identity = forced_trigger->perk_identity;
                Sf2PerkModRecord *rec = &ps->pool[ps->used++];
                status = sf2_perk_mod_prepare(rec, d, entry->actor, emitter, r);
                if (status) return status;
            }
            for (size_t aj = 0; aj < forced_trigger->action_count; ++aj) {
                status = sf2_perk_mod_dispatch(&ps->active, &ps->pool[base + aj], r);
                if (status) return status;
            }
            status = sf2_perk_mod_sweep(&ps->active, r);
            if (status) return status;
        }
    }
    /* 0x4a700ac8 -> 0x4a700bb0: 0x4a700238 flush runs ONLY when forced_trigger == NULL. */
    if (forced_trigger == NULL) {
        size_t flush_actors = mgr->actor_count;
        for (size_t ai = 0; ai < flush_actors; ++ai) {
            Sf2PerkActorEntry *entry = mgr->actors[ai];
            if (!entry) return SF2_ANIM_ARGUMENT;
            size_t state_end = entry->state_count;
            for (size_t si = 0; si < state_end; ++si) {
                Sf2PerkModPerkState *ps = entry->states[si];
                if (!ps) return SF2_ANIM_ARGUMENT;
                size_t pend_end = ps->pending.count;
                if (!pend_end) continue;
                if (pend_end > ps->pending.capacity || !ps->pending.records)
                    return SF2_ANIM_ARGUMENT;
                for (size_t j = 0; j < pend_end; ++j) {
                    status = sf2_perk_mod_dispatch(&ps->active, ps->pending.records[j], r);
                    if (status) return status;
                }
                /* Clear pending end BEFORE sweep, matching 0x4a6ff11c line 366. */
                ps->pending.count = 0;
                status = sf2_perk_mod_sweep(&ps->active, r);
                if (status) return status;
            }
        }
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_manager_deliver(Sf2PerkManager *mgr, Sf2PerkModRuntime *r,
    uint32_t emitter, uint32_t code, uint32_t use_namespace,
    const Sf2PerkDefTrigger *forced_trigger) {
    if (!mgr || !mgr->fight || !r || !r->fight_present || r->fight != mgr->fight ||
        !r->expressions || !r->actors) return SF2_ANIM_ARGUMENT;
    Sf2PerkModFight *f = mgr->fight;
    if (f->actor_count > SIZE_MAX / sizeof *f->actors ||
        mgr->actor_capacity > SIZE_MAX / sizeof *mgr->actors) return SF2_ANIM_RANGE;
    if (!f->event_namespace || !f->actors || f->actor_count != r->actor_count ||
        mgr->actor_count > mgr->actor_capacity || (mgr->actor_count && !mgr->actors))
        return SF2_ANIM_ARGUMENT;
    if (emitter >= r->actor_count && emitter != UINT32_MAX) return SF2_ANIM_RANGE;
    if (f->depth >= 32u) return SF2_ANIM_RANGE;
    ++f->depth;
    Sf2AnimResult status = deliver_body(mgr, r, emitter, code, use_namespace, forced_trigger);
    --f->depth;
    return status;
}
Sf2AnimResult sf2_perk_manager_update(Sf2PerkManager *mgr, Sf2PerkModRuntime *r) {
    if (!mgr || !mgr->fight || !r) return SF2_ANIM_ARGUMENT;
    if (mgr->actor_count > mgr->actor_capacity || (mgr->actor_count && !mgr->actors))
        return SF2_ANIM_ARGUMENT;
    /* 0x4a7011a8: clear retired vector FIRST (0x4a6fb054). */
    mgr->fight->retired.count = 0;
    size_t actor_end = mgr->actor_count;
    for (size_t ai = 0; ai < actor_end; ++ai) {
        Sf2PerkActorEntry *entry = mgr->actors[ai];
        if (!entry) return SF2_ANIM_ARGUMENT;
        size_t state_end = entry->state_count;
        for (size_t si = 0; si < state_end; ++si) {
            Sf2PerkModPerkState *ps = entry->states[si];
            if (!ps) return SF2_ANIM_ARGUMENT;
            Sf2AnimResult status = sf2_perk_mod_tick(&ps->active, r);
            if (status) return status;
        }
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_manager_end_frame(Sf2PerkManager *mgr, Sf2PerkModRuntime *r) {
    if (!mgr || !mgr->fight || !r) return SF2_ANIM_ARGUMENT;
    if (mgr->actor_count > mgr->actor_capacity || (mgr->actor_count && !mgr->actors))
        return SF2_ANIM_ARGUMENT;
    size_t actor_end = mgr->actor_count;
    for (size_t ai = 0; ai < actor_end; ++ai) {
        Sf2PerkActorEntry *entry = mgr->actors[ai];
        if (!entry) return SF2_ANIM_ARGUMENT;
        size_t state_end = entry->state_count;
        for (size_t si = 0; si < state_end; ++si) {
            Sf2PerkModPerkState *ps = entry->states[si];
            if (!ps) return SF2_ANIM_ARGUMENT;
            /* 0x4a6fcf84: clears state->old_names, then sets Fight["ModExpires"] = NULL. */
            ps->old_count = 0;
            if (!r->fight_present) return SF2_ANIM_UNSUPPORTED;
            Sf2PerkNamespaceEntry *slot = NULL;
            Sf2AnimResult status = sf2_perk_mod_event_slot(mgr->fight->event_namespace, "ModExpires", &slot);
            if (status) return status;
            slot->kind = SF2_PERK_NS_NONE;
            slot->word = 0;
            slot->text = (Sf2ItemText){0};
            slot->animation = NULL;
        }
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_manager_disable_perks(Sf2PerkManager *mgr, Sf2PerkModRuntime *r,
    uint32_t actor, const uint32_t *perk_identities, size_t perk_count) {
    if (!mgr || !mgr->fight || !r || (perk_count && !perk_identities)) return SF2_ANIM_ARGUMENT;
    if (perk_count > SIZE_MAX / sizeof *perk_identities) return SF2_ANIM_RANGE;
    if (mgr->actor_count > mgr->actor_capacity || (mgr->actor_count && !mgr->actors))
        return SF2_ANIM_ARGUMENT;
    /* 0x4a70120c..0x4a70124c: find ActorEntry; return early if perk_count == 0 even when missing. */
    Sf2PerkActorEntry *entry = NULL;
    for (size_t ai = 0; ai < mgr->actor_count; ++ai) {
        if (!mgr->actors[ai]) return SF2_ANIM_ARGUMENT;
        if (mgr->actors[ai]->actor == actor) { entry = mgr->actors[ai]; break; }
    }
    if (!perk_count) return SF2_ANIM_OK;
    if (!entry) return SF2_ANIM_RANGE;
    for (size_t pi = 0; pi < perk_count; ++pi) {
        uint32_t pid = perk_identities[pi];
        size_t state_end = entry->state_count;
        for (size_t si = 0; si < state_end; ++si) {
            Sf2PerkModPerkState *ps = entry->states[si];
            if (!ps) return SF2_ANIM_ARGUMENT;
            if (ps->perk_identity == pid) {
                while (ps->active.count > 0) {
                    Sf2AnimResult status = sf2_perk_mod_remove(&ps->active, ps->active.records[0], r);
                    if (status) return status;
                }
            }
        }
        /* 0x4a701288..0x4a7012c8: disable FIRST matching assoc AFTER removing active records. */
        for (size_t k = 0; k < entry->assoc_count; ++k) {
            if (entry->assocs[k].perk_identity == pid) {
                entry->assocs[k].enabled = 0u;
                break;
            }
        }
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_manager_reset(Sf2PerkManager *mgr, Sf2PerkModRuntime *r) {
    if (!mgr || !mgr->fight || !r) return SF2_ANIM_ARGUMENT;
    if (mgr->actor_count > mgr->actor_capacity || (mgr->actor_count && !mgr->actors))
        return SF2_ANIM_ARGUMENT;
    /* 0x4a701348: clear global PerkStart cache FIRST (0x4a6fbef8). */
    if (r->expressions && r->expressions->starts) r->expressions->starts->count = 0;
    size_t actor_end = mgr->actor_count;
    for (size_t ai = 0; ai < actor_end; ++ai) {
        Sf2PerkActorEntry *entry = mgr->actors[ai];
        if (!entry) return SF2_ANIM_ARGUMENT;
        size_t state_end = entry->state_count;
        for (size_t si = 0; si < state_end; ++si) {
            Sf2PerkModPerkState *ps = entry->states[si];
            if (!ps) return SF2_ANIM_ARGUMENT;
            while (ps->active.count > 0) {
                Sf2AnimResult status = sf2_perk_mod_remove(&ps->active, ps->active.records[0], r);
                if (status) return status;
            }
        }
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_manager_active_descriptions(const Sf2PerkManager *mgr,
    uint32_t target_actor, Sf2PerkModDescription *out, size_t capacity, size_t *out_count) {
    if (!mgr || !out_count || (capacity && !out)) return SF2_ANIM_ARGUMENT;
    if (capacity > SIZE_MAX / sizeof *out) return SF2_ANIM_RANGE;
    if (mgr->actor_count > mgr->actor_capacity || (mgr->actor_count && !mgr->actors))
        return SF2_ANIM_ARGUMENT;
    size_t n = 0;
    for (size_t ai = 0; ai < mgr->actor_count; ++ai) {
        const Sf2PerkActorEntry *entry = mgr->actors[ai];
        if (!entry) return SF2_ANIM_ARGUMENT;
        for (size_t si = 0; si < entry->state_count; ++si) {
            const Sf2PerkModPerkState *ps = entry->states[si];
            if (!ps) return SF2_ANIM_ARGUMENT;
            for (size_t ri = 0; ri < ps->active.count; ++ri) {
                const Sf2PerkModRecord *rec = ps->active.records[ri];
                if (!rec || !rec->data) return SF2_ANIM_ARGUMENT;
                if (rec->target != target_actor) continue;
                if (n == capacity) return SF2_ANIM_RANGE;
                out[n++] = (Sf2PerkModDescription){
                    rec->data->perk_name,
                    rec->data->payload.name,
                    rec->data->payload.tag
                };
            }
        }
    }
    *out_count = n;
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_manager_retired_descriptions(const Sf2PerkManager *mgr,
    uint32_t target_actor, Sf2PerkModDescription *out, size_t capacity, size_t *out_count) {
    if (!mgr || !mgr->fight || !out_count || (capacity && !out)) return SF2_ANIM_ARGUMENT;
    if (capacity > SIZE_MAX / sizeof *out) return SF2_ANIM_RANGE;
    const Sf2PerkModState *ret = &mgr->fight->retired;
    if (ret->count > ret->capacity || (ret->count && !ret->records)) return SF2_ANIM_ARGUMENT;
    size_t n = 0;
    for (size_t ri = 0; ri < ret->count; ++ri) {
        const Sf2PerkModRecord *rec = ret->records[ri];
        if (!rec || !rec->data) return SF2_ANIM_ARGUMENT;
        if (rec->target != target_actor) continue;
        if (n == capacity) return SF2_ANIM_RANGE;
        /* Exact 0x4a6fc408 original behavior: action_name in BOTH slots 1 and 2. */
        out[n++] = (Sf2PerkModDescription){
            rec->data->perk_name,
            rec->data->payload.name,
            rec->data->payload.name
        };
    }
    *out_count = n;
    return SF2_ANIM_OK;
}
