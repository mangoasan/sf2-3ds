#ifndef SF2_MOVE_CONTEXT_FIGHT_H
#define SF2_MOVE_CONTEXT_FIGHT_H
#include "sf2/move_context_prepare.h"
#include "sf2/perk_manager.h"

typedef struct {
    const Sf2PerkModDescription *items;
    uint32_t count;
} Sf2MoveContextDescriptionList;

/* prepared and condition remain first; all existing ARM32 layouts stay
 * unchanged. The full third string is retained as well as the older
 * condition.mods projection. Enemy list pointers survive clearing. */
typedef struct {
    Sf2MoveContextPrepared prepared;
    Sf2MoveContextDescriptionList active[2]; /* Me, Enemy */
    Sf2MoveContextDescriptionList retired[2];
} Sf2MoveContextFightPrepared;

/* Caller-owned mutable output arrays, disjoint from out, model/input and
 * manager/records/name bytes, and from each other. They must stay stable
 * through every consumer, including after manager retirement. Names remain
 * borrowed immutable bytes. Reusing arrays invalidates earlier list views.
 * This bounded adapter does not reproduce owning C++ vector allocation. */
typedef struct {
    Sf2PerkModDescription *active;
    size_t active_capacity;
    Sf2PerkModDescription *retired;
    size_t retired_capacity;
    Sf2MoveMod *mods;
    size_t mod_capacity;
} Sf2MoveContextModStorage;

#ifdef __cplusplus
extern "C" {
#endif
/* Active Fight+1c0 PerkManager -> 4853d0, Enemy=NULL, with the detached
 * model/class/key restrictions. actor is the manager identity of model.
 * No ready description lists or getter callbacks are accepted. Me vectors
 * are replaced (empty clears); Enemy active/retired counts are cleared.
 * Refusal leaves out/input unchanged; scratch arrays may be partially
 * written. Full triples borrow their names; prepared owns its key_view.
 * Not caller 486d88, candidate production, Actions or fighter integration. */
Sf2AnimResult sf2_move_context_prepare_fight(Sf2MoveContextFightPrepared *out,
    const Sf2MoveContextModel *model, const Sf2PerkManager *manager,
    uint32_t actor, const Sf2MoveContextModStorage *storage);
/* The same with model->enemy read (NULL included). enemy_actor is its manager
 * identity. Both Enemy vectors receive its ACTIVE descriptions: the original
 * calls 0x4a6fda74 twice (4a485480, 4a4854a4) and never asks for its retired
 * ones. They are stored behind the model's own in storage->active and ->mods,
 * so those need room for both. */
Sf2AnimResult sf2_move_context_prepare_fight_enemy(Sf2MoveContextFightPrepared *out,
    const Sf2MoveContextModel *model, const Sf2PerkManager *manager,
    uint32_t actor, uint32_t enemy_actor, const Sf2MoveContextModStorage *storage);
#ifdef __cplusplus
}
#endif
#endif
