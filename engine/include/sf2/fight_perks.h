#ifndef SF2_FIGHT_PERKS_H
#define SF2_FIGHT_PERKS_H
#include "sf2/animation.h"
#ifdef __cplusplus
extern "C" {
#endif
/* Perks whose Triggers the hit of the port runs itself, by name; every other Perk that a fighter owns in the
 * PerkManager is refused by sf2_fight_hit. Perks without Triggers only open Moves (the loadout of the pack). */
enum {
    /* PERK_BEGINNER of perks.xml, Set Health 0.4: HitPreCrit Player=Me Block=1 and
     * LessEqual ?PlayerParameter[Enemy].Health _Health -> SetHit Block=0. Its second Trigger (EndStanceClear: ClearMods
     * at RoundStageStart EndStance) has nothing to clear, because the Perk makes no modifiers. */
    SF2_FIGHT_PERK_BEGINNER = 1u,
    SF2_FIGHT_PERK_NO_BLOCK = 0x80u     /* no Perk: <RemoveInterval Type="Block"> of the battle (battle_rules.h) */
};
/* Event 5 of 0x4a700814 (0x4a40efd8, code HitPreCrit) for the fighter that was hit. perks: SF2_FIGHT_PERK_* of it;
 * enemy_health: +0x1a8 of the other one; block: the record +0x1c2. The comparison goes through the string
 * interpreter of the port (perk_interpreter.h), as in the original. */
Sf2AnimResult sf2_fight_perks_before_critical(uint32_t perks, const float *enemy_health, uint8_t *block);
#ifdef __cplusplus
}
#endif
#endif
