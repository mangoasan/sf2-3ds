#ifndef SF2_FIGHT_COOLDOWN_H
#define SF2_FIGHT_COOLDOWN_H
#include "sf2/animation.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Live indicator fields +0x1b8 / +0x1d4 / +0x1d0. Kept compatible with
 * the existing Perk cooldown and magic field bindings. */
typedef struct { uint32_t current_bits, rate_bits, target_bits; } Sf2PerkCooldownIndicator;

/* Portable field bindings, not the original Cocos2d/Fight C++ layout.
 * Enum order 13..17: Punch, Kick, Ranged, Magic, RaidCharge. The original
 * HUD offsets are +0x12c, +0x128, +0x130, +0x134, +0x138 respectively. */
typedef struct { Sf2PerkCooldownIndicator *indicators[5]; } Sf2FightCooldownHud;
typedef struct {
    uint32_t button, fraction_bits, duration, unused;
} Sf2FightCooldownMessage;

/* Complete Fight notification-12 member 0x4a4076ac -> 0x4a419bb4 ->
 * 0x4a418080 -> 0x4a1643c8. Registered Subject members call this in order.
 * fraction*100 is binary32; Magic alone caps ordered 97<pct<100 at 97.
 * Signed duration<0 leaves rate untouched; ==0 uses saturating VCVT then
 * wrapping signed abs; >0 uses fabs((current-pct)/(float)duration).
 * Rate is written before target clamping to [0,100]. Current is unchanged.
 * Unknown enums are no-ops and need no HUD/indicator binding. A recognized
 * enum requires its live indicator. All storage is borrowed, no allocation;
 * payload fields are read before any writes. No renderer/constructor implied. */
Sf2AnimResult sf2_fight_cooldown_notify(const Sf2FightCooldownHud *hud,
    const Sf2FightCooldownMessage *message);

/* One frame of a button: 0x4a4180e8 -> 0x4a16436c moves current towards target by rate and no further, then 0x4a164154. Returns the end of
 * the picture of the ring in degrees, clockwise from its top (0x4a194b08); full: current is 100, the picture of a full button is seen. The
 * constructor 0x4a16420c gives rate 1 and the rest 0. Only the button RaidCharge pulses when it is full (0x4a417518 -> 0x4a4173a0). */
float sf2_fight_cooldown_step(Sf2PerkCooldownIndicator *indicator, uint32_t *full);

#ifdef __cplusplus
}
#endif
#endif
