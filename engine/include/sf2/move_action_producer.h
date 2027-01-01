#ifndef SF2_MOVE_ACTION_PRODUCER_H
#define SF2_MOVE_ACTION_PRODUCER_H
#include "sf2/move_candidate_producer.h"
#ifdef __cplusplus
extern "C" {
#endif

/* Pre-indexed Trigger object (original 0x4a481004 / vtable 0x4a8d1430).
 * Events and Conditions are complete borrowed lists. Registration/Locks and
 * bucket construction are upstream dependencies; supplied membership is a
 * typed fixture, not evidence of evaluated Locks. id identifies the stable
 * source Trigger/payload definition externally; this view neither contains
 * nor executes payload Actions. id must be nonzero. */
typedef struct {
    Sf2MoveProducerEventSpec *events;
    uint32_t event_count;
    const Sf2MoveCondition *const *conditions;
    uint32_t condition_count;
    uint32_t id;
} Sf2MoveActionTrigger;

typedef struct {
    const Sf2MoveActionTrigger *trigger;
    Sf2MoveProducerModel *model;
} Sf2MoveActionQueueItem;

typedef struct {
    Sf2MoveActionQueueItem *items;
    uint32_t count;
    uint32_t capacity;
} Sf2MoveActionQueue;

typedef struct {
    uint32_t player_skips, event_matches, condition_evals, queued;
    uint32_t hit_type_writes, last_hit_type_kind, chained_key_resets;
} Sf2MoveActionProducerStats;

/* Genuine 0x4a488a00 semantics in the no-enemy prepared-context domain:
 * preserve trigger/spec order and duplicate queue entries (0x4a485ab8);
 * match -> temporary chained gate/Hit Type -> 0x4a480d7c -> enqueue -> clear.
 * Unlike 0x4a4884f0: no dedup or Move-name/direction/+0x88 writes, Block reads
 * event.source+0x1c2. Borrowed owners/contexts/triggers/specs/queue storage must
 * be stable and disjoint for the call and all queued consumers.
 * Structural errors and Enemy are refused before writes. Later unsupported
 * Conditions/matcher errors preserve the committed prefix and temporary
 * mutations; overflow preserves the prefix and clears this match's temporary
 * fields. Caller-owned bounds do not prove C++ allocation failure semantics. */
Sf2AnimResult sf2_move_actions_produce(
    Sf2MoveContextManager *manager, uint32_t model_index,
    Sf2MoveProducerModel *model, const Sf2MoveProducerEvent *event,
    const Sf2MoveActionTrigger *const *triggers, uint32_t trigger_count,
    Sf2MoveActionQueue *queue, Sf2MoveActionProducerStats *stats);
/* The same for a model with the enemy relation; enemy as in
 * sf2_move_candidates_produce_enemy. ctx+0x84 stays what the last Move wrote. */
Sf2AnimResult sf2_move_actions_produce_enemy(
    Sf2MoveContextManager *manager, uint32_t model_index,
    Sf2MoveProducerModel *model, Sf2MoveProducerModel *enemy,
    const Sf2MoveProducerEvent *event,
    const Sf2MoveActionTrigger *const *triggers, uint32_t trigger_count,
    Sf2MoveActionQueue *queue, Sf2MoveActionProducerStats *stats);
#ifdef __cplusplus
}
#endif
#endif
