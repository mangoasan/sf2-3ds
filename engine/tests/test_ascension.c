/* test_ascension FOLDER: answers the lines of the input for the comparison with the original, then plays the Ascension of act 2 on the real
 * stages.xml: the run of five fights, the wheel, the set. tools/verify-ascension.py.
 * R fight has: the two factors; M base times: money of a slot; P spins: price; A has by: resistance after it. */
#include "sf2/ascension.h"
#include "sf2/forge.h"
#include "sf2/quest.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int bad, checks;
#define CHECK(what) do { ++checks; if (!(what)) { ++bad; printf("line %d: %s\n", __LINE__, #what); } } while (0)
#define BATTLE "ZONE_2|Ascension"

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

static uint32_t bits(float v) { uint32_t w; memcpy(&w, &v, sizeof(w)); return w; }

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    const Sf2Tree stages = load(argv[1], "stages"), items = load(argv[1], "items"), progress = load(argv[1], "progress"), user = load(argv[1], "user"), forge = load(argv[1], "forge");
    static Sf2Account a, empty;
    CHECK(sf2_account_new(&empty, &user, 7u));
    char line[256], name[SF2_NAME];
    while (fgets(line, sizeof(line), stdin)) {
        long long x, y;
        double times;
        a = empty;
        if (sscanf(line, "R %lld %lld", &x, &y) == 2) {
            uint32_t battle;
            float f[2];
            snprintf(name, sizeof(name), BATTLE "|%lld", x);
            const uint32_t fight = sf2_stage_fight(&stages, name, &battle);
            sf2_resistance_add(&a, SF2_RESISTANCE, (int32_t)y);
            sf2_resistance_factors(&stages, battle, fight, &a, f);
            printf("%08x %08x\n", (unsigned)bits(f[0]), (unsigned)bits(f[1]));
        } else if (sscanf(line, "M %lld %lf", &x, &times) == 2) printf("%lld\n", (long long)sf2_lottery_money(x, times));
        else if (sscanf(line, "P %lld", &x) == 1) printf("%d\n", (int)sf2_lottery_price((uint32_t)x));
        else if (sscanf(line, "A %lld %lld", &x, &y) == 2) {
            sf2_resistance_add(&a, SF2_RESISTANCE, (int32_t)x);
            sf2_resistance_add(&a, SF2_RESISTANCE, (int32_t)y);
            printf("%d\n", (int)sf2_resistance(&a, SF2_RESISTANCE));
        } else return 4;
    }

    /* The run: five fights, each win one on, a loss back to the first. */
    a = empty;
    a.level = 12u;
    uint32_t battle, fights[5];
    for (uint32_t i = 0u; i < 5u; ++i) {
        snprintf(name, sizeof(name), BATTLE "|%u", i + 1u);
        fights[i] = sf2_stage_fight(&stages, name, &battle);
        CHECK(fights[i] != SF2_TREE_NONE);
        CHECK(sf2_resistance_asked(&stages, battle, fights[i]) == (int32_t)(i * 250u));
        CHECK(sf2_ascension_cost(&stages, fights[i]) == (i ? 0 : 3));
        CHECK(sf2_resistance_reward(&stages, fights[i], 0u) == 45 && !sf2_resistance_reward(&stages, fights[i], 1u));
    }
    for (uint32_t round = 0u; round < 2u; ++round) for (uint32_t i = 0u; i < 5u; ++i) {
        CHECK(sf2_stage_next(&stages, &a, battle, BATTLE "|") == fights[i]);
        snprintf(name, sizeof(name), BATTLE "|%u", i + 1u);
        CHECK(!sf2_ascension_end(&stages, &a, name, 1));
    }
    CHECK(sf2_ascension_next(&a, BATTLE "|") == 1u);
    CHECK(!sf2_ascension_end(&stages, &a, BATTLE "|1", 1) && sf2_ascension_next(&a, BATTLE "|2") == 2u);
    CHECK(sf2_ascension_end(&stages, &a, BATTLE "|2", 0) && sf2_ascension_next(&a, BATTLE) == 1u);
    CHECK(!sf2_ascension_end(&stages, &a, "ZONE_2|Tournament|1", 0));

    /* Tickets drop in the duels of act 2. */
    int64_t out[SF2_DROPS], tickets = 0;
    uint32_t random = 5u, duel_battle;
    const uint32_t duel = sf2_stage_fight(&stages, "ZONE_2|Duel|1", &duel_battle);
    for (uint32_t i = 0u; i < 200u; ++i) {
        sf2_forge_drops(&stages, &progress, duel, 1u, 12u, 0, &random, out);
        CHECK(out[SF2_DROP_TICKET] == 2);
        tickets += out[SF2_DROP_TICKET];
        sf2_forge_drops(&stages, &progress, duel, 0u, 12u, 0, &random, out);
        CHECK(!out[SF2_DROP_TICKET]);
    }
    sf2_currency_add(&a, SF2_TICKET, tickets);
    sf2_currency_add(&a, SF2_TICKET, -3);
    CHECK(sf2_currency(&a, SF2_TICKET) == tickets - 3);

    /* The wheel: a row for each fight and level, then every slot until nothing but money is left. */
    for (uint32_t i = 0u; i < 5u; ++i) {
        Sf2Lottery l;
        CHECK(!sf2_lottery_open(&l, &stages, &items, &progress, &a, fights[i], 0u, &random));
        for (uint32_t level = 1u; level <= 52u; ++level) {
            Sf2Account b = empty;
            b.level = level;
            CHECK(sf2_lottery_open(&l, &stages, &items, &progress, &b, fights[i], 1u, &random));
            printf("slots %u %u", i + 1u, level);
            for (uint32_t s = 0u; s < l.count; ++s) printf(" %u", (unsigned)(l.slots[s] - l.node));
            printf("\n");
        }
    }
    uint32_t seen[4] = {0u, 0u, 0u, 0u}, things = 0u;
    for (uint32_t i = 0u; i < 5u; ++i) {
        Sf2Lottery l;
        CHECK(sf2_lottery_open(&l, &stages, &items, &progress, &a, fights[i], 1u, &random));
        const uint32_t before = l.count;
        uint32_t cancelled = 0u;
        for (uint32_t s = 0u; s < before; ++s) cancelled += sf2_tree_attribute(&stages, l.slots[s], "CancellingItem") != NULL;
        uint32_t won = 0u;
        a.bonus = 0;
        for (uint32_t spin = 0u; spin < 600u; ++spin) {
            Sf2LotteryPrize prize;
            const int32_t price = sf2_lottery_price(spin);
            if (price) { a.bonus = price - 1; CHECK(!sf2_lottery_spin(&l, &a, &random, &prize) && a.bonus == price - 1 && prize.kind == SF2_PRIZE_NOTHING); }
            a.bonus = price;
            const int64_t money = a.money;
            CHECK(sf2_lottery_spin(&l, &a, &random, &prize) && !a.bonus && prize.kind && prize.amount > 0 && prize.slot < l.count);
            ++seen[prize.kind];
            CHECK((prize.kind == SF2_PRIZE_MONEY) == (a.money > money));
            if (prize.kind != SF2_PRIZE_ITEM) continue;
            ++won;
            const Sf2AccountItem *mine = sf2_account_item(&a, prize.name, 0);
            CHECK(mine && mine->count == 1 && mine->upgrade == 1200u && !strcmp(mine->combo, "PERK_MONK_SET_WHIRL") && mine->perk[0] && mine->aspect > 0);
        }
        things += won;
        sf2_lottery_slots(&l, &a);
        CHECK(cancelled && l.count + cancelled == before && won == 1u);                                     /* a thing he has does not come again */
    }
    CHECK(seen[SF2_PRIZE_ITEM] == things && things == 5u && seen[SF2_PRIZE_MONEY] && seen[SF2_PRIZE_CURRENCY]);

    /* The set: works when all he wears has it; the Complex recipe opens with the last thing. */
    static const char *const set[5] = {"WEAPON_C2_Z2_MONK_KATAR", "ARMOR_C2_Z2_MONK", "HELM_C2_Z2_MONK", "RANGED_C2_Z2_MONK_SHURIKEN", "MAGIC_C2_Z2_MONK_ROOT_STUN"};
    static const uint32_t slot[5] = {SF2_SLOT_WEAPON, SF2_SLOT_ARMOR, SF2_SLOT_HELM, SF2_SLOT_RANGED, SF2_SLOT_MAGIC};
    const char *names[SF2_FORGE_CHOICES];
    CHECK(!sf2_item_set_works(&items, &a, NULL, "PERK_MONK_SET_WHIRL"));
    for (uint32_t i = 0u; i < 5u; ++i) {
        CHECK(sf2_account_item(&a, set[i], 0));
        snprintf(a.worn[slot[i]], SF2_NAME, "%s", set[i]);
    }
    CHECK(sf2_item_set_works(&items, &a, NULL, "PERK_MONK_SET_WHIRL") && !sf2_item_set_works(&items, &a, NULL, "PERK_ITEM_LIFESTEAL_WEAPON"));
    a.worn[SF2_SLOT_MAGIC][0] = 0;
    CHECK(sf2_item_set_works(&items, &a, NULL, "PERK_MONK_SET_WHIRL"));
    snprintf(a.worn[SF2_SLOT_MAGIC], SF2_NAME, "MAGIC_FIRE_BALL");
    sf2_account_item(&a, "MAGIC_FIRE_BALL", 1)->count = 1;
    CHECK(!sf2_item_set_works(&items, &a, NULL, "PERK_MONK_SET_WHIRL"));
    const uint32_t complex = sf2_forge_recipe(&forge, 2u);
    CHECK(sf2_forge_choices(&forge, &items, &a, complex, "Magic", names) == 1u && !strcmp(names[0], "PERK_MONK_SET_WHIRL"));
    const uint32_t ball = sf2_item_row(&items, "MAGIC_FIRE_BALL"), simple = sf2_forge_recipe(&forge, 0u);
    for (uint32_t i = 0u; i < SF2_FORGE_MATERIALS; ++i) sf2_forge_add(&a, i, 1000000);
    CHECK(sf2_forge_enchant(&forge, &items, &a, ball, simple, &random) == SF2_FORGE_DONE);
    Sf2AccountItem was = *sf2_account_item(&a, "MAGIC_FIRE_BALL", 0);
    CHECK(was.perk[0] && !was.combo[0] && sf2_forge_enchant(&forge, &items, &a, ball, complex, &random) == SF2_FORGE_DONE);
    const Sf2AccountItem *now = sf2_account_item(&a, "MAGIC_FIRE_BALL", 0);
    CHECK(!strcmp(now->perk, was.perk) && now->aspect == was.aspect && !strcmp(now->combo, "PERK_MONK_SET_WHIRL"));
    Sf2ItemEnchantment e[4];
    CHECK(sf2_item_enchantments(&items, &a, "MAGIC_FIRE_BALL", e, 4u) == 2u && !strcmp(e[1].name, "PERK_MONK_SET_WHIRL"));
    CHECK(sf2_item_set_works(&items, &a, NULL, "PERK_MONK_SET_WHIRL"));
    CHECK(sf2_forge_enchant(&forge, &items, &a, ball, complex, &random) == SF2_FORGE_NOTHING);          /* he has the only one */
    CHECK(sf2_forge_enchant(&forge, &items, &a, ball, simple, &random) == SF2_FORGE_DONE && !strcmp(now->combo, "PERK_MONK_SET_WHIRL"));
    sf2_account_item(&a, set[0], 0)->count = 0;
    CHECK(!sf2_forge_choices(&forge, &items, &a, complex, "Magic", names));
    CHECK(!a.lost);
    printf("%s: %d checks\n", bad ? "FAIL" : "PASS", checks);
    return bad != 0;
}
