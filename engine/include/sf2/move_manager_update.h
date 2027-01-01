#ifndef SF2_MOVE_MANAGER_UPDATE_H
#define SF2_MOVE_MANAGER_UPDATE_H

#include "sf2/action.h"
#include "sf2/move_event_dispatch.h"
#include "sf2/move_inner.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38 no-enemy MoveManager update 0x4a489fa0 (entry -> return) and
 * the event post 0x4a4863b8:
 *
 *   0x4a486d88(mgr);                                  contexts
 *   newborn models (+0x30) cleared;
 *   0x4a489afc(mgr, &models, &candidates);            dispatch
 *   for (ev : events)                                 bounds captured
 *       if (ev->source) 0x4a44f244(source+0x630, ev->type);
 *           -> Actions of the current Move with Event == type, as one vector
 *              through observer channel 4 -> 0x4a49446c -> vtable+8 each
 *   for (ev : events) release ev in the pool;         bounds read again
 *   events.clear();
 *   for (q : queue) 0x4a497304(q->model, *(q->trigger+4)+0x28); vtable+8 each
 *   (newborn dispatch), queue.clear();
 *   0x4a487ac0(mgr, &models, &candidates);            selection
 *   (newborn selection);
 *   if (!pending.empty()) { events = pending; pending.clear(); }
 *   ++counter; for (m : models) m+0x224 = counter;
 *
 * Consequences kept here: an event posted while the event Actions run is
 * released and lost; one posted during Trigger delivery or selection is
 * dispatched by the next update unless IntervalEnd (12) events were
 * pending, which replace the vector (its pool slot then stays used); 12
 * is always one update late.
 *
 * Action bodies that end in a genuine observer call are executed (methods
 * below). Any other method is refused, never skipped or faked. The second
 * (newborn) phase is only reachable through CreatePlayer 0x4a49a410, which
 * is one of the refused methods, so it is not represented.
 *
 * Open: Enemy, CreatePlayer and the newborn phase, the HitEffect/
 * SetCooldown/AddBullets bodies, the inner selector with an enemy,
 * registration/Locks/bucket construction. Not a complete fight update. */

/* Action vtable+8 body. The first seven are executed; RANDOM_SOUND, SOUND and
 * STOP_SOUND only by the calls of sf2/move_sound.h. */
enum {
    SF2_MOVE_ACTION_DELETE = 0,         /* 0x4a4533ac -> 0x4a4964bc, channel 5 */
    SF2_MOVE_ACTION_EFFECT,             /* 0x4a453574 -> 0x4a496658, channel 7 */
    SF2_MOVE_ACTION_STOP_EFFECT,        /* 0x4a4567ac -> 0x4a496684, channel 8 */
    SF2_MOVE_ACTION_STOP_FOLLOW_EFFECT, /* 0x4a456f04 -> 0x4a4966b0, channel 9 */
    SF2_MOVE_ACTION_TRY_ON_END,         /* 0x4a457dd0 -> 0x4a4966dc, channel 14 */
    SF2_MOVE_ACTION_SHAKE_SCREEN,       /* 0x4a455b78 -> 0x4a4966e8, channel 15 */
    SF2_MOVE_ACTION_ZOOM_EFFECT,        /* 0x4a457ff0 -> 0x4a4966f4, channel 17 */
    SF2_MOVE_ACTION_SUPPORTED_COUNT,
    SF2_MOVE_ACTION_ADD_BULLETS = SF2_MOVE_ACTION_SUPPORTED_COUNT,
    SF2_MOVE_ACTION_CREATE_PLAYER,
    SF2_MOVE_ACTION_HIT_EFFECT,
    SF2_MOVE_ACTION_RANDOM_SOUND,
    SF2_MOVE_ACTION_SET_COOLDOWN,
    SF2_MOVE_ACTION_SOUND,
    SF2_MOVE_ACTION_STOP_SOUND
};

typedef struct Sf2MoveUpdateModel Sf2MoveUpdateModel;

/* One source Action. ARM32: 24 bytes. */
typedef struct {
    Sf2ActionBase base;                /* +0x4 Player, +0x14/+0x18 Frame|Event */
    uint32_t method;                   /* SF2_MOVE_ACTION_* */
    uint32_t id;                       /* opaque source identity */
    Sf2MoveUpdateModel *linked_model;  /* +0x10, written by 0x4a4526a8 */
} Sf2MoveUpdateAction;

/* Sf2MoveProducerMove.select of every Move of every bucket must be the
 * first member of one of these. ARM32: 60 bytes. */
typedef struct {
    Sf2MoveSelectMove select;
    Sf2MoveInnerInfo inner;
    Sf2MoveUpdateAction *const *actions;  /* *(Move+0x94)+0x4c..+0x50 */
    uint32_t action_count;
} Sf2MoveUpdateMove;

/* Every Trigger of every bucket must be the first member of one of these.
 * ARM32: 28 bytes. */
typedef struct {
    Sf2MoveActionTrigger trigger;
    Sf2MoveUpdateAction *const *actions;  /* *(Trigger+4)+0x28..+0x2c */
    uint32_t action_count;
} Sf2MoveUpdateTrigger;

/* 0x1c-byte record of the per-Move lists behind ModelObject +0x638 that
 * Delete folds through 0x4a49fd08. Meaning of the floats is not proven;
 * 28 bytes on ARM32. */
typedef struct {
    const Sf2MoveUpdateMove *move;
    float f04, f08, f0c, f10, f14;
    uint32_t word_18;
} Sf2MoveTrackerRecord;

/* capacity is the capacity of the original vector (0, then doubling): the
 * reallocating push zeroes word_18 of every copied record. storage is the
 * real size of records. ARM32: 16 bytes. */
typedef struct {
    Sf2MoveTrackerRecord *records;
    uint32_t count;
    uint32_t capacity;
    uint32_t storage;
} Sf2MoveTrackerList;

/* ModelObject view. producer is first: parent/last_child, event models and
 * queued models all point to the producer of an Sf2MoveUpdateModel.
 * dispatch.model must be &producer. ARM32: 284 bytes. */
struct Sf2MoveUpdateModel {
    Sf2MoveProducerModel producer;
    Sf2MoveDispatchModel dispatch;         /* buckets, +0x228/+0x22c mirror */
    Sf2MoveSelectModel select;             /* pending, target, state */
    const Sf2MoveUpdateMove *current_move; /* ModelAnimation +0x20 */
    const Sf2MoveProducerModel *event_other; /* +0x150, becomes event +4 */
    uint32_t word_224;                     /* +0x224 last update counter */
    Sf2MoveTrackerList tracker_own;        /* +0x638 +0x10 (kind 0) */
};

/* Pool slot: the 0x14-byte event and the record's used byte. ARM32: 40. */
typedef struct {
    Sf2MoveProducerEvent event;
    uint8_t used;
    uint8_t reserved[3];
} Sf2MoveEventSlot;

/* Payload of a final model listener (channels 5/7/8/9/14/15/17).
 * action is NULL for 5 and 14, target is set only for 5 (may be NULL).
 * The callback may post events and change current_move, children,
 * pending Moves; it may not free or reorder borrowed arrays, change Action
 * bases or call the update again. */
typedef void (*Sf2MoveUpdateNotify)(void *context, Sf2MoveUpdateModel *model,
    uint32_t channel, Sf2MoveUpdateAction *action, Sf2MoveUpdateModel *target);

/* Caller scratch. The two pointer arrays hold model_count entries, the
 * three inner arrays inner_capacity entries (longest chained list + 1). */
typedef struct {
    Sf2MoveDispatchModel **dispatch;
    const Sf2MoveConditionContext **contexts;
    Sf2MoveCandidate *inner_candidates;
    Sf2MoveInnerInfo *inner_info;
    uint32_t *inner_work;
    uint32_t model_capacity;
    uint32_t inner_capacity;
} Sf2MoveUpdateScratch;

/* MoveManager. Everything is borrowed, stable caller storage. */
typedef struct {
    Sf2MoveContextManager *contexts;       /* +0x24 models (same order), +0x3c */
    Sf2MoveUpdateModel *const *models;
    uint32_t model_count;
    Sf2MoveEventSlot *pool;                /* +0x48 */
    uint32_t pool_count;                   /* slots ever created */
    uint32_t pool_capacity;
    const Sf2MoveProducerEvent **events;   /* +0x8 */
    uint32_t event_count;
    uint32_t event_capacity;
    const Sf2MoveProducerEvent **pending;  /* +0x14 (IntervalEnd only) */
    uint32_t pending_count;
    uint32_t pending_capacity;             /* <= event_capacity */
    Sf2MoveCandidateTable candidates;      /* +0x58 */
    Sf2MoveActionQueue queue;              /* +0x70 */
    uint32_t counter;                      /* +0x20 */
    uint32_t random_state;                 /* 0x4a8faea0 */
    Sf2MoveUpdateNotify notify;            /* may be NULL */
    void *notify_context;
    Sf2MoveUpdateScratch scratch;
} Sf2MoveManager;

/* 0x4a4863b8 payload {source, other, data}; data is the union member the
 * event code uses. */
typedef struct {
    Sf2MoveUpdateModel *first;             /* +0x0: source, except Strike */
    Sf2MoveUpdateModel *second;            /* +0x4: source for Strike (7) */
    const Sf2MoveLiveInterval *interval;   /* 11, 12 */
    int32_t stage;                         /* 1 */
    const Sf2MoveEventHitContext *hit;     /* 6, 7 */
    Sf2MoveText expired_name;              /* 15 */
} Sf2MoveEventPayload;

enum {
    SF2_MOVE_UPDATE_SKIPPED = 0,    /* empty list */
    SF2_MOVE_UPDATE_SELECTED = 1,   /* selection holds a transition/physical apply */
    SF2_MOVE_UPDATE_INNER_IDLE = 2, /* chained list: 0x4a4872c0 applied nothing */
    SF2_MOVE_UPDATE_INNER_SELECTED = 3  /* chained list: the brain's choice was applied */
};

/* Per model, ARM32/native: 84 bytes. */
typedef struct {
    Sf2MoveSelectResult selection;  /* chosen/top/random also for INNER_IDLE */
    Sf2MoveInnerResult inner;       /* INNER_* only */
    uint8_t outcome;                /* SF2_MOVE_UPDATE_* */
    uint8_t reserved[3];
} Sf2MoveUpdateResult;

/* ARM32/native: 116 bytes. */
typedef struct {
    Sf2MoveEventDispatchStats dispatch;
    uint32_t event_actions;     /* Actions run by event name */
    uint32_t triggers;          /* delivered queue records */
    uint32_t trigger_actions;   /* Actions run by Triggers */
    uint32_t notifications;     /* final observer calls */
    uint32_t events_released;
    uint32_t events_lost;       /* of those, posted during the event Actions */
    uint32_t events_rotated;    /* pending -> events */
    uint32_t events_overwritten;/* dropped by that assignment */
} Sf2MoveUpdateStats;

/* 0x4a4863b8 with the pool 0x4a485d74: first unused slot, else a new one.
 * SF2_ANIM_ARGUMENT for a NULL source (the original reads +0x150 of it),
 * SF2_ANIM_RANGE when the pool or target vector is full; no writes then. */
Sf2AnimResult sf2_move_manager_post(Sf2MoveManager *manager, uint32_t code,
    const Sf2MoveEventPayload *payload, uint32_t chained);

/* 0x4a49fd08(tracker, 0, move): find or append move's record, then
 * f08 += f04, f14 += f10, f04 = f10 = 0. SF2_ANIM_RANGE when storage is
 * too small, before any write. */
Sf2AnimResult sf2_move_tracker_fold(Sf2MoveTrackerList *list,
    const Sf2MoveUpdateMove *move);

/* 0x4a4a0598(tracker, 0, move), run when an Uninterrupt interval ends: one
 * more use of move, f0c += 1, word_18 = hits. hits is ModelObject +0x71c, the
 * hits this model has received; when it grew since the last use the original
 * first scales the record by powf(2, -grown / half-life), which is refused
 * with SF2_ANIM_UNSUPPORTED until hits are ported. */
Sf2AnimResult sf2_move_tracker_count(Sf2MoveTrackerList *list,
    const Sf2MoveUpdateMove *move, uint32_t hits);

/* The same with hits ported: the five floats are first scaled by
 * 2^(-grown / half_life) when hits grew. half_life is *(0x4a4430a4(AI)), 0
 * without a Tactic, which forgets everything. */
Sf2AnimResult sf2_move_tracker_use(Sf2MoveTrackerList *list,
    const Sf2MoveUpdateMove *move, uint32_t hits, float half_life);

/* 0x4a4a067c(tracker, kind, move, ..): the record of move, appended when
 * missing, after the same ageing: f0c, f08 and f14 are what the brain reads.
 * move NULL is a key like any other. */
Sf2AnimResult sf2_move_tracker_read(Sf2MoveTrackerList *list,
    const Sf2MoveUpdateMove *move, uint32_t hits, float half_life, Sf2MoveTrackerRecord *known);

/* The same for a caller that reads many Moves again and again: *place is where
 * the record was last found (records never move). */
Sf2AnimResult sf2_move_tracker_read_near(Sf2MoveTrackerList *list, const Sf2MoveUpdateMove *move, uint32_t hits,
    float half_life, uint16_t *place, Sf2MoveTrackerRecord *record);

/* 0x4a4a04a4(tracker, kind, move, damage): the same ageing, then
 * f04 += damage, f10 += 1. */
Sf2AnimResult sf2_move_tracker_damage(Sf2MoveTrackerList *list,
    const Sf2MoveUpdateMove *move, float damage, uint32_t hits, float half_life);

/* 0x4a489fa0. results has model_count entries; stats is optional. Both are
 * published completely only on SF2_ANIM_OK.
 *
 * Refused before any write: structural errors and any model with an enemy.
 * Refused after preparation and dispatch, before the first Action payload
 * and before the random state changes: an Action with an unsupported method
 * that would run (SF2_ANIM_UNSUPPORTED), and everything the selection would
 * refuse (out-of-range draw, Tactics of a kept chained candidate,
 * transition checks, inner_capacity). Contexts, +0x228/+0x22c, candidates
 * and queue are then already changed: the frame is lost, it must not be
 * retried on the same manager. Errors caused by callback mutations or by a
 * full tracker stop at that point with the executed prefix kept. */
Sf2AnimResult sf2_move_manager_update(Sf2MoveManager *manager,
    const Sf2PerkManager *perks, Sf2MoveUpdateResult *results,
    Sf2MoveUpdateStats *stats);

/* What the enemy relation +0x1e4 adds to an update. A model's enemy is the
 * one of owner->model.enemy; event_other (+0x150) must be its producer, as
 * 0x4a49a1c4 leaves it. trackers is the tracker's other list, +0x638 +0x4
 * (kind 1): what my root's enemy played, one per manager->models entry, only
 * the entries of root models are used. ARM32: 12 bytes. */
typedef struct {
    Sf2MoveDirections directions;
    Sf2MoveTrackerList *trackers;
} Sf2MoveEnemies;

/* The list +0x638 +0x4 of the enemy's root (+0x620 chain), NULL without an
 * enemy. SF2_ANIM_ARGUMENT for a relation that is not among the models. */
Sf2AnimResult sf2_move_enemy_tracker(const Sf2MoveManager *manager,
    const Sf2MoveEnemies *enemies, const Sf2MoveUpdateModel *model,
    Sf2MoveTrackerList **list, const Sf2MoveUpdateModel **root);

#ifdef __cplusplus
}
#endif

#endif
