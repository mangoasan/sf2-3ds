#ifndef SF2_FIGHT_PAUSE_END_H
#define SF2_FIGHT_PAUSE_END_H

#include "sf2/fight_shake.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Complete scene-channel-1 Fight member 4a407684 -> 4a3feb98 ->
 * 4a405f9c -> 4a40298c -> 4a3f9228, using the existing borrowed views.
 * Player bar paused=0, enemy bar paused=0, then simulation_enabled=1.
 * Missing HUD sides are optional; repeated stores to shared bars remain.
 * Required target/HUD and stable registration lists are caller-owned.
 * Missing required views give a C-only ARGUMENT guard before any writes.
 * No timer/effect-state changes, generic Subject registry or allocation.
 * The original member ignores its notification argument entirely. */
Sf2AnimResult sf2_fight_pause_end(Sf2FightShakeTarget *target);
Sf2AnimResult sf2_fight_pause_end_notify(
    Sf2FightShakeTarget *const *listeners, uint32_t count);

#ifdef __cplusplus
}
#endif
#endif
