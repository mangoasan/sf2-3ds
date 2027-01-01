#include "sf2/shop.h"

#include <string.h>

#define NONE SF2_TREE_NONE

int32_t sf2_shop_slot(const char *type) {
    static const char *const names[SF2_SLOTS] = {"Skeleton", "Armor", "Helm", "Weapon", "Ranged", "Magic"};
    for (int32_t i = 1; i < SF2_SLOTS; ++i) if (!strcmp(names[i], type)) return i;
    return -1;
}

static uint32_t all_items(const Sf2Tree *t) { return sf2_tree_child(t, 0, "Items"); }

/* <Upgrades Template="Weapon_Bonus"/> of the item: the rows of <UpgradeList><Upgrades Name="Weapon_Bonus">. */
static uint32_t upgrades(const Sf2Tree *t, uint32_t node) {
    const uint32_t own = sf2_tree_child(t, node, "Upgrades"), list = sf2_tree_child(t, 0, "UpgradeList");
    if (own == NONE) return NONE;
    const char *name = sf2_tree_attribute(t, own, "Template");
    return !name ? own : list == NONE ? NONE : sf2_tree_find(t, list, "Upgrades", "Name", name);
}

/* 0x4a2557b0: of the steps over the one it has that the player's level allows, the highest Milestone, when its level is above the one of the
 * item itself (OutdateLevels 1); else simply the next step, also when the level does not allow it. */
static uint32_t after(const Sf2Tree *t, uint32_t node, uint32_t have, uint32_t player) {
    const uint32_t all = upgrades(t, node);
    const int32_t own = sf2_tree_integer(t, node, "Level", 1);
    uint32_t next = NONE, great = NONE;
    int32_t least = 0x7fffffff, most = 0;
    if (all == NONE) return NONE;
    for (uint32_t u = sf2_tree_child(t, all, "Upgrade"); u != NONE; u = sf2_tree_next(t, u, "Upgrade")) {
        const int32_t to = sf2_tree_integer(t, u, "UpgradeLevel", 0), level = sf2_tree_integer(t, u, "Level", 0);
        if (to <= (int32_t)have) continue;
        if (to < least) { least = to; next = u; }
        if (level <= (int32_t)player && level > own && to > most && sf2_tree_integer(t, u, "Milestone", 0)) { most = to; great = u; }
    }
    return great != NONE ? great : next;
}

int32_t sf2_item_attribute(const Sf2Tree *t, uint32_t node, uint32_t level, const char *name) {
    const uint32_t all = upgrades(t, node);
    const int32_t own = sf2_tree_integer(t, node, "UpgradeLevel", 0), at = (int32_t)level > own ? (int32_t)level : own;
    /* The row of its own UpgradeLevel speaks for the item when it names the attribute: WEAPON_HW17_STAFF has no WeaponDamage, and
     * MAGIC_NY18_SNOWBALL has 5 where its row and the original have 105. */
    for (uint32_t u = all == NONE || at <= 0 ? NONE : sf2_tree_child(t, all, "Upgrade"); u != NONE; u = sf2_tree_next(t, u, "Upgrade")) {
        if (sf2_tree_integer(t, u, "UpgradeLevel", 0) != at) continue;
        if (at > own || sf2_tree_attribute(t, u, name)) return sf2_tree_integer(t, u, name, 0);
        break;
    }
    return sf2_tree_integer(t, node, name, 0);
}

/* The price of a step in the list of the things that are sold for coins (<Upgrades Name="Weapon_Bonus">), for bonus rubies; 0: it has none. */
static int64_t usual_step(const Sf2Tree *t, const char *type, int32_t step, int32_t bonus) {
    char name[32];
    const size_t n = strlen(type);
    const uint32_t list = sf2_tree_child(t, 0, "UpgradeList");
    if (n + sizeof("_Bonus") > sizeof(name) || list == NONE) return 0;
    memcpy(name, type, n);
    memcpy(name + n, "_Bonus", sizeof("_Bonus"));
    const uint32_t all = sf2_tree_find(t, list, "Upgrades", "Name", name);
    for (uint32_t u = all == NONE ? NONE : sf2_tree_child(t, all, "Upgrade"); u != NONE; u = sf2_tree_next(t, u, "Upgrade")) {
        const int32_t rubies = sf2_tree_integer(t, u, "BonusPrice", 0);
        if (sf2_tree_integer(t, u, "UpgradeLevel", 0) == step) return rubies > 0 ? bonus * sf2_tree_long(t, u, "Price", 0) / rubies : 0;
    }
    return 0;
}

/* Rule of the port: what costs only rubies has a price in coins too, at the rate of its level: of the item of the same Type and Level that has
 * both prices. For a step it is the level of the step, an old weapon brought to level 11 is paid as one of 11. The same step for coins
 * (usual_step) is the most it can cost, and is taken where the rate says nothing: no item has that Level (most of the magic), or it gives
 * less than half of it (the cheap first thing of an act; elsewhere it gives 0.58 to 0.9). docs/SHOP_LAYOUT.md. */
static int64_t in_coins(const Sf2Tree *t, uint32_t node, int32_t level, int32_t step, int32_t bonus) {
    const char *type = sf2_tree_attribute_or(t, node, "Type", "");
    int64_t price = 0;
    int32_t best = 0, rubies = 1;
    for (uint32_t i = sf2_tree_child(t, all_items(t), "Item"); i != NONE; i = sf2_tree_next(t, i, "Item")) {
        const int32_t l = sf2_tree_integer(t, i, "Level", 0);
        if (l > level || l <= best) continue;
        const int32_t b = sf2_tree_integer(t, i, "BonusPrice", 0);
        const int64_t p = sf2_tree_long(t, i, "Price", 0);
        if (p > 0 && b > 0 && !strcmp(sf2_tree_attribute_or(t, i, "Type", ""), type)) { best = l; price = p; rubies = b; }
    }
    price = bonus * price / rubies;
    const int64_t usual = usual_step(t, type, step, bonus);
    if (usual && (best != level || price > usual || price * 2 < usual)) price = usual;
    return (price + 9) / 10 * 10;
}

int sf2_shop_upgrades_open(const Sf2Account *a) {
    const char *v = sf2_account_variable(a, "ShowUpgrades");
    return v && !strcmp(v, "1");
}

int sf2_shop_row(const Sf2Tree *t, const Sf2Account *a, uint32_t node, Sf2ShopRow *out) {
    if (node == NONE) return 0;
    memset(out, 0, sizeof(*out));
    out->node = node;
    out->name = sf2_tree_attribute_or(t, node, "Name", "");
    out->image = sf2_tree_attribute_or(t, node, "Image", "");
    out->level = sf2_tree_integer(t, node, "Level", 1);
    out->price = sf2_tree_long(t, node, "Price", 0);
    out->bonus = sf2_tree_integer(t, node, "BonusPrice", 0);
    if (!out->price && out->bonus) out->price = in_coins(t, node, sf2_tree_integer(t, node, "Level", 0), sf2_tree_integer(t, node, "UpgradeLevel", 0), out->bonus);
    const int64_t unit = sf2_account_unit(a);
    out->price = sf2_coins_up(out->price, unit);
    out->upgrade_level = (uint32_t)sf2_tree_integer(t, node, "UpgradeLevel", 0);
    out->locked = out->level > (int32_t)a->level;
    for (uint32_t i = 0; i < a->item_count; ++i)
        if (!strcmp(a->items[i].name, out->name) && a->items[i].count > 0) {
            out->owned = 1;
            if (a->items[i].upgrade > out->upgrade_level) out->upgrade_level = a->items[i].upgrade;
        }
    for (uint32_t i = 0; i < SF2_SLOTS; ++i) out->worn |= !strcmp(a->worn[i], out->name);
    out->next = sf2_shop_upgrades_open(a) ? after(t, node, out->upgrade_level, a->level) : NONE;
    if (out->next != NONE) {
        out->next_level = sf2_tree_integer(t, out->next, "Level", 0);
        out->next_price = sf2_tree_long(t, out->next, "Price", 0);
        out->next_bonus = sf2_tree_integer(t, out->next, "BonusPrice", 0);
        out->next_locked = out->next_level > (int32_t)a->level;
        if (!out->next_price && out->next_bonus) out->next_price = in_coins(t, node, out->next_level, sf2_tree_integer(t, out->next, "UpgradeLevel", 0), out->next_bonus);
        out->next_price = sf2_coins_up(out->next_price, unit);
    }
    return 1;
}

uint32_t sf2_shop_list(const Sf2Tree *t, const Sf2Account *a, const char *type, uint32_t highest, Sf2ShopRow *rows, uint32_t capacity) {
    uint32_t n = 0;
    for (uint32_t i = sf2_tree_child(t, all_items(t), "Item"); i != NONE; i = sf2_tree_next(t, i, "Item")) {
        Sf2ShopRow row;
        const char *label = sf2_tree_attribute(t, i, "PackLabel");
        if (!label) label = sf2_tree_attribute_or(t, i, "GroupID", "");
        if (strcmp(sf2_tree_attribute_or(t, i, "Type", ""), type) || !sf2_shop_row(t, a, i, &row)) continue;
        if (!row.owned && (sf2_tree_integer(t, i, "ShopHide", 0) || (!row.price && !row.bonus) || row.level > (int32_t)highest || (*label && !sf2_account_label(a, label)))) continue;
        if (row.owned && !*row.image) continue;                 /* Fists, Body, Head */
        uint32_t at = n;
        if (n == capacity) {
            if (rows[n - 1u].upgrade_level <= row.upgrade_level) continue;
            at = --n;
        }
        while (at && rows[at - 1u].upgrade_level > row.upgrade_level) { rows[at] = rows[at - 1u]; --at; }
        rows[at] = row;
        ++n;
    }
    return n;
}

static int pay(Sf2Account *a, int64_t price, int32_t bonus, int rubies) {
    const int64_t cost = rubies ? bonus : price;
    int64_t *purse = rubies ? &a->bonus : &a->money;
    if (cost <= 0 || *purse < cost) return 0;
    *purse -= cost;
    return 1;
}

int sf2_shop_wear(const Sf2Tree *t, Sf2Account *a, uint32_t node) {
    Sf2ShopRow row;
    const int32_t slot = sf2_shop_slot(sf2_tree_attribute_or(t, node, "Type", ""));
    if (slot < 0 || !sf2_shop_row(t, a, node, &row) || !row.owned || strlen(row.name) >= SF2_NAME) return SF2_SHOP_NOTHING;
    strcpy(a->worn[slot], row.name);
    return SF2_SHOP_DONE;
}

int sf2_shop_buy(const Sf2Tree *t, Sf2Account *a, uint32_t node, int rubies) {
    Sf2ShopRow row;
    if (!sf2_shop_row(t, a, node, &row) || row.owned) return SF2_SHOP_NOTHING;
    if (row.locked) return SF2_SHOP_LEVEL;
    Sf2AccountItem *mine = sf2_account_item(a, row.name, 1);    /* before the money: the table may be full */
    if (!mine) return SF2_SHOP_NOTHING;
    if (!pay(a, row.price, row.bonus, rubies)) return SF2_SHOP_MONEY;
    mine->count = 1;
    mine->upgrade = row.upgrade_level;
    return sf2_shop_wear(t, a, node);
}

int sf2_shop_upgrade(const Sf2Tree *t, Sf2Account *a, uint32_t node, int rubies) {
    Sf2ShopRow row;
    if (!sf2_shop_row(t, a, node, &row) || !row.owned || row.next == NONE) return SF2_SHOP_NOTHING;
    if (row.next_locked) return SF2_SHOP_LEVEL;
    if (!pay(a, row.next_price, row.next_bonus, rubies)) return SF2_SHOP_MONEY;
    sf2_account_item(a, row.name, 0)->upgrade = (uint32_t)sf2_tree_integer(t, row.next, "UpgradeLevel", 0);
    return SF2_SHOP_DONE;
}
