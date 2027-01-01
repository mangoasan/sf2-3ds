#include "sf2/move_candidate_producer.h"
#include "sf2/move_points.h"

/* SF2 1.9.38 Move candidate producer 0x4a4884f0 and the direction 0x4a46b334.
 * Freestanding, deterministic, zero heap allocation. */

static int text_list_valid(const Sf2MoveTextList *list)
{
    if (!list->items && list->count) return 0;
    for (uint32_t i = 0; i < list->count; ++i)
        if (!list->items[i].data && list->items[i].length) return 0;
    return 1;
}

static int already_candidate(const Sf2MoveCandidateBuffer *buf, const Sf2MoveSelectMove *move)
{
    for (uint32_t i = 0; i < buf->count; ++i)
        if (buf->items[i].move == move) return 1;
    return 0;
}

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

Sf2AnimResult sf2_move_direction_of(const Sf2MoveSetDirection *set, const struct Sf2MovePointContext *context,
                                    int32_t facing, int32_t *direction)
{
    if (!set || !context || !context->prepared || !direction) return SF2_ANIM_ARGUMENT;
    if (!set->from) {                                       /* 4a46b34c */
        *direction = facing;
        return SF2_ANIM_OK;
    }
    const int32_t impulse = context->prepared->remaining;
    float along;
    if (set->mode == SF2_MOVE_DIRECTION_POINTS) {
        Sf2Vec3 from, to;
        Sf2AnimResult rc = sf2_move_point_resolve(context, set->to, &to, 0);    /* 4a46b3a0: +0x114 first */
        if (rc == SF2_ANIM_OK) rc = sf2_move_point_resolve(context, set->from, &from, 0);
        if (rc != SF2_ANIM_OK) return rc;
        along = to.x - from.x;
    } else if (set->mode == SF2_MOVE_DIRECTION_IMPULSE) {
        along = (float)impulse;
    } else {
        along = impulse == INT32_MIN ? (float)INT32_MIN : (float)-impulse;      /* rsb wraps */
    }
    *direction = along >= 0.0f ? 1 : -1;
    return SF2_ANIM_OK;
}

/* ctx+0x84 of one Move (4a4886e4..4a488738). */
static Sf2AnimResult choose_direction(const Sf2MoveDirections *directions, const Sf2MoveProducerModel *model,
                                      const Sf2MoveProducerMove *move, int32_t *direction)
{
    const Sf2ModelPlayMove *play = move->select->play;
    if (!directions || !directions->items || !play || !play->fields) return SF2_ANIM_ARGUMENT;
    if (!play->fields->id || play->fields->id > directions->count) return SF2_ANIM_RANGE;
    const Sf2MovePointContext context = {&model->owner->context.prepared, model->move_word_80};
    return sf2_move_direction_of(&directions->items[play->fields->id - 1u], &context, model->owner->model.sign,
                                 direction);
}

Sf2AnimResult sf2_move_candidates_produce(
    Sf2MoveContextManager *manager, uint32_t model_index, Sf2MoveProducerModel *model,
    const Sf2MoveProducerEvent *event, const Sf2MoveProducerMove *moves, uint32_t move_count,
    Sf2MoveCandidateBuffer *out_candidates, Sf2MoveProducerStats *stats)
{
    return sf2_move_candidates_produce_enemy(manager, model_index, model, 0, 0, event, moves, move_count,
                                             out_candidates, stats);
}

Sf2AnimResult sf2_move_candidates_produce_enemy(
    Sf2MoveContextManager *manager,
    uint32_t model_index,
    Sf2MoveProducerModel *model,
    Sf2MoveProducerModel *enemy,
    const Sf2MoveDirections *directions,
    const Sf2MoveProducerEvent *event,
    const Sf2MoveProducerMove *moves,
    uint32_t move_count,
    Sf2MoveCandidateBuffer *out_candidates,
    Sf2MoveProducerStats *stats)
{
    if (!manager || !model || !model->owner || !event || !out_candidates)
        return SF2_ANIM_ARGUMENT;
    if ((!moves && move_count) ||
        (!out_candidates->items && out_candidates->capacity) ||
        out_candidates->count > out_candidates->capacity)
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

    for (uint32_t i = 0; i < move_count; ++i) {
        if (!moves[i].select || !text_list_valid(&moves[i].names) ||
            (!moves[i].events && moves[i].event_count) ||
            (!moves[i].conditions && moves[i].condition_count))
            return SF2_ANIM_ARGUMENT;
        for (uint32_t s = 0; s < moves[i].event_count; ++s)
            if (!moves[i].events[s].id) return SF2_ANIM_ARGUMENT;
    }

    Sf2MoveProducerStats local = {0u, 0u, 0u, 0u, 0u, 0u, 0u, 0u};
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

    for (uint32_t m = 0; m < move_count; ++m) {
        const Sf2MoveProducerMove *mv = &moves[m];
        for (uint32_t s = 0; s < mv->event_count; ++s) {
            Sf2MoveProducerEventSpec *pspec = &mv->events[s];
            Sf2MoveEventSpec *spec = &pspec->spec;

            /* 0x4a4885b0: dedup Move before Player filter and event matcher. */
            if (already_candidate(out_candidates, mv->select)) {
                ++local.dedup_skips;
                continue;
            }

            /* 0x4a488638: Player filter (5 any, 1 ==model, 2 !=model, 3 parent, 4 last child). */
            if (!player_matches(spec->player, model, event->source)) {
                ++local.player_skips;
                continue;
            }

            /* 0x4a488690: event match BEFORE copying Move names into ctx+0x14. */
            uint32_t matched = 0u;
            Sf2AnimResult rc = match_event_spec(spec, event, ctx, &matched);
            if (rc != SF2_ANIM_OK) return rc;
            if (!matched) continue;
            ++local.event_matches;

            /* 0x4a4886b8..0x4a488750: Move names -> ctx+0x14, direction (1 without
             * an enemy) -> +0x84, MoveInfo+0x80 -> ctx+0x88. */
            ctx->moves = mv->names;
            int32_t direction = 1;
            if (enemy) {
                rc = choose_direction(directions, model, mv, &direction);
                if (rc != SF2_ANIM_OK) return rc;
            }
            ctx->direction = direction;
            model->move_word_80 = mv->word_80;

            /* 0x4a488754 / 0x4a4888c8: temporary ctx+0xa8 = 0 for chained KeyPressed. */
            int chained_key = (event->base.type == 2u && event->base.chained != 0u);
            if (chained_key) ctx->keys_check = 0u;

            /* 0x4a488760 / 0x4a4888ec: temporary Hit Type on spec+0x1c. */
            if (spec->type == 6u) {
                if (!event->source) return SF2_ANIM_ARGUMENT;
                if (event->source->critical) {
                    if (event->source->shock) {
                        spec->type_name.data = "Critical|Shock";
                        spec->type_name.length = 14u;
                        local.last_hit_type_kind = 3u;
                    } else {
                        spec->type_name.data = "Critical";
                        spec->type_name.length = 8u;
                        local.last_hit_type_kind = 1u;
                    }
                    ++local.hit_type_writes;
                } else if (event->source->shock) {
                    spec->type_name.data = "Shock";
                    spec->type_name.length = 5u;
                    local.last_hit_type_kind = 2u;
                    ++local.hit_type_writes;
                } else {
                    if (!event->target) return SF2_ANIM_ARGUMENT;
                    if (event->target->block) {
                        spec->type_name.data = "Block";
                        spec->type_name.length = 5u;
                        local.last_hit_type_kind = 4u;
                        ++local.hit_type_writes;
                    }
                }
            }

            /* 0x4a48876c: 0x4a46a62c(move, model, NULL, spec). */
            Sf2MoveModelConditionsResult cres;
            me_points.pivot_side = model->move_word_80;
            const Sf2MoveCurrentEvent current = {spec->type, spec->type_name, sf2_move_event_hit_name(event->hit)};
            rc = sf2_move_conditions_eval_model_event(mv->conditions, mv->condition_count,
                                                      &me_node, &points, pspec->id, &current, &cres);
            if (rc != SF2_ANIM_OK) return rc;
            ++local.condition_evals;
            if (cres.event_model == &me_node)
                pspec->linked_model = model->owner;
            else if (model->parent && cres.event_model == &parent_node)
                pspec->linked_model = model->parent->owner;
            else if (model->last_child && cres.event_model == &child_node)
                pspec->linked_model = model->last_child->owner;
            else if (enemy && cres.event_model == &enemy_node)
                pspec->linked_model = enemy->owner;

            if (cres.value) {
                /* 0x4a488984 always proceeds to the push without an enemy. */
                if (enemy && event->base.chained && mv->select->word_5c == 2u) {
                    if (model->spare == SF2_MOVE_SPARE_UNKNOWN) return SF2_ANIM_UNSUPPORTED;
                    if (model->spare == SF2_MOVE_SPARE_YES) continue;   /* 4a4889e4: past the cleanup */
                }
                /* 0x4a4887a0..0x4a488858: push 0x18 candidate record. */
                if (out_candidates->count >= out_candidates->capacity) {
                    if (spec->type == 6u) {
                        spec->type_name.data = "";
                        spec->type_name.length = 0u;
                    }
                    if (chained_key) {
                        ctx->keys_check = 1u;
                        ++local.chained_key_resets;
                    }
                    return SF2_ANIM_RANGE;
                }
                Sf2MoveCandidate *cand = &out_candidates->items[out_candidates->count++];
                cand->move = mv->select;
                cand->sign = (uint32_t)ctx->direction;
                cand->context = model_index;
                cand->word_10 = event->base.type;
                cand->word_14 = pspec->id;
                cand->byte_8 = (event->base.type == 6u) ? 1u : 0u;
                cand->chained = event->base.chained;
                cand->reserved[0] = 0u;
                cand->reserved[1] = 0u;
                ++local.candidates_added;
            }

            /* 0x4a48885c..0x4a488894 / 0x4a488964: unconditional cleanup. */
            if (spec->type == 6u) {
                spec->type_name.data = "";
                spec->type_name.length = 0u;
            }
            if (chained_key) {
                ctx->keys_check = 1u;
                ++local.chained_key_resets;
            }
        }
    }

    if (stats) *stats = local;
    return SF2_ANIM_OK;
}

/* The condition side of one model: its context and the link of its event. */
static Sf2MoveConditionModel node_of(Sf2MoveProducerModel *m)
{
    return (Sf2MoveConditionModel){m ? &m->owner->context.prepared.condition : 0, 0, 0, 0, m ? &m->event_link : 0};
}

static Sf2MovePointContext points_of(const Sf2MoveProducerModel *m)
{
    return (Sf2MovePointContext){m ? &m->owner->context.prepared : 0, m ? m->move_word_80 : 0u};
}

Sf2AnimResult sf2_move_conditions_hold(Sf2MoveProducerModel *model, Sf2MoveProducerModel *enemy, const Sf2MoveDirections *directions,
    const Sf2MoveProducerMove *move, Sf2MoveProducerEventSpec *event, uint32_t *value)
{
    if (!model || !model->owner || !move || !move->select || !value || (enemy && !enemy->owner) || (model->parent && !model->parent->owner) ||
        (model->last_child && !model->last_child->owner))
        return SF2_ANIM_ARGUMENT;
    Sf2MoveConditionContext *ctx = &model->owner->context.prepared.condition;
    ctx->keys_check = 0u;                                   /* 4a444fcc */
    ctx->moves = move->names;
    int32_t direction;
    Sf2AnimResult rc = choose_direction(directions, model, move, &direction);
    if (rc != SF2_ANIM_OK) return rc;
    ctx->direction = direction;
    model->move_word_80 = move->word_80;
    Sf2MoveConditionModel enemy_node = node_of(enemy), parent_node = node_of(model->parent), child_node = node_of(model->last_child);
    Sf2MoveConditionModel me_node = node_of(model);
    me_node.enemy = enemy ? &enemy_node : 0;
    me_node.parent = model->parent ? &parent_node : 0;
    me_node.child = model->last_child ? &child_node : 0;
    const Sf2MovePointContext mine = points_of(model), theirs = points_of(enemy), parents = points_of(model->parent),
        childs = points_of(model->last_child);
    const Sf2MoveConditionPoints points = {&mine, enemy ? &theirs : 0, model->parent ? &parents : 0, model->last_child ? &childs : 0};
    const Sf2MoveCurrentEvent current = {event ? event->spec.type : 0u, event ? event->spec.type_name : (Sf2MoveText){0, 0u}, 0};
    Sf2MoveModelConditionsResult result;
    rc = sf2_move_conditions_eval_model_event(move->conditions, move->condition_count, &me_node, &points, event ? event->id : 0u, &current,
                                              &result);
    if (rc != SF2_ANIM_OK) return rc;
    if (event && result.event_model)
        event->linked_model = result.event_model == &me_node ? model->owner : result.event_model == &enemy_node ? enemy->owner :
            result.event_model == &parent_node ? model->parent->owner : model->last_child->owner;
    *value = result.value;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_tactics_allow(Sf2MoveProducerModel *model, const Sf2MoveDirections *directions,
    const Sf2MoveProducerMove *move, const Sf2MoveCondition *const *tactics, uint32_t count,
    uint32_t event, uint32_t *allowed)
{
    if (!model || !model->owner || !move || !move->select || (!tactics && count) || !allowed) return SF2_ANIM_ARGUMENT;
    Sf2MoveConditionContext *ctx = &model->owner->context.prepared.condition;
    ctx->moves = move->names;                               /* 4a487448 */
    int32_t direction;
    Sf2AnimResult rc = choose_direction(directions, model, move, &direction);
    if (rc != SF2_ANIM_OK) return rc;
    ctx->direction = direction;
    model->move_word_80 = move->word_80;
    const Sf2MovePointContext points = {&model->owner->context.prepared, model->move_word_80};
    Sf2MoveConditionResult result;
    rc = sf2_move_conditions_eval_points(tactics, count, &points, &result);
    if (rc != SF2_ANIM_OK) return rc;
    if (event) {                                            /* 4a46a5e0: both links, before the conditions */
        model->event_link = event;
        for (uint32_t s = 0u; s < move->event_count; ++s)
            if (move->events[s].id == event) move->events[s].linked_model = model->owner;
    }
    *allowed = result.value;
    return SF2_ANIM_OK;
}

_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveProducerEventSpec) == 40,
               "Sf2MoveProducerEventSpec ARM32 layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveProducerMove) == 32,
               "Sf2MoveProducerMove ARM32 layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveProducerModel) == 24,
               "Sf2MoveProducerModel ARM32 layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveProducerEvent) == 36,
               "Sf2MoveProducerEvent ARM32 layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveCandidateBuffer) == 12,
               "Sf2MoveCandidateBuffer ARM32 layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveProducerStats) == 32,
               "Sf2MoveProducerStats ARM32 layout");
