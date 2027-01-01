#include "sf2/move_event_dispatch.h"

/* SF2 1.9.38 outer event dispatch caller 0x4a489afc with genuine
 * Move bucket getter 0x4a495c5c and Trigger bucket getter 0x4a495d7c.
 * Freestanding, deterministic, zero heap allocation. */

uint32_t sf2_move_event_bucket_index(uint32_t event_type)
{
    switch (event_type) {
    case 1u:  return 1u;  /* +0x0c RoundStageStart */
    case 2u:  return 2u;  /* +0x18 KeyPressed */
    case 3u:  return 3u;  /* +0x24 KeyReleased */
    case 9u:  return 4u;  /* +0x30 AnimationStart */
    case 10u: return 5u;  /* +0x3c AnimationEnd */
    case 11u: return 6u;  /* +0x48 IntervalStart */
    case 12u: return 7u;  /* +0x54 IntervalEnd */
    case 6u:  return 8u;  /* +0x60 Hit */
    case 7u:  return 9u;  /* +0x6c Strike */
    case 13u: return 10u; /* +0x78 EveryFrame */
    case 14u: return 11u; /* +0x84 Birth */
    case 15u: return 12u; /* +0x90 ModExpires */
    default:  return 0u;  /* +0x00 base bucket (0, 4, 5, 8, >= 16) */
    }
}

static void add_move_stats(Sf2MoveProducerStats *dst, const Sf2MoveProducerStats *src)
{
    dst->dedup_skips += src->dedup_skips;
    dst->player_skips += src->player_skips;
    dst->event_matches += src->event_matches;
    dst->condition_evals += src->condition_evals;
    dst->candidates_added += src->candidates_added;
    dst->hit_type_writes += src->hit_type_writes;
    if (src->hit_type_writes) dst->last_hit_type_kind = src->last_hit_type_kind;
    dst->chained_key_resets += src->chained_key_resets;
}

static void add_action_stats(Sf2MoveActionProducerStats *dst,
                             const Sf2MoveActionProducerStats *src)
{
    dst->player_skips += src->player_skips;
    dst->event_matches += src->event_matches;
    dst->condition_evals += src->condition_evals;
    dst->queued += src->queued;
    dst->hit_type_writes += src->hit_type_writes;
    if (src->hit_type_writes) dst->last_hit_type_kind = src->last_hit_type_kind;
    dst->chained_key_resets += src->chained_key_resets;
}

/* Producer of the model whose context source is enemy. */
static Sf2MoveProducerModel *producer_of(Sf2MoveDispatchModel *const *models, uint32_t count,
                                         const Sf2MoveContextModel *enemy)
{
    for (uint32_t i = 0u; enemy && i < count; ++i)
        if (models[i] && models[i]->model && models[i]->model->owner && &models[i]->model->owner->model == enemy)
            return models[i]->model;
    return 0;
}

static Sf2AnimResult dispatch(
    Sf2MoveContextManager *manager,
    Sf2MoveDispatchModel *const *models,
    uint32_t model_count,
    uint32_t enemies,
    const Sf2MoveDirections *directions,
    const Sf2MoveProducerEvent *const *events,
    uint32_t event_count,
    Sf2MoveCandidateTable *out_candidates,
    Sf2MoveActionQueue *action_queue,
    Sf2MoveEventDispatchStats *stats)
{
    if (!manager || !out_candidates || !action_queue)
        return SF2_ANIM_ARGUMENT;
    if ((!models && model_count) || (!events && event_count))
        return SF2_ANIM_ARGUMENT;
    if ((!out_candidates->buffers && out_candidates->capacity) ||
        out_candidates->count > out_candidates->capacity)
        return SF2_ANIM_ARGUMENT;
    if ((!action_queue->items && action_queue->capacity) ||
        action_queue->count > action_queue->capacity)
        return SF2_ANIM_ARGUMENT;
    if (manager->context_count != model_count || (!manager->contexts && model_count))
        return SF2_ANIM_ARGUMENT;
    if (model_count > out_candidates->capacity)
        return SF2_ANIM_RANGE;

    for (uint32_t i = 0u; i < model_count; ++i) {
        const Sf2MoveDispatchModel *dm = models[i];
        if (!dm || !dm->model || !dm->model->owner)
            return SF2_ANIM_ARGUMENT;
        if (manager->contexts[i] != &dm->model->owner->context)
            return SF2_ANIM_ARGUMENT;
        const Sf2MoveContextModel *enemy = dm->model->owner->model.enemy;
        if (enemy && (!enemies || !producer_of(models, model_count, enemy)))
            return SF2_ANIM_UNSUPPORTED;

        const Sf2MoveCandidateBuffer *buf = &out_candidates->buffers[i];
        if ((!buf->items && buf->capacity) || buf->count > buf->capacity)
            return SF2_ANIM_ARGUMENT;

        for (uint32_t b = 0u; b < SF2_MOVE_EVENT_BUCKET_COUNT; ++b) {
            if (!dm->move_buckets[b].moves && dm->move_buckets[b].count)
                return SF2_ANIM_ARGUMENT;
            if (!dm->trigger_buckets[b].triggers && dm->trigger_buckets[b].count)
                return SF2_ANIM_ARGUMENT;
        }
    }

    for (uint32_t e = 0u; e < event_count; ++e) {
        if (!events[e]) return SF2_ANIM_ARGUMENT;
        if (events[e]->source && !events[e]->source->owner) return SF2_ANIM_ARGUMENT;
        if (events[e]->target && !events[e]->target->owner) return SF2_ANIM_ARGUMENT;
    }

    /* 0x4a489b04..0x4a489bb8: clear/recreate per-model candidate vectors to model_count. */
    for (uint32_t i = 0u; i < out_candidates->count; ++i)
        out_candidates->buffers[i].count = 0u;
    for (uint32_t i = 0u; i < model_count; ++i)
        out_candidates->buffers[i].count = 0u;
    out_candidates->count = model_count;

    Sf2MoveEventDispatchStats local;
    local.events_processed = 0u;
    local.model_visits = 0u;
    local.move_bucket_base_hits = 0u;
    local.trigger_bucket_base_hits = 0u;
    local.candidates_added = 0u;
    local.actions_queued = 0u;
    local.move_stats = (Sf2MoveProducerStats){0u, 0u, 0u, 0u, 0u, 0u, 0u, 0u};
    local.action_stats = (Sf2MoveActionProducerStats){0u, 0u, 0u, 0u, 0u, 0u, 0u};

    /* 0x4a489bb8..0x4a489c88: iterate events outer, models inner. */
    for (uint32_t e = 0u; e < event_count; ++e) {
        const Sf2MoveProducerEvent *ev = events[e];
        uint32_t bidx = sf2_move_event_bucket_index(ev->base.type);
        ++local.events_processed;

        for (uint32_t m = 0u; m < model_count; ++m) {
            Sf2MoveDispatchModel *dm = models[m];
            ++local.model_visits;

            /* 0x4a489c10 / 0x4a489c18: clear model+0x228 and model+0x22c. */
            dm->word_228 = 0u;
            dm->word_22c = 0u;

            /* 0x4a489c20 -> 0x4a495c5c, 0x4a489c38 -> 0x4a4884f0. */
            const Sf2MoveEventMoveBucket *mb = &dm->move_buckets[bidx];
            if (bidx == 0u) ++local.move_bucket_base_hits;
            Sf2MoveProducerStats mstats;
            Sf2MoveProducerModel *enemy = producer_of(models, model_count, dm->model->owner->model.enemy);
            Sf2AnimResult rc = sf2_move_candidates_produce_enemy(
                manager, m, dm->model, enemy, directions, ev, mb->moves, mb->count,
                &out_candidates->buffers[m], &mstats);
            if (rc != SF2_ANIM_OK) return rc;
            add_move_stats(&local.move_stats, &mstats);
            local.candidates_added += mstats.candidates_added;

            /* 0x4a489c44 -> 0x4a495d7c, 0x4a489c60 -> 0x4a488a00. */
            const Sf2MoveEventTriggerBucket *tb = &dm->trigger_buckets[bidx];
            if (bidx == 0u) ++local.trigger_bucket_base_hits;
            Sf2MoveActionProducerStats astats;
            rc = sf2_move_actions_produce_enemy(
                manager, m, dm->model, enemy, ev, tb->triggers, tb->count,
                action_queue, &astats);
            if (rc != SF2_ANIM_OK) return rc;
            add_action_stats(&local.action_stats, &astats);
            local.actions_queued += astats.queued;
        }
    }

    if (stats) *stats = local;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_event_dispatch(
    Sf2MoveContextManager *manager, Sf2MoveDispatchModel *const *models, uint32_t model_count,
    const Sf2MoveProducerEvent *const *events, uint32_t event_count, Sf2MoveCandidateTable *out_candidates,
    Sf2MoveActionQueue *action_queue, Sf2MoveEventDispatchStats *stats)
{
    return dispatch(manager, models, model_count, 0u, 0, events, event_count, out_candidates, action_queue, stats);
}

Sf2AnimResult sf2_move_event_dispatch_enemies(
    Sf2MoveContextManager *manager, Sf2MoveDispatchModel *const *models, uint32_t model_count,
    const Sf2MoveDirections *directions, const Sf2MoveProducerEvent *const *events, uint32_t event_count,
    Sf2MoveCandidateTable *out_candidates, Sf2MoveActionQueue *action_queue, Sf2MoveEventDispatchStats *stats)
{
    return dispatch(manager, models, model_count, 1u, directions, events, event_count, out_candidates, action_queue,
                    stats);
}

_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveEventMoveBucket) == 8, "MoveBucket ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveEventTriggerBucket) == 8, "TriggerBucket ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveDispatchModel) == 220, "DispatchModel ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveCandidateTable) == 12, "CandidateTable ARM32");
_Static_assert(sizeof(Sf2MoveEventDispatchStats) == 84, "DispatchStats layout");
