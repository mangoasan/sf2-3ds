#include "sf2/move_action_producer.h"
#include "sf2/move_points.h"

/* SF2 1.9.38 0x4a488a00 -> 0x4a480d7c -> 0x4a485ab8.
 * No allocation and no Action execution callback. */
static int player_matches(uint32_t player, const Sf2MoveProducerModel *model,
                          const Sf2MoveProducerModel *source)
{
    const Sf2MoveContextOwnedModel *ev_src = source ? source->owner : 0;
    const Sf2MoveContextOwnedModel *me = model->owner;
    if (player == 5u) return 1;
    if (player == 1u) return ev_src == me;
    if (player == 2u) return ev_src != me;
    if (player == 3u) return ev_src == (model->parent ? model->parent->owner : 0);
    if (player == 4u) return ev_src == (model->last_child ? model->last_child->owner : 0);
    return 0;
}

static Sf2AnimResult match_event_spec(const Sf2MoveEventSpec *spec,
                                      const Sf2MoveProducerEvent *event,
                                      const Sf2MoveConditionContext *ctx,
                                      uint32_t *matched)
{
    if (spec->type != event->base.type)
        return sf2_move_event_match(spec, &event->base, matched);
    switch (spec->type) {
    case 3u: case 9u: case 10u: {
        if (spec->player == 2u && spec->name.length != 0u && !event->source)
            return SF2_ANIM_ARGUMENT;
        uint32_t has_parent = (event->source && event->source->owner->model.parent) ? 1u : 0u;
        return sf2_move_event_match_context(spec, &event->base, ctx, has_parent, matched);
    }
    case 6u: case 7u:
        if (!event->source || !event->hit) return SF2_ANIM_ARGUMENT;
        if (event->hit->critical != event->source->critical ||
            event->hit->shock != event->source->shock)
            return SF2_ANIM_ARGUMENT;
        return sf2_move_event_match_hit(spec, &event->base, event->hit, matched);
    case 15u:
        return sf2_move_event_match_mod_expires(spec, &event->base, &event->expired_name, matched);
    default:
        return sf2_move_event_match(spec, &event->base, matched);
    }
}

Sf2AnimResult sf2_move_actions_produce(
    Sf2MoveContextManager *manager, uint32_t model_index,
    Sf2MoveProducerModel *model, const Sf2MoveProducerEvent *event,
    const Sf2MoveActionTrigger *const *triggers, uint32_t trigger_count,
    Sf2MoveActionQueue *queue, Sf2MoveActionProducerStats *stats)
{
    return sf2_move_actions_produce_enemy(manager, model_index, model, 0, event, triggers, trigger_count, queue, stats);
}

Sf2AnimResult sf2_move_actions_produce_enemy(
    Sf2MoveContextManager *manager, uint32_t model_index,
    Sf2MoveProducerModel *model, Sf2MoveProducerModel *enemy,
    const Sf2MoveProducerEvent *event,
    const Sf2MoveActionTrigger *const *triggers, uint32_t trigger_count,
    Sf2MoveActionQueue *queue, Sf2MoveActionProducerStats *stats)
{
    if (!manager || !model || !model->owner || !event || !queue)
        return SF2_ANIM_ARGUMENT;
    if ((!triggers && trigger_count) ||
        (!queue->items && queue->capacity) ||
        queue->count > queue->capacity)
        return SF2_ANIM_ARGUMENT;
    if (model_index >= manager->context_count || !manager->contexts ||
        manager->contexts[model_index] != &model->owner->context)
        return SF2_ANIM_ARGUMENT;
    if (model->owner->model.enemy && !enemy)
        return SF2_ANIM_UNSUPPORTED;
    if (enemy && (!enemy->owner || &enemy->owner->model != model->owner->model.enemy))
        return SF2_ANIM_ARGUMENT;

    /* Validate relation agreement with owner->model before any writes. */
    if (model->parent) {
        if (!model->parent->owner || &model->parent->owner->model != model->owner->model.parent)
            return SF2_ANIM_ARGUMENT;
    } else if (model->owner->model.parent) {
        return SF2_ANIM_ARGUMENT;
    }

    const Sf2MoveContextModel *expected_child = 0;
    if (model->owner->model.child_count) {
        if (!model->owner->model.children) return SF2_ANIM_ARGUMENT;
        expected_child = model->owner->model.children[model->owner->model.child_count - 1u];
    }
    if (model->last_child) {
        if (!model->last_child->owner || &model->last_child->owner->model != expected_child)
            return SF2_ANIM_ARGUMENT;
    } else if (expected_child) {
        return SF2_ANIM_ARGUMENT;
    }

    if (event->source && !event->source->owner) return SF2_ANIM_ARGUMENT;
    if (event->target && !event->target->owner) return SF2_ANIM_ARGUMENT;

    for (uint32_t t = 0; t < trigger_count; ++t) {
        const Sf2MoveActionTrigger *tr = triggers[t];
        if (!tr || !tr->id || (!tr->events && tr->event_count) ||
            (!tr->conditions && tr->condition_count)) return SF2_ANIM_ARGUMENT;
        for (uint32_t s = 0; s < tr->event_count; ++s)
            if (!tr->events[s].id) return SF2_ANIM_ARGUMENT;
    }
    Sf2MoveActionProducerStats local = {0u, 0u, 0u, 0u, 0u, 0u, 0u};
    Sf2MoveConditionContext *ctx = &manager->contexts[model_index]->prepared.condition;
    Sf2MoveConditionModel parent_node = {0, 0, 0, 0, 0};
    Sf2MoveConditionModel child_node = {0, 0, 0, 0, 0};
    if (model->parent) {
        parent_node.context = &model->parent->owner->context.prepared.condition;
        parent_node.link = &model->parent->event_link;
    }
    if (model->last_child) {
        child_node.context = &model->last_child->owner->context.prepared.condition;
        child_node.link = &model->last_child->event_link;
    }
    Sf2MoveConditionModel enemy_node = {0, 0, 0, 0, 0};
    if (enemy) {
        enemy_node.context = &enemy->owner->context.prepared.condition;
        enemy_node.link = &enemy->event_link;
    }
    Sf2MoveConditionModel me_node = {
        ctx,
        enemy ? &enemy_node : 0,
        model->parent ? &parent_node : 0,
        model->last_child ? &child_node : 0,
        &model->event_link
    };
    /* pivot_side is ModelConditions +0x88 of each model, read per Condition. */
    Sf2MovePointContext me_points = {&model->owner->context.prepared, 0u};
    Sf2MovePointContext parent_points = {0, 0u}, child_points = {0, 0u};
    if (model->parent)
        parent_points = (Sf2MovePointContext){&model->parent->owner->context.prepared, model->parent->move_word_80};
    if (model->last_child)
        child_points = (Sf2MovePointContext){&model->last_child->owner->context.prepared,
                                             model->last_child->move_word_80};
    Sf2MovePointContext enemy_points = {0, 0u};
    if (enemy) enemy_points = (Sf2MovePointContext){&enemy->owner->context.prepared, enemy->move_word_80};
    const Sf2MoveConditionPoints points = {&me_points, enemy ? &enemy_points : 0, model->parent ? &parent_points : 0,
                                           model->last_child ? &child_points : 0};

    for (uint32_t t = 0; t < trigger_count; ++t) {
        const Sf2MoveActionTrigger *tr = triggers[t];
        for (uint32_t s = 0; s < tr->event_count; ++s) {
            Sf2MoveProducerEventSpec *ps = &tr->events[s];
            Sf2MoveEventSpec *spec = &ps->spec;
            if (!player_matches(spec->player, model, event->source)) {
                ++local.player_skips;
                continue;
            }
            uint32_t matched = 0u;
            Sf2AnimResult rc = match_event_spec(spec, event, ctx, &matched);
            if (rc != SF2_ANIM_OK) return rc;
            if (!matched) continue;
            ++local.event_matches;
            int chained_key = event->base.type == 2u && event->base.chained != 0u;
            if (chained_key) ctx->keys_check = 0u;
            if (spec->type == 6u) {
                if (!event->source) return SF2_ANIM_ARGUMENT;
                if (event->source->critical) {
                    spec->type_name = event->source->shock
                        ? (Sf2MoveText){"Critical|Shock", 14u}
                        : (Sf2MoveText){"Critical", 8u};
                    local.last_hit_type_kind = event->source->shock ? 3u : 1u;
                    ++local.hit_type_writes;
                } else if (event->source->shock) {
                    spec->type_name = (Sf2MoveText){"Shock", 5u};
                    local.last_hit_type_kind = 2u;
                    ++local.hit_type_writes;
                } else if (event->source->block) {
                    spec->type_name = (Sf2MoveText){"Block", 5u};
                    local.last_hit_type_kind = 4u;
                    ++local.hit_type_writes;
                }
            }
            Sf2MoveModelConditionsResult cres;
            me_points.pivot_side = model->move_word_80;
            const Sf2MoveCurrentEvent current = {spec->type, spec->type_name, sf2_move_event_hit_name(event->hit)};
            rc = sf2_move_conditions_eval_model_event(tr->conditions, tr->condition_count,
                                                      &me_node, &points, ps->id, &current, &cres);
            if (rc != SF2_ANIM_OK) return rc;
            ++local.condition_evals;
            if (cres.event_model == &me_node) ps->linked_model = model->owner;
            else if (model->parent && cres.event_model == &parent_node)
                ps->linked_model = model->parent->owner;
            else if (model->last_child && cres.event_model == &child_node)
                ps->linked_model = model->last_child->owner;
            else if (enemy && cres.event_model == &enemy_node)
                ps->linked_model = enemy->owner;
            int full = 0;
            if (cres.value) {
                if (queue->count == queue->capacity) full = 1;
                else {
                    queue->items[queue->count++] = (Sf2MoveActionQueueItem){tr, model};
                    ++local.queued;
                }
            }
            if (spec->type == 6u) spec->type_name = (Sf2MoveText){"", 0u};
            if (chained_key) {
                ctx->keys_check = 1u;
                ++local.chained_key_resets;
            }
            if (full) return SF2_ANIM_RANGE;
        }
    }
    if (stats) *stats = local;
    return SF2_ANIM_OK;
}
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveActionTrigger) == 20, "Trigger ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveActionQueueItem) == 8, "queue item ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveActionQueue) == 12, "queue ARM32");
_Static_assert(sizeof(Sf2MoveActionProducerStats) == 28, "stats layout");
