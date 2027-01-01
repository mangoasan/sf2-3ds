#ifndef SF2_MOVE_EVENT_DISPATCH_H
#define SF2_MOVE_EVENT_DISPATCH_H

#include "sf2/move_action_producer.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38 no-enemy outer event dispatch caller 0x4a489afc with genuine
 * Move bucket getter 0x4a495c5c (model+8) and Trigger bucket getter
 * 0x4a495d7c (model+0xb0).
 *
 * Original sequence:
 *   1. Clear/recreate per-model candidate vectors to models.size() empty slots
 *      (even when events is empty).
 *   2. Iterate events (manager+8..+0xc) outer, models (r1) inner.
 *   3. For each (event, model_index):
 *        model+0x228 = 0; model+0x22c = 0;
 *        move_bucket = 0x4a495c5c(model+8, event.type);
 *        0x4a4884f0(manager, event, model, move_bucket, model_index, out_candidates);
 *        trigger_bucket = 0x4a495d7c(model+0xb0, event.type);
 *        0x4a488a00(manager, event, model, trigger_bucket, model_index);
 *
 * Both bucket getters return the BASE BUCKET (slot 0, offset +0x00) on switch
 * miss (codes 0, 4, 5, 8, >= 16), never NULL.
 *
 * Move branch changes to the shared model-owned context (Move names ctx+0x14,
 * direction ctx+0x84, MoveInfo word ctx+0x88, event link ctx+0x7c, and
 * chained KeyPressed ctx+0xa8 restore to 1) are immediately visible to the
 * subsequent Actions branch for the same (event, model) and later events.
 * Move dedup (per model_index) and Trigger duplicates (no dedup, queue
 * preserved across calls) remain distinct rules.
 *
 * Upstream registration/Locks, bucket construction, payload Action execution,
 * full MoveManager update 0x4a489fa0 and Enemy paths remain open. */

#define SF2_MOVE_EVENT_BUCKET_COUNT 13u

/* Exact 0x4a495c5c / 0x4a495d7c bucket slot index for event_type:
 *   1->1 (+0x0c), 2->2 (+0x18), 3->3 (+0x24), 9->4 (+0x30), 10->5 (+0x3c),
 *   11->6 (+0x48), 12->7 (+0x54), 6->8 (+0x60), 7->9 (+0x6c), 13->10 (+0x78),
 *   14->11 (+0x84), 15->12 (+0x90), all other codes (0/4/5/8/>=16)->0 (+0x00). */
uint32_t sf2_move_event_bucket_index(uint32_t event_type);

/* Borrowed Move bucket vector (one slot of model+8 table). ARM32: 8 bytes. */
typedef struct {
    const Sf2MoveProducerMove *moves;
    uint32_t count;
} Sf2MoveEventMoveBucket;

/* Borrowed Trigger bucket vector (one slot of model+0xb0 table). ARM32: 8 bytes. */
typedef struct {
    const Sf2MoveActionTrigger *const *triggers;
    uint32_t count;
} Sf2MoveEventTriggerBucket;

/* Per-model dispatch wrapper owning pre-indexed buckets and +0x228/+0x22c
 * words cleared before each (event, model) dispatch. ARM32: 220 bytes. */
typedef struct {
    Sf2MoveProducerModel *model;
    uint32_t word_228;
    uint32_t word_22c;
    Sf2MoveEventMoveBucket move_buckets[SF2_MOVE_EVENT_BUCKET_COUNT];
    Sf2MoveEventTriggerBucket trigger_buckets[SF2_MOVE_EVENT_BUCKET_COUNT];
} Sf2MoveDispatchModel;

/* Caller-owned bounded table of per-model candidate buffers. ARM32: 12 bytes. */
typedef struct {
    Sf2MoveCandidateBuffer *buffers;
    uint32_t count;
    uint32_t capacity;
} Sf2MoveCandidateTable;

/* Optional dispatch statistics. ARM32/native: 84 bytes. */
typedef struct {
    uint32_t events_processed;
    uint32_t model_visits;
    uint32_t move_bucket_base_hits;
    uint32_t trigger_bucket_base_hits;
    uint32_t candidates_added;
    uint32_t actions_queued;
    Sf2MoveProducerStats move_stats;
    Sf2MoveActionProducerStats action_stats;
} Sf2MoveEventDispatchStats;

/* Execute no-enemy outer caller 0x4a489afc over prepared model-owned contexts.
 * Structural errors, table capacity < model_count and Enemy != NULL are refused
 * before any writes. During iteration, inner producer errors (unsupported
 * Condition, missing Hit Attack part, candidate buffer or action queue
 * overflow) return immediately preserving committed prefix; stats are published
 * only on SF2_ANIM_OK. */
Sf2AnimResult sf2_move_event_dispatch(
    Sf2MoveContextManager *manager,
    Sf2MoveDispatchModel *const *models,
    uint32_t model_count,
    const Sf2MoveProducerEvent *const *events,
    uint32_t event_count,
    Sf2MoveCandidateTable *out_candidates,
    Sf2MoveActionQueue *action_queue,
    Sf2MoveEventDispatchStats *stats);

/* The same with the enemy relation: a model's enemy is looked up among
 * models by owner->model.enemy, one that is not there is refused before any
 * write. directions: see move_candidate_producer.h; unused without enemies. */
Sf2AnimResult sf2_move_event_dispatch_enemies(
    Sf2MoveContextManager *manager,
    Sf2MoveDispatchModel *const *models,
    uint32_t model_count,
    const Sf2MoveDirections *directions,
    const Sf2MoveProducerEvent *const *events,
    uint32_t event_count,
    Sf2MoveCandidateTable *out_candidates,
    Sf2MoveActionQueue *action_queue,
    Sf2MoveEventDispatchStats *stats);

#ifdef __cplusplus
}
#endif

#endif
