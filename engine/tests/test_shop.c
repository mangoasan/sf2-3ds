/* test_shop FOLDER: the shop over the real list.xml. Every price, level and upgrade is printed for tools/verify-shop.py; the rules of buying are checked here. */
#include "sf2/shop.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(x) do { if (!(x)) { printf("! line %d: %s\n", __LINE__, #x); return 1; } } while (0)

static Sf2Tree load(const char *folder, const char *name) {
    char path[512];
    snprintf(path, sizeof(path), "%s/%s.sf2", folder, name);
    FILE *f = fopen(path, "rb");
    if (!f) exit(2);
    fseek(f, 0, SEEK_END);
    const size_t n = (size_t)ftell(f);
    rewind(f);
    uint8_t *d = malloc(n);
    const uint8_t *p;
    uint32_t bytes;
    Sf2Tree t;
    if (!d || fread(d, 1, n, f) != n || sf2_data_check(d, n, "TREE", SF2_TREE_VERSION, &p, &bytes) || sf2_tree_open(&t, p, bytes)) exit(2);
    fclose(f);
    return t;
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    const Sf2Tree items = load(argv[1], "items"), user = load(argv[1], "user");
    static Sf2Account a;
    static Sf2ShopRow rows[200];
    static const char *const types[] = {"Weapon", "Armor", "Helm", "Ranged", "Magic"};
    CHECK(sf2_account_new(&a, &user, 1u));
    /* First the act as it begins, then with every label the quests can switch on. */
    static const char *const labels[] = {"ZONE_2", "ZONE_3", "ZONE_4", "ZONE_5", "ZONE_6", "ZONE_IM", "ZONE_7", "ZONE_7_2", "ZONE_7_3"};
    for (int k = 0; k < 5; ++k) {
        const uint32_t n = sf2_shop_list(&items, &a, types[k], 52u, rows, 200u);
        for (uint32_t i = 0; i < n; ++i) printf("act1 %s %s %d\n", types[k], rows[i].name, rows[i].locked);
    }
    for (size_t i = 0; i < sizeof(labels) / sizeof(labels[0]); ++i) sf2_account_toggle_label(&a, labels[i], 1);
    a.level = 52;
    for (int k = 0; k < 5; ++k) {
        const uint32_t n = sf2_shop_list(&items, &a, types[k], 52u, rows, 200u);
        for (uint32_t i = 0; i < n; ++i) {
            CHECK(!i || rows[i - 1u].upgrade_level <= rows[i].upgrade_level);
            printf("%s %s %d %lld %d %u\n", types[k], rows[i].name, rows[i].level, (long long)rows[i].price, rows[i].bonus, rows[i].upgrade_level);
        }
    }
    /* Every step of every thing: with a player of level 0 no Milestone jumps ahead, the row names the next step. */
    sf2_account_set(&a, "ShowUpgrades", "1");
    for (int k = 0; k < 5; ++k) {
        a.level = 52;
        const uint32_t n = sf2_shop_list(&items, &a, types[k], 52u, rows, 200u);
        static uint32_t nodes[200];
        for (uint32_t i = 0; i < n; ++i) nodes[i] = rows[i].node;
        a.level = 0;
        for (uint32_t i = 0; i < n; ++i) {
            Sf2ShopRow r;
            CHECK(sf2_shop_row(&items, &a, nodes[i], &r));
            Sf2AccountItem *mine = sf2_account_item(&a, r.name, 1);
            CHECK(mine);
            mine->count = 1;
            for (mine->upgrade = r.upgrade_level; sf2_shop_row(&items, &a, nodes[i], &r) && r.next != SF2_TREE_NONE; mine->upgrade = (uint32_t)sf2_tree_integer(&items, r.next, "UpgradeLevel", 0))
                printf("step %s %s %d %d %lld %d\n", types[k], r.name, sf2_tree_integer(&items, r.next, "UpgradeLevel", 0), r.next_level, (long long)r.next_price, r.next_bonus);
            mine->count = 0;
            mine->name[0] = 0;
            --a.item_count;
        }
    }
    /* A new player: 0 coins, 9 rubies. */
    CHECK(sf2_account_new(&a, &user, 1u));
    uint32_t n = sf2_shop_list(&items, &a, "Weapon", 52u, rows, 200u);
    CHECK(n && !strcmp(rows[0].name, "WEAPON_KNIVES") && rows[0].price == 50 && !rows[0].owned && !rows[0].locked);
    const uint32_t knives = rows[0].node;
    CHECK(sf2_shop_buy(&items, &a, knives, 0) == SF2_SHOP_MONEY && a.money == 0);
    CHECK(sf2_shop_wear(&items, &a, knives) == SF2_SHOP_NOTHING && !strcmp(a.worn[SF2_SLOT_WEAPON], "Fists"));
    a.money = 49;
    CHECK(sf2_shop_buy(&items, &a, knives, 0) == SF2_SHOP_MONEY && a.money == 49);
    a.money = 1000;
    CHECK(sf2_shop_buy(&items, &a, knives, 1) == SF2_SHOP_MONEY && a.bonus == 9);       /* it has no price in rubies */
    CHECK(sf2_shop_buy(&items, &a, knives, 0) == SF2_SHOP_DONE && a.money == 950 && !strcmp(a.worn[SF2_SLOT_WEAPON], "WEAPON_KNIVES"));
    CHECK(sf2_shop_buy(&items, &a, knives, 0) == SF2_SHOP_NOTHING && a.money == 950);   /* once only */
    for (uint32_t i = 0; i < n; ++i) if (rows[i].level > 1) CHECK(sf2_shop_buy(&items, &a, rows[i].node, 0) == SF2_SHOP_LEVEL && a.money == 950);
    CHECK(sf2_shop_upgrade(&items, &a, knives, 0) == SF2_SHOP_NOTHING && a.money == 950);       /* closed before the quest */
    sf2_account_set(&a, "ShowUpgrades", "1");
    CHECK(sf2_shop_upgrade(&items, &a, knives, 0) == SF2_SHOP_LEVEL && a.money == 950);
    CHECK(sf2_item_attribute(&items, knives, 100u, "WeaponDamage") == 5);
    /* A player who rises from level 2 to 8 and buys all that is offered: each step takes its own price once and the number grows. */
    a.money = 1000000;
    int32_t damage = 5;
    for (a.level = 2; a.level <= 8; a.level += a.level == 4 ? 2 : 1)                            /* level 5 is passed without the shop */
        for (Sf2ShopRow r; sf2_shop_row(&items, &a, knives, &r) && r.next != SF2_TREE_NONE && !r.next_locked;) {
            const int64_t before = a.money;
            CHECK(sf2_shop_upgrade(&items, &a, knives, 0) == SF2_SHOP_DONE && a.money == before - r.next_price && r.next_price > 0);
            const uint32_t now = sf2_account_item(&a, "WEAPON_KNIVES", 0)->upgrade;
            const int32_t better = sf2_item_attribute(&items, knives, now, "WeaponDamage");
            CHECK(now > r.upgrade_level && better > damage);
            damage = better;
            printf("upgrade %u %lld %d %u\n", now, (long long)r.next_price, better, a.level);
        }
    a.level = 1;
    n = sf2_shop_list(&items, &a, "Helm", 52u, rows, 4u);       /* a short table keeps the weakest; their level locks them */
    CHECK(n == 4u && rows[0].upgrade_level <= rows[3].upgrade_level && rows[3].level <= 4 && rows[0].locked);
    return 0;
}
