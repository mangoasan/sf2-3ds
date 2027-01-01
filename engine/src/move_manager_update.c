#include "sf2/move_manager_update.h"
#include "sf2/move_sound.h"
#include "sf2/pow2.h"

/* SF2 1.9.38 MoveManager update 0x4a489fa0 -> 0x4a489d18, event
 * post 0x4a4863b8 / pool 0x4a485d74, the observer-only Action bodies and the
 * sound bodies of move_sound.c.
 * Freestanding, deterministic, zero heap allocation. */

#define EVENT_STRIKE 7u
#define EVENT_INTERVAL_END 12u

static Sf2MoveUpdateModel *model_of(const Sf2MoveProducerModel *producer)
{
    /* producer is the first member of a caller-owned mutable model. */
    return (Sf2MoveUpdateModel *)(uintptr_t)producer;
}

Sf2AnimResult sf2_move_manager_post(Sf2MoveManager *manager, uint32_t code,
    const Sf2MoveEventPayload *payload, uint32_t chained)
{
    if (!manager || !payload) return SF2_ANIM_ARGUMENT;
    Sf2MoveUpdateModel *source = code == EVENT_STRIKE ? payload->second : payload->first;   /* 4a4863e8 */
    if (!source || (!manager->pool && manager->pool_capacity)) return SF2_ANIM_ARGUMENT;
    uint32_t late = code == EVENT_INTERVAL_END;                                             /* 4a486404 */
    const Sf2MoveProducerEvent **target = late ? manager->pending : manager->events;
    uint32_t *count = late ? &manager->pending_count : &manager->event_count;
    if (*count >= (late ? manager->pending_capacity : manager->event_capacity)) return SF2_ANIM_RANGE;
    if (!target) return SF2_ANIM_ARGUMENT;

    /* 0x4a485d74: first record with used == 0, else append a new event. */
    uint32_t slot = 0u;
    while (slot < manager->pool_count && manager->pool[slot].used) ++slot;
    if (slot >= manager->pool_capacity) return SF2_ANIM_RANGE;
    if (slot == manager->pool_count) ++manager->pool_count;

    Sf2MoveEventSlot *s = &manager->pool[slot];
    s->used = 1u;
    s->event.base.interval = payload->interval;
    s->event.base.type = code;
    s->event.base.stage = payload->stage;
    s->event.base.chained = (uint8_t)chained;             /* 4a4863fc: strb */
    s->event.source = &source->producer;
    s->event.target = source->event_other;                /* 4a4863f8: source+0x150 */
    s->event.hit = payload->hit;
    s->event.expired_name = payload->expired_name;
    target[(*count)++] = &s->event;
    return SF2_ANIM_OK;
}

/* 0x4a49fd08 / 0x4a4a0284: the record of move, appended when missing. */
static Sf2AnimResult tracker_record(Sf2MoveTrackerList *list, const Sf2MoveUpdateMove *move, Sf2MoveTrackerRecord **out)
{
    if (!list || list->count > list->storage || list->count > list->capacity ||
        (!list->records && list->storage)) return SF2_ANIM_ARGUMENT;
    uint32_t i = 0u;
    while (i < list->count && list->records[i].move != move) ++i;
    if (i == list->count) {
        if (i >= list->storage) return SF2_ANIM_RANGE;
        if (list->count == list->capacity) {
            /* 4a49fe38: 2n (1 when empty); the copy loop stores +0x18 = 0. */
            for (uint32_t k = 0u; k < i; ++k) list->records[k].word_18 = 0u;
            list->capacity = i ? i * 2u : 1u;
        }
        list->records[i] = (Sf2MoveTrackerRecord){move, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0u};
        ++list->count;
    }
    *out = &list->records[i];
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_tracker_fold(Sf2MoveTrackerList *list, const Sf2MoveUpdateMove *move)
{
    Sf2MoveTrackerRecord *r;
    Sf2AnimResult rc = tracker_record(list, move, &r);
    if (rc != SF2_ANIM_OK) return rc;
    r->f08 = r->f08 + r->f04;                             /* 4a49fdcc */
    r->f14 = r->f14 + r->f10;
    r->f04 = 0.0f;
    r->f10 = 0.0f;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_tracker_count(Sf2MoveTrackerList *list, const Sf2MoveUpdateMove *move, uint32_t hits)
{
    if (!list || (!list->records && list->count) || list->count > list->storage) return SF2_ANIM_ARGUMENT;
    uint32_t last = 0u;
    for (uint32_t i = 0u; i < list->count; ++i)
        if (list->records[i].move == move) { last = list->records[i].word_18; break; }
    if ((int32_t)(hits - last) > 0) return SF2_ANIM_UNSUPPORTED;   /* 4a4a0600: powf decay */
    Sf2MoveTrackerRecord *r;
    Sf2AnimResult rc = tracker_record(list, move, &r);
    if (rc != SF2_ANIM_OK) return rc;
    r->word_18 = hits;                                    /* 4a4a0658 */
    r->f0c = r->f0c + 1.0f;
    return SF2_ANIM_OK;
}

/* 4a4a04a4 / 4a4a0598 up to the write of +0x18: the record of move, scaled by
 * what the hits since its last change leave of it. */
static Sf2AnimResult tracker_aged(Sf2MoveTrackerList *list, const Sf2MoveUpdateMove *move, uint32_t hits,
                                  float half_life, Sf2MoveTrackerRecord **out)
{
    Sf2AnimResult rc = tracker_record(list, move, out);
    if (rc != SF2_ANIM_OK) return rc;
    Sf2MoveTrackerRecord *r = *out;
    const int32_t grown = (int32_t)(hits - r->word_18);
    if (grown > 0) {
        const float rest = sf2_pow2f(-(float)grown / half_life);
        r->f08 = r->f08 * rest;
        r->f04 = r->f04 * rest;
        r->f14 = r->f14 * rest;
        r->f10 = r->f10 * rest;
        r->f0c = r->f0c * rest;
    }
    r->word_18 = hits;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_tracker_use(Sf2MoveTrackerList *list, const Sf2MoveUpdateMove *move, uint32_t hits,
                                   float half_life)
{
    Sf2MoveTrackerRecord *r;
    Sf2AnimResult rc = tracker_aged(list, move, hits, half_life, &r);
    if (rc == SF2_ANIM_OK) r->f0c = r->f0c + 1.0f;
    return rc;
}

Sf2AnimResult sf2_move_tracker_damage(Sf2MoveTrackerList *list, const Sf2MoveUpdateMove *move, float damage,
                                      uint32_t hits, float half_life)
{
    Sf2MoveTrackerRecord *r;
    Sf2AnimResult rc = tracker_aged(list, move, hits, half_life, &r);
    if (rc != SF2_ANIM_OK) return rc;
    r->f04 = damage + r->f04;
    r->f10 = r->f10 + 1.0f;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_tracker_read(Sf2MoveTrackerList *list, const Sf2MoveUpdateMove *move, uint32_t hits,
                                    float half_life, Sf2MoveTrackerRecord *known)
{
    Sf2MoveTrackerRecord *r;
    if (!known) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = tracker_aged(list, move, hits, half_life, &r);
    if (rc == SF2_ANIM_OK) *known = *r;
    return rc;
}

Sf2AnimResult sf2_move_tracker_read_near(Sf2MoveTrackerList *list, const Sf2MoveUpdateMove *move, uint32_t hits,
    float half_life, uint16_t *place, Sf2MoveTrackerRecord *known)
{
    if (!list || !place || !known) return SF2_ANIM_ARGUMENT;
    if (*place >= list->count || list->records[*place].move != move) {
        Sf2MoveTrackerRecord *r;
        Sf2AnimResult rc = tracker_record(list, move, &r);
        if (rc != SF2_ANIM_OK) return rc;
        if (list->count > UINT16_MAX) return SF2_ANIM_RANGE;
        *place = (uint16_t)(r - list->records);
    }
    Sf2MoveTrackerRecord *r = &list->records[*place];
    /* Nothing to age in a record of a Move that was never played: +0 stays +0. */
    if (half_life > 0.0f && r->f04 == 0.0f && r->f08 == 0.0f && r->f0c == 0.0f && r->f10 == 0.0f && r->f14 == 0.0f) {
        r->word_18 = hits;
        *known = *r;
        return SF2_ANIM_OK;
    }
    return sf2_move_tracker_read(list, move, hits, half_life, known);
}

static const Sf2MoveUpdateModel *root_of(const Sf2MoveUpdateModel *model)
{
    const Sf2MoveProducerModel *root = &model->producer;  /* 4a49653c: +0x620 chain */
    while (root->parent) root = root->parent;
    return model_of(root);
}

static Sf2MoveUpdateModel *enemy_of(const Sf2MoveUpdateModel *model)
{
    return model->producer.owner->model.enemy && model->event_other ? model_of(model->event_other) : 0;
}

Sf2AnimResult sf2_move_enemy_tracker(const Sf2MoveManager *m, const Sf2MoveEnemies *enemies,
    const Sf2MoveUpdateModel *model, Sf2MoveTrackerList **list, const Sf2MoveUpdateModel **root)
{
    if (!m || !model || !model->producer.owner || !list) return SF2_ANIM_ARGUMENT;
    const Sf2MoveUpdateModel *enemy = enemy_of(model);
    *list = 0;
    if (!enemy) return model->producer.owner->model.enemy ? SF2_ANIM_ARGUMENT : SF2_ANIM_OK;
    if (!enemies || !enemies->trackers) return SF2_ANIM_UNSUPPORTED;
    const Sf2MoveUpdateModel *top = root_of(enemy);
    for (uint32_t i = 0u; i < m->model_count && !*list; ++i)
        if (m->models[i] == top) *list = &enemies->trackers[i];
    if (!*list) return SF2_ANIM_ARGUMENT;
    if (root) *root = top;
    return SF2_ANIM_OK;
}

static void emit(Sf2MoveManager *m, Sf2MoveUpdateStats *st, Sf2MoveUpdateModel *model,
                 uint32_t channel, Sf2MoveUpdateAction *action, Sf2MoveUpdateModel *target)
{
    ++st->notifications;                                  /* 0x4a202560 */
    if (m->notify) m->notify(m->notify_context, model, channel, action, target);
}

/* 0x4a4964bc. */
static Sf2AnimResult run_delete(Sf2MoveManager *m, Sf2MoveUpdateStats *st, const Sf2MoveEnemies *enemies,
                                Sf2MoveUpdateModel *model, const Sf2MoveUpdateAction *action)
{
    const Sf2MoveProducerModel *target = 0;
    switch (action->base.player) {                        /* 4a4964d4 */
    case 1u: target = &model->producer; break;
    case 2u: {                                            /* +0x1e4 */
        const Sf2MoveUpdateModel *enemy = enemy_of(model);
        target = enemy ? &enemy->producer : 0;
        break;
    }
    case 3u: target = model->producer.parent; break;
    case 4u: target = model->producer.last_child; break;  /* *(+0x278 - 4) */
    default: break;                                       /* log 0x4a1d5570, 0 */
    }
    Sf2MoveTrackerList *theirs;
    Sf2AnimResult rc = sf2_move_enemy_tracker(m, enemies, model, &theirs, 0);
    if (rc == SF2_ANIM_OK && theirs) rc = sf2_move_tracker_fold(theirs, model->current_move);   /* kind 1 first */
    if (rc != SF2_ANIM_OK) return rc;
    rc = sf2_move_tracker_fold(&model_of(&root_of(model)->producer)->tracker_own, model->current_move);
    if (rc != SF2_ANIM_OK) return rc;
    emit(m, st, model, 5u, 0, target ? model_of(target) : 0);
    return SF2_ANIM_OK;
}

static int is_sound(const Sf2MoveUpdateAction *action)
{
    return action->method == SF2_MOVE_ACTION_SOUND || action->method == SF2_MOVE_ACTION_RANDOM_SOUND ||
           action->method == SF2_MOVE_ACTION_STOP_SOUND;
}

/* 0x4a4965b0 / 0x4a49661c / 0x4a496604 on a generator state. */
static Sf2AnimResult resolve_sound(const Sf2MoveUpdateModel *model, const Sf2MoveUpdateAction *action,
                                   uint32_t *random_state, Sf2MoveSoundCall *call, uint32_t *audible)
{
    return sf2_move_sound_resolve((const Sf2MoveSoundAction *)(const void *)action,
                                  &((const Sf2MoveVoicedModel *)(const void *)model)->voice, random_state, call, audible);
}

static Sf2AnimResult run_sound(Sf2MoveManager *m, Sf2MoveUpdateStats *st, const Sf2MoveAudio *audio,
                               const Sf2MoveUpdateModel *model, const Sf2MoveUpdateAction *action)
{
    Sf2MoveSoundCall call;
    uint32_t audible = 0u;
    Sf2AnimResult rc = resolve_sound(model, action, &m->random_state, &call, &audible);
    if (rc != SF2_ANIM_OK || !audible) return rc;
    ++st->notifications;                                  /* 0x4a2302e8 / 0x4a22e110 */
    if (audio->notify) audio->notify(audio->context, &call);
    return SF2_ANIM_OK;
}

/* Action vtable+8 (model). */
static Sf2AnimResult run_action(Sf2MoveManager *m, Sf2MoveUpdateStats *st, const Sf2MoveAudio *audio,
                                const Sf2MoveEnemies *enemies, const Sf2MoveEffects *effects, Sf2MoveUpdateModel *model,
                                Sf2MoveUpdateAction *action)
{
    if (audio && is_sound(action)) return run_sound(m, st, audio, model, action);
    if (effects && action->method == SF2_MOVE_ACTION_HIT_EFFECT) {      /* 0x4a4540a8 -> 0x4a496444 */
        effects->hit_effect(effects->context, model, action);
        return SF2_ANIM_OK;
    }
    if (effects && effects->create_player && action->method == SF2_MOVE_ACTION_CREATE_PLAYER)
        return effects->create_player(effects->context, model, action);
    switch (action->method) {
    case SF2_MOVE_ACTION_DELETE:
        return run_delete(m, st, enemies, model, action);
    case SF2_MOVE_ACTION_EFFECT:
    case SF2_MOVE_ACTION_STOP_EFFECT:
    case SF2_MOVE_ACTION_STOP_FOLLOW_EFFECT:
        action->linked_model = model;                     /* 0x4a4526a8 */
        emit(m, st, model, 7u + (action->method - SF2_MOVE_ACTION_EFFECT), action, 0);
        return SF2_ANIM_OK;
    case SF2_MOVE_ACTION_TRY_ON_END:
        emit(m, st, model, 14u, 0, 0);
        return SF2_ANIM_OK;
    case SF2_MOVE_ACTION_SHAKE_SCREEN:
        emit(m, st, model, 15u, action, 0);
        return SF2_ANIM_OK;
    case SF2_MOVE_ACTION_ZOOM_EFFECT:
        emit(m, st, model, 17u, action, 0);
        return SF2_ANIM_OK;
    default:
        return SF2_ANIM_UNSUPPORTED;
    }
}

/* 0x4a452668: named event, never a frame. */
static int action_on_event(const Sf2MoveUpdateAction *a, uint32_t type)
{
    return a->base.kind == 1u && a->base.value == type;
}

enum { WITH_HIT_EFFECT = 1u, WITH_CREATE_PLAYER = 2u };

static uint32_t offered(const Sf2MoveEffects *effects)
{
    return effects ? WITH_HIT_EFFECT | (effects->create_player ? (uint32_t)WITH_CREATE_PLAYER : 0u) : 0u;
}

/* One Action that is about to run. rng follows the RandomSound draws. */
static Sf2AnimResult check_action(const Sf2MoveUpdateAction *action, const Sf2MoveUpdateModel *model,
                                  const Sf2MoveAudio *audio, uint32_t effects, uint32_t *rng)
{
    if (audio && is_sound(action)) {
        Sf2MoveSoundCall call;
        uint32_t audible;
        return resolve_sound(model, action, rng, &call, &audible);
    }
    if ((effects & WITH_HIT_EFFECT) && action->method == SF2_MOVE_ACTION_HIT_EFFECT) return SF2_ANIM_OK;
    if ((effects & WITH_CREATE_PLAYER) && action->method == SF2_MOVE_ACTION_CREATE_PLAYER) return SF2_ANIM_OK;
    return action->method < SF2_MOVE_ACTION_SUPPORTED_COUNT ? SF2_ANIM_OK : SF2_ANIM_UNSUPPORTED;
}

static Sf2AnimResult check_actions(Sf2MoveUpdateAction *const *actions, uint32_t count,
                                   uint32_t by_event, uint32_t type, const Sf2MoveUpdateModel *model,
                                   const Sf2MoveAudio *audio, uint32_t effects, uint32_t *rng)
{
    if (!actions && count) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0u; i < count; ++i) {
        if (!actions[i]) return SF2_ANIM_ARGUMENT;
        if (by_event && !action_on_event(actions[i], type)) continue;
        Sf2AnimResult rc = check_action(actions[i], model, audio, effects, rng);
        if (rc != SF2_ANIM_OK) return rc;
    }
    return SF2_ANIM_OK;
}

/* Chained list: 4a487e.. copies the +9 candidates in list order, appends the
 * chosen one again and calls 0x4a4872c0. */
static Sf2AnimResult chain(const Sf2MoveUpdateScratch *scratch, const Sf2MoveCandidateBuffer *list,
                           uint32_t chosen, uint32_t *count)
{
    uint32_t n = 0u;
    for (uint32_t i = 0u; i <= list->count; ++i) {
        const Sf2MoveCandidate *c = &list->items[i < list->count ? i : chosen];
        if (i < list->count && !c->chained) continue;
        if (n >= scratch->inner_capacity) return SF2_ANIM_RANGE;
        scratch->inner_candidates[n] = *c;
        scratch->inner_info[n] = ((const Sf2MoveUpdateMove *)(const void *)c->move)->inner;
        ++n;
    }
    *count = n;
    return SF2_ANIM_OK;
}

static Sf2AnimResult run_inner(const Sf2MoveUpdateScratch *scratch, const Sf2MoveCandidateBuffer *list,
                               uint32_t chosen, uint32_t enemy, Sf2MoveInnerResult *out)
{
    uint32_t n = 0u;
    Sf2AnimResult rc = chain(scratch, list, chosen, &n);
    return rc != SF2_ANIM_OK ? rc : sf2_move_inner_select_idle(scratch->inner_candidates, scratch->inner_info, n, enemy,
                                                               scratch->inner_work, out);
}

/* 0x4a4872c0 with a brain, from its entry to its return. */
static Sf2AnimResult run_mind(Sf2MoveManager *m, uint32_t models, const Sf2MoveMinds *minds, uint32_t i, uint32_t chosen,
                              Sf2MoveUpdateResult *r)
{
    const Sf2MoveCandidateBuffer *b = &m->candidates.buffers[i];
    uint32_t n = 0u;
    Sf2MoveInnerChoice choice;
    Sf2AnimResult rc = chain(&m->scratch, b, chosen, &n);
    if (rc == SF2_ANIM_OK) rc = sf2_move_inner_select(m->scratch.inner_candidates, m->scratch.inner_info, n, i, minds,
                                                      m->scratch.inner_work, &m->random_state, &choice);
    if (rc != SF2_ANIM_OK) return rc;
    r->inner = choice.inner;
    r->outcome = SF2_MOVE_UPDATE_INNER_IDLE;
    r->selection.chosen = SF2_MOVE_SELECT_NONE;
    if (choice.chosen == SF2_MOVE_SELECT_NONE) return SF2_ANIM_OK;
    const Sf2MoveCandidate *c = &m->scratch.inner_candidates[choice.chosen];
    const Sf2MoveSelectModel *model = &m->models[i]->select;
    rc = sf2_move_select_check(model, c, m->scratch.contexts, models);
    if (rc == SF2_ANIM_OK) rc = sf2_move_select_one(model, c, m->scratch.contexts, &r->selection);
    if (rc != SF2_ANIM_OK) return rc;
    for (uint32_t k = 0u; k < b->count; ++k)            /* a list holds a Move once */
        if (b->items[k].move == c->move) r->selection.chosen = k;
    r->selection.top_count = choice.top_count;
    r->outcome = SF2_MOVE_UPDATE_INNER_SELECTED;
    return SF2_ANIM_OK;
}

static Sf2AnimResult check_selection(const Sf2MoveManager *m, const Sf2MoveMinds *minds, uint32_t rng)
{
    for (uint32_t i = 0u; i < m->model_count; ++i) {
        const Sf2MoveCandidateBuffer *b = &m->candidates.buffers[i];
        if (!b->count) continue;
        Sf2MoveCandidateList list = {b->items, b->count};
        Sf2MoveSelectChoice choice;
        Sf2AnimResult rc = sf2_move_select_choose(&list, &rng, &choice);
        if (rc != SF2_ANIM_OK) return rc;
        if (choice.chosen == SF2_MOVE_SELECT_NONE) return SF2_ANIM_UNSUPPORTED;
        if (choice.chained && minds) return SF2_ANIM_OK;
        if (choice.chained) {
            Sf2MoveInnerResult inner;
            rc = run_inner(&m->scratch, b, choice.chosen, enemy_of(m->models[i]) != 0, &inner);
        } else {
            rc = sf2_move_select_check(&m->models[i]->select, &b->items[choice.chosen],
                                       m->scratch.contexts, m->model_count);
        }
        if (rc != SF2_ANIM_OK) return rc;
    }
    return SF2_ANIM_OK;
}

/* 0x4a487ac0(mgr, &models, &candidates). Called for the dispatch models (+0x24) and, if Triggers made any, for the newborn (+0x30). */
static Sf2AnimResult run_selection(Sf2MoveManager *m, uint32_t first, uint32_t end, uint32_t context_count,
                                   const Sf2MoveMinds *minds, Sf2MoveUpdateResult *results)
{
    for (uint32_t i = first; i < end; ++i) {
        const Sf2MoveCandidateBuffer *b = &m->candidates.buffers[i];
        Sf2MoveUpdateResult *r = &results[i];
        *r = (Sf2MoveUpdateResult){0};
        r->selection.chosen = SF2_MOVE_SELECT_NONE;
        r->selection.transition.transition_index = SF2_MOVE_TRANSITION_NONE;
        if (!b->count) continue;
        Sf2MoveCandidateList list = {b->items, b->count};
        uint32_t rng = m->random_state;
        Sf2MoveSelectChoice choice;
        Sf2AnimResult rc = sf2_move_select_choose(&list, &rng, &choice);
        if (rc != SF2_ANIM_OK) return rc;
        if (choice.chained) {
            if (choice.chosen == SF2_MOVE_SELECT_NONE) return SF2_ANIM_UNSUPPORTED;
            if (minds) {
                m->random_state = rng;
                rc = run_mind(m, context_count, minds, i, choice.chosen, r);
                if (rc != SF2_ANIM_OK) return rc;
                r->selection.random = choice.random;
                m->models[i]->dispatch.word_228 = m->models[i]->select.state->word_228;
                m->models[i]->dispatch.word_22c = m->models[i]->select.state->word_22c;
                continue;
            }
            rc = run_inner(&m->scratch, b, choice.chosen, enemy_of(m->models[i]) != 0, &r->inner);
            if (rc != SF2_ANIM_OK) return rc;
            m->random_state = rng;
            r->selection.chosen = choice.chosen;
            r->selection.top_count = choice.top_count;
            r->selection.random = choice.random;
            r->outcome = SF2_MOVE_UPDATE_INNER_IDLE;
            continue;
        }
        rc = sf2_move_select_apply(&m->models[i]->select, 1u, &list, 1u, m->scratch.contexts,
                                   context_count, &m->random_state, &r->selection);
        if (rc != SF2_ANIM_OK) return rc;
        r->outcome = SF2_MOVE_UPDATE_SELECTED;
        m->models[i]->dispatch.word_228 = m->models[i]->select.state->word_228;
        m->models[i]->dispatch.word_22c = m->models[i]->select.state->word_22c;
    }
    return SF2_ANIM_OK;
}

/* 0x4a489e80 -> 0x4a489f84: 0x4a489afc(mgr, mgr+0x30, mgr+0x64) for models registered during this update. */
static Sf2AnimResult dispatch_newborn(Sf2MoveManager *m, uint32_t first, const Sf2MoveEnemies *enemies)
{
    if (m->model_count > m->scratch.model_capacity || m->model_count > m->candidates.capacity ||
        m->model_count > m->contexts->context_capacity)
        return SF2_ANIM_RANGE;
    for (uint32_t i = first; i < m->model_count; ++i) {
        Sf2MoveUpdateModel *u = m->models[i];
        m->scratch.dispatch[i] = &u->dispatch;
        m->scratch.contexts[i] = &u->producer.owner->context.prepared.condition;
        m->contexts->contexts[i] = &u->producer.owner->context;
        u->dispatch.word_228 = u->select.state->word_228;
        u->dispatch.word_22c = u->select.state->word_22c;
        m->candidates.buffers[i].count = 0u;
    }
    m->contexts->context_count = m->model_count;
    for (uint32_t e = 0u; e < m->event_count; ++e) {
        const Sf2MoveProducerEvent *ev = m->events[e];
        const uint32_t bidx = sf2_move_event_bucket_index(ev->base.type);
        for (uint32_t i = first; i < m->model_count; ++i) {
            const uint32_t slot = i - first;
            Sf2MoveUpdateModel *u = m->models[i];
            Sf2MoveDispatchModel *dm = &u->dispatch;
            Sf2MoveConditionContext *own_ctx = &u->producer.owner->context.prepared.condition;
            const Sf2MoveTextList saved_moves = own_ctx->moves;
            const int32_t saved_dir = own_ctx->direction;
            const uint32_t saved_w80 = u->producer.move_word_80;
            const uint32_t before = m->candidates.buffers[i].count;
            dm->word_228 = 0u;
            dm->word_22c = 0u;
            const Sf2MoveUpdateModel *enemy_u = enemies ? enemy_of(u) : 0;
            Sf2MoveProducerModel *enemy = enemy_u ? (Sf2MoveProducerModel *)(uintptr_t)&enemy_u->producer : 0;
            Sf2MoveProducerStats mstats;
            Sf2AnimResult rc = sf2_move_candidates_produce_enemy(
                m->contexts, i, dm->model, enemy, enemies ? &enemies->directions : 0, ev,
                dm->move_buckets[bidx].moves, dm->move_buckets[bidx].count,
                &m->candidates.buffers[i], &mstats);
            if (rc != SF2_ANIM_OK) return rc;
            /* 0x4a4886c8 / 0x4a488738 / 0x4a488750 write into mgr->contexts[slot] (0, 1, ...) of the dispatch vector. */
            if (mstats.event_matches && slot < first) {
                Sf2MoveConditionContext *dst_ctx = &m->contexts->contexts[slot]->prepared.condition;
                dst_ctx->moves = own_ctx->moves;
                dst_ctx->direction = own_ctx->direction;
                m->models[slot]->producer.move_word_80 = u->producer.move_word_80;
                own_ctx->moves = saved_moves;
                own_ctx->direction = saved_dir;
                u->producer.move_word_80 = saved_w80;
            }
            for (uint32_t c = before; c < m->candidates.buffers[i].count; ++c)
                if (slot < first) m->candidates.buffers[i].items[c].context = slot;
            Sf2MoveActionProducerStats astats;
            rc = sf2_move_actions_produce_enemy(
                m->contexts, i, dm->model, enemy, ev,
                dm->trigger_buckets[bidx].triggers, dm->trigger_buckets[bidx].count,
                &m->queue, &astats);
            if (rc != SF2_ANIM_OK) return rc;
        }
    }
    m->contexts->context_count = first;
    for (uint32_t i = first; i < m->model_count; ++i) {
        m->models[i]->select.state->word_228 = m->models[i]->dispatch.word_228;
        m->models[i]->select.state->word_22c = m->models[i]->dispatch.word_22c;
    }
    return SF2_ANIM_OK;
}

static Sf2AnimResult validate(const Sf2MoveManager *m, const Sf2MoveEnemies *enemies, const Sf2MoveUpdateResult *results)
{
    if (!m || !m->contexts) return SF2_ANIM_ARGUMENT;
    if (m->model_count && (!m->models || !results)) return SF2_ANIM_ARGUMENT;
    if (m->contexts->model_count != m->model_count || (!m->contexts->models && m->model_count))
        return SF2_ANIM_ARGUMENT;
    if ((!m->pool && m->pool_capacity) || m->pool_count > m->pool_capacity ||
        (!m->events && m->event_capacity) || m->event_count > m->event_capacity ||
        (!m->pending && m->pending_capacity) || m->pending_count > m->pending_capacity ||
        m->pending_capacity > m->event_capacity)
        return SF2_ANIM_ARGUMENT;
    const Sf2MoveUpdateScratch *s = &m->scratch;
    if (m->model_count > s->model_capacity) return SF2_ANIM_RANGE;
    if (m->model_count && (!s->dispatch || !s->contexts)) return SF2_ANIM_ARGUMENT;
    if (s->inner_capacity && (!s->inner_candidates || !s->inner_info || !s->inner_work))
        return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0u; i < m->model_count; ++i) {
        const Sf2MoveUpdateModel *u = m->models[i];
        if (!u || !u->producer.owner || u->dispatch.model != &u->producer || !u->select.state ||
            m->contexts->models[i] != u->producer.owner)
            return SF2_ANIM_ARGUMENT;
        const Sf2MoveContextModel *enemy = u->producer.owner->model.enemy;
        if (!enemy) continue;
        if (!enemies) return SF2_ANIM_UNSUPPORTED;
        if (!enemies->trackers || !u->event_other || !u->event_other->owner || &u->event_other->owner->model != enemy)
            return SF2_ANIM_ARGUMENT;
    }
    for (uint32_t i = 0u; i < m->event_count; ++i)
        if (!m->events[i]) return SF2_ANIM_ARGUMENT;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_manager_run_actions(Sf2MoveManager *m, Sf2MoveUpdateModel *model,
    Sf2MoveUpdateAction *const *actions, uint32_t action_count, const uint32_t *indices, uint32_t count,
    const Sf2MoveAudio *audio, uint32_t *ran)
{
    return sf2_move_manager_run_actions_enemies(m, model, actions, action_count, indices, count, audio, 0, ran);
}

Sf2AnimResult sf2_move_manager_run_actions_enemies(Sf2MoveManager *m, Sf2MoveUpdateModel *model,
    Sf2MoveUpdateAction *const *actions, uint32_t action_count, const uint32_t *indices, uint32_t count,
    const Sf2MoveAudio *audio, const Sf2MoveEnemies *enemies, uint32_t *ran)
{
    if (!indices) count = action_count;
    if (!m || !model || (!actions && count)) return SF2_ANIM_ARGUMENT;
    uint32_t rng = m->random_state;
    for (uint32_t i = 0u; i < count; ++i) {
        uint32_t k = indices ? indices[i] : i;
        if (k >= action_count) return SF2_ANIM_RANGE;
        if (!actions[k]) return SF2_ANIM_ARGUMENT;
        Sf2AnimResult rc = check_action(actions[k], model, audio, 0u, &rng);
        if (rc != SF2_ANIM_OK) return rc;
    }
    Sf2MoveUpdateStats st = {0};
    for (uint32_t i = 0u; i < count; ++i) {               /* 4a494490 */
        Sf2AnimResult rc = run_action(m, &st, audio, enemies, 0, model, actions[indices ? indices[i] : i]);
        if (rc != SF2_ANIM_OK) return rc;
    }
    if (ran) *ran = count;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_manager_update(Sf2MoveManager *m, const Sf2PerkManager *perks,
    Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats)
{
    return sf2_move_manager_update_audio(m, perks, 0, results, stats);
}

Sf2AnimResult sf2_move_manager_update_audio(Sf2MoveManager *m, const Sf2PerkManager *perks,
    const Sf2MoveAudio *audio, Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats)
{
    return sf2_move_manager_update_enemies(m, perks, audio, 0, results, stats);
}

Sf2AnimResult sf2_move_manager_update_enemies(Sf2MoveManager *m, const Sf2PerkManager *perks,
    const Sf2MoveAudio *audio, const Sf2MoveEnemies *enemies, Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats)
{
    return sf2_move_manager_update_effects(m, perks, audio, enemies, 0, results, stats);
}

Sf2AnimResult sf2_move_manager_update_effects(Sf2MoveManager *m, const Sf2PerkManager *perks,
    const Sf2MoveAudio *audio, const Sf2MoveEnemies *enemies, const Sf2MoveEffects *effects,
    Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats)
{
    return sf2_move_manager_update_minds(m, perks, audio, enemies, effects, 0, results, stats);
}

Sf2AnimResult sf2_move_manager_update_minds(Sf2MoveManager *m, const Sf2PerkManager *perks,
    const Sf2MoveAudio *audio, const Sf2MoveEnemies *enemies, const Sf2MoveEffects *effects,
    const Sf2MoveMinds *minds, Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats)
{
    if (effects && !effects->hit_effect) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = validate(m, enemies, results);
    if (rc != SF2_ANIM_OK) return rc;

    /* 0x4a489fa0 -> 0x4a486d88. */
    rc = enemies ? sf2_move_context_manager_prepare_enemies(m->contexts, perks) :
        sf2_move_context_manager_prepare(m->contexts, perks);
    if (rc != SF2_ANIM_OK) return rc;
    for (uint32_t i = 0u; i < m->model_count; ++i) {
        Sf2MoveUpdateModel *u = m->models[i];
        m->scratch.dispatch[i] = &u->dispatch;
        m->scratch.contexts[i] = &m->contexts->contexts[i]->prepared.condition;
        u->dispatch.word_228 = u->select.state->word_228;
        u->dispatch.word_22c = u->select.state->word_22c;
    }

    /* 4a489d38: 0x4a489afc(mgr, +0x24, +0x58). */
    Sf2MoveUpdateStats st;
    st.event_actions = st.triggers = st.trigger_actions = st.notifications = 0u;
    st.events_released = st.events_lost = st.events_rotated = st.events_overwritten = 0u;
    rc = enemies ? sf2_move_event_dispatch_enemies(m->contexts, m->scratch.dispatch, m->model_count,
                                                   &enemies->directions, m->events, m->event_count,
                                                   &m->candidates, &m->queue, &st.dispatch) :
        sf2_move_event_dispatch(m->contexts, m->scratch.dispatch, m->model_count, m->events,
                                m->event_count, &m->candidates, &m->queue, &st.dispatch);
    for (uint32_t i = 0u; i < m->model_count; ++i) {
        m->models[i]->select.state->word_228 = m->models[i]->dispatch.word_228;
        m->models[i]->select.state->word_22c = m->models[i]->dispatch.word_22c;
    }
    if (rc != SF2_ANIM_OK) return rc;

    const uint32_t models = m->model_count;
    /* Safety pass over everything that is about to run. */
    uint32_t dispatched = m->event_count;
    uint32_t queued = m->queue.count;
    uint32_t rng = m->random_state;
    for (uint32_t i = 0u; i < dispatched; ++i) {
        const Sf2MoveProducerEvent *ev = m->events[i];
        const Sf2MoveUpdateModel *u = ev->source ? model_of(ev->source) : 0;
        const Sf2MoveUpdateMove *move = u ? u->current_move : 0;
        if (!move) continue;
        rc = check_actions(move->actions, move->action_count, 1u, ev->base.type, u, audio, offered(effects), &rng);
        if (rc != SF2_ANIM_OK) return rc;
    }
    for (uint32_t i = 0u; i < queued; ++i) {
        if (!m->queue.items[i].trigger || !m->queue.items[i].model) continue;
        const Sf2MoveUpdateTrigger *t = (const Sf2MoveUpdateTrigger *)(const void *)m->queue.items[i].trigger;
        rc = check_actions(t->actions, t->action_count, 0u, 0u, model_of(m->queue.items[i].model), audio,
                           offered(effects), &rng);
        if (rc != SF2_ANIM_OK) return rc;
    }
    rc = check_selection(m, minds, rng);
    if (rc != SF2_ANIM_OK) return rc;

    /* 4a489d3c: event Actions of each source's current Move, 0x4a44f244. */
    for (uint32_t i = 0u; i < dispatched; ++i) {
        const Sf2MoveProducerEvent *ev = m->events[i];
        if (!ev->source) continue;
        Sf2MoveUpdateModel *u = model_of(ev->source);
        const Sf2MoveUpdateMove *move = u->current_move;
        if (!move) continue;
        uint32_t type = ev->base.type;
        for (uint32_t a = 0u; a < move->action_count; ++a) {
            if (!action_on_event(move->actions[a], type)) continue;
            rc = run_action(m, &st, audio, enemies, effects, u, move->actions[a]);
            if (rc != SF2_ANIM_OK) return rc;
            ++st.event_actions;
        }
    }

    /* 4a489d80: the vector is read again; every pool record of it is free. */
    st.events_lost = m->event_count - dispatched;
    for (uint32_t i = 0u; i < m->event_count; ++i) {
        for (uint32_t p = 0u; p < m->pool_count; ++p)
            if (&m->pool[p].event == m->events[i]) m->pool[p].used = 0u;
        ++st.events_released;
    }
    m->event_count = 0u;                                  /* 4a489e24 */

    /* 4a489e1c: 0x4a497304(model, *(trigger+4)+0x28) per queue record. */
    for (uint32_t i = 0u; i < queued; ++i) {
        const Sf2MoveActionQueueItem item = m->queue.items[i];
        if (!item.trigger || !item.model) continue;       /* 4a489e5c */
        const Sf2MoveUpdateTrigger *t = (const Sf2MoveUpdateTrigger *)(const void *)item.trigger;
        ++st.triggers;
        for (uint32_t a = 0u; a < t->action_count; ++a) {
            rc = run_action(m, &st, audio, enemies, effects, model_of(item.model), t->actions[a]);
            if (rc != SF2_ANIM_OK) return rc;
            ++st.trigger_actions;
        }
    }
    if (m->model_count > models) {                        /* 4a489e80 -> 4a489f84: newborn models */
        rc = dispatch_newborn(m, models, enemies);
        if (rc != SF2_ANIM_OK) return rc;
    }
    m->queue.count = 0u;                                  /* 4a489ecc */

    rc = run_selection(m, 0u, models, models, minds, results);         /* 4a489ed8 */
    if (rc != SF2_ANIM_OK) return rc;
    if (m->model_count > models) {                        /* 4a489edc -> 4a489f7c: newborn selection */
        rc = run_selection(m, models, m->model_count, m->model_count, minds, results);
        if (rc != SF2_ANIM_OK) return rc;
    }

    if (m->pending_count) {                               /* 4a489f58: events = pending */
        st.events_overwritten = m->event_count;
        st.events_rotated = m->pending_count;
        for (uint32_t i = 0u; i < m->pending_count; ++i) m->events[i] = m->pending[i];
        m->event_count = m->pending_count;
        m->pending_count = 0u;
    }
    ++m->counter;                                         /* 4a489f18 */
    for (uint32_t i = 0u; i < m->model_count; ++i) m->models[i]->word_224 = m->counter;
    if (stats) *stats = st;
    return SF2_ANIM_OK;
}

_Static_assert(offsetof(Sf2MoveUpdateModel, producer) == 0, "producer first");
_Static_assert(offsetof(Sf2MoveUpdateMove, select) == 0, "select first");
_Static_assert(offsetof(Sf2MoveUpdateTrigger, trigger) == 0, "trigger first");
_Static_assert(sizeof(Sf2MoveUpdateResult) == 84, "Sf2MoveUpdateResult layout");
_Static_assert(sizeof(Sf2MoveUpdateStats) == 116, "Sf2MoveUpdateStats layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveUpdateAction) == 24, "UpdateAction ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveUpdateMove) == 60, "UpdateMove ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveUpdateTrigger) == 28, "UpdateTrigger ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveTrackerRecord) == 28, "TrackerRecord ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveTrackerList) == 16, "TrackerList ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveUpdateModel) == 284, "UpdateModel ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveEventSlot) == 40, "EventSlot ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveUpdateScratch) == 28, "UpdateScratch ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveManager) == 116, "MoveManager ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveEventPayload) == 28, "EventPayload ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveEnemies) == 12, "MoveEnemies ARM32");
