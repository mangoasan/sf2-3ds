#ifndef SF2_SCENE_TIMERS_H
#define SF2_SCENE_TIMERS_H

#include "sf2/fight_pause_end.h"

/* Borrowed portable views, not original C++ layouts. Reuse the existing
 * ShakeScreen state without changing its ABI or taking ownership. */
typedef struct {
    Sf2FightShakeState *shake;
    Sf2FightShakeTarget *const *end_listeners;
    uint32_t end_listener_count;
    uint8_t enabled, zoom_active, reserved[2];
    uint32_t zoom_remaining;
} Sf2SceneTimers;

/* Per-step notification journal. Channels are appended before synchronous
 * delivery. Channel 1 executes the real typed pause-end bodies; channel 2 has
 * no registrations in this bounded projection. Unused slots are preserved. */
typedef struct { uint32_t count, channels[2]; } Sf2SceneTimerEvents;

#ifdef __cplusplus
extern "C" {
#endif

/* Timer phase of 4a3f0938, stopping before camera block 4a3f0a2c.
 * Original fixtures require pending visibility (+20c) and blood (+148) = 0,
 * stable channel-1 registrations, and empty channel 2. No full-function PASS,
 * generic Subject registry, graphics, timer callbacks or allocation here.
 * One call advances one original tick; no wall-clock/port-rule override.
 * All views/lists/journal must stay live and not overlap, except shared bars
 * and HUDs. Invalid required C views fail before writes. Disabled gate needs
 * neither shake nor listeners. Scene fields are raw binary32/uint32 values.
 */
Sf2AnimResult sf2_scene_timers_step(Sf2SceneTimers *timers,
    Sf2SceneTimerEvents *events);

#ifdef __cplusplus
}
#endif
#endif
