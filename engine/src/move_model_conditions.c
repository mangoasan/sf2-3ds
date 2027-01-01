#include "sf2/move_points.h"
#include "sf2/move_model_conditions.h"

/* SF2 1.9.38 0x4a46a62c with 0x4a496700 (Player -> ModelObject) and
 * 0x4a45d404 / 0x4a45d328 (Operator on the caller's ModelConditions), over
 * the predicates of move_transition.c. Freestanding, no allocation. */

static int kind_supported(const Sf2MoveCondition *c, uint32_t points, uint32_t current)
{
    switch (c->kind) {
    case SF2_MOVE_CONDITION_EVENT:
        return current && c->event;
    case SF2_MOVE_CONDITION_DISTANCE: case SF2_MOVE_CONDITION_DIRECTION:
        return points && c->points;
    case SF2_MOVE_CONDITION_ROUND_STAGE: case SF2_MOVE_CONDITION_KEYS: case SF2_MOVE_CONDITION_PLAYER:
    case SF2_MOVE_CONDITION_HEALTH: case SF2_MOVE_CONDITION_OPERATOR: case SF2_MOVE_CONDITION_CURRENT_INTERVAL:
    case SF2_MOVE_CONDITION_CURRENT_ANIMATION: case SF2_MOVE_CONDITION_PHYSICS_FRAME:
    case SF2_MOVE_CONDITION_ROUND_RESULT: case SF2_MOVE_CONDITION_BULLETS: case SF2_MOVE_CONDITION_NAME:
    case SF2_MOVE_CONDITION_MOD_EXISTS:
        return 1;
    default:
        return 0;
    }
}

static Sf2AnimResult check_kinds(const Sf2MoveCondition *c, uint32_t points, uint32_t current, uint32_t depth)
{
    if (!c) return SF2_ANIM_ARGUMENT;
    if (depth >= SF2_MOVE_CONDITION_MAX_DEPTH) return SF2_ANIM_UNSUPPORTED;
    if (!kind_supported(c, points, current)) return SF2_ANIM_UNSUPPORTED;
    if (c->kind == SF2_MOVE_CONDITION_OPERATOR) {
        if (!c->children && c->child_count) return SF2_ANIM_ARGUMENT;
        for (uint32_t i = 0; i < c->child_count; ++i) {
            Sf2AnimResult rc = check_kinds(c->children[i], points, current, depth + 1u);
            if (rc != SF2_ANIM_OK) return rc;
        }
    }
    return SF2_ANIM_OK;
}

/* 0x4a496700. *logged is set for the "wrong player" log branch. */
static const Sf2MoveConditionModel *resolve(const Sf2MoveConditionModel *model, uint32_t player, uint32_t *logged)
{
    switch (player) {
    case 1u: return model;            /* 4a496714: r0 unchanged */
    case 2u: return model->enemy;     /* 4a496758: +0x1e4 */
    case 3u: return model->parent;    /* 4a496750: +0x620 */
    case 4u: return model->child;     /* 4a496738: last of +0x274..+0x278 */
    default: *logged = 1u; return 0;  /* 4a496724: 0x4a1d5570, then 0 */
    }
}

/* vtable +0x18. Direction has its own 0x4a459cd0: always the caller. */
static const Sf2MoveConditionModel *condition_model(const Sf2MoveCondition *c, const Sf2MoveConditionModel *model,
                                                    uint32_t *logged)
{
    return c->kind == SF2_MOVE_CONDITION_DIRECTION ? model : resolve(model, c->player, logged);
}

/* The point context of the same Player. */
static const Sf2MovePointContext *point_context(const Sf2MoveConditionPoints *points, uint32_t player)
{
    return player == 1u ? points->self : player == 2u ? points->enemy : player == 3u ? points->parent : points->child;
}

static Sf2AnimResult eval_one(const Sf2MoveCondition *c, const Sf2MoveConditionModel *m,
                              const Sf2MoveConditionPoints *points, uint32_t player,
                              const Sf2MoveCurrentEvent *current, Sf2MoveConditionResult *r)
{
    if (!points) return sf2_move_condition_eval(c, m->context, r);
    const Sf2MovePointContext *x = point_context(points, player);
    if (!x || !x->prepared || &x->prepared->condition != m->context) return SF2_ANIM_ARGUMENT;
    return sf2_move_conditions_eval_event(&c, 1u, x, current, r);
}

static Sf2AnimResult eval_model(const Sf2MoveCondition *const *conditions, uint32_t count,
                                const Sf2MoveConditionModel *model, const Sf2MoveConditionPoints *points,
                                uint32_t event, const Sf2MoveCurrentEvent *current,
                                Sf2MoveModelConditionsResult *result)
{
    if (!result || !model || (!conditions && count)) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0; i < count; ++i) {
        Sf2AnimResult rc = check_kinds(conditions[i], points != 0, current != 0, 0u);
        if (rc != SF2_ANIM_OK) return rc;
    }
    /* Pass 1: resolve and evaluate (predicates are pure), stop as the
     * original does. */
    Sf2MoveModelConditionsResult out = {1u, 0u, 0u, 0u, 0u, 0};
    for (uint32_t i = 0; i < count; ++i) {
        const Sf2MoveCondition *c = conditions[i];
        uint32_t logged = 0u;
        const Sf2MoveConditionModel *m = condition_model(c, model, &logged);
        out.player_logs += logged;
        if (!m) { out.value = 0u; break; }                  /* 4a46a760 */
        if (event && !m->link) return SF2_ANIM_ARGUMENT;
        Sf2MoveConditionResult r;
        Sf2AnimResult rc;
        if (c->kind == SF2_MOVE_CONDITION_OPERATOR) {
            /* 4a46a730: mov r0, r8 -- the caller model's ModelConditions. */
            rc = eval_one(c, model, points, 1u, current, &r);
            if (rc == SF2_ANIM_OK) --r.predicates;              /* 0x4a45d404 is not vtable +8 */
        } else if (c->kind == SF2_MOVE_CONDITION_DIRECTION) {
            /* vtable +0x1c is 0x4a459cd8, empty: Player still names the sign. */
            rc = eval_one(c, model, points, 1u, current, &r);
        } else {
            Sf2MoveCondition forced = *c;
            forced.player = 1u;                                 /* vtable +0x1c (0x4a458a38) */
            rc = eval_one(&forced, m, points, c->player, current, &r);
        }
        if (rc != SF2_ANIM_OK) return rc;
        out.predicates += r.predicates;
        out.diagnostics += r.diagnostics;
        ++out.evaluated;
        if (event) out.event_model = m;
        if (!r.value) { out.value = 0u; break; }
    }
    /* Pass 2: the link writes of the evaluated prefix, in order. */
    if (event) {
        for (uint32_t i = 0; i < out.evaluated; ++i) {
            uint32_t logged = 0u;
            const Sf2MoveConditionModel *m = condition_model(conditions[i], model, &logged);
            *m->link = event;                                   /* 4a46a6a4: strne r5, [r0, #0x7c] */
        }
    }
    *result = out;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_conditions_eval_model(const Sf2MoveCondition *const *conditions, uint32_t count,
                                             const Sf2MoveConditionModel *model, uint32_t event,
                                             Sf2MoveModelConditionsResult *result)
{
    return eval_model(conditions, count, model, 0, event, 0, result);
}

Sf2AnimResult sf2_move_conditions_eval_model_points(const Sf2MoveCondition *const *conditions, uint32_t count,
                                                    const Sf2MoveConditionModel *model,
                                                    const Sf2MoveConditionPoints *points, uint32_t event,
                                                    Sf2MoveModelConditionsResult *result)
{
    return points ? eval_model(conditions, count, model, points, event, 0, result) : SF2_ANIM_ARGUMENT;
}

Sf2AnimResult sf2_move_conditions_eval_model_event(const Sf2MoveCondition *const *conditions, uint32_t count,
                                                   const Sf2MoveConditionModel *model,
                                                   const Sf2MoveConditionPoints *points, uint32_t event,
                                                   const Sf2MoveCurrentEvent *current,
                                                   Sf2MoveModelConditionsResult *result)
{
    return points ? eval_model(conditions, count, model, points, event, current, result) : SF2_ANIM_ARGUMENT;
}

_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveConditionPoints) == 16, "Sf2MoveConditionPoints ARM32 layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveConditionModel) == 20, "Sf2MoveConditionModel ARM32 layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveModelConditionsResult) == 24,
               "Sf2MoveModelConditionsResult ARM32 layout");
