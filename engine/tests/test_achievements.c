/* test_achievements GAME_FOLDER: reads commands from the input for tools/verify-achievements.py and answers in lines. GAME_FOLDER: the unpacked
 * achievements.sf2, stages.sf2, progress.sf2. */
#include "sf2/achievements.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static Sf2Account account, scratch, other;
static Sf2Feats feats;
static uint8_t data[SF2_SAVE_LARGEST], again[SF2_SAVE_LARGEST];

static int open_tree(const char *folder, const char *name, Sf2Tree *t) {
    char path[512];
    snprintf(path, sizeof(path), "%s/%s", folder, name);
    FILE *f = fopen(path, "rb");
    if (!f) return 0;
    fseek(f, 0, SEEK_END);
    const size_t n = (size_t)ftell(f);
    rewind(f);
    uint8_t *d = malloc(n);                                 /* lives as long as the program */
    const uint8_t *p;
    uint32_t bytes;
    const int ok = d && fread(d, 1, n, f) == n && !sf2_data_check(d, n, "TREE", SF2_TREE_VERSION, &p, &bytes) && !sf2_tree_open(t, p, bytes);
    fclose(f);
    return ok;
}

/* Version 1: the same file without the two tables at its end, which are empty here. */
static size_t old_save(void) {
    const size_t n = sf2_account_write(&account, data, sizeof(data)) - 8u;
    Sf2DataHeader h;
    memcpy(&h, data, sizeof(h));
    h.version = 1u;
    h.bytes = (uint32_t)(n - SF2_DATA_HEADER);
    h.crc32 = sf2_data_crc32(0, data + SF2_DATA_HEADER, h.bytes);
    memcpy(data, &h, sizeof(h));
    return n;
}

int main(int argc, char **argv) {
    static Sf2Tree tree, stages, progress;
    if (argc != 2 || !open_tree(argv[1], "achievements.sf2", &tree) || !open_tree(argv[1], "stages.sf2", &stages) || !open_tree(argv[1], "progress.sf2", &progress)) return 2;
    if (!sf2_feats_open(&feats, &tree, &account)) return 3;
    account.level = 1u;
    char line[1024], w[10][SF2_NAME * 3];
    while (fgets(line, sizeof(line), stdin)) {
        char what[16];
        for (int i = 0; i < 10; ++i) w[i][0] = 0;
        if (sscanf(line, "%15s %167s %167s %167s %167s %167s %167s %167s %167s %167s", what, w[0], w[1], w[2], w[3], w[4], w[5], w[6], w[7], w[8]) < 1) continue;
        if (!strcmp(what, "fight")) {
            const Sf2FeatFight f = {w[0], w[1], w[2], (uint32_t)atoi(w[3]), (uint32_t)atoi(w[4]), strtof(w[5], NULL)};
            sf2_feats_fight(&feats, &f);
        } else if (!strcmp(what, "hit")) {
            Sf2FeatName names[8];
            Sf2FeatHit h = {(uint32_t)atoi(w[0]), (uint32_t)atoi(w[1]), (uint32_t)atoi(w[2]), (uint32_t)atoi(w[3]), (uint32_t)atoi(w[4]), (uint32_t)atoi(w[5]), (uint32_t)atoi(w[6]), names, 0};
            for (const char *p = w[7]; *p && h.name_count < 8u;) {
                const size_t n = strcspn(p, ",");
                names[h.name_count++] = (Sf2FeatName){p, (uint32_t)n};
                p += n + (p[n] == ',');
            }
            sf2_feats_hit(&feats, &h);
        } else if (!strcmp(what, "combo")) sf2_feats_combo(&feats, (uint32_t)atoi(w[0]));
        else if (!strcmp(what, "style")) sf2_feats_style(&feats, atoi(w[0]));
        else if (!strcmp(what, "round")) sf2_feats_round(&feats, (uint32_t)atoi(w[0]), (uint32_t)atoi(w[1]), strtof(w[2], NULL), atoi(w[3]));
        else if (!strcmp(what, "end")) sf2_feats_end(&feats, (uint32_t)atoi(w[0]), (uint32_t)atoi(w[1]), (uint32_t)atoi(w[2]), (uint32_t)atoi(w[3]));
        else if (!strcmp(what, "close")) printf("new %u\n", sf2_feats_close(&feats));
        else if (!strcmp(what, "popups")) {
            printf("popups");
            for (uint32_t n; (n = sf2_feats_next(&feats)) != SF2_TREE_NONE;) printf(" %s", sf2_tree_attribute_or(&tree, n, "Name", ""));
            printf("\n");
        } else if (!strcmp(what, "won")) {
            Sf2AccountFight *row = sf2_account_fight(&account, w[0], 1);
            if (!row) return 5;
            row->wins += (uint32_t)atoi(w[1]);
            row->losses += (uint32_t)atoi(w[2]);
        } else if (!strcmp(what, "dump")) {
            printf("counters");
            for (uint32_t i = 0; i < account.counter_count; ++i) printf(" %s=%ld", account.counters[i].name, (long)account.counters[i].value);
            printf("\nfeats");
            for (uint32_t i = 0; i < account.feat_count; ++i) printf(" %s=%u", account.feats[i].name, account.feats[i].taken);
            printf("\n");
        } else if (!strcmp(what, "rows")) {
            Sf2FeatRow rows[SF2_FEATS_ROWS];
            const uint32_t n = sf2_feats_rows(&feats, rows, SF2_FEATS_ROWS);
            printf("rows");
            for (uint32_t i = 0; i < n; ++i) printf(" %s:%ld/%ld:%u%u", sf2_tree_attribute_or(&tree, rows[i].node, "Name", ""), (long)rows[i].value, (long)rows[i].need, rows[i].reached, rows[i].taken);
            printf("\n");
        } else if (!strcmp(what, "take")) {
            uint32_t found = SF2_TREE_NONE;
            for (uint32_t i = 0; i < tree.count; ++i) if (!strcmp(sf2_tree_tag(&tree, i), "Achievement") && !strcmp(sf2_tree_attribute_or(&tree, i, "Name", ""), w[0])) found = i;
            const int64_t before = account.bonus;
            const int ok = found != SF2_TREE_NONE && sf2_feats_take(&feats, found);
            printf("take %d %ld %u\n", ok, (long)(account.bonus - before), sf2_feats_waiting(&feats));
        } else if (!strcmp(what, "cap")) {
            other.level = (uint32_t)atoi(w[0]);
            other.experience = atoll(w[1]);
            printf("cap %d\n", sf2_feats_level_cap(&other, &progress, atoll(w[2])));
        } else if (!strcmp(what, "save")) {                 /* out and in again, the same bytes */
            const size_t n = sf2_account_write(&account, data, sizeof(data));
            memset(&other, 0x5a, sizeof(other));
            if (!n || sf2_account_read(&other, &scratch, data, n) || memcmp(&other, &account, sizeof(account)) || sf2_account_write(&other, again, sizeof(again)) != n || memcmp(data, again, n)) return 6;
            printf("save %lu\n", (unsigned long)n);
        } else if (!strcmp(what, "old")) {                  /* a save of version 1 and what its fights prove */
            account.counter_count = account.feat_count = 0u;
            memset(account.counters, 0, sizeof(account.counters));
            memset(account.feats, 0, sizeof(account.feats));
            const size_t n = old_save();
            memset(&other, 0x5a, sizeof(other));
            if (sf2_account_read(&other, &scratch, data, n) || memcmp(&other, &account, sizeof(account)) || sf2_account_read(&other, &scratch, data, n - 1u) == SF2_DATA_OK) return 7;
            account = other;
            printf("old %u", sf2_feats_adopt(&feats, &stages));
            printf(" %u\n", sf2_feats_adopt(&feats, &stages));      /* only once */
        } else if (!strcmp(what, "read")) {                 /* a save of the application */
            FILE *f = fopen(w[0], "rb");
            const size_t n = f ? fread(data, 1, sizeof(data), f) : 0;
            if (f) fclose(f);
            printf("read %d\n", (int)sf2_account_read(&account, &scratch, data, n));
        } else if (!strcmp(what, "full")) {                 /* every table full still fits */
            memset(&other, 0, sizeof(other));
            other.level = 1u;
            other.variable_count = SF2_ACCOUNT_VARIABLES; other.battle_count = SF2_ACCOUNT_BATTLES; other.fight_count = SF2_ACCOUNT_FIGHTS; other.item_count = SF2_ACCOUNT_ITEMS;
            other.perk_count = SF2_ACCOUNT_PERKS; other.label_count = SF2_ACCOUNT_LABELS; other.quest_count = SF2_ACCOUNT_QUESTS; other.counter_count = SF2_ACCOUNT_COUNTERS; other.feat_count = SF2_ACCOUNT_FEATS;
#define FILL(table, count, field) for (uint32_t i = 0; i < (count); ++i) memset(other.table[i].field, 'a', sizeof(other.table[i].field) - 1u)
            FILL(variables, other.variable_count, name); FILL(variables, other.variable_count, value); FILL(battles, other.battle_count, name); FILL(fights, other.fight_count, name); FILL(items, other.item_count, name);
            FILL(perks, other.perk_count, name); FILL(labels, other.label_count, name); FILL(quests, other.quest_count, name); FILL(quests, other.quest_count, fight); FILL(quests, other.quest_count, result);
            FILL(counters, other.counter_count, name); FILL(feats, other.feat_count, name);
            const size_t n = sf2_account_write(&other, data, sizeof(data));
            if (!n || sf2_account_read(&account, &scratch, data, n) || memcmp(&account, &other, sizeof(other))) return 8;
            printf("full %lu of %u\n", (unsigned long)n, SF2_SAVE_LARGEST);
        } else return 4;
        fflush(stdout);
    }
    return account.lost || feats.refused ? 9 : 0;
}
