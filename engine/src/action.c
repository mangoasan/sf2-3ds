#include "sf2/action.h"

_Static_assert(sizeof(Sf2ActionBase) == 12, "portable Action base");
_Static_assert(sizeof(Sf2ActionGate) == 20, "portable Action gate");

void sf2_action_base_init(Sf2ActionBase *a, uint32_t player,
                         uint32_t has_frame, uint32_t frame, uint32_t event)
{
    a->player = player;
    a->kind = has_frame ? 0u : 1u;
    a->value = has_frame ? frame : event;
}

uint32_t sf2_action_matches_frame(const Sf2ActionBase *a, uint32_t frame)
{
    return (uint32_t)(a->kind == 0 && a->value == frame);
}

uint32_t sf2_action_source_frame(const Sf2ActionGate *g)
{
    return g->physics ? g->working_index :
        g->first_frame + (g->working_index > 2 ? g->working_index - 2 : 0);
}

Sf2AnimResult sf2_actions_dispatch(Sf2ActionGate *g,
    const Sf2ActionBase *actions, uint32_t count,
    uint32_t *scratch, size_t capacity, uint32_t *selected_count,
    Sf2ActionNotify notify, void *context)
{
    if (!g || !selected_count) return SF2_ANIM_ARGUMENT;
    if (!g->frame_changed || !g->phase_boundary) {
        *selected_count = 0;
        return SF2_ANIM_OK;
    }
    if (!actions && count) return SF2_ANIM_ARGUMENT;
    uint32_t frame = sf2_action_source_frame(g), needed = 0;
    for (uint32_t i = 0; i < count; ++i)
        needed += sf2_action_matches_frame(actions + i, frame);
    if (needed > capacity) return SF2_ANIM_RANGE;
    if (needed && !scratch) return SF2_ANIM_ARGUMENT;
    g->frame_changed = 0;
    uint32_t position = 0;
    for (uint32_t i = 0; i < count; ++i)
        if (sf2_action_matches_frame(actions + i, frame)) scratch[position++] = i;
    *selected_count = position;
    if (position && notify) notify(context, 4, scratch, position);
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_actions_execute(const Sf2ActionExecutor *actions, uint32_t count,
    const uint32_t *indices, uint32_t selected_count, void *model)
{
    if ((!actions && count) || (!indices && selected_count)) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0; i < selected_count; ++i) {
        if (indices[i] >= count) return SF2_ANIM_RANGE;
        if (!actions[indices[i]].execute) return SF2_ANIM_ARGUMENT;
    }
    for (uint32_t i = 0; i < selected_count; ++i) {
        const Sf2ActionExecutor *action = actions + indices[i];
        action->execute(action->action, model);
    }
    return SF2_ANIM_OK;
}
