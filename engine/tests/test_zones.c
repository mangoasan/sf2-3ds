/* test_zones FOLDER SEED LOSSES: the story from the last fight of act 1 to the map of zone 6 without pictures. A player who answers every
 * dialog and wins the fights in the order of the map, after LOSSES defeats in each; prints what is asked, for tools/verify-zones.py.
 * A fight is begun only when its battle is on the map and open. After every fight the save goes through its file; behind every boss the
 * program is started anew, once in the middle of the words after the fight. */
#include "sf2/quest.h"
#include "sf2/shop.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char *folder;
static int strange, closing = -1;       /* closing: so many questions until the console is switched off */

static const Sf2Tree *load(const char *name) {
    static struct { char name[32]; Sf2Tree *tree; } kept[24];
    uint32_t k = 0;
    while (k < 24u && kept[k].tree && strcmp(kept[k].name, name)) ++k;
    if (k == 24u) exit(2);
    if (kept[k].tree) return kept[k].tree;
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
    snprintf(kept[k].name, sizeof(kept[k].name), "%s", name);
    return kept[k].tree = t;
}
/* As App::attach of fighter/source/app.h. */
static const Sf2Tree *attach(void *c, const char *path) {
    (void)c;
    unsigned zone = 0;
    char part[16] = "", name[32];
    if (!strcmp(path, "assets/quest_extensions/intermission/story.xml")) return load("intermission_story");
    if (sscanf(path, "assets/quest_extensions/zone_%u/%15[a-z].xml", &zone, part) != 2) return NULL;
    snprintf(name, sizeof(name), "zone_%u_%s", zone, part);
    return load(name);
}
static double difficulty(void *c, const char *fight) { (void)c; (void)fight; return 1.0; }
static void unknown(void *c, const char *what, const char *name) { (void)c; printf("? %s %s\n", what, name); if (strcmp(what, "file")) ++strange; }
static void focus(void *c, const char *b, uint32_t frames) { (void)c; printf("  focus %s %u\n", b, frames); }

static const Sf2Tree *stages, *items, *progress;
static Sf2Account account, scratch;
static Sf2Quests q;
static char scene[16] = "Map";

static void stop(const char *what, const char *name, int code) { printf("! %s %s\n", what, name); exit(code); }

/* Until nothing waits any more. left: the player says no where he can. 0: the console was switched off. */
static int run(int left) {
    for (int i = 0; i < 4000; ++i) {
        sf2_quests_step(&q, 0);
        if (q.ask == SF2_ASK_NOTHING || q.ask == SF2_ASK_FRAMES) { if (!sf2_quests_busy(&q)) return 1; continue; }
        if (closing >= 0 && !closing--) return 0;
        const Sf2Tree *t = q.files[q.ask_file];
        int button = SF2_BUTTON_RIGHT, no = 0;
        if (q.ask == SF2_ASK_DIALOG) {
            char title[160], line[160];
            sf2_quest_string(&q, sf2_tree_attribute_or(t, q.ask_node, "Title", ""), title, sizeof(title));
            printf("  dialog %s:", title);
            for (uint32_t l = sf2_tree_child(t, q.ask_node, "Line"); l != SF2_TREE_NONE; l = sf2_tree_next(t, l, "Line")) {
                sf2_quest_string(&q, sf2_tree_attribute_or(t, l, "Text", ""), line, sizeof(line));
                /* blank{?Concat(...)}: the words inside, as App::phrase reads them */
                if (!strncmp(line, "blank{", 6u)) {
                    char inner[160];
                    snprintf(inner, sizeof(inner), "%.*s", (int)(strlen(line) - 7u), line + 6);
                    sf2_quest_string(&q, inner, line, sizeof(line));
                }
                printf(" %s", line);
            }
            printf("\n");
            for (uint32_t b = sf2_tree_child(t, q.ask_node, "Button"); b != SF2_TREE_NONE; b = sf2_tree_next(t, b, "Button")) {
                const char *type = sf2_tree_attribute_or(t, b, "Type", "");
                if (!strcmp(type, "Middle")) button = SF2_BUTTON_MIDDLE;       /* the stranger: fight, not shop */
                no |= !strcmp(type, "Left");
            }
            if (left && no) button = SF2_BUTTON_LEFT;
        } else if (q.ask == SF2_ASK_SCENE || q.ask == SF2_ASK_SHOP) {
            char to[16];
            snprintf(to, sizeof(to), "%.15s", q.ask == SF2_ASK_SHOP ? "Shop" : q.ask_text);
            printf("  scene %s%s%s %s\n", to, q.ask == SF2_ASK_SHOP ? " " : "", q.ask == SF2_ASK_SHOP ? q.ask_text : "", q.ask_more);
            if (q.ask == SF2_ASK_SHOP && *q.ask_more && sf2_item_row(items, q.ask_more) == SF2_TREE_NONE) stop("no such item", q.ask_more, 4);
            memcpy(scene, to, sizeof(scene));
        } else if (q.ask == SF2_ASK_BUTTON) {               /* the lesson of the eclipse: the player presses the button he is shown, as game.h does it */
            char name[SF2_NAME];
            snprintf(name, sizeof(name), "%s", q.ask_text);
            sf2_quests_answer(&q, 0);
            (void)sf2_quests_map_button(&q, name);
            printf("  button %s\n", name);
            continue;
        } else if (q.ask == SF2_ASK_VIDEO) {
            printf("  film %s\n", q.ask_text);
        } else if (q.ask == SF2_ASK_CREDITS) {
            printf("  credits\n");
        } else {
            printf("  act %s\n", sf2_tree_attribute_or(t, q.ask_node, "Text", ""));
        }
        sf2_quests_answer(&q, button);
    }
    stop("the quests never end", q.fight, 4);
    return 0;
}

static void sent(void);

/* The player goes to another scene as the buttons of the menu do it. */
static void go(const char *to) {
    if (!strcmp(scene, to)) return;
    if (sf2_quests_change(&q, scene, to)) snprintf(scene, sizeof(scene), "%s", to);
    (void)run(0);
    sent();
    /* The shop shows the things of an act that is open at the first visit: no label is still to come, and that of the zone of the map is there. */
    if (!strcmp(to, "Shop")) {
        const uint32_t there = account.label_count;
        sf2_quests_packs(&q);
        if (account.label_count != there) stop("the shop had to wait for the things of", account.labels[account.label_count - 1u].name, 9);
        if (strcmp(account.zone, "ZONE_1") && sf2_account_unit(&account) == 1 && !sf2_account_label(&account, account.zone)) stop("no things in the shop of", account.zone, 9);
    }
}

static void through_file(void) {
    static uint8_t data[SF2_SAVE_LARGEST], again[SF2_SAVE_LARGEST];
    sf2_quests_keep(&q);
    const size_t n = sf2_account_write(&account, data, sizeof(data));
    if (!n || sf2_account_read(&account, &scratch, data, n) || sf2_account_write(&account, again, sizeof(again)) != n || memcmp(data, again, n)) stop("save", "", 5);
}

/* App::begin and the first events, on the account there is. */
static void start(void) {
    const Sf2QuestHost host = {NULL, attach, difficulty, NULL, focus, NULL, NULL, unknown, NULL, NULL, NULL, NULL};
    sf2_quests_init(&q, &account, stages, items, &host);
    sf2_quests_attach(&q, "quests", load("quests"));
    snprintf(scene, sizeof(scene), "Map");
    sf2_quests_event(&q, "ApplicationStart");
    (void)run(0);
    sf2_quests_event(&q, "SessionStart");
    (void)run(0);
}
static void again(void) {
    through_file();
    printf("START with %u files before, %u quests in the save\n", q.file_count, account.quest_count);
    start();
    account.quest_count = 0;
}

static int64_t now = 1000000;

static void end_fight(const char *name, int win) {
    uint32_t battle;
    const uint32_t f = sf2_stage_fight(stages, name, &battle);
    if (f == SF2_TREE_NONE) stop("no fight", name, 6);
    Sf2AccountFight *row = sf2_account_fight(&account, name, 1);
    if (!row) stop("the save is full", name, 6);
    uint32_t up = 0;
    if (win) {
        ++row->wins;
        row->time = now;
        const uint32_t rewards = sf2_tree_child(stages, f, "Rewards");
        uint32_t r = sf2_tree_child(stages, rewards, "Reward");
        for (uint32_t n; (n = sf2_tree_next(stages, r, "Reward")) != SF2_TREE_NONE;) r = n;
        account.money += sf2_tree_long(stages, r, "Money", 0);
        (void)sf2_stage_give_items(stages, items, &account, f, 1000u);
        up = sf2_account_experience(&account, progress, sf2_tree_integer(stages, r, "Exp", 0));
    } else ++row->losses;
    row->level = account.level;
    printf("%s %s level %u money %lld\n", win ? "WIN" : "LOSS", name, account.level, (long long)account.money);
    sf2_quests_fight_end(&q, name, win ? "Win" : "Loss", up);
    if (!run(0)) { closing = -1; printf("OFF in the middle of %s\n", sf2_tree_attribute_or(q.files[q.queue[0].file], q.queue[0].node, "Name", "")); again(); }
    through_file();
    account.quest_count = 0;
}

/* What the player wears has this level: an upgrade of each thing. */
static void dress(uint32_t level) {
    static const struct { uint32_t slot; const char *name; } worn[5] = {{SF2_SLOT_WEAPON, "WEAPON_KNIVES"}, {SF2_SLOT_ARMOR, "ARMOR_OLD_LEATHER"},
        {SF2_SLOT_HELM, "HELM_KENDO_MASK"}, {SF2_SLOT_RANGED, "RANGED_THROWING_DAGGERS"}, {SF2_SLOT_MAGIC, "MAGIC_FIRE_BALL"}};
    for (uint32_t i = 0; i < 5u; ++i) {
        if (sf2_item_row(items, worn[i].name) == SF2_TREE_NONE) stop("no such item", worn[i].name, 4);
        Sf2AccountItem *row = sf2_account_item(&account, worn[i].name, 1);
        row->count = 1;
        row->upgrade = level * 100u;
        snprintf(account.worn[worn[i].slot], SF2_NAME, "%s", worn[i].name);
    }
}

/* The level the rules of a fight ask for, 0: none. */
static uint32_t asked(uint32_t f) {
    const uint32_t rules = sf2_tree_child(stages, f, "Rules");
    int32_t most = 0;
    for (uint32_t r = rules == SF2_TREE_NONE ? rules : sf2_tree_child(stages, rules, "RequireItem"); r != SF2_TREE_NONE; r = sf2_tree_next(stages, r, "RequireItem"))
        if (sf2_tree_integer(stages, r, "MinLevel", 0) > most) most = sf2_tree_integer(stages, r, "MinLevel", 0);
    return (uint32_t)most;
}

static uint32_t fought, denied, strangers;

/* A quest sent the player into another fight. */
static void sent(void) {
    while (q.pending_fight[0]) {
        char one[SF2_NAME];
        snprintf(one, sizeof(one), "%s", q.pending_fight);
        q.pending_fight[0] = 0;
        strangers += strstr(one, "|Stranger") != NULL;
        ++fought;
        end_fight(one, 1);
    }
}

/* SF2_ZONES_SAVES=FOLDER: the save in front of every fight of a boss of act 7, for tools/make-test-saves.py: NAME-FIGHT-LEVEL.sf2. */
static void keep(const char *name) {
    const char *const into = getenv("SF2_ZONES_SAVES");
    if (!into || ((strncmp(name, "ZONE_7|", 7) || !strstr(name, "BOSS_")) && strncmp(name, "ZONE_6|BOSS_SAMURAI_INTERMISSION|", 33))) return;     /* and the one that opens the act */
    static uint8_t data[SF2_SAVE_LARGEST];
    char path[512];
    snprintf(path, sizeof(path), "%s/%s-%u.sf2", into, name + 7, account.level);
    for (char *c = strrchr(path, '/'); *c; ++c) if (*c == '|') *c = '-';
    const size_t n = sf2_account_write(&account, data, sizeof(data));
    FILE *f = fopen(path, "wb");
    if (!n || !f || fwrite(data, 1, n, f) != n || fclose(f)) stop("cannot keep", path, 5);
}

static void fight(const char *name, int losses) {
    go("Map");
    char battle[SF2_NAME];
    snprintf(battle, sizeof(battle), "%s", name);
    char *last = strrchr(battle, '|');
    if (!last) stop("name", name, 6);
    last[1] = 0;
    const Sf2AccountBattle *point = sf2_account_battle(&account, battle, 0);
    if (!point || point->locked || point->hidden) stop(!point ? "not on the map:" : "locked:", name, 7);
    uint32_t b;
    const uint32_t f = sf2_stage_fight(stages, name, &b);
    if (f == SF2_TREE_NONE || sf2_stage_next(stages, &account, b, battle) != f) stop("the map offers another fight than", name, 7);
    if (sf2_stage_wait(stages, &account, f, name, now)) stop("the map lets wait for", name, 7);
    const uint32_t need = asked(f);
    if (need) {                                         /* too weak: a word about it, and no fight */
        dress(1u);
        (void)sf2_quests_enter(&q, name);
        (void)run(1);
        if (q.pending_fight[0]) stop("began without the things it asks for:", name, 7);
        ++denied;
        go("Map");
    }
    dress(need > account.level ? need : account.level);
    if (!losses) keep(name);
    int quest_lost = 0;
    for (int i = 0; i <= losses; ++i) {
        q.pending_fight[0] = 0;
        sf2_quests_enter(&q, name);
        (void)run(0);
        if (!q.pending_fight[0]) stop("did not start:", name, 7);
        char one[SF2_NAME];
        snprintf(one, sizeof(one), "%s", q.pending_fight);
        if (strcmp(one, name) && (strstr(one, "|QuestBattle|") || strstr(one, "|C3_FightWithMay"))) {       /* the story puts a fight before this one (guard 5 of zone 6, May before the Titan); lost, it comes again */
            q.pending_fight[0] = 0;
            ++fought;
            end_fight(one, quest_lost++ >= losses);
            --i;
            continue;
        }
        if (strcmp(one, name)) stop("another fight starts than", name, 7);
        q.pending_fight[0] = 0;
        end_fight(one, i == losses);
        ++fought;
        sent();
    }
}

/* H the next fight of the boss, t of the Tournament, c of the Challenge, S, D. The order of tools/check-game-act2.py: what the map has open. */
static const char kOrder[] = "HttttttHccccccSDttttttHccccccttttttHccccccHttttttccccccH";

static void zone(unsigned number, const char *boss, int losses) {
    char name[SF2_NAME], battle[SF2_NAME];
    printf("ZONE %u\n", number);
    if (strcmp(account.zone + 5, (char[2]){(char)('0' + number), 0})) stop("another zone:", account.zone, 8);
    unsigned bosses = 0;
    for (const char *o = kOrder; *o; ++o) {
        const char *which = *o == 'H' ? boss : *o == 't' ? "Tournament" : *o == 'c' ? "Challenge" : *o == 'S' ? "Survival" : "Duel";
        snprintf(battle, sizeof(battle), "ZONE_%u|%s|", number, which);
        const uint32_t b = sf2_stage_battle(stages, battle), next = b == SF2_TREE_NONE ? b : sf2_stage_next(stages, &account, b, battle);
        if (next == SF2_TREE_NONE) stop("nothing left in", battle, 8);
        snprintf(name, sizeof(name), "%s%s", battle, sf2_tree_attribute_or(stages, next, "Name", ""));
        if (*o == 'H' && ++bosses == 6u) closing = 2;   /* off at the third question after the last fight of the zone, or before it */
        fight(name, losses);
        closing = -1;
        if (*o == 'D') {                                /* four hours for the next one; as often as one likes */
            if (!sf2_stage_wait(stages, &account, next, name, now + 60)) stop("no time between two duels:", name, 8);
            now += 14400;
            fight(name, 0);
        }
        if (*o == 'H') { go("Shop"); go("Profile"); go("Map"); again(); }
    }
    for (unsigned k = 0; k < 4u; ++k) {                 /* Survival and Duel never end */
        snprintf(battle, sizeof(battle), "ZONE_%u|%s|", number, k ? k == 1u ? "Tournament" : k == 2u ? "Challenge" : "Duel" : boss);
        const uint32_t left = sf2_stage_next(stages, &account, sf2_stage_battle(stages, battle), battle);
        if ((left == SF2_TREE_NONE) != (k < 3u)) stop("completed or not:", battle, 8);
    }
}

/* The interlude: in every zone what its boss of the first time has left, then the boss with his guards in one fight. */
static void interlude(int losses) {
    static const char *const bosses[6] = {"BOSS_LYNX", "BOSS_HERMIT", "BOSS_BUTCHER", "BOSS_WASP", "BOSS_HUNTRESS", "BOSS_SAMURAI"};
    printf("ZONE 7\n");
    if (sf2_account_unit(&account) != 100000) stop("the old coins in", "the interlude", 8);
    for (unsigned number = 1u; number <= 6u; ++number) {
        char battle[SF2_NAME], name[SF2_NAME];
        for (const char *o = number > 1u ? "ttttttttccccccccSDH" : "ttttttttSDH"; *o; ++o) {
            snprintf(battle, sizeof(battle), "ZONE_%u|%s_INTERMISSION|", number, *o == 'H' ? bosses[number - 1u] : *o == 't' ? "Tournament" : *o == 'c' ? "Challenge" : *o == 'S' ? "Survival" : "Duel");
            const uint32_t b = sf2_stage_battle(stages, battle), next = b == SF2_TREE_NONE ? b : sf2_stage_next(stages, &account, b, battle);
            if (next == SF2_TREE_NONE) stop("nothing left in", battle, 8);
            snprintf(name, sizeof(name), "%s%s", battle, sf2_tree_attribute_or(stages, next, "Name", ""));
            if (*o == 'H' && number == 6u && losses == 1) closing = 2;       /* these words are lost then: ZONE_7_unlock_exception opens the act */
            fight(name, losses);
            closing = -1;
            if (*o == 'D') { now += 14400; fight(name, 0); }
            if (*o == 'H') { go("Shop"); go("Profile"); go("Map"); again(); }
        }
    }
}

/* Act 7: the map offers what the story has opened, and the player takes the first of this list that is there with a fight left. A duel
 * and a Survival once. The fights a quest puts before another one (May before the last fight of the Titan) come from the quest itself. */
static void titan(int losses) {
    static const char *const order[] = {"MINIBOSS_CYPHER", "MINIBOSS_HYPERION", "MINIBOSS_ANCIENT", "MINIBOSS_SHROUD2", "CLIFFHANGER_STONE_FOREST", "Survival", "Survival2", "Duel", "Tournament2", "Challenge",
        "Tournament", "Challenge1_1", "C3_Survival", "C3_Duel", "C3_Tournament", "C3_Challenge", "C3_BOSS_TITAN"};
    enum { ORDER = sizeof(order) / sizeof(order[0]) };
    uint32_t once = 0;
    printf("ZONE 8\n");
    for (int left = 1; left;) {
        left = 0;
        go("Map");
        for (uint32_t k = 0; k < ORDER && !left; ++k) {
            char battle[SF2_NAME], name[SF2_NAME];
            snprintf(battle, sizeof(battle), "ZONE_7|%s|", order[k]);
            const Sf2AccountBattle *point = sf2_account_battle(&account, battle, 0);
            const uint32_t b = sf2_stage_battle(stages, battle);
            if (b == SF2_TREE_NONE) stop("no battle", battle, 8);
            const int endless = strstr(order[k], "Survival") || strstr(order[k], "Duel");
            if (!point || point->locked || point->hidden || (endless && once & 1u << k)) continue;
            const uint32_t next = sf2_stage_next(stages, &account, b, battle);
            if (next == SF2_TREE_NONE) continue;
            snprintf(name, sizeof(name), "%s%s", battle, sf2_tree_attribute_or(stages, next, "Name", ""));
            if (sf2_stage_wait(stages, &account, next, name, now)) now += 14400;
            once |= 1u << k;
            const int boss = strstr(order[k], "BOSS") != NULL;
            if (!strcmp(order[k], "CLIFFHANGER_STONE_FOREST")) {        /* the trap of Shroud: words instead of a fight, and chapter 2 */
                (void)sf2_quests_enter(&q, name);
                (void)run(0);
                if (q.pending_fight[0]) stop("a fight in the trap:", name, 7);
                printf("TRAP\n");
                again();
            } else fight(name, losses);
            if (boss) { go("Shop"); go("Profile"); go("Map"); again(); }
            left = 1;
        }
    }
}

int main(int argc, char **argv) {
    if (argc != 4 && argc != 5) return 2;                   /* 6 behind them: zone 6 and the last battle too; 7: and the interlude; 8: and act 7 */
    folder = argv[1];
    const int losses = atoi(argv[3]);
    stages = load("stages"); items = load("items"); progress = load("progress");
    const Sf2Tree *user = load("user");
    if (!stages || !items || !progress || !user || !sf2_account_new(&account, user, (uint32_t)atoi(argv[2]))) return 3;
    start();
    snprintf(account.tutorial, sizeof(account.tutorial), "END");
    /* Act 1 as a save of its end: every fight won but the last one, whose victory leads into zone 2 (tools/verify-story.py plays it). */
    char name[SF2_NAME];
    dress(1u);
    fight("ZONE_1|BOSS_LYNX|1", 0);
    for (int i = 2; i <= 5; ++i) { snprintf(name, sizeof(name), "ZONE_1|BOSS_LYNX|%d", i); fight(name, 0); }
    for (int i = 1; i <= 24; ++i) { snprintf(name, sizeof(name), "ZONE_1|Tournament|%d", i); fight(name, 0); }
    fight("ZONE_1|Survival|1", 0);
    fight("ZONE_1|Duel|1", 0);
    fight("ZONE_1|BOSS_LYNX|6", losses);
    zone(2, "BOSS_HERMIT", losses);
    zone(3, "BOSS_BUTCHER", losses);
    zone(4, "BOSS_WASP", losses);
    zone(5, "BOSS_HUNTRESS", losses);
    if (argc == 5) {
        zone(6, "BOSS_SAMURAI", losses);
        printf("FINAL\n");
        fight("ZONE_6|FINAL_BATTLE|1", losses);
        go("Shop"); go("Map");
        snprintf(account.focus, sizeof(account.focus), "ZONE_6|FINAL_BATTLE|");
        (void)sf2_quests_event(&q, "VideoButtonPress");
        (void)run(0);
        again();
        if (atoi(argv[4]) > 6) interlude(losses);
        if (atoi(argv[4]) > 7) titan(losses);
    }
    printf("END zone %s focus %s level %u lost %u variables %u of %d fights %u of %d battles %u of %d items %u files %u of %d refused %u strange %d\n", account.zone, account.focus, account.level,
           account.lost, account.variable_count, SF2_ACCOUNT_VARIABLES, account.fight_count, SF2_ACCOUNT_FIGHTS, account.battle_count, SF2_ACCOUNT_BATTLES, account.item_count, q.file_count,
           SF2_QUEST_FILES, q.refused, strange);
    printf("fought %u strangers %u denied %u\n", fought, strangers, denied);
    for (uint32_t i = 0; i < account.battle_count; ++i) printf("battle %s locked %u hidden %u\n", account.battles[i].name, account.battles[i].locked, account.battles[i].hidden);
    for (uint32_t i = 0; i < account.label_count; ++i) printf("label %s\n", account.labels[i].name);
    for (uint32_t i = 0; i < account.item_count; ++i) if (strstr(account.items[i].name, "seal")) printf("seal %s %d\n", account.items[i].name, account.items[i].count);
    return account.lost || q.refused ? 9 : 0;
}
