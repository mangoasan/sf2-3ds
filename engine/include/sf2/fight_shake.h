#ifndef SF2_FIGHT_SHAKE_H
#define SF2_FIGHT_SHAKE_H

#include "sf2/animation.h"

/* Portable borrowed views, not original C++ layouts. The original payload's
 * std::string is not read by this closure and is not represented here. */
typedef struct {
    int32_t pause_time, effect_time;
    uint32_t amplitude_x_bits, amplitude_y_bits, frequency_x_bits, frequency_y_bits;
} Sf2FightShakePayload;
typedef struct { uint8_t paused; } Sf2FightShakeBar;
typedef struct { Sf2FightShakeBar *player, *enemy; } Sf2FightShakeHud;
typedef struct {
    Sf2FightShakeHud *hud;
    uint8_t simulation_enabled, reserved[3];
} Sf2FightShakeTarget;
typedef struct {
    const Sf2FightShakePayload *payload;
    uint32_t pause_active, pause_remaining_bits;
    uint32_t effect_active, effect_remaining_bits, effect_total_bits;
    Sf2FightShakeTarget *const *start_listeners;
    uint32_t start_listener_count;
} Sf2FightShakeState;

#ifdef __cplusplus
extern "C" {
#endif

/* Complete channel-15 member 4a40773c -> 4a455bcc -> 4a3f0660,
 * including scene channel-0 delivery to the actual 4a407664 listener closure
 * (3feb98 -> 405f9c -> 40298c -> 3f9228). Registrations are already resolved,
 * ordered, borrowed and stable during delivery; no generic Subject registry.
 * NULL payload is the original helper's no-op, even with NULL state.
 * Other missing required views are C-only ARGUMENT guards, before writes.
 * Optional HUD sides are skipped independently, player before enemy.
 * Signed int32 -> binary32 uses the normal round-to-nearest environment.
 * The payload pointer is retained, not copied or freed. Caller must keep it,
 * listener arrays and target/HUD/bar views live while referenced. Input views
 * must not overlap state, except shared targets/bars are expressly allowed.
 * No timer advance, rendering, XML parser or constructor is performed. */
Sf2AnimResult sf2_fight_shake_notify(Sf2FightShakeState *state,
    const Sf2FightShakePayload *payload);

#ifdef __cplusplus
}
#endif
#endif
