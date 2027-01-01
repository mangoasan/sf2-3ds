#include "sf2/move_context_manager.h"

static Sf2AnimResult prepare_one(Sf2MoveContextOwnedModel *model, const Sf2PerkManager *perks, uint32_t enemies)
{
    Sf2MoveContextFightPrepared *out = &model->context;
    if (!enemies)
        return perks ? sf2_move_context_prepare_fight(out, &model->model, perks, model->actor, &model->storage) :
            sf2_move_context_prepare_detached(&out->prepared, &model->model, 0);
    if (!perks) return sf2_move_context_prepare_detached_enemy(&out->prepared, &model->model);
    const Sf2MoveContextOwnedModel *enemy = (const Sf2MoveContextOwnedModel *)(const void *)model->model.enemy;
    return sf2_move_context_prepare_fight_enemy(out, &model->model, perks, model->actor, enemy ? enemy->actor : 0u,
        &model->storage);
}

static Sf2AnimResult prepare_all(Sf2MoveContextManager *manager, const Sf2PerkManager *perks, uint32_t enemies)
{
    if (!manager || (!manager->models && manager->model_count) ||
        (!manager->contexts && manager->context_capacity) ||
        manager->context_count > manager->context_capacity)
        return SF2_ANIM_ARGUMENT;
    if (manager->model_count > manager->context_capacity) return SF2_ANIM_RANGE;
    for (uint32_t i = 0; i < manager->model_count; ++i)
        if (!manager->models[i]) return SF2_ANIM_ARGUMENT;
    /* 486d88 resets end to begin, then inserts model_count NULLs. The
     * original reserve may grow; this adapter requires supplied capacity. */
    manager->context_count = 0;
    for (uint32_t i = 0; i < manager->model_count; ++i) manager->contexts[i] = 0;
    manager->context_count = manager->model_count;
    for (uint32_t i = 0; i < manager->model_count; ++i) {
        Sf2MoveContextOwnedModel *model = manager->models[i];
        manager->contexts[i] = &model->context;
        Sf2AnimResult rc = prepare_one(model, perks, enemies);
        if (rc != SF2_ANIM_OK) return rc;
    }
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_context_manager_prepare(Sf2MoveContextManager *manager, const Sf2PerkManager *perks)
{
    return prepare_all(manager, perks, 0u);
}

Sf2AnimResult sf2_move_context_manager_prepare_enemies(Sf2MoveContextManager *manager, const Sf2PerkManager *perks)
{
    return prepare_all(manager, perks, 1u);
}

_Static_assert(offsetof(Sf2MoveContextOwnedModel, model) == 0, "model first");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveContextOwnedModel) == 504, "owned model ARM32");
_Static_assert(sizeof(void *) != 4 || offsetof(Sf2MoveContextOwnedModel, context) == 140, "embedded context ARM32");
_Static_assert(sizeof(void *) != 4 || offsetof(Sf2MoveContextOwnedModel, storage) == 476, "storage ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveContextManager) == 20, "manager ARM32");
