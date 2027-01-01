#ifndef SF2_MOVE_CONTEXT_MANAGER_H
#define SF2_MOVE_CONTEXT_MANAGER_H
#include "sf2/move_context_fight.h"

/* Portable model-owned context (original getter 495f80: model+2a4).
 * model stays first so parent/child views may point to an owned model.
 * This is not the original C++ ModelObject layout or its lifecycle. Keep
 * the object, input, storage arrays and borrowed names stable through all
 * consumers. Distinct models need disjoint contexts/input/scratch; repeated
 * pointers refer to exactly the same context and are prepared again. */
typedef struct {
    Sf2MoveContextModel model;
    Sf2MoveContextFightPrepared context;
    Sf2MoveContextModStorage storage;
    uint32_t actor;
} Sf2MoveContextOwnedModel;

/* Bounded adapter for MoveManager +24 models and +3c contexts. Storage is
 * caller-owned, disjoint from models, inputs and borrowed sources. capacity
 * is a supplied reserve, never allocated here. Shrinking/empty updates keep
 * the backing pointer/capacity and do not destroy model-owned contexts. */
typedef struct {
    Sf2MoveContextOwnedModel *const *models;
    uint32_t model_count;
    Sf2MoveContextFightPrepared **contexts;
    uint32_t context_count;
    uint32_t context_capacity;
} Sf2MoveContextManager;

#ifdef __cplusplus
extern "C" {
#endif
/* 486d88 -> 486b88 -> 495f80 -> 4853d0, no Enemy/base-model restrictions
 * of the preparers. NULL perks selects Fight=NULL; otherwise real manager
 * queries feed each context. Structural/capacity refusal precedes writes.
 * Then resize/reset, store embedded context, prepare in original order.
 * A per-model refusal leaves earlier preparations committed and later
 * slots NULL; the failing slot already points at its unchanged context.
 * Scratch may be partly written by a refused preparation. No rollback or
 * successful substitute is supplied. Allocation failure/C++ ownership,
 * Enemy, candidate producer and fighter integration remain unproved. */
Sf2AnimResult sf2_move_context_manager_prepare(Sf2MoveContextManager *manager,
    const Sf2PerkManager *perks);
/* The same with the +0x1e4 relation: every non-NULL model.enemy must be the
 * first member of an Sf2MoveContextOwnedModel, whose actor is used. */
Sf2AnimResult sf2_move_context_manager_prepare_enemies(Sf2MoveContextManager *manager,
    const Sf2PerkManager *perks);
#ifdef __cplusplus
}
#endif
#endif
