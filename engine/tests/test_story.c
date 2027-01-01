/* test_story FOLDER SEED LOSSES: act 1 without pictures. A player who answers every dialog and wins the fights in the order of the
 * map, after LOSSES defeats in each; prints what is asked, for tools/verify-story.py. The save goes through its file after every fight. */
#include "sf2/quest.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char *folder;
static int strange;

static const Sf2Tree *load(const char *name) {
    char path[512];
    snprintf(path, sizeof(path), "%s/%s.sf2", folder, name);
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    const size_t n = (size_t)ftell(f);
    rewind(f);
    uint8_t *d = malloc(n);
    Sf2Tree *t = malloc(sizeof(*t));
    const uint8_t *p;
    uint32_t bytes;
    if (!d || !t || fread(d, 1, n, f) != n || sf2_data_check(d, n, "TREE", SF2_TREE_VERSION, &p, &bytes) || sf2_tree_open(t, p, bytes)) exit(2);
    fclose(f);
    return t;
}
static const Sf2Tree *attach(void *c, const char *path) {
    (void)c;
    static const char *const known[][2] = {{"assets/quest_extensions/zone_1/core.xml", "zone_1_core"}, {"assets/quest_extensions/zone_1/story.xml", "zone_1_story"},
                                           {"assets/quest_extensions/zone_2/core.xml", "zone_2_core"}, {"assets/quest_extensions/zone_2/story.xml", "zone_2_story"}};
    for (size_t i = 0; i < 4; ++i) if (!strcmp(path, known[i][0])) return load(known[i][1]);
    return NULL;
}
static double difficulty(void *c, const char *fight) { (void)c; (void)fight; return 1.0; }
static void unknown(void *c, const char *what, const char *name) { (void)c; printf("? %s %s\n", what, name); if (strcmp(what, "file")) ++strange; }
static void focus(void *c, const char *b, uint32_t frames) { (void)c; printf("  focus %s %u\n", b, frames); }

static const Sf2Tree *stages, *items, *progress;
static Sf2Account account, scratch;
static Sf2Quests q;

static void run(void) {
    for (int i = 0; i < 2000; ++i) {
        sf2_quests_step(&q, 0);
        if (q.ask == SF2_ASK_NOTHING || q.ask == SF2_ASK_FRAMES) { if (!sf2_quests_busy(&q)) return; continue; }
        const Sf2Tree *t = q.files[q.ask_file];
        int button = SF2_BUTTON_RIGHT;
        if (q.ask == SF2_ASK_DIALOG) {
            char title[160];
            sf2_quest_string(&q, sf2_tree_attribute_or(t, q.ask_node, "Title", ""), title, sizeof(title));
            printf("  dialog %s:", title);
            for (uint32_t l = sf2_tree_child(t, q.ask_node, "Line"); l != SF2_TREE_NONE; l = sf2_tree_next(t, l, "Line")) printf(" %s", sf2_tree_attribute_or(t, l, "Text", ""));
            printf("\n");
            /* the stranger: fight, not shop */
            for (uint32_t b = sf2_tree_child(t, q.ask_node, "Button"); b != SF2_TREE_NONE; b = sf2_tree_next(t, b, "Button"))
                if (!strcmp(sf2_tree_attribute_or(t, b, "Type", ""), "Middle")) button = SF2_BUTTON_MIDDLE;
        } else printf("  ask %d %s %s\n", (int)q.ask, q.ask_text, q.ask_more);
        sf2_quests_answer(&q, button);
    }
    printf("! the quests never end\n");
    exit(4);
}

static void through_file(void) {
    static uint8_t data[SF2_SAVE_LARGEST], again[SF2_SAVE_LARGEST];
    sf2_quests_keep(&q);
    const size_t n = sf2_account_write(&account, data, sizeof(data));
    if (!n || sf2_account_read(&account, &scratch, data, n) || sf2_account_write(&account, again, sizeof(again)) != n || memcmp(data, again, n)) { printf("! save\n"); exit(5); }
    account.quest_count = 0;
}

static void end_fight(const char *name, int win) {
    uint32_t battle;
    const uint32_t f = sf2_stage_fight(stages, name, &battle);
    if (f == SF2_TREE_NONE) { printf("! no fight %s\n", name); exit(6); }
    Sf2AccountFight *row = sf2_account_fight(&account, name, 1);
    uint32_t up = 0;
    if (win) {
        ++row->wins;
        const uint32_t rewards = sf2_tree_child(stages, f, "Rewards");
        uint32_t r = sf2_tree_child(stages, rewards, "Reward");
        for (uint32_t n; (n = sf2_tree_next(stages, r, "Reward")) != SF2_TREE_NONE;) r = n;
        account.money += sf2_tree_integer(stages, r, "Money", 0);
        up = sf2_account_experience(&account, progress, sf2_tree_integer(stages, r, "Exp", 0));
    } else ++row->losses;
    row->level = account.level;
    printf("%s %s level %u money %lld\n", win ? "WIN" : "LOSS", name, account.level, (long long)account.money);
    sf2_quests_fight_end(&q, name, win ? "Win" : "Loss", up);
    run();
    through_file();
}

static void fight(const char *name, int losses) {
    for (int i = 0; i <= losses; ++i) {
        q.pending_fight[0] = 0;
        sf2_quests_enter(&q, name);
        run();
        if (!q.pending_fight[0]) { printf("! %s did not start\n", name); exit(7); }
        char now[SF2_NAME];
        snprintf(now, sizeof(now), "%s", q.pending_fight);
        q.pending_fight[0] = 0;
        end_fight(now, i == losses);
        while (q.pending_fight[0]) {                    /* a quest sent the player into another fight */
            snprintf(now, sizeof(now), "%s", q.pending_fight);
            q.pending_fight[0] = 0;
            end_fight(now, 1);
        }
    }
}

int main(int argc, char **argv) {
    if (argc != 4) return 2;
    folder = argv[1];
    const int losses = atoi(argv[3]);
    stages = load("stages"); items = load("items"); progress = load("progress");
    const Sf2Tree *user = load("user");
    if (!sf2_account_new(&account, user, (uint32_t)atoi(argv[2]))) return 3;
    const Sf2QuestHost host = {NULL, attach, difficulty, NULL, focus, NULL, NULL, unknown, NULL, NULL, NULL, NULL};
    sf2_quests_init(&q, &account, stages, items, &host);
    sf2_quests_attach(&q, "quests", load("quests"));
    sf2_quests_event(&q, "ApplicationStart"); run();
    sf2_quests_event(&q, "SessionStart"); run();
    snprintf(account.tutorial, sizeof(account.tutorial), "END");
    Sf2AccountItem *knives = sf2_account_item(&account, "WEAPON_KNIVES", 1);
    knives->count = 1;
    fight("ZONE_1|BOSS_LYNX|1", losses);
    for (int boss = 2; boss <= 6; ++boss) {
        char name[SF2_NAME];
        for (int i = (boss - 2) * 5 + 1; i <= (boss - 1) * 5 && i <= 24; ++i) {
            snprintf(name, sizeof(name), "ZONE_1|Tournament|%d", i);
            fight(name, losses);
        }
        if (sf2_account_battle(&account, "ZONE_1|Survival", 0)) fight("ZONE_1|Survival|1", 0);
        snprintf(name, sizeof(name), "ZONE_1|BOSS_LYNX|%d", boss);
        fight(name, losses);
    }
    printf("END zone %s focus %s level %u lost %u variables %u fights %u refused %u strange %d\n", account.zone, account.focus, account.level, account.lost,
           account.variable_count, account.fight_count, q.refused, strange);
    for (uint32_t i = 0; i < account.battle_count; ++i) printf("battle %s locked %u hidden %u\n", account.battles[i].name, account.battles[i].locked, account.battles[i].hidden);
    const uint32_t lynx = sf2_stage_battle(stages, "ZONE_1|BOSS_LYNX|");
    if (sf2_stage_next(stages, &account, lynx, "ZONE_1|BOSS_LYNX|") != SF2_TREE_NONE) { printf("! Lynx is not completed\n"); return 8; }
    return 0;
}
