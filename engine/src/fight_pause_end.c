#include "sf2/fight_pause_end.h"
#include <stddef.h>

/* The independent ARM serializer reuses the checkpoint-117 layouts. */
#if UINTPTR_MAX == UINT32_MAX
_Static_assert(sizeof(Sf2FightShakeBar) == 1, "ARM pause bar layout");
_Static_assert(sizeof(Sf2FightShakeHud) == 8, "ARM pause HUD layout");
_Static_assert(offsetof(Sf2FightShakeHud, enemy) == 4, "ARM pause enemy offset");
_Static_assert(sizeof(Sf2FightShakeTarget) == 8, "ARM pause target layout");
_Static_assert(offsetof(Sf2FightShakeTarget, simulation_enabled) == 4,
    "ARM pause simulation byte");
#endif

static void ended(Sf2FightShakeTarget *target) {
    Sf2FightShakeHud *hud = target->hud;
    if (hud->player) ((volatile Sf2FightShakeBar *)hud->player)->paused = 0u;
    if (hud->enemy) ((volatile Sf2FightShakeBar *)hud->enemy)->paused = 0u;
    ((volatile Sf2FightShakeTarget *)target)->simulation_enabled = 1u;
}

Sf2AnimResult sf2_fight_pause_end(Sf2FightShakeTarget *target) {
    if (!target || !target->hud) return SF2_ANIM_ARGUMENT;
    ended(target);
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_pause_end_notify(
    Sf2FightShakeTarget *const *listeners, uint32_t count) {
    if (count && !listeners) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0; i < count; ++i)
        if (!listeners[i] || !listeners[i]->hud) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0; i < count; ++i) ended(listeners[i]);
    return SF2_ANIM_OK;
}
