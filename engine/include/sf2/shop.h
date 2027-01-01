#ifndef SF2_SHOP_H
#define SF2_SHOP_H
#include "sf2/account.h"
#ifdef __cplusplus
extern "C" {
#endif
/* The shop over list.xml: prices, levels and upgrades are its numbers; delivery takes no time (docs/PORT_RULES.md).
 *
 * Rule of the port, not of the original: an item that list.xml sells only for rubies (PaidItem) may also be bought for coins. Its
 * price in coins is its BonusPrice times the coins a ruby is worth in the first ordinary item of the same Type and Level
 * (Price / BonusPrice), or of the nearest level below; rounded up to 10. */
typedef struct {
    uint32_t node;                          /* <Item> */
    const char *name, *image;
    int64_t price;                          /* to buy; 0: not for this money */
    int32_t level, bonus;
    uint32_t upgrade_level;                 /* what it is now: 100 for each level and 10 for each step between */
    int32_t owned, worn, locked;            /* locked: the player's level is too low */
    uint32_t next;                          /* <Upgrade> that is offered (0x4a2557b0), or NONE */
    int64_t next_price;
    int32_t next_level, next_bonus, next_locked;
} Sf2ShopRow;

int32_t sf2_shop_slot(const char *type);    /* SF2_SLOT_* of Weapon, Armor, Helm, Ranged, Magic; -1 */
/* 0x4a285a10: upgrades are for sale once the quest ShowUpgrades has run (it sets the variable of that name). Without it next is NONE. */
int sf2_shop_upgrades_open(const Sf2Account *account);
int sf2_shop_row(const Sf2Tree *items, const Sf2Account *account, uint32_t node, Sf2ShopRow *out);
/* 0x4a6583d0, 0x4a26cda4: the items of a Type without ShopHide whose PackLabel (or GroupID) is empty or switched on by ToggleItems; the level
 * hides nothing, it only locks. Weakest first by the UpgradeLevel they have now, then by the file. highest: of the levels the files of the port
 * have pictures for. */
uint32_t sf2_shop_list(const Sf2Tree *items, const Sf2Account *account, const char *type, uint32_t highest, Sf2ShopRow *rows, uint32_t capacity);
enum { SF2_SHOP_DONE = 0, SF2_SHOP_LEVEL, SF2_SHOP_MONEY, SF2_SHOP_NOTHING };
/* rubies 0: for coins. A bought item is put on. */
int sf2_shop_buy(const Sf2Tree *items, Sf2Account *account, uint32_t node, int rubies);
int sf2_shop_upgrade(const Sf2Tree *items, Sf2Account *account, uint32_t node, int rubies);
int sf2_shop_wear(const Sf2Tree *items, Sf2Account *account, uint32_t node);
/* An attribute (WeaponDamage, BodyDefense ...) of an item at an upgrade level: the row of its Upgrades, else the item's own. */
int32_t sf2_item_attribute(const Sf2Tree *items, uint32_t node, uint32_t upgrade_level, const char *name);
#ifdef __cplusplus
}
#endif
#endif
