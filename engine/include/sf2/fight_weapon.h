#ifndef SF2_FIGHT_WEAPON_H
#define SF2_FIGHT_WEAPON_H

#include "sf2/fight_hit_data.h"
#include "sf2/move_points.h"

#ifdef __cplusplus
extern "C" {
#endif

struct Sf2FightAi;

/* SF2 1.9.38: a fighter loses its weapon and gets it back.
 *
 *   0x4a49aff0  from 0x4a49b21c, when the countdown +0x65c of a shock is over:
 *     0x4a49adcc puts <Shock Weapon> on: the attribute <SetAttribute> of the
 *       totals +0x1d8 is written, 0x4a49ac08 chooses the Moves of the fighter
 *       again, resolves their nodes (0x4a4948f8) and binds their points
 *       (0x4a49505c)
 *     +0x4dc = 1: the nodes with the byte Shock fall from now on
 *     those nodes are moved by <Impulse> / mass
 *     the brain of the fighter takes the tables of the other weapon
 *   0x4a49b424  the next round: 0x4a49adcc with the old weapon. The brain is
 *     not told: it keeps the tables of <Shock Weapon> until the fight is over.
 *
 * The loadout without the weapon is in the same SFMV pack
 * (Sf2FightPack.unarmed). Event 16 has one listener, the PerkManager, and no
 * Perk of the port hears it. Freestanding, no allocation. */
typedef struct {
    Sf2MoveSet *set;
    const Sf2MoveLockContext *armed, *bare;     /* bare NULL: the pack has no Moves without the weapon */
    Sf2PerkRatingIntAttr *attribute;            /* <SetAttribute> among the totals of the fighter */
    int32_t full;                               /* its value with the weapon */
    uint32_t bare_table;                        /* number of the weapon in the SFTT file */
    uint32_t lost;                              /* +0x4dc */
    Sf2MoveTextList forbidden;                  /* names of Moves a rule of the battle takes away: <NoAnimation>, 0x4a4c1858 */
} Sf2FightWeapon;

typedef struct Sf2FightWeapons {
    const Sf2FightShockWeapon *shock;
    const Sf2FightPack *pack;
    const Sf2MovePointModel *points[SF2_FIGHT_HITS_FIGHTERS];
    const Sf2MoveNodeScene *scenes[SF2_FIGHT_HITS_FIGHTERS];
    Sf2FightWeapon fighters[SF2_FIGHT_HITS_FIGHTERS];
    struct Sf2BattleRules *rules;               /* of the battle (battle_rules.h), NULL without: the round asks them */
} Sf2FightWeapons;

/* 0x4a49aff0 for fighter i of fight. SF2_ANIM_UNSUPPORTED without the Moves of
 * the bare fighter; nothing is changed then. ai may be NULL. */
Sf2AnimResult sf2_fight_weapon_lose(Sf2FightWeapons *weapons, const Sf2Fight *fight, Sf2FightHits *hits, struct Sf2FightAi *ai, uint32_t i);

/* <NoAnimation>: fighter i has no Move with one of these names (0x4a49ac08 asks 0x4a44a834 for them), armed or not, until the next call.
 * names stay the caller's. Before the first frame of a fight or between two rounds. */
Sf2AnimResult sf2_fight_weapon_forbid(Sf2FightWeapons *weapons, const Sf2Fight *fight, struct Sf2FightAi *ai, uint32_t i, const Sf2MoveText *names, uint32_t count);

/* The part of 0x4a49b424 about the weapon; nothing for a fighter that lost none. */
Sf2AnimResult sf2_fight_weapon_return(Sf2FightWeapons *weapons, const Sf2Fight *fight, Sf2FightHits *hits, struct Sf2FightAi *ai, uint32_t i);

#ifdef __cplusplus
}
#endif

#endif
