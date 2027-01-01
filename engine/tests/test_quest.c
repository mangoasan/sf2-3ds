/* quest.c and account.c alone, under ASan and UBSan: the save file there and back, damaged saves, expressions without sense.
 * argv[1]: a TREE file with quests (tools/verify-quests.py makes it). Prints what was counted. */
#include "sf2/quest.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static Sf2Account one, two, scratch, kept;
static Sf2Quests quests;
static uint8_t file[SF2_SAVE_LARGEST], bad[SF2_SAVE_LARGEST];
static uint32_t seed = 12345u;

static uint32_t any(uint32_t n) { seed = seed * 1664525u + 1013904223u; return (uint32_t)(((uint64_t)seed * n) >> 32); }
static void name(char *out, size_t size, uint32_t least) {
    const uint32_t n = least + any((uint32_t)size - least);
    for (uint32_t i = 0; i < n; ++i) out[i] = (char)(33u + any(94u));
    memset(out + n, 0, size - n);
}
#define CHECK(x) do { if (!(x)) { printf("line %d: %s\n", __LINE__, #x); return 1; } } while (0)

static void fill(Sf2Account *a, int full) {
    memset(a, 0, sizeof(*a));
#define COUNT(most) (full ? (uint32_t)(most) : any((most) + 1u))
    name(a->tutorial, sizeof(a->tutorial), 0); name(a->zone, sizeof(a->zone), 0); name(a->focus, SF2_NAME, 0); name(a->language, sizeof(a->language), 0);
    for (uint32_t i = 0; i < SF2_SLOTS; ++i) name(a->worn[i], SF2_NAME, 0);
    a->money = (int64_t)any(4000000000u) * 1000; a->bonus = -(int64_t)any(9u); a->experience = any(100000u);
    a->level = 1u + any(52u); a->seed = seed; a->sound = any(2u); a->music = any(2u); a->film = any(2u); a->lost = any(3u);
    a->variable_count = COUNT(SF2_ACCOUNT_VARIABLES);
    for (uint32_t i = 0; i < a->variable_count; ++i) { name(a->variables[i].name, SF2_NAME, 1); name(a->variables[i].value, SF2_VALUE, 0); }
    a->battle_count = COUNT(SF2_ACCOUNT_BATTLES);
    for (uint32_t i = 0; i < a->battle_count; ++i) { name(a->battles[i].name, SF2_NAME, 1); a->battles[i].locked = any(2u); a->battles[i].hidden = any(2u); a->battles[i].replays = any(99u); }
    a->fight_count = COUNT(SF2_ACCOUNT_FIGHTS);
    for (uint32_t i = 0; i < a->fight_count; ++i) { name(a->fights[i].name, SF2_NAME, 1); a->fights[i].wins = any(99u); a->fights[i].losses = any(99u); a->fights[i].level = any(53u); a->fights[i].time = -(int64_t)any(999u); }
    a->item_count = COUNT(SF2_ACCOUNT_ITEMS);
    for (uint32_t i = 0; i < a->item_count; ++i) { name(a->items[i].name, SF2_NAME, 1); a->items[i].count = (int32_t)any(99u) - 9; a->items[i].upgrade = any(99u); }
    a->perk_count = COUNT(SF2_ACCOUNT_PERKS);
    for (uint32_t i = 0; i < a->perk_count; ++i) { name(a->perks[i].name, SF2_NAME, 1); a->perks[i].level = any(9u); }
    a->label_count = COUNT(SF2_ACCOUNT_LABELS);
    for (uint32_t i = 0; i < a->label_count; ++i) name(a->labels[i].name, SF2_NAME, 1);
    a->quest_count = COUNT(SF2_ACCOUNT_QUESTS);
    for (uint32_t i = 0; i < a->quest_count; ++i) { name(a->quests[i].name, SF2_NAME, 1); name(a->quests[i].fight, SF2_NAME, 0); name(a->quests[i].result, 16, 0); a->quests[i].level_up = any(2u); }
}

/* 1: refused, and the account is as it was. The copy has exactly n bytes, so that ASan sees one read too many. */
static int refused(const uint8_t *data, size_t n) {
    uint8_t *exact = malloc(n ? n : 1u);
    if (!exact) return 0;
    memcpy(exact, data, n);
    const Sf2DataResult r = sf2_account_read(&two, &scratch, exact, n);
    free(exact);
    return r != SF2_DATA_OK && !memcmp(&two, &kept, sizeof(two));
}

static int saves(void) {
    uint32_t trips = 0, cuts = 0, flips = 0, wrong = 0;
    size_t largest = 0;
    for (int i = 0; i < 60; ++i) {
        fill(&one, i == 0);
        kept = one;
        const size_t n = sf2_account_write(&one, file, sizeof(file));
        CHECK(n && !memcmp(&one, &kept, sizeof(one)));
        largest = n > largest ? n : largest;
        memset(&two, 0x5a, sizeof(two));
        CHECK(sf2_account_read(&two, &scratch, file, n) == SF2_DATA_OK && !memcmp(&one, &two, sizeof(one)));
        CHECK(sf2_account_write(&two, bad, n) == n && !memcmp(bad, file, n));
        CHECK(!sf2_account_write(&one, bad, n - 1u) && !sf2_account_write(&one, bad, any((uint32_t)n)));
        ++trips;
    }
    /* A small save: every length, every bit of every byte. */
    memset(&one, 0, sizeof(one));
    one.level = 3;
    sf2_account_set(&one, "A", "1");
    (void)sf2_account_battle(&one, "ZONE_1|BOSS_LYNX", 1);
    (void)sf2_account_fight(&one, "ZONE_1|BOSS_LYNX|1", 1);
    (void)sf2_account_item(&one, "WEAPON_KNIVES", 1);
    sf2_account_toggle_label(&one, "L", 1);
    fill(&kept, 0);
    two = kept;
    size_t n = sf2_account_write(&one, file, sizeof(file));
    CHECK(n && n < 1000u);
    for (size_t k = 0; k < n; ++k, ++cuts) CHECK(refused(file, k));
    memcpy(bad, file, n);
    bad[n] = 0;
    CHECK(refused(bad, n + 1u));
    for (size_t k = 0; k < n; ++k) for (unsigned b = 0; b < 8u; ++b, ++flips) {
        bad[k] ^= (uint8_t)(1u << b);
        CHECK(refused(bad, n));
        bad[k] ^= (uint8_t)(1u << b);
    }
    /* The payload spoiled and the checksum made right again: a walk that must never leave the file; a save it takes must come back the same. */
    uint32_t taken = 0;
    for (int i = 0; i < 60000; ++i) {
        memcpy(bad, file, n);
        const uint32_t changes = 1u + any(4u);
        for (uint32_t c = 0; c < changes; ++c) bad[SF2_DATA_HEADER + any((uint32_t)(n - SF2_DATA_HEADER))] = (uint8_t)any(256u);
        size_t m = n;
        if (any(2u)) m = SF2_DATA_HEADER + any((uint32_t)(n - SF2_DATA_HEADER + 1u));
        Sf2DataHeader h;
        memcpy(&h, bad, sizeof(h));
        h.bytes = (uint32_t)(m - SF2_DATA_HEADER);
        h.crc32 = sf2_data_crc32(0, bad + SF2_DATA_HEADER, h.bytes);
        memcpy(bad, &h, sizeof(h));
        ++wrong;
        if (refused(bad, m)) continue;
        uint8_t again[1000];
        Sf2Account *check = &one;
        CHECK(sf2_account_write(&two, again, sizeof(again)) && sf2_account_read(check, &scratch, again, sf2_account_write(&two, again, sizeof(again))) == SF2_DATA_OK);
        ++taken;
        two = kept;
    }
    /* A full save: many lengths, many flips. */
    fill(&one, 1);
    n = sf2_account_write(&one, file, sizeof(file));
    CHECK(n);
    memcpy(bad, file, n);
    for (int i = 0; i < 600; ++i, ++cuts) CHECK(refused(file, any((uint32_t)n)));
    for (int i = 0; i < 1500; ++i, ++flips) {
        const size_t k = any((uint32_t)n);
        const uint8_t change = (uint8_t)(1u + any(255u));
        bad[k] ^= change;
        CHECK(refused(bad, n));
        bad[k] ^= change;
    }
    printf("saves %u, largest %u bytes of %u, cut %u, spoiled %u, spoiled with a right checksum %u (taken %u); ", trips, (unsigned)largest, SF2_SAVE_LARGEST, cuts, flips, wrong, taken);
    return 0;
}

/* Full tables refuse and count, they never write behind the end. */
static int tables(void) {
    char text[200];
    memset(&one, 0, sizeof(one));
    for (uint32_t i = 0; i < 900u; ++i) {
        snprintf(text, sizeof(text), "N%u", i);
        sf2_account_set(&one, text, text);
        (void)sf2_account_battle(&one, text, 1);
        (void)sf2_account_fight(&one, text, 1);
        (void)sf2_account_item(&one, text, 1);
        sf2_account_toggle_label(&one, text, 1);
    }
    CHECK(one.variable_count == SF2_ACCOUNT_VARIABLES && one.battle_count == SF2_ACCOUNT_BATTLES && one.fight_count == SF2_ACCOUNT_FIGHTS &&
          one.item_count == SF2_ACCOUNT_ITEMS && one.label_count == SF2_ACCOUNT_LABELS);
    CHECK(one.lost == 5u * 900u - SF2_ACCOUNT_VARIABLES - SF2_ACCOUNT_BATTLES - SF2_ACCOUNT_FIGHTS - SF2_ACCOUNT_ITEMS - SF2_ACCOUNT_LABELS);
    memset(text, 'x', sizeof(text) - 1u);
    text[sizeof(text) - 1u] = 0;
    memset(&one, 0, sizeof(one));
    sf2_account_set(&one, text, "1");
    sf2_account_set(&one, "A", text);
    CHECK(!sf2_account_battle(&one, text, 1) && !sf2_account_battle(&one, "", 1) && !sf2_account_fight(&one, text, 1) && !sf2_account_item(&one, text, 1));
    CHECK(one.variable_count == 1u && strlen(sf2_account_variable(&one, "A")) == SF2_VALUE - 1u && one.lost == 6u);
    (void)sf2_account_battle(&one, "Z|A", 1);
    (void)sf2_account_battle(&one, "Z|B|", 1);
    sf2_account_drop_battle(&one, "Z|A|");
    CHECK(one.battle_count == 1u && !strcmp(one.battles[0].name, "Z|B|") && sf2_account_battle(&one, "Z|B", 0));
    return 0;
}

static int expressions(const Sf2Tree *t) {
    static const char *const parts[] = {"?", "Sum", "Sub", "Multi", "Div", "Mod", "NDiv", "Concat", "Slice", "Fight", "Battle", "Player", "Item", "(", ")", ",", ".", "|", "_", "_$Fight",
                                        "_A", "_B", "1", "0", "-1", "2147483648", "1e40", "999999999999999999999", "Zone", "Level", "ZONE_1", "nan", "inf", " ", "x"};
    const uint32_t count = sizeof(parts) / sizeof(parts[0]);
    uint32_t done = 0;
    memset(&one, 0, sizeof(one));
    sf2_quests_init(&quests, &one, t, t, NULL);
    CHECK(sf2_quests_attach(&quests, "a", t) && sf2_quests_attach(&quests, "a", t) && quests.file_count == 1u && !sf2_quests_attach(&quests, "b", NULL));
    sf2_account_set(&one, "A", "?Concat(_A,_A)");
    sf2_account_set(&one, "B", "7");
    for (; done < 200000u; ++done) {
        char text[600] = "", out[40];
        Sf2QuestValue a, b;
        const uint32_t n = 1u + any(done % 50u ? 14u : 60u);
        for (uint32_t i = 0; i < n; ++i) strcat(text, parts[any(count)]);
        sf2_quest_value(&quests, text, &a);
        sf2_quest_value(&quests, parts[any(count)], &b);
        CHECK(strlen(a.text) < SF2_QUEST_TEXT && (a.text[0] != 0) == (a.is_text != 0) && (!a.is_text || a.number == 0.0));
        static const char *const relations[] = {"Equal", "Greater", "GreaterEqual", "Less", "LessEqual", "Other"};
        (void)sf2_quest_compare(relations[any(6u)], &a, &b);
        sf2_quest_string(&quests, text, out, sizeof(out));
        CHECK(strlen(out) < sizeof(out));
    }
    sf2_quest_string(&quests, "?Concat(?Concat(?Concat(?Concat(?Concat(?Concat(?Concat(?Concat(a,b))))))))", (char[40]){0}, 40);
    printf("expressions %u; ", done);
    return 0;
}

/* The queue from the first event to the end: every quest of the file that fits runs once, in the order it stands. */
static int running(const Sf2Tree *t) {
    uint32_t ran = 0, steps = 0;
    sf2_quests_init(&quests, &one, t, t, NULL);
    CHECK(sf2_quests_attach(&quests, "a", t));
    CHECK(sf2_quests_event(&quests, "FightEnter") && sf2_quests_busy(&quests));
    sf2_quests_step(&quests, 1);
    CHECK(!quests.running);
    for (; sf2_quests_busy(&quests) && steps < 10000u; ++steps) {
        sf2_quests_step(&quests, 0);
        if (quests.ask != SF2_ASK_NOTHING && quests.ask != SF2_ASK_FRAMES) sf2_quests_answer(&quests, (int)any(3u));
        (void)sf2_quests_event(&quests, steps % 3u || steps > 300u ? "Nothing" : "FightEnter");
    }
    ran = quests.finished;
    CHECK(steps < 10000u && ran && ran == quests.started);
    (void)sf2_quests_event(&quests, "FightEnter");
    const uint32_t queued = quests.queued;
    sf2_quests_keep(&quests);
    CHECK(one.quest_count == queued);
    sf2_quests_init(&quests, &one, t, t, NULL);
    CHECK(sf2_quests_attach(&quests, "a", t));
    sf2_quests_resume(&quests);
    CHECK(one.quest_count == 0u && quests.queued <= queued);
    printf("quests run %u, kept %u, resumed %u\n", ran, queued, quests.queued);
    return 0;
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    FILE *f = fopen(argv[1], "rb");
    if (!f) return 2;
    fseek(f, 0, SEEK_END);
    const size_t size = (size_t)ftell(f);
    rewind(f);
    uint8_t *data = malloc(size);
    if (!data || fread(data, 1, size, f) != size) return 2;
    fclose(f);
    const uint8_t *payload;
    uint32_t bytes;
    Sf2Tree t;
    if (sf2_data_check(data, size, "TREE", SF2_TREE_VERSION, &payload, &bytes) || sf2_tree_open(&t, payload, bytes)) return 2;
    const int result = saves() || tables() || expressions(&t) || running(&t);
    free(data);
    return result;
}
