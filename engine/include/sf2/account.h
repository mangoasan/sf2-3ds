#ifndef SF2_ACCOUNT_H
#define SF2_ACCOUNT_H

#include "sf2/data_tree.h"

#ifdef __cplusplus
extern "C" {
#endif

/* The player between the fights: what the save file of the original keeps (0x4a292218, usersDefault.xml) and a game without a
 * network needs. Fixed tables, no allocation; a full table refuses the new row and counts it in lost. */
#define SF2_NAME 56u
#define SF2_VALUE 72u
enum { SF2_SLOT_SKELETON, SF2_SLOT_ARMOR, SF2_SLOT_HELM, SF2_SLOT_WEAPON, SF2_SLOT_RANGED, SF2_SLOT_MAGIC, SF2_SLOTS };
/* All of stages.xml: 124 battles, 768 fights. */
enum { SF2_ACCOUNT_VARIABLES = 384, SF2_ACCOUNT_BATTLES = 136, SF2_ACCOUNT_FIGHTS = 800, SF2_ACCOUNT_ITEMS = 320, SF2_ACCOUNT_PERKS = 48,
       SF2_ACCOUNT_LABELS = 32, SF2_ACCOUNT_QUESTS = 24, SF2_ACCOUNT_COUNTERS = 128, SF2_ACCOUNT_FEATS = 160 };

typedef struct { char name[SF2_NAME], value[SF2_VALUE]; } Sf2AccountVariable;      /* name without its _ */
typedef struct { char name[SF2_NAME]; uint32_t locked, hidden, replays; } Sf2AccountBattle;        /* ZONE_1|BOSS_LYNX| */
typedef struct { char name[SF2_NAME]; uint32_t wins, losses, level; int64_t time; } Sf2AccountFight;   /* ZONE_1|BOSS_LYNX|1; time of the last win */
typedef struct { char name[SF2_NAME]; int32_t count; uint32_t upgrade; char perk[SF2_NAME]; int32_t aspect; char combo[SF2_NAME]; } Sf2AccountItem;
/* perk: its enchantment of the forge or of a reward, sf2/forge.h; empty: that of list.xml. combo: the one of a set beside it (PerkType="Combo", 0x4a70c864) */
typedef struct { char name[SF2_NAME]; uint32_t level; } Sf2AccountPerk;
typedef struct { char name[SF2_NAME]; } Sf2AccountLabel;                            /* ToggleItems that are on */
typedef struct { char name[SF2_NAME], fight[SF2_NAME], result[16]; uint32_t level_up; } Sf2AccountQuest;   /* waiting in the queue */
typedef struct { char name[SF2_NAME]; int32_t value; } Sf2AccountCounter;          /* <Counters>: sf2/achievements.h */
typedef struct { char name[SF2_NAME]; uint32_t taken; } Sf2AccountFeat;            /* <Achievements>: reached; taken: ObtainedReward */

typedef struct {
    char tutorial[32], zone[32], focus[SF2_NAME], language[8];
    char worn[SF2_SLOTS][SF2_NAME];
    int64_t money, bonus, experience;
    uint32_t level, seed;
    uint32_t sound, music, film;            /* on; the film was shown */
    uint32_t variable_count, battle_count, fight_count, item_count, perk_count, label_count, quest_count, counter_count, feat_count, lost;
    Sf2AccountVariable variables[SF2_ACCOUNT_VARIABLES];
    Sf2AccountBattle battles[SF2_ACCOUNT_BATTLES];
    Sf2AccountFight fights[SF2_ACCOUNT_FIGHTS];
    Sf2AccountItem items[SF2_ACCOUNT_ITEMS];
    Sf2AccountPerk perks[SF2_ACCOUNT_PERKS];
    Sf2AccountLabel labels[SF2_ACCOUNT_LABELS];
    Sf2AccountQuest quests[SF2_ACCOUNT_QUESTS];
    Sf2AccountCounter counters[SF2_ACCOUNT_COUNTERS];
    Sf2AccountFeat feats[SF2_ACCOUNT_FEATS];
} Sf2Account;

/* A new game: usersDefault.xml as a tree. 0: it does not have what is needed. */
int sf2_account_new(Sf2Account *account, const Sf2Tree *defaults, uint32_t seed);

const char *sf2_account_variable(const Sf2Account *account, const char *name);     /* NULL: never set */
void sf2_account_set(Sf2Account *account, const char *name, const char *value);
Sf2AccountBattle *sf2_account_battle(Sf2Account *account, const char *name, int make);     /* with or without the | at the end */
void sf2_account_drop_battle(Sf2Account *account, const char *name);
Sf2AccountFight *sf2_account_fight(Sf2Account *account, const char *name, int make);
Sf2AccountItem *sf2_account_item(Sf2Account *account, const char *name, int make);
/* <Denomination> (0x4a2aff30): behind the gates the coins lose DenominationDigits digits. The original divides the purse, every price and every row
 * of a prize by 10^digits, each rounded up (0x4a6b1228, 0x4a287fb0), and multiplies the purse again for its file (0x4a28e218). The port keeps the
 * old coins in the account: all of them are then multiples of this unit, and only what is drawn and what the quests ask is divided by it. */
int64_t sf2_account_unit(const Sf2Account *account);
int64_t sf2_coins_up(int64_t coins, int64_t unit);
int sf2_account_label(const Sf2Account *account, const char *name);
void sf2_account_toggle_label(Sf2Account *account, const char *name, int on);
/* 0x4a28fe44: the experience grows; what is over the threshold of a level goes to the next one. Returns the levels won.
 * progress: CharacterProgress.xml. */
uint32_t sf2_account_experience(Sf2Account *account, const Sf2Tree *progress, int64_t gain);
int64_t sf2_account_threshold(const Sf2Tree *progress, uint32_t level);             /* 0: the last level */

/* The save file: header SF2D of type SAVE, then every field in a fixed order. write returns the bytes, 0 when there is no room.
 * read leaves the account as it was unless the whole file is right. Version 1 ends before the counters of the achievements: it is read
 * too, they are empty then. Version 2 ends before the enchantments of the items, version 3 before those of the sets. */
#define SF2_SAVE_VERSION 4u
#define SF2_AVATAR "<Avatar>"                /* the variable that keeps the portrait of the player; none: avatar_hero */
#define SF2_SAVE_LARGEST (192u * 1024u)
size_t sf2_account_write(const Sf2Account *account, uint8_t *data, size_t capacity);
Sf2DataResult sf2_account_read(Sf2Account *account, Sf2Account *scratch, const uint8_t *data, size_t size);

#ifdef __cplusplus
}
#endif
#endif
