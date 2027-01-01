#ifndef SF2_FIGHT_PLAYER_H
#define SF2_FIGHT_PLAYER_H

#include "sf2/account.h"
#include "sf2/fight_attributes.h"

#ifdef __cplusplus
extern "C" {
#endif

/* What the player brings into a fight: the numbers of sf2_fight_player_attributes read from the trees of CharacterProgress.xml and
 * list.xml for what the account wears, each item with its upgrade. Every name of <StartingAttributes> is looked up in the items. */
enum { SF2_FIGHT_PLAYER_NAMES = 24 };
typedef struct {
    Sf2PerkRatingIntAttr start[SF2_FIGHT_PLAYER_NAMES], gain[SF2_FIGHT_PLAYER_NAMES], worn[SF2_SLOTS][SF2_FIGHT_PLAYER_NAMES];
    Sf2FightAttributeList items[SF2_SLOTS];
    Sf2FightPlayerNumbers numbers;          /* shows the tables above: do not move. rules are the caller's */
} Sf2FightPlayer;

/* What a fight puts on the player instead of his own things: <EquipItem> of the <Rules> of the battle and of the fight for ApplyTo Player
 * (0x4a4b5fdc: also without the word, and All), one by chance of a <RandomRule>, all of a <ComplexRule> (0x4a2a5838, 0x4a6d42c8). In the
 * mode without the eclipse. worn[slot] is the name of an item or empty: his own. Returns the items given. */
uint32_t sf2_fight_player_equip(const Sf2Tree *stages, const Sf2Tree *items, const char *fight, uint32_t *random, char worn[SF2_SLOTS][SF2_NAME]);

/* The same for a later round (0 the first): a RandomRule with Refresh="EachRound" draws again for every round, with NoDoubles none of those
 * it has drawn before, until it has no other (0x4a4bb59c); the rest stays what the first draw gave. random begins as for round 0 and ends
 * as there, so that the rules of the fight still draw the same. own: bits of the slots whose thing has NoAttributeChange (+0x50 of the
 * rule): only its Moves and its look count, the numbers are those of the player's own thing. May be NULL.
 * The fights of this game with such a rule have one round for each opponent, so that the round is the number of the opponent. */
uint32_t sf2_fight_player_equip_round(const Sf2Tree *stages, const Sf2Tree *items, const char *fight, uint32_t round, uint32_t *random, char worn[SF2_SLOTS][SF2_NAME], uint32_t *own);
/* The same in a mode (eclipse 1: the mode of the eclipse, sf2_tree_rule_in_mode); the two above are the mode without it. */
uint32_t sf2_fight_player_equip_mode(const Sf2Tree *stages, const Sf2Tree *items, const char *fight, uint32_t round, uint32_t *random, char worn[SF2_SLOTS][SF2_NAME], uint32_t *own, uint32_t eclipse);

/* The same with <RandomAquiredItem> for the player (0x4a4b9d30): one of the things he has. account NULL: such a rule gives nothing. */
uint32_t sf2_fight_player_equip_owned(const Sf2Tree *stages, const Sf2Tree *items, const char *fight, uint32_t round, uint32_t *random, char worn[SF2_SLOTS][SF2_NAME], uint32_t *own, uint32_t eclipse, const Sf2Account *account);

/* given: from sf2_fight_player_equip, or NULL; such an item has the numbers of list.xml without upgrades.
 * 0: the tables are not there or have more names than fit. */
int sf2_fight_player_read(Sf2FightPlayer *player, const Sf2Account *account, const char given[SF2_SLOTS][SF2_NAME], const Sf2Tree *items, const Sf2Tree *progress);
int sf2_fight_player_read_own(Sf2FightPlayer *player, const Sf2Account *account, const char given[SF2_SLOTS][SF2_NAME], uint32_t own, const Sf2Tree *items, const Sf2Tree *progress);

#ifdef __cplusplus
}
#endif
#endif
