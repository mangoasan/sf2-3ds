#ifndef SF2_DIFFICULTY_H
#define SF2_DIFFICULTY_H

#include "sf2/fight_player.h"

#ifdef __cplusplus
extern "C" {
#endif

/* The difficulty rating of a fight, SF2 1.9.38 0x4a2a7114 (docs/DIFFICULTY.md):
 *
 *   R of the enemy / R of the player
 *     * 2 ^ ((DamageFactor of the enemy - DamageFactor of the player) * 0.0001)
 *     * 2 ^ ((needed - has) / 500) / 2 ^ ((has - needed) / 500)     for every resistance the player lacks
 *     * 2 ^ (2 * correction / 10)
 *
 *   R (0x4a6d9644) = the sum over the kinds of damage and what they hit of
 *     weight * min(1, base * 2 ^ (attack over defense / 10))
 *
 * The factors of perks (0x4a6da818) are not here: no perk an item, an opponent or the perk tree of 1.9.38 gives has a <Rating>, because
 * RatingEvaluation is not inherited through Template. The tool that makes the file refuses data where that is not so.
 * The same floats as the original in every build: each step is rounded alone, and powf and logf are the ones of its library. */
enum { SF2_RATING_WEAPON, SF2_RATING_UNARMED, SF2_RATING_RANGED, SF2_RATING_MAGIC, SF2_RATING_BODY, SF2_RATING_HEAD, SF2_RATING_FACTOR,
       SF2_RATING_NUMBERS };                            /* attributes +0x1d8; FACTOR: DamageFactor */
enum { SF2_RATING_DAMAGES = 4, SF2_RATING_ATTACKS = 2, SF2_RATING_DEFENSES = 2, SF2_RATING_ALIGNS = 12, SF2_RATING_CHANGES = 12,
       SF2_RATING_NEEDS = 2, SF2_RATING_WORDS = 5 };
#define SF2_RATING_ANY 0xffffffffu

typedef struct { uint32_t number; float shift; } Sf2RatingAttack;                       /* SF2_RATING_*, what is added to it */
typedef struct { uint32_t number; float weight; } Sf2RatingDefense;
typedef struct {
    float base;                             /* AverageBaseDamage */
    uint32_t attack_count, defense_count;
    Sf2RatingAttack attacks[SF2_RATING_ATTACKS];
    Sf2RatingDefense defenses[SF2_RATING_DEFENSES];
} Sf2RatingDamage;
/* <RatingEvaluation> and its neighbours of internalSettings.xml. */
typedef struct {
    uint32_t damage_count, formula_number;  /* formula: <ModifiedAlignFormula> for the attacks of the player; ANY: none */
    Sf2RatingDamage damages[SF2_RATING_DAMAGES];
    float targets[SF2_RATING_NUMBERS];      /* <AlignTargetAttributes> */
    float damage_range, resistance_range, factor_base;
    float formula_multiplier, formula_net, formula_minimum;
    float words[SF2_RATING_WORDS];          /* <DifficultyEvaluation> */
} Sf2RatingSettings;

typedef struct {
    int32_t numbers[SF2_RATING_NUMBERS];
    uint32_t without;                       /* bit d: wears what cancels damages[d] (NoRanged, NoMagic) */
} Sf2RatingFighter;
typedef struct { float factor, shift; } Sf2RatingAlign;                                 /* <AttributesAlign> of the enemy with the highest Priority */
typedef struct { uint32_t number; float value; } Sf2RatingChange;                       /* <Attributes> of the Rules */
typedef struct { int32_t needed, has; } Sf2RatingNeed;

/* A fight in plain numbers. changes[0]: for the rating of the player (0x4a2a5d30 with 1: his attacks, the defenses of the enemy),
 * changes[1]: for the rating of the enemy. */
typedef struct {
    uint32_t enemies;                       /* 0: the rating is 0 */
    Sf2RatingFighter player, enemy;
    uint32_t align_count, change_count[2], need_count;
    Sf2RatingAlign aligns[SF2_RATING_ALIGNS];
    Sf2RatingChange changes[2][SF2_RATING_CHANGES];
    Sf2RatingNeed needs[SF2_RATING_NEEDS];
    float rule_rating[2], own_rating[2];    /* of the player and of the enemy: <RatingEvaluation>, the <Warrior>; 0: look further, below 0: count */
    float rule_correction;
    int32_t correction;
} Sf2RatingFight;

float sf2_rating_side(const Sf2RatingSettings *settings, const Sf2RatingFight *fight, uint32_t enemy);      /* 0x4a6d9644 */
float sf2_rating_fight(const Sf2RatingSettings *settings, const Sf2RatingFight *fight);                     /* 0x4a2a7114 */
/* 0..4, the number of the slider and of its word: the largest threshold below the rating (0x4a4ce384). */
uint32_t sf2_rating_word(const Sf2RatingSettings *settings, float rating);

/* ------------------------------------------------------------ from the files of the port */
typedef struct {
    const Sf2Tree *ratings, *items, *progress;              /* game/ratings.sf2 (tools/sf2_difficulty_assets.py), items.sf2, progress.sf2 */
    Sf2RatingSettings settings;
    int32_t resistance;                                     /* of the player, for Ascension; the port has none: 0 */
    Sf2RatingFight fight;                                   /* the last one that was asked for */
    Sf2FightPlayer player;
    char given[SF2_SLOTS][SF2_NAME];
} Sf2Difficulty;

/* The trees stay with the caller. 0: a table is missing or does not fit. */
int sf2_difficulty_open(Sf2Difficulty *difficulty, const Sf2Tree *ratings, const Sf2Tree *items, const Sf2Tree *progress);

typedef enum {
    SF2_DIFFICULTY_QUEST = 0,               /* ?Fight().Difficulty, 0x4a6bdc2c: an item the Rules lend only takes a kind of damage away */
    SF2_DIFFICULTY_PANEL = 1                /* the map, 0x4a6c2f0c: the numbers of the lent items count as well */
} Sf2DifficultyReader;

/* The rating for "zone|battle|number" in the mode of the account (sf2_quests_eclipse: the rules with Eclipse="1" make the same fight harder).
 * -1: the file does not know the fight.
 * drawn: the items the RandomRules of the fight have drawn (one name or "" for each slot), or NULL before the draw; the original lends
 * them to both fighters (0x4a2a5838). variant: the row a Group with Random gives the last opponent; _variants says how many differ. */
float sf2_difficulty_read(Sf2Difficulty *difficulty, const Sf2Account *account, const char *fight, const char drawn[SF2_SLOTS][SF2_NAME],
                          uint32_t variant, Sf2DifficultyReader reader);
uint32_t sf2_difficulty_variants(const Sf2Difficulty *difficulty, const char *fight);       /* 0: no such fight or nobody to fight */

#ifdef __cplusplus
}
#endif
#endif
