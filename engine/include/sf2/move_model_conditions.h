#ifndef SF2_MOVE_MODEL_CONDITIONS_H
#define SF2_MOVE_MODEL_CONDITIONS_H

#include <stddef.h>
#include <stdint.h>

#include "sf2/move_transition.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38 Conditions of a Move evaluated for a ModelObject,
 * 0x4a46a62c(move, model, conditions, event) (conditions NULL ->
 * MoveInfo+0x10). Callers: the candidate producer 0x4a4884f0, 0x4a445248,
 * 0x4a44b4d4.
 *
 *   for (c : conditions) {
 *       saved = c->player (+0x10)                              0x4a458b7c
 *       m = 0x4a496700(model, saved)                            vtable +0x18
 *           1 model, 2 +0x1e4 (enemy), 3 +0x620 (parent),
 *           4 last element of +0x274..+0x278 (NULL when empty),
 *           otherwise log "..." (0x4a1d5570) and NULL
 *       if (!m) { c->player = saved; return 0; }
 *       ctx = m + 0x2a4 (0x4a495f80)
 *       if (event) { ctx+0x7c = event; event+4 = ctx; }
 *       c->player = 1                                           vtable +0x1c
 *       if (c->kind == 8)                                       Operator
 *           r = 0x4a45d404(op, model+0x2a4, model, event)       the CALLER's
 *               0x4a45d328: And/Or over the children through    context, not m's
 *               vtable +8 (event children 0x15 rerouted), then Not
 *       else r = 0x4a458a88 -> vtable +8 (c, m+0x2a4)           Player forced to 1
 *       c->player = saved                                       0x4a458b84
 *       if (!r) return 0;
 *   }
 *   return 1;
 *
 * Supported kinds are those of sf2_move_condition_eval; any other kind
 * anywhere in the list (event conditions 0x15 included) is refused with
 * SF2_ANIM_UNSUPPORTED before any write. */

typedef struct Sf2MoveConditionModel Sf2MoveConditionModel;

/* The ModelObject fields 0x4a46a62c reaches. ARM32: 20 bytes.
 *   context  +0x2a4 (ModelConditions, typed view)
 *   enemy    +0x1e4, parent +0x620, child: last of +0x274..+0x278
 *   link     ModelConditions +0x7c, written with the event id */
struct Sf2MoveConditionModel {
    const Sf2MoveConditionContext *context;
    const Sf2MoveConditionModel *enemy;
    const Sf2MoveConditionModel *parent;
    const Sf2MoveConditionModel *child;
    uint32_t *link;
};

/* ARM32: 24 bytes. */
typedef struct {
    uint32_t value;        /* r0 of 0x4a46a62c (0 or 1) */
    uint32_t predicates;   /* vtable +8 calls (a top-level Operator is not one) */
    uint32_t diagnostics;  /* CurrentAnimation wrong-type logs */
    uint32_t player_logs;  /* 0x4a496700 unknown-Player logs */
    uint32_t evaluated;    /* conditions whose model resolved (linked) */
    const Sf2MoveConditionModel *event_model;   /* last linked model, NULL */
} Sf2MoveModelConditionsResult;

/* 0x4a46a62c over conditions[0..count) for model. event 0 links nothing;
 * otherwise every resolved model's link slot receives event (the
 * original's ctx+0x7c; event+4 is result->event_model's context). The
 * whole list is validated by kind first, every evaluated predicate is run
 * on its context before the first link write; result is written only on
 * success. */
Sf2AnimResult sf2_move_conditions_eval_model(
    const Sf2MoveCondition *const *conditions,
    uint32_t count,
    const Sf2MoveConditionModel *model,
    uint32_t event,
    Sf2MoveModelConditionsResult *result);

/* Point contexts (move_points.h) of the models that Player 1..4 select; a
 * NULL entry is allowed for a missing relation. Every entry must wrap the
 * context of the matching Sf2MoveConditionModel. ARM32: 16 bytes. */
struct Sf2MovePointContext;
typedef struct {
    const struct Sf2MovePointContext *self;
    const struct Sf2MovePointContext *enemy;
    const struct Sf2MovePointContext *parent;
    const struct Sf2MovePointContext *child;
} Sf2MoveConditionPoints;

/* The same 0x4a46a62c with Distance and Direction accepted when their
 * points are set. An Operator keeps the caller model's point context.
 * Direction overrides both Player steps (vtable +0x18 0x4a459cd0, +0x1c
 * 0x4a459cd8): it always runs on the caller and keeps its Player, which
 * only names the compared sign. */
Sf2AnimResult sf2_move_conditions_eval_model_points(
    const Sf2MoveCondition *const *conditions,
    uint32_t count,
    const Sf2MoveConditionModel *model,
    const Sf2MoveConditionPoints *points,
    uint32_t event,
    Sf2MoveModelConditionsResult *result);

/* And with Event conditions, compared with the spec being matched. */
Sf2AnimResult sf2_move_conditions_eval_model_event(
    const Sf2MoveCondition *const *conditions,
    uint32_t count,
    const Sf2MoveConditionModel *model,
    const Sf2MoveConditionPoints *points,
    uint32_t event,
    const Sf2MoveCurrentEvent *current,
    Sf2MoveModelConditionsResult *result);

#ifdef __cplusplus
}
#endif

#endif
