#ifndef SF2_ACHIEVEMENTS_H
#define SF2_ACHIEVEMENTS_H

#include "sf2/account.h"

#ifdef __cplusplus
extern "C" {
#endif

/* The achievements of SF2 1.9.38 over game/achievements.sf2 (Achievements.xml and <AchievementCounter> of internalSettings.xml);
 * docs/ACHIEVEMENTS.md has the addresses.
 *
 *   _fight begins a fight 0x4a3f4da4: every counter that counts here starts at 0
 *   _hit, _combo, _style, _round, _end say what happened; a counter grows by 0x4a3f1bac, if its <Battle> fits
 *   the sum with the account reaches a CounterValue: the achievement joins the queue of the popups 0x4a6b7ee0
 *   _close 0x4a3f50b4, 0x4a28bed8: the counts go to the account, what is reached becomes an <Achievement> with its reward not taken
 *
 * Nothing here changes a fight. No allocation, no clock, no random numbers. The tree and the account stay with the caller. */
enum { SF2_FEATS_COUNTERS = 112, SF2_FEATS_QUEUE = 16, SF2_FEATS_ROWS = 160 };

typedef enum {
    SF2_FEAT_PERFECT_ROUND, SF2_FEAT_ENCHANTMENTS, SF2_FEAT_FIRST_HITS, SF2_FEAT_COMBO, SF2_FEAT_STYLE, SF2_FEAT_HEAD_HIT_ROUND, SF2_FEAT_DISARM,
    SF2_FEAT_BLOCKED_ROUND, SF2_FEAT_LOSSES, SF2_FEAT_HEALTH_REMAINED, SF2_FEAT_ROUND_QUICKER, SF2_FEAT_ROUND_LONGER, SF2_FEAT_BODYGUARDS, SF2_FEAT_BOSS,
    SF2_FEAT_BOSS_NO_LOSE, SF2_FEAT_TOURNAMENTS, SF2_FEAT_CHALLENGES, SF2_FEAT_DAILY, SF2_FEAT_SURVIVAL_ROUNDS, SF2_FEAT_RESTRICTED, SF2_FEAT_HEAD_KICK,
    SF2_FEAT_FIGHT_BEATEN, SF2_FEAT_WIN_BATTLE, SF2_FEAT_DIFFICULTY, SF2_FEAT_MAXIMUM_LEVEL, SF2_FEAT_SHOCK_WIN, SF2_FEAT_KINDS
} Sf2FeatKind;

typedef struct {
    uint32_t node, list;                    /* <Counter> of both tables; list NONE: counted without an achievement */
    uint32_t kind, span;                    /* Sf2FeatKind; 0, 1 Round, 2 Fight (+0x6c) */
    float value;                            /* +0x74 */
    uint32_t here;                          /* this fight counts for it: EclipseMode fits, 0x4a6b39e8 */
    int32_t count;                          /* +0x24 of the row: in this fight */
    uint32_t broken;                        /* byte +0x20 of the row: this round, or this fight, does not count any more */
} Sf2FeatCounter;

/* Names of a Move: its own and those of its Templates (+0xa8), as counted strings. */
typedef struct { const char *data; uint32_t length; } Sf2FeatName;
typedef struct {
    uint32_t by_player;                     /* else the player was hit */
    uint32_t first, head, block, shock, disarm, fatal;      /* +0x1c0, +0x1c1, +0x1c2, +0x1c4, +0x1c5; fatal: no health is left */
    const Sf2FeatName *names;               /* of the Move that struck */
    uint32_t name_count;
} Sf2FeatHit;

typedef struct {
    const char *name;                       /* zone|battle|number */
    const char *type;                       /* Type of the <Battle>: BOSSES, TOURNAMENT, SURVIVAL ... */
    const char *weapon;                     /* Name of the weapon of the player, Fists without one */
    uint32_t last, eclipse;                 /* the last <Fight> of its battle */
    float difficulty;                       /* 0x4a6bdc2c */
} Sf2FeatFight;

typedef struct {
    const Sf2Tree *tree;
    Sf2Account *account;
    uint32_t lists;                         /* <Achievements> */
    uint32_t count, unknown;                /* unknown: counters this module cannot count */
    Sf2FeatCounter counters[SF2_FEATS_COUNTERS];
    /* the fight */
    uint32_t open;
    char name[SF2_NAME], type[32], weapon[SF2_NAME];
    uint32_t last, eclipse;
    float difficulty;
    uint32_t struck;                        /* +0x8: the player was hit in this round */
    uint32_t shocked;                       /* Fight +0x86c */
    uint32_t lost_round;                    /* Fight +0x818, the other way round */
    /* the popups 0x4a407d30: <Achievement> nodes, the largest Priority first */
    uint32_t queue[SF2_FEATS_QUEUE];
    uint32_t queued, refused;               /* refused: the queue was full */
    uint32_t told[SF2_FEATS_ROWS];          /* byte +0x40 of those reached in this fight: they are told once */
    uint32_t told_count;
} Sf2Feats;

/* 0: the file is not what this module knows. */
int sf2_feats_open(Sf2Feats *feats, const Sf2Tree *tree, Sf2Account *account);

void sf2_feats_fight(Sf2Feats *feats, const Sf2FeatFight *fight);
void sf2_feats_hit(Sf2Feats *feats, const Sf2FeatHit *hit);                 /* 0x4a3f460c, 0x4a3f452c */
void sf2_feats_combo(Sf2Feats *feats, uint32_t hits);                       /* 0x4a3f2308: after every hit of a combo of the player */
void sf2_feats_style(Sf2Feats *feats, int32_t level);                       /* 0x4a3f2450: a new style of the player */
/* 0x4a4162c4: a round is over. health: 0..1 of the player; seconds: passed. Over the opponent of a gauntlet too. */
void sf2_feats_round(Sf2Feats *feats, uint32_t won, uint32_t perfect, float health, int32_t seconds);
/* 0x4a40b8ec: the fight has a winner. beaten: opponents that have fallen; rounds: <Fight Rounds>; level_cap: this victory gives the last level. */
void sf2_feats_end(Sf2Feats *feats, uint32_t won, uint32_t beaten, uint32_t rounds, uint32_t level_cap);
/* The counts go to the account; also after a surrender, as in the original. Returns the number of new achievements. */
uint32_t sf2_feats_close(Sf2Feats *feats);
uint32_t sf2_feats_enchanted(Sf2Feats *feats);                              /* the forge has enchanted a thing: counts at once; the new achievements */
void sf2_feats_drop(Sf2Feats *feats);                                       /* a fight that does not count */
uint32_t sf2_feats_next(Sf2Feats *feats);                                   /* the <Achievement> to show now, or NONE */

/* 0x4a40b838: this much experience lifts the player to the last row of <Thresholds>. */
int sf2_feats_level_cap(const Sf2Account *account, const Sf2Tree *progress, int64_t gain);

/* Rule of the port: a save from before the achievements takes over what its fights prove: beaten fights, whole battles, defeats. */
uint32_t sf2_feats_adopt(Sf2Feats *feats, const Sf2Tree *stages);

/* ------------------------------------------------------------ the page 0x4a5d5260, 0x4a5d4d70 */
typedef struct {
    uint32_t node;                          /* <Achievement> */
    int32_t value, need;                    /* value is not above need */
    uint32_t reached, taken;                /* reached and not taken: the reward waits */
} Sf2FeatRow;
/* For every counter what is reached and then the next one; Hidden ones only when reached. */
uint32_t sf2_feats_rows(const Sf2Feats *feats, Sf2FeatRow *rows, uint32_t capacity);
uint32_t sf2_feats_waiting(const Sf2Feats *feats);                          /* 0x4a28adf0: the number in the red circle */
int sf2_feats_take(Sf2Feats *feats, uint32_t node);                         /* 0x4a5da30c: 1: MoneyPrize and BonusPrize are with the player */

#ifdef __cplusplus
}
#endif
#endif
