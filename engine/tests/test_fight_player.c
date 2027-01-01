/* test_fight_player ITEMS PROGRESS USER LEVEL NAME=UPGRADE...: the numbers of a player who wears these items, one line for each source. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "sf2/fight_player.h"
#include "sf2/quest.h"
#include "sf2/shop.h"

static void *load(const char *path, Sf2Tree *t)
{
    FILE *f = fopen(path, "rb");
    if (!f) exit(1);
    fseek(f, 0, SEEK_END);
    const size_t n = (size_t)ftell(f);
    rewind(f);
    void *data = malloc(n);
    const uint8_t *payload;
    uint32_t bytes;
    if (fread(data, 1, n, f) != n || fclose(f) || sf2_data_check(data, n, "TREE", SF2_TREE_VERSION, &payload, &bytes) != SF2_DATA_OK || sf2_tree_open(t, payload, bytes) != SF2_DATA_OK) exit(1);
    return data;
}

static void show(const char *what, const Sf2FightAttributeList *l)
{
    printf("%s", what);
    for (uint32_t i = 0; i < l->count; ++i) printf(" %.*s=%d", (int)l->values[i].name.length, l->values[i].name.data, (int)l->values[i].value);
    printf("\n");
}

int main(int argc, char **argv)
{
    Sf2Tree items, progress, user;
    if (argc == 5 && strchr(argv[3], '|')) {                    /* STAGES ITEMS FIGHT SEED: what the fight gives to the player */
        void *both[2] = {load(argv[1], &progress), load(argv[2], &items)};
        uint32_t random = (uint32_t)strtoul(argv[4], NULL, 10);
        char worn[SF2_SLOTS][SF2_NAME];
        for (int n = 0; n < 200; ++n) {
            printf("%u", (unsigned)sf2_fight_player_equip(&progress, &items, argv[3], &random, worn));
            for (unsigned i = 0; i < SF2_SLOTS; ++i) printf(" %s", worn[i][0] ? worn[i] : "-");
            printf("\n");
        }
        /* Every round of a fight with a new weapon: nothing twice until all of them were there; round 0 is the plain call. */
        for (int n = 0; n < 200; ++n) {
            char first[SF2_SLOTS][SF2_NAME], seen[64][SF2_NAME];
            uint32_t from = random, count = 0, own = 0;
            (void)sf2_fight_player_equip(&progress, &items, argv[3], &random, first);
            for (uint32_t round = 0; round < 12u; ++round) {
                uint32_t mine = from;
                (void)sf2_fight_player_equip_round(&progress, &items, argv[3], round, &mine, worn, &own);
                if (mine != random || (!round && memcmp(first, worn, sizeof(worn)))) return 4;
                /* The Ascension draws whole sets of rules for every round; everywhere else only weapons that keep the numbers change. */
                if (!own) { if (memcmp(first, worn, sizeof(worn)) && !strstr(argv[3], "|Ascension")) return 5; continue; }
                if (own != 1u << SF2_SLOT_WEAPON) return 6;
                for (uint32_t k = 0; k < count; ++k) if (!strcmp(seen[k], worn[SF2_SLOT_WEAPON])) { if (count < 8u) return 7; count = 0; break; }
                strcpy(seen[count++], worn[SF2_SLOT_WEAPON]);
            }
        }
        free(both[0]);
        free(both[1]);
        return 0;
    }
    if (argc < 5) return 1;
    void *files[3] = {load(argv[1], &items), load(argv[2], &progress), load(argv[3], &user)};
    Sf2Account *a = calloc(1, sizeof(*a));
    if (!a || !sf2_account_new(a, &user, 1u)) return 1;
    a->level = (uint32_t)atoi(argv[4]);
    for (int i = 5; i < argc; ++i) {
        char *at = strchr(argv[i], '=');
        if (!at) return 1;
        *at = 0;
        const uint32_t node = sf2_item_row(&items, argv[i]);
        const int32_t slot = node == SF2_TREE_NONE ? -1 : sf2_shop_slot(sf2_tree_attribute_or(&items, node, "Type", ""));
        Sf2AccountItem *mine = sf2_account_item(a, argv[i], 1);
        if (slot < 0 || !mine) return 1;
        mine->count = 1;
        mine->upgrade = (uint32_t)atoi(at + 1);
        snprintf(a->worn[slot], SF2_NAME, "%s", argv[i]);
    }
    Sf2FightPlayer *p = malloc(sizeof(*p));
    if (!p || !sf2_fight_player_read(p, a, NULL, &items, &progress)) return 2;
    printf("level %d\n", (int)p->numbers.level);
    show("start", &p->numbers.start);
    show("gain", &p->numbers.gain);
    for (uint32_t i = 0; i < p->numbers.item_count; ++i) show(a->worn[i], &p->numbers.items[i]);
    free(p);
    free(a);
    for (int i = 0; i < 3; ++i) free(files[i]);
    return 0;
}
