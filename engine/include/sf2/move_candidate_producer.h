#ifndef SF2_MOVE_CANDIDATE_PRODUCER_H
#define SF2_MOVE_CANDIDATE_PRODUCER_H

#include <stddef.h>
#include <stdint.h>

#include "sf2/move_context_manager.h"
#include "sf2/move_event.h"
#include "sf2/move_model_conditions.h"
#include "sf2/move_select.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38 no-enemy Move candidate producer 0x4a4884f0:
 *
 *   for (move : moves)
 *     for (spec : *(move+0x94)+4) {
 *       if (move already in out_candidates[model_index]) continue;
 *       Player filter (spec+0x38):
 *         5: any; 1: event.source == model; 2: event.source != model;
 *         3: event.source == model.parent (0x4a495f64);
 *         4: event.source == last child (0x4a496700(model, 4));
 *         other: skip.
 *       if (!0x4a488368(manager, spec, ctx, event)) continue;
 *       ctx+0x14 = move+0xa8 (0x4a46b32c -> 0x4a410f08);
 *       ctx+0x84 = (enemy == NULL) ? 1 : 0x4a46b334(...);   // enemy!=NULL refused here
 *       ctx+0x88 = *(move+0x94)+0x80;
 *       if (event.type == 2 && event.chained) ctx+0xa8 = 0;
 *       if (spec.type == 6) spec+0x1c = Critical / Shock / Critical|Shock / Block;
 *       ok = 0x4a46a62c(move, model, NULL, spec);
 *       if (ok) push 0x18 candidate {move, ctx+0x84, event.type==6, event.chained,
 *                                    model_index, event.type, spec};
 *       if (spec.type == 6) spec+0x1c = "";
 *       if (event.type == 2 && event.chained) ctx+0xa8 = 1; // unconditional 1
 *     }
 *
 * Enemy-present paths (0x4a46b334 direction and 0x4a488984 enemy health ratio),
 * outer caller 0x4a489afc, Actions branch 0x4a488a00 and MoveManager update
 * 0x4a489fa0 remain open. */

/* Mutable event spec slot (MoveInfo +4 element). ARM32: 40 bytes.
 * id must be nonzero (represents the non-NULL original EventSpec* written to
 * candidate+0x14 and ctx+0x7c). spec.type_name is updated in-place on Hit
 * matches and reset to "" after 0x4a46a62c. */
typedef struct {
    Sf2MoveEventSpec spec;
    uint32_t id;
    const Sf2MoveContextOwnedModel *linked_model; /* last ctx linked into spec+4 */
} Sf2MoveProducerEventSpec;

/* One Move in the bucket vector passed to 0x4a4884f0. ARM32: 32 bytes. */
typedef struct {
    const Sf2MoveSelectMove *select;
    Sf2MoveTextList names;                  /* Move +0xa8 (0x4a46b32c) */
    Sf2MoveProducerEventSpec *events;       /* *(Move+0x94)+4 */
    uint32_t event_count;
    const Sf2MoveCondition *const *conditions; /* *(Move+0x94)+0x10 */
    uint32_t condition_count;
    uint32_t word_80;                       /* *(Move+0x94)+0x80 -> ctx+0x88 */
} Sf2MoveProducerMove;

/* Per-model producer state wrapping an owned prepared model. ARM32: 24 bytes.
 * parent and last_child must agree with owner->model.parent and the last
 * element of owner->model.children. critical/shock/block are concrete borrowed
 * ModelObject bytes (+0x215/+0x216/+0x1c2). */
typedef struct Sf2MoveProducerModel Sf2MoveProducerModel;
struct Sf2MoveProducerModel {
    Sf2MoveContextOwnedModel *owner;
    Sf2MoveProducerModel *parent;
    Sf2MoveProducerModel *last_child;
    uint32_t event_link;    /* ModelConditions +0x7c */
    uint32_t move_word_80;  /* ModelConditions +0x88 */
    uint8_t critical;       /* ModelObject +0x215 */
    uint8_t shock;          /* ModelObject +0x216 */
    uint8_t block;          /* ModelObject +0x1c2 */
    uint8_t spare;          /* SF2_MOVE_SPARE_*, the gate 0x4a488984 */
};

/* 0x4a488984: a model with an AI and the BeginnerCheat offers no strike
 * (word_5c 2) to a chained event while its enemy's health / maximum is at or
 * below the Treshold. The caller answers once per frame; UNKNOWN refuses. */
enum { SF2_MOVE_SPARE_UNKNOWN = 0, SF2_MOVE_SPARE_NO = 1, SF2_MOVE_SPARE_YES = 2 };

/* Dispatched event passed to 0x4a4884f0. ARM32: 36 bytes. */
typedef struct {
    Sf2MoveEvent base;
    const Sf2MoveProducerModel *source; /* event +0, may be NULL if not dereferenced */
    const Sf2MoveProducerModel *target; /* event +4, required for Hit Block check */
    const Sf2MoveEventHitContext *hit;  /* required when base.type is 6 or 7 */
    Sf2MoveText expired_name;           /* event +8 when base.type is 15 */
} Sf2MoveProducerEvent;

/* Bounded caller-owned candidate vector for one model. ARM32: 12 bytes. */
typedef struct {
    Sf2MoveCandidate *items;
    uint32_t count;
    uint32_t capacity;
} Sf2MoveCandidateBuffer;

/* Optional execution counters and last temporary Hit Type observation.
 * ARM32/native: 32 bytes. */
typedef struct {
    uint32_t dedup_skips;
    uint32_t player_skips;
    uint32_t event_matches;
    uint32_t condition_evals;
    uint32_t candidates_added;
    uint32_t hit_type_writes;
    uint32_t last_hit_type_kind; /* 0 none, 1 Critical, 2 Shock, 3 Critical|Shock, 4 Block */
    uint32_t chained_key_resets;
} Sf2MoveProducerStats;

/* Execute 0x4a4884f0 for one no-enemy model whose context is prepared at
 * manager->contexts[model_index]. Structural errors and enemy!=NULL are
 * refused before any write. During iteration, an unsupported Condition kind
 * or missing Hit Attack part returns SF2_ANIM_UNSUPPORTED and a full candidate
 * buffer returns SF2_ANIM_RANGE; earlier matched moves/candidates remain
 * committed. */
Sf2AnimResult sf2_move_candidates_produce(
    Sf2MoveContextManager *manager,
    uint32_t model_index,
    Sf2MoveProducerModel *model,
    const Sf2MoveProducerEvent *event,
    const Sf2MoveProducerMove *moves,
    uint32_t move_count,
    Sf2MoveCandidateBuffer *out_candidates,
    Sf2MoveProducerStats *stats);

/* SetDirection of one Move: byte MoveInfo+0xc0 and what 0x4a46b334 reads.
 * ARM32: 12 bytes. from NULL = no SetDirection, the facing is kept. */
struct Sf2MovePoint;
typedef struct {
    const struct Sf2MovePoint *from;    /* +0xc4 */
    const struct Sf2MovePoint *to;      /* +0x114 */
    uint32_t mode;                      /* +0x164: 0 points, 1 impulse, other -impulse */
} Sf2MoveSetDirection;

/* By Move number: entry Sf2ModelAnimationMove.id - 1 of select->play. A Move
 * without play fields or outside the table is refused. ARM32: 8 bytes. */
typedef struct {
    const Sf2MoveSetDirection *items;
    uint32_t count;
} Sf2MoveDirections;

/* 0x4a46b334(move, ctx, facing): facing without SetDirection, else the sign of
 * to.x - from.x or of +-(+0xb4); a NaN is -1. The points are read with the
 * direction and pivot side that context still holds from the previous Move. */
struct Sf2MovePointContext;
Sf2AnimResult sf2_move_direction_of(const Sf2MoveSetDirection *set,
    const struct Sf2MovePointContext *context, int32_t facing, int32_t *direction);

/* 0x4a4884f0 for a model with the enemy relation +0x1e4. enemy is its
 * producer: enemy->owner->model is model->owner->model.enemy, NULL for none.
 * Without an enemy this is the call above. A chained event, word_5c 2 and an
 * enemy reach the gate 0x4a488984: model->spare answers it, and a spared
 * strike leaves ctx+0xa8 at 0, as the original does. */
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
    Sf2MoveProducerStats *stats);

/* One Move of 0x4a444f44 up to the return of 0x4a46a62c: the context is filled
 * as above with the Keys left open (and stays so), the Conditions of the Move
 * run with event, its KeyPressed spec or NULL. Nothing is matched or pushed. */
Sf2AnimResult sf2_move_conditions_hold(Sf2MoveProducerModel *model, Sf2MoveProducerModel *enemy, const Sf2MoveDirections *directions,
    const Sf2MoveProducerMove *move, Sf2MoveProducerEventSpec *event, uint32_t *value);

/* Phase 2 of 0x4a4872c0 for one kept candidate: the Move's names, direction
 * and pivot side are written to the model's context as above, then its
 * <Tactics><Conditions> run through 0x4a46a5c4, which, unlike 0x4a46a62c, always
 * asks the context of the model itself. event is the candidate's word_14. */
Sf2AnimResult sf2_move_tactics_allow(Sf2MoveProducerModel *model, const Sf2MoveDirections *directions,
    const Sf2MoveProducerMove *move, const Sf2MoveCondition *const *tactics, uint32_t count,
    uint32_t event, uint32_t *allowed);

#ifdef __cplusplus
}
#endif

#endif
