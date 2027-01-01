/* test_forge FOLDER: amounts for the lines of the input (five numbers), then the recipes as rows of text, then checks. tools/verify-forge.py. */
#include "sf2/forge.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int bad, checks;
#define CHECK(what) do { ++checks; if (!(what)) { ++bad; printf("line %d: %s\n", __LINE__, #what); } } while (0)

static Sf2Tree load(const char *folder, const char *name)
{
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
    if (!d || fread(d, 1, n, f) != n || sf2_data_check(d, n, "TREE", SF2_TREE_VERSION, &p, &bytes) || sf2_tree_open(&t, p, bytes)) exit(3);
    fclose(f);
    return t;
}

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    float c[5];
    char line[256];
    while (fgets(line, sizeof(line), stdin) && sscanf(line, "%f %f %f %f %f", &c[0], &c[1], &c[2], &c[3], &c[4]) == 5) printf("%d\n", (int)sf2_forge_amount(c[0], c[1], c[2], c[3], c[4]));

    static const char *const types[5] = {"Weapon", "Armor", "Helm", "Ranged", "Magic"}, *const things[5] = {"WEAPON_MACHETE", "ARMOR_CHAIN_ROBE", "HELM_BLOOD", "RANGED_SHURIKENS", "MAGIC_FIRE_BALL"};
    const Sf2Tree forge = load(argv[1], "forge"), items = load(argv[1], "items"), progress = load(argv[1], "progress"), stages = load(argv[1], "stages"), user = load(argv[1], "user");
    static Sf2Account nobody;                                                 /* has no set */
    for (uint32_t r = 0u; r < SF2_FORGE_RECIPES; ++r) for (unsigned k = 0u; k < 5u; ++k) {
        const uint32_t recipe = sf2_forge_recipe(&forge, r);
        const char *names[SF2_FORGE_CHOICES];
        const uint32_t n = sf2_forge_choices(&forge, &items, &nobody, recipe, types[k], names);
        printf("%s %s", sf2_tree_attribute_or(&forge, recipe, "Name", ""), types[k]);
        for (uint32_t i = 0u; i < n; ++i) printf(" %s", names[i]);
        printf("\n");
        for (uint32_t level = 1u; level < 54u; ++level) {
            int64_t price[SF2_FORGE_MATERIALS];
            CHECK(sf2_forge_price(&forge, recipe, types[k], level, price));
            printf("%lld %lld %lld\n", (long long)price[0], (long long)price[1], (long long)price[2]);
        }
    }
    CHECK(sf2_forge_recipe(&forge, 3u) == SF2_TREE_NONE);

    static Sf2Account a, b, scratch;
    CHECK(sf2_account_new(&a, &user, 7u));
    const uint32_t all = sf2_tree_child(&items, 0u, "Items");
    uint32_t random = 1u, drawn = 0u;
    a.level = 9u;
    CHECK(!sf2_forge_open(&a));
    sf2_account_set(&a, "ForgeEnabled", "1");
    CHECK(sf2_forge_open(&a));
    sf2_account_set(&a, "PortForgeMaterial1", "7");
    sf2_forge_old_materials(&a);
    sf2_forge_old_materials(&a);
    CHECK(sf2_forge_material(&a, 0u) == 7 && !sf2_forge_material(&a, 1u));
    for (unsigned k = 0u; k < 5u; ++k) for (uint32_t r = 0u; r < SF2_FORGE_RECIPES; ++r) {
        const uint32_t item = sf2_tree_find(&items, all, "Item", "Name", things[k]), recipe = sf2_forge_recipe(&forge, r);
        const char *names[SF2_FORGE_CHOICES];
        const uint32_t n = sf2_forge_choices(&forge, &items, &nobody, recipe, types[k], names);
        int64_t price[SF2_FORGE_MATERIALS];
        uint32_t seen = 0u;
        CHECK(item != SF2_TREE_NONE && sf2_forge_price(&forge, recipe, types[k], a.level, price));
        if (!r) CHECK(sf2_forge_enchant(&forge, &items, &a, item, recipe, &random) == SF2_FORGE_NOTHING);          /* not his */
        sf2_account_item(&a, things[k], 1)->count = 1;
        for (unsigned i = 0u; i < 3u; ++i) sf2_forge_add(&a, i, price[i] - 1 - sf2_forge_material(&a, i));
        CHECK(sf2_forge_enchant(&forge, &items, &a, item, recipe, &random) == SF2_FORGE_POOR);
        for (unsigned times = 0u; n && times < 400u; ++times) {
            for (unsigned i = 0u; i < 3u; ++i) sf2_forge_add(&a, i, price[i] + 2 - sf2_forge_material(&a, i));
            char before[SF2_NAME];
            strcpy(before, sf2_account_item(&a, things[k], 0)->perk);
            CHECK(sf2_forge_enchant(&forge, &items, &a, item, recipe, &random) == SF2_FORGE_DONE);
            const Sf2AccountItem *mine = sf2_account_item(&a, things[k], 0);
            for (unsigned i = 0u; i < 3u; ++i) CHECK(sf2_forge_material(&a, i) == 2);
            CHECK(strcmp(before, mine->perk) && mine->aspect >= 296 - 30 && mine->aspect <= 296 + 30);     /* AspectScale of level 9 */
            uint32_t at = 0u;
            while (at < n && strcmp(names[at], mine->perk)) ++at;
            CHECK(at < n);
            if (at < 32u) seen |= 1u << at;
            Sf2ItemEnchantment e[4];
            CHECK(sf2_item_enchantments(&items, &a, things[k], e, 4u) == 1u && !strcmp(e[0].name, mine->perk) && e[0].aspect == mine->aspect && e[0].node == SF2_TREE_NONE);
            ++drawn;
        }
        CHECK(!n || seen == (n == 32u ? 0xffffffffu : (1u << n) - 1u));        /* each of them comes */
        if (!n) CHECK(r == 2u);
    }
    Sf2ItemEnchantment e[4];
    CHECK(sf2_item_enchantments(&items, &a, "WEAPON_KATANA", e, 4u) == 1u && !strcmp(e[0].name, "PERK_ITEM_SPECIAL_OVERHEAT_WEAPON") && e[0].node != SF2_TREE_NONE);

    /* The save: the new fields, and a file of version 2 as the builds before wrote it. */
    static uint8_t data[SF2_SAVE_LARGEST];
    const size_t n = sf2_account_write(&a, data, sizeof(data));
    CHECK(n && !sf2_account_read(&b, &scratch, data, n) && !memcmp(&a, &b, sizeof(a)));
    size_t extra = 0u;
    for (uint32_t i = 0u; i < a.item_count; ++i) extra += 6u + strlen(a.items[i].perk) + strlen(a.items[i].combo);
    Sf2DataHeader h;
    memcpy(&h, data, sizeof(h));
    h.version = 2u;
    h.bytes = (uint32_t)(n - sizeof(h) - extra);
    h.crc32 = sf2_data_crc32(0, data + sizeof(h), h.bytes);
    memcpy(data, &h, sizeof(h));
    CHECK(!sf2_account_read(&b, &scratch, data, n - extra) && b.item_count == a.item_count && !b.items[0].perk[0] && !strcmp(b.items[0].name, a.items[0].name));

    /* Drops of tournament 5 of act 2: ExpectedValue .509 green and .211 red, 17 and 2 in the eclipse. */
    int64_t out[SF2_DROPS];
    uint32_t zones = sf2_tree_child(&stages, 0u, "Zones"), z = sf2_tree_find(&stages, zones, "Zone", "Name", "ZONE_2"), t2 = sf2_tree_find(&stages, z, "Battle", "Name", "Tournament"), f5 = sf2_tree_find(&stages, t2, "Fight", "Name", "5");
    unsigned some[2] = {0u, 0u};
    for (unsigned times = 0u; times < 300u; ++times) {                      /* 0x4a280adc gives 0 or 2 for these numbers, never 1 */
        sf2_forge_drops(&stages, &progress, f5, 1u, 9u, 0, &random, out);
        for (unsigned i = 0u; i < 2u; ++i) { CHECK(out[i] == 0 || out[i] == 2); some[i] += out[i] != 0; }
        CHECK(!out[2]);
    }
    CHECK(some[0] > 100u && some[0] < 220u && some[1] > 30u && some[1] < 120u);
    sf2_forge_drops(&stages, &progress, f5, 1u, 9u, 1, &random, out);
    CHECK(out[0] == 15 && out[1] == 2 && !out[2]);
    sf2_forge_drops(&stages, &progress, f5, 0u, 9u, 0, &random, out);
    CHECK(!out[0] && !out[1] && !out[2]);
    printf("%s: %d checks, %u enchantments drawn\n", bad ? "FAIL" : "PASS", checks, drawn);
    return bad != 0;
}
