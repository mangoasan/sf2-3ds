#ifndef SF2_FIGHT_ATTRIBUTES_H
#define SF2_FIGHT_ATTRIBUTES_H

#include "sf2/fight_session.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38 0x4a6d559c for the player: the totals +0x1d8 a fight reads, from
 * plain numbers the game knows before the battle.
 *
 *   total = the sum over the worn items (+0x214, the numbers of the upgrade
 *           the item has) + StartingAttributes (0x4a6ae3e8)
 *           + LevelAttributeGain (0x4a6ae350) * level
 *   then <Attributes> of the Rules: total = (int)((float)total + value), 0x4a4ad378
 *
 * Every attribute the SFHT file names for the fighter gets a total, 0 without
 * a source; a name the file does not have is left out, as the original walks
 * its definitions. Alignment needs nothing here: a hit reads the totals of both
 * fighters with the rules of the opponent (0x4a6b6a5c).
 * Freestanding, no allocation. */
typedef struct {
    const Sf2PerkRatingIntAttr *values;
    uint32_t count;
} Sf2FightAttributeList;

typedef struct {
    Sf2ItemText name;
    float value;
} Sf2FightAttributeRule;

typedef struct {
    Sf2FightAttributeList start, gain;      /* CharacterProgress.xml */
    int32_t level;                          /* the number ModelInfo +0x1a0 holds */
    const Sf2FightAttributeList *items;     /* one list per worn item */
    uint32_t item_count;
    const Sf2FightAttributeRule *rules;     /* of the player, in the order of the battle */
    uint32_t rule_count;
} Sf2FightPlayerNumbers;

/* Writes the totals of a fighter into an opened SFHT. SF2_ANIM_ARGUMENT before any write for a list without its numbers. */
Sf2AnimResult sf2_fight_player_attributes(Sf2FightHitData *data, uint32_t fighter, const Sf2FightPlayerNumbers *numbers);

/* The same for a session that is built and has not played a frame; the weapon remembers its new number. */
Sf2AnimResult sf2_fight_session_set_attributes(Sf2FightSession *session, uint32_t fighter, const Sf2FightPlayerNumbers *numbers);

#ifdef __cplusplus
}
#endif

#endif
