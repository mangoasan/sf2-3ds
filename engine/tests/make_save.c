/* make_save USER_TREE OUT.sf2 WORD...: a save at some place of the story, for the checks of the application. A save in place of USER_TREE
 * is changed by the words. The words, in order:
 * level=N money=N bonus=N exp=N tutorial=END zone=ZONE_1 focus=ZONE_1|Tournament| language=rus film=1 battle=NAME win=FIGHT[:N] loss=FIGHT[:N]
 * locked=BATTLE (on the map, not open yet) away=BATTLE (taken from the map, as HideBattle does)
 * seed=N (what the rules of the first fight are drawn with)
 * count=COUNTER:N feat=ACHIEVEMENT[:TAKEN] item=NAME[:UPGRADE] wear=SLOT:NAME set=VARIABLE:VALUE label=NAME perk=NAME. Not a save a player made. */
#include "sf2/account.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static Sf2Account a, scratch;

int main(int argc, char **argv) {
    static uint8_t data[SF2_SAVE_LARGEST], again[SF2_SAVE_LARGEST];
    if (argc < 3) return 2;
    FILE *f = fopen(argv[1], "rb");
    if (!f) return 2;
    uint8_t *file = malloc(1u << 20);
    const size_t size = file ? fread(file, 1, 1u << 20, f) : 0;
    fclose(f);
    const uint8_t *payload;
    uint32_t bytes;
    Sf2Tree t;
    if (sf2_account_read(&a, &scratch, file, size) != SF2_DATA_OK &&
        (sf2_data_check(file, size, "TREE", SF2_TREE_VERSION, &payload, &bytes) || sf2_tree_open(&t, payload, bytes) || !sf2_account_new(&a, &t, 7u))) return 3;
    for (int i = 3; i < argc; ++i) {
        char word[160], *value, *more;
        snprintf(word, sizeof(word), "%s", argv[i]);
        if (!(value = strchr(word, '='))) return 4;
        *value++ = 0;
        more = strrchr(value, ':');
        const char *extra = more ? more + 1 : "";
        const int number = atoi(value);
        if (more && (!strcmp(word, "win") || !strcmp(word, "loss") || !strcmp(word, "item") || !strcmp(word, "enchant") || !strcmp(word, "combo") || !strcmp(word, "wear") || !strcmp(word, "set") || !strcmp(word, "count") || !strcmp(word, "feat"))) *more = 0;
        if (!strcmp(word, "level")) a.level = (uint32_t)number;
        else if (!strcmp(word, "money")) a.money = atoll(value);
        else if (!strcmp(word, "bonus")) a.bonus = number;
        else if (!strcmp(word, "exp")) a.experience = number;
        else if (!strcmp(word, "seed")) a.seed = (uint32_t)number;
        else if (!strcmp(word, "film")) a.film = (uint32_t)number;
        else if (!strcmp(word, "tutorial")) snprintf(a.tutorial, sizeof(a.tutorial), "%s", value);
        else if (!strcmp(word, "zone")) snprintf(a.zone, sizeof(a.zone), "%s", value);
        else if (!strcmp(word, "focus")) snprintf(a.focus, sizeof(a.focus), "%s", value);
        else if (!strcmp(word, "language")) snprintf(a.language, sizeof(a.language), "%s", value);
        else if (!strcmp(word, "battle")) (void)sf2_account_battle(&a, value, 1);
        else if (!strcmp(word, "locked")) {
            Sf2AccountBattle *row = sf2_account_battle(&a, value, 1);
            if (!row) return 5;
            row->locked = 1u;
        } else if (!strcmp(word, "away")) {
            Sf2AccountBattle *row = sf2_account_battle(&a, value, 0);
            if (!row) return 5;
            memmove(row, row + 1, (size_t)(&a.battles[--a.battle_count] - row) * sizeof(*row));
            memset(&a.battles[a.battle_count], 0, sizeof(*row));
        }
        else if (!strcmp(word, "label")) sf2_account_toggle_label(&a, value, 1);
        else if (!strcmp(word, "set")) sf2_account_set(&a, value, extra);
        else if (!strcmp(word, "win") || !strcmp(word, "loss")) {
            Sf2AccountFight *row = sf2_account_fight(&a, value, 1);
            if (!row) return 5;
            *(word[0] == 'w' ? &row->wins : &row->losses) = *extra ? (uint32_t)atoi(extra) : 1u;
            row->level = a.level;
        } else if (!strcmp(word, "item")) {
            Sf2AccountItem *row = sf2_account_item(&a, value, 1);
            if (!row) return 5;
            row->count = 1;
            row->upgrade = (uint32_t)atoi(extra);
        } else if (!strcmp(word, "enchant")) {                              /* as the forge leaves it: the perk of a thing he has */
            Sf2AccountItem *row = sf2_account_item(&a, value, 0);
            if (!row) return 5;
            snprintf(row->perk, sizeof(row->perk), "%s", extra);
            row->aspect = 3000;
        } else if (!strcmp(word, "combo")) {                                /* the perk of a set beside it */
            Sf2AccountItem *row = sf2_account_item(&a, value, 0);
            if (!row) return 5;
            snprintf(row->combo, sizeof(row->combo), "%s", extra);
        } else if (!strcmp(word, "wear")) {
            static const char *const slots[SF2_SLOTS] = {"Skeleton", "Armor", "Helm", "Weapon", "Ranged", "Magic"};
            int found = 0;
            for (int s = 0; s < SF2_SLOTS; ++s) if (!strcmp(slots[s], value)) { snprintf(a.worn[s], SF2_NAME, "%s", extra); found = 1; }
            if (!found) return 6;
        } else if (!strcmp(word, "count")) {
            if (a.counter_count == SF2_ACCOUNT_COUNTERS) return 5;
            snprintf(a.counters[a.counter_count].name, SF2_NAME, "%s", value);
            a.counters[a.counter_count++].value = atoi(extra);
        } else if (!strcmp(word, "feat")) {
            if (a.feat_count == SF2_ACCOUNT_FEATS) return 5;
            snprintf(a.feats[a.feat_count].name, SF2_NAME, "%s", value);
            a.feats[a.feat_count++].taken = (uint32_t)atoi(extra);
        } else if (!strcmp(word, "perk")) {
            if (a.perk_count == SF2_ACCOUNT_PERKS) return 5;
            snprintf(a.perks[a.perk_count].name, SF2_NAME, "%s", value);
            a.perks[a.perk_count++].level = 1u;
        } else return 4;
    }
    const size_t n = sf2_account_write(&a, data, sizeof(data));
    if (!n || a.lost || sf2_account_read(&a, &scratch, data, n) || sf2_account_write(&a, again, sizeof(again)) != n || memcmp(data, again, n)) return 7;
    f = fopen(argv[2], "wb");
    if (!f || fwrite(data, 1, n, f) != n || fclose(f)) return 8;
    free(file);
    return 0;
}
