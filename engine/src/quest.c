#include "sf2/quest.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define NONE SF2_TREE_NONE

static void copy(char *out, size_t size, const char *text) {
    size_t n = strlen(text);
    if (n >= size) n = size - 1u;
    memmove(out, text, n);
    out[n] = 0;
}

static void unknown(Sf2Quests *q, const char *what, const char *name) { if (q->host.unknown) q->host.unknown(q->host.context, what, name); }

/* ---- stages.xml and list.xml */

static size_t part(const char *name, unsigned number, const char **at) {
    while (number--) {
        while (*name && *name != '|') ++name;
        if (*name) ++name;
    }
    *at = name;
    size_t n = 0;
    while (name[n] && name[n] != '|') ++n;
    return n;
}

static uint32_t named(const Sf2Tree *t, uint32_t parent, const char *tag, const char *name, size_t n) {
    for (uint32_t c = sf2_tree_child(t, parent, tag); c != NONE; c = sf2_tree_next(t, c, tag)) {
        const char *v = sf2_tree_attribute(t, c, "Name");
        if (v && strlen(v) == n && !memcmp(v, name, n)) return c;
    }
    return NONE;
}

uint32_t sf2_stage_battle(const Sf2Tree *t, const char *name) {
    const char *zone, *battle;
    const size_t z = part(name, 0, &zone), b = part(name, 1, &battle);
    const uint32_t zones = sf2_tree_child(t, 0, "Zones");
    if (zones == NONE || !z || !b) return NONE;
    const uint32_t at = named(t, zones, "Zone", zone, z);
    return at == NONE ? NONE : named(t, at, "Battle", battle, b);
}

uint32_t sf2_stage_fight(const Sf2Tree *t, const char *name, uint32_t *battle) {
    const uint32_t b = sf2_stage_battle(t, name);
    if (battle) *battle = b;
    const char *number;
    const size_t n = part(name, 2, &number);
    return b == NONE || !n ? NONE : named(t, b, "Fight", number, n);
}

/* ---- the run of the Ascension */
static void run_key(const char *name, char out[SF2_NAME])       /* PortFight_zone|battle of "zone|battle|number" and of "zone|battle|" */
{
    size_t n = 0u;
    for (unsigned bars = 0u; name[n] && n + 1u < SF2_NAME; ++n) if (name[n] == '|' && ++bars == 2u) break;
    snprintf(out, SF2_NAME, "PortFight_%.*s", (int)n, name);
}

uint32_t sf2_ascension_next(const Sf2Account *a, const char *name)
{
    char key[SF2_NAME];
    run_key(name, key);
    const char *v = sf2_account_variable(a, key);
    const long at = v ? strtol(v, NULL, 10) : 1;
    return at > 1 ? (uint32_t)at : 1u;
}

int sf2_ascension_end(const Sf2Tree *t, Sf2Account *a, const char *name, int won)
{
    char key[SF2_NAME], text[12];
    uint32_t node, count = 0u, at = 0u;
    const uint32_t fight = sf2_stage_fight(t, name, &node);
    if (fight == NONE || node == NONE || strcmp(sf2_tree_attribute_or(t, node, "Type", ""), "ASCENSION")) return 0;
    for (uint32_t f = sf2_tree_child(t, node, "Fight"); f != NONE; f = sf2_tree_next(t, f, "Fight")) {
        ++count;
        if (f == fight) at = count;
    }
    run_key(name, key);
    snprintf(text, sizeof(text), "%u", (unsigned)(won && at < count ? at + 1u : 1u));
    sf2_account_set(a, key, text);
    return !won;
}

uint32_t sf2_stage_next(const Sf2Tree *t, Sf2Account *a, uint32_t battle, const char *battle_name) {
    char name[SF2_NAME];
    const char *zone, *which;
    const size_t z = part(battle_name, 0, &zone), b = part(battle_name, 1, &which);
    if (!strcmp(sf2_tree_attribute_or(t, battle, "Type", ""), "ASCENSION")) {       /* its fights come in a run, however often they were won */
        uint32_t f = sf2_tree_child(t, battle, "Fight");
        for (uint32_t i = sf2_ascension_next(a, battle_name); f != NONE && i > 1u; --i) f = sf2_tree_next(t, f, "Fight");
        return f;
    }
    for (uint32_t f = sf2_tree_child(t, battle, "Fight"); f != NONE; f = sf2_tree_next(t, f, "Fight")) {
        const int n = snprintf(name, sizeof(name), "%.*s|%.*s|%s", (int)z, zone, (int)b, which, sf2_tree_attribute_or(t, f, "Name", ""));
        if (n < 0 || (size_t)n >= sizeof(name)) return NONE;
        const Sf2AccountFight *row = sf2_account_fight(a, name, 0);
        const int32_t most = sf2_tree_integer(t, f, "Replays", 0);
        /* A duel comes back after its ReplayInterval, however often it was won: sf2_stage_wait says when. */
        if (most <= 0 || !row || row->wins < (uint32_t)most || sf2_tree_long(t, f, "ReplayInterval", 0) > 0) return f;
    }
    return NONE;
}

/* The walk of sf2_fight_player_equip: every RandomRule draws one of its rules, in the order of the tree. */
static const char *described(const Sf2Tree *t, uint32_t rules, int one, uint32_t *random, uint32_t eclipse) {
    uint32_t count = 0, drawn = 0;
    const char *out = NULL;
    for (uint32_t r = sf2_tree_child(t, rules, NULL); r != NONE; r = sf2_tree_next(t, r, NULL)) ++count;
    if (!count) return NULL;
    if (one) {
        *random = *random * 1103515245u + 12345u;
        drawn = (*random >> 16) % count;
    }
    count = 0;
    for (uint32_t r = sf2_tree_child(t, rules, NULL); r != NONE; r = sf2_tree_next(t, r, NULL), ++count) {
        const char *tag = sf2_tree_tag(t, r), *more = NULL;
        if ((one && count != drawn) || !sf2_tree_rule_in_mode(t, r, eclipse)) continue;
        if (!strcmp(tag, "RandomRule")) more = described(t, r, 1, random, eclipse);
        else if (!strcmp(tag, "ComplexRule")) more = described(t, r, 0, random, eclipse);
        else if (!strcmp(tag, "Description")) more = sf2_tree_attribute(t, r, "Alias");
        if (more) out = more;
    }
    return out;
}

const char *sf2_stage_description(const Sf2Tree *t, uint32_t battle, uint32_t fight, uint32_t seed) {
    return sf2_stage_description_mode(t, battle, fight, seed, 0u);
}

const char *sf2_stage_description_mode(const Sf2Tree *t, uint32_t battle, uint32_t fight, uint32_t seed, uint32_t eclipse) {
    const uint32_t from[2] = {battle, fight};
    const char *out = NULL;
    for (unsigned i = 0; i < 2u; ++i) {
        const uint32_t rules = from[i] == NONE ? NONE : sf2_tree_child(t, from[i], "Rules");
        const char *own = rules == NONE ? NULL : described(t, rules, 0, &seed, eclipse);
        if (own) out = own;
    }
    return out ? out : fight == NONE ? "" : sf2_tree_attribute_or(t, fight, "Description", "");
}

int64_t sf2_stage_wait(const Sf2Tree *t, Sf2Account *a, uint32_t fight, const char *name, int64_t now) {
    const int64_t interval = sf2_tree_long(t, fight, "ReplayInterval", 0);
    const Sf2AccountFight *row = sf2_account_fight(a, name, 0);
    if (interval <= 0 || !row || !row->wins) return 0;
    const int64_t passed = now - row->time;
    return passed < 0 || passed >= interval ? 0 : interval - passed;       /* a clock that was set back does not lock the fight */
}

uint32_t sf2_item_row(const Sf2Tree *t, const char *name) {
    const uint32_t all = sf2_tree_child(t, 0, "Items");
    return all == NONE ? NONE : named(t, all, "Item", name, strlen(name));
}

/* The weapon of a boss: list.xml has no <Enchantments> for it, the <Item> of the reward has, with <Set Aspect="3639 / 100 * ?Player[].Level + 60">.
 * The whole number of it goes to the item (0x4a70c864); an enchantment it has already stays. */
static void enchanted(const Sf2Tree *t, uint32_t given, const Sf2Tree *items, uint32_t item, const Sf2Account *a, Sf2AccountItem *row) {
    const uint32_t list = sf2_tree_child(t, given, "Enchantments"), perk = list == NONE ? NONE : sf2_tree_child(t, list, "Perk");
    const uint32_t set = perk == NONE ? NONE : sf2_tree_child(t, perk, "Set");
    const char *name = perk == NONE ? "" : sf2_tree_attribute_or(t, perk, "Name", "");
    for (uint32_t p = perk; p != NONE; p = sf2_tree_next(t, p, "Perk")) {       /* that of a set has no <Set> and a place of its own */
        const char *set_name = sf2_tree_attribute_or(t, p, "Name", "");
        if (sf2_tree_child(t, p, "Set") == NONE && strlen(set_name) < sizeof(row->combo)) copy(row->combo, sizeof(row->combo), set_name);
    }
    int over = 0, under = 0, more = 0;
    if (row->perk[0] || set == NONE || strlen(name) >= sizeof(row->perk) || sf2_tree_child(items, item, "Enchantments") != NONE) return;
    if (sscanf(sf2_tree_attribute_or(t, set, "Aspect", ""), "%d / %d * ?Player[].Level + %d", &over, &under, &more) != 3 || !under) return;
    copy(row->perk, sizeof(row->perk), name);
    row->aspect = (int32_t)((float)over / (float)under * (float)a->level + (float)more);
}

int sf2_stage_give_thing(const Sf2Tree *t, uint32_t given, const Sf2Tree *items, Sf2Account *a) {
    const char *name = sf2_tree_attribute_or(t, given, "Name", "");
    const uint32_t node = sf2_item_row(items, name);
    Sf2AccountItem *row = node == NONE ? NULL : sf2_account_item(a, name, 1);
    if (!row) return 0;
    if (row->count < 1) row->count = 1;
    if (row->upgrade < a->level * 100u) row->upgrade = a->level * 100u;
    enchanted(t, given, items, node, a, row);
    return 1;
}

uint32_t sf2_stage_give_items(const Sf2Tree *t, const Sf2Tree *items, Sf2Account *a, uint32_t fight, uint32_t number) {
    return sf2_stage_give_items_mode(t, items, a, fight, number, 0);
}

uint32_t sf2_stage_give_items_mode(const Sf2Tree *t, const Sf2Tree *items, Sf2Account *a, uint32_t fight, uint32_t number, int eclipse) {
    const uint32_t all = sf2_tree_child(t, fight, "Rewards");
    uint32_t r = all == NONE ? NONE : sf2_tree_child(t, all, "Reward"), given = 0;
    if (r == NONE) return 0;
    for (uint32_t next; number && (next = sf2_tree_next(t, r, "Reward")) != NONE; --number) r = next;
    const uint32_t normal = sf2_tree_child(t, r, eclipse ? "EclipseModeReward" : "NormalModeReward");
    for (unsigned part = 0; part < 2u; ++part) {
        const uint32_t from = part ? normal : r;
        for (uint32_t i = from == NONE ? NONE : sf2_tree_child(t, from, "Item"); i != NONE; i = sf2_tree_next(t, i, "Item")) {
            const char *name = sf2_tree_attribute_or(t, i, "Name", "");
            const uint32_t node = sf2_item_row(items, name);
            if (node == NONE || !strcmp(sf2_tree_attribute_or(items, node, "Type", ""), "Seal")) continue;
            given += (uint32_t)sf2_stage_give_thing(t, i, items, a);
        }
    }
    return given;
}

/* ---- values */

static void number(Sf2QuestValue *v, double n) { v->text[0] = 0; v->number = n; v->is_text = 0; }

/* A word; the empty one is the number 0. */
static void word(Sf2QuestValue *v, const char *text) {
    copy(v->text, sizeof(v->text), text);
    v->number = 0.0;
    v->is_text = v->text[0] != 0;
}

/* A word, or a number when every character may belong to one: 0x4a2176ac, strtod rounded to a float. */
static void literal(Sf2QuestValue *v, const char *text) {
    const char *p = text;
    while (*p && strchr("+,-./0123456789", *p)) ++p;
    if (!*p) number(v, (double)(float)strtod(text, NULL));
    else word(v, text);
}

/* 0x4a207bb4, arguments and variables: a whole number with all its digits, any other with six. */
static void as_text(const Sf2QuestValue *v, char *out, size_t size) {
    double whole;
    if (v->is_text) copy(out, size, v->text);
    else snprintf(out, size, modf(v->number, &whole) == 0.0 ? "%.0f" : "%g", v->number);
}

/* 0x4a304670 beside a word: six digits always, a million is 1e+06. */
static void as_compared(const Sf2QuestValue *v, char *out, size_t size) {
    if (v->is_text) copy(out, size, v->text);
    else snprintf(out, size, "%g", v->number);
}

/* vcvt.s32.f32 of the float; what does not fit goes to the nearest end. */
static int32_t whole(double n) {
    const float f = (float)n;
    if (f >= 2147483648.0f) return INT32_MAX;
    if (f <= -2147483648.0f) return INT32_MIN;
    return f == f ? (int32_t)f : 0;
}

/* 0x4a21765c: atoi with a long of 32 bits. */
static int32_t integer(const char *text) {
    const long long n = strtoll(text, NULL, 10);
    return n > INT32_MAX ? INT32_MAX : n < INT32_MIN ? INT32_MIN : (int32_t)n;
}

/* An attribute that is on: 1, true, yes (0x4a23831c). */
static int set(const Sf2Tree *t, uint32_t node, const char *name) {
    const char *v = sf2_tree_attribute(t, node, name);
    return v && *v && strchr("1tTyY", *v) != NULL;
}

int sf2_quest_compare(const char *relation, const Sf2QuestValue *a, const Sf2QuestValue *b) {
    if (a->is_text || b->is_text) {
        char x[SF2_QUEST_TEXT], y[SF2_QUEST_TEXT];
        as_compared(a, x, sizeof(x));
        as_compared(b, y, sizeof(y));
        return !strcmp(x, y);
    }
    const int32_t x = whole(a->number), y = whole(b->number);
    if (!strcmp(relation, "Greater")) return x > y;
    if (!strcmp(relation, "GreaterEqual")) return x >= y;
    if (!strcmp(relation, "Less")) return x < y;
    if (!strcmp(relation, "LessEqual")) return x <= y;
    return !strcmp(relation, "Equal") && x == y;
}

static const char *context(const Sf2Quests *q, const char *name) {
    static const char *const digits[2] = {"0", "1"};
    if (!strcmp(name, "Fight")) return q->fight;
    if (!strcmp(name, "FightResult")) return q->result;
    if (!strcmp(name, "LevelUp")) return digits[q->level_up ? 1 : 0];
    if (!strcmp(name, "SceneFrom")) return q->scene_from;
    if (!strcmp(name, "SceneTo")) return q->scene_to;
    if (!strcmp(name, "TabFrom")) return q->tab_from;
    if (!strcmp(name, "TabTo")) return q->tab_to;
    if (!strcmp(name, "ActionID")) return q->action_id;
    if (!strcmp(name, "Purchase")) return q->purchase;
    if (!strcmp(name, "Enchantment")) return q->enchantment;
    if (!strcmp(name, "ButtonName")) return q->button;
    if (!strcmp(name, "Iterator")) return q->iterator;
    if (!strcmp(name, "InLottery")) return digits[0];
    if (!strcmp(name, "SetItem")) return *q->set_item ? q->set_item : digits[0];       /* of the rewards of the Ascension; 0: none */
    return NULL;
}

static double divided(double a, double b) {
    if (b != 0.0) return a / b;
    return a == 0.0 || a != a ? (double)NAN : (signbit(a) != 0) == (signbit(b) != 0) ? (double)INFINITY : -(double)INFINITY;
}

/* 0x4a2a25b4, 0x4a2a275c: what the <RequireItem> of this Type in the <Rules> of a fight asks for, its Name or its MinLevel. */
static const char *required(const Sf2Quests *q, uint32_t fight, const char *type, size_t n, int32_t *level) {
    const uint32_t rules = fight == NONE ? NONE : sf2_tree_child(q->stages, fight, "Rules");
    const char *name = "";
    *level = 0;
    for (uint32_t r = rules == NONE ? NONE : sf2_tree_child(q->stages, rules, "RequireItem"); r != NONE; r = sf2_tree_next(q->stages, r, "RequireItem")) {
        const char *of = sf2_tree_attribute_or(q->stages, r, "Type", "");
        if (strlen(of) != n || memcmp(of, type, n)) continue;
        name = sf2_tree_attribute_or(q->stages, r, "Name", "");
        *level = sf2_tree_integer(q->stages, r, "MinLevel", 0);
        break;
    }
    return name;
}

/* Weapon, Armor, Helm, Ranged, Magic, and the same with Level behind it. 0: another word. */
static size_t slot_word(const char *property, int *level) {
    static const char *const slots[5] = {"Weapon", "Armor", "Helm", "Ranged", "Magic"};
    for (size_t i = 0; i < 5u; ++i) {
        const size_t n = strlen(slots[i]);
        if (strncmp(property, slots[i], n)) continue;
        *level = !strcmp(property + n, "Level");
        if (*level || !property[n]) return n;
    }
    return 0;
}

/* UpgradeLevel of an item the player has: the one of list.xml and what its Upgrades added. */
static double upgrade_level(Sf2Quests *q, const char *name, uint32_t row) {
    const Sf2AccountItem *mine = sf2_account_item(q->account, name, 0);
    const double start = row == NONE ? 0.0 : sf2_tree_integer(q->items, row, "UpgradeLevel", 0);
    return mine && (double)mine->upgrade > start ? (double)mine->upgrade : start;
}

/* The arguments are texts. A word it gives is evaluated once more by sf2_quest_value, but not inside of another call. */
static void call(Sf2Quests *q, const char *function, char (*arguments)[SF2_QUEST_TEXT], unsigned count, const char *property, Sf2QuestValue *out) {
    char name[SF2_QUEST_TEXT] = "";
    Sf2Account *a = q->account;
    if (count) copy(name, sizeof(name), arguments[0]);
    number(out, 0.0);
    if (!strcmp(function, "Sum") || !strcmp(function, "Sub") || !strcmp(function, "Multi") || !strcmp(function, "Div")) {
        double v = count ? strtod(arguments[0], NULL) : 0.0;                /* 0x4a203fb8; by 0: infinity or nan */
        for (unsigned i = 1; i < count; ++i) {
            const double n = strtod(arguments[i], NULL);
            if (function[0] == 'D') v = divided(v, n);
            else if (function[0] == 'M') v *= n;
            else if (function[2] == 'b') v -= n;
            else v += n;
        }
        number(out, v);
        return;
    }
    if ((!strcmp(function, "Mod") || !strcmp(function, "NDiv")) && count == 2u) {
        const int64_t x = integer(arguments[0]), y = integer(arguments[1]);
        if (function[0] == 'M') number(out, y ? (double)(x % y) : 0.0);
        else number(out, y ? (double)(int32_t)(uint32_t)(uint64_t)(x / y) : x > 0 ? (double)INT32_MAX : x < 0 ? (double)INT32_MIN : 0.0);
        return;
    }
    if (!strcmp(function, "UniformIntRandom") && count == 2u) {
        const int32_t low = whole(strtod(arguments[0], NULL)), high = whole(strtod(arguments[1], NULL));
        a->seed = a->seed * 1103515245u + 12345u;
        if (high >= low) number(out, low + (double)((a->seed >> 8) % ((uint32_t)high - (uint32_t)low + 1u)));
        return;
    }
    if (!strcmp(function, "Concat")) {
        char joined[SF2_QUEST_TEXT] = "";
        for (unsigned i = 0; i < count; ++i) {
            const size_t n = strlen(joined);
            copy(joined + n, sizeof(joined) - n, arguments[i]);
        }
        word(out, joined);
        return;
    }
    if (!strcmp(function, "Slice") && count < 3u) { word(out, name); return; }
    if (!strcmp(function, "Slice")) {                                       /* 0x4a204330 */
        const int32_t from = integer(arguments[1]), to = integer(arguments[2]);
        if (from >= 0 && (size_t)from < strlen(name) && from <= to) {
            if ((size_t)to < strlen(name)) name[to + 1] = 0;
            word(out, name + from);
        }
        return;
    }
    if (!strcmp(function, "Player")) {
        static const char *const slots[SF2_SLOTS] = {"Skeleton", "Armor", "Helm", "Weapon", "Ranged", "Magic"};
        if (!strcmp(property, "Level")) number(out, a->level);
        else if (!strcmp(property, "Money")) number(out, (double)(a->money / sf2_account_unit(a)));       /* the quests count in the new coins */
        else if (!strcmp(property, "Bonus")) number(out, (double)a->bonus);
        else if (!strcmp(property, "Power")) number(out, 5.0);              /* PORT_RULES: energy never ends */
        else if (!strcmp(property, "Language")) word(out, a->language);
        else if (!strcmp(property, "MapFocus")) {                           /* zone|battle, without the bar behind it (0x4a303b68) */
            word(out, a->focus);
            for (uint32_t bars = 0, i = 0; out->text[i]; ++i) if (out->text[i] == '|' && ++bars == 2u) { out->text[i] = 0; break; }
        }
        else {
            for (uint32_t i = 0; i < SF2_SLOTS; ++i) if (!strcmp(property, slots[i])) { word(out, a->worn[i]); return; }
            unknown(q, "Player", property);
        }
        return;
    }
    if (!strcmp(function, "Enchantment")) {                                 /* 0x4a302ac0: item|recipe|0 */
        char *recipe = strchr(name, '|'), *end = recipe ? strchr(recipe + 1, '|') : NULL;
        if (recipe) *recipe++ = 0;
        if (end) *end = 0;
        if (!strcmp(property, "Item")) word(out, name);
        else if (!strcmp(property, "Recipe")) word(out, recipe ? recipe : "");
        else if (!strcmp(property, "Available")) number(out, recipe && q->enchantable && q->enchantable(q->host.context, name, recipe) ? 1.0 : 0.0);
        else unknown(q, "Enchantment", property);
        return;
    }
    if (!strcmp(function, "Fight")) {
        uint32_t battle;
        const uint32_t node = sf2_stage_fight(q->stages, name, &battle);
        const Sf2AccountFight *row = sf2_account_fight(a, name, 0);
        const char *at;
        char piece[SF2_NAME];
        int level = 0;
        const size_t slot = slot_word(property, &level);
        const unsigned which = !strcmp(property, "Zone") ? 0u : !strcmp(property, "Battle") ? 1u : !strcmp(property, "Fight") ? 2u : 3u;
        if (which < 3u) {
            const size_t n = part(name, which, &at);
            snprintf(piece, sizeof(piece), "%.*s", (int)(n < sizeof(piece) ? n : sizeof(piece) - 1u), at);
            word(out, piece);
        } else if (!strcmp(property, "WinCount")) number(out, row ? row->wins : 0u);
        else if (!strcmp(property, "LossCount")) number(out, row ? row->losses : 0u);
        else if (!strcmp(property, "Level")) number(out, row ? row->level : 0u);
        else if (!strcmp(property, "Name")) word(out, name);
        else if (!strcmp(property, "Type")) { if (battle != NONE) word(out, sf2_tree_attribute_or(q->stages, battle, "Type", "")); }
        else if (!strcmp(property, "Power")) { if (node != NONE) number(out, sf2_tree_integer(q->stages, node, "Power", 0)); }
        else if (!strcmp(property, "Description")) {
            word(out, sf2_stage_description_mode(q->stages, battle, node, q->rule_seed, (uint32_t)sf2_quests_eclipse(q->account)));
        } else if (slot) {
            int32_t least;
            const char *item = required(q, node, property, slot, &least);
            if (level) number(out, least);
            else word(out, item);
        } else if (!strcmp(property, "Difficulty")) {
            if (q->host.difficulty) number(out, q->host.difficulty(q->host.context, name));
            else unknown(q, "Fight", property);
        } else unknown(q, "Fight", property);
        return;
    }
    if (!strcmp(function, "Battle")) {
        const Sf2AccountBattle *row = sf2_account_battle(a, name, 0);
        const uint32_t node = sf2_stage_battle(q->stages, name);
        const char *at;
        char piece[SF2_NAME];
        if (!strcmp(property, "Available")) number(out, row ? 1.0 : 0.0);
        else if (!strcmp(property, "Locked")) number(out, !row || row->locked ? 1.0 : 0.0);
        else if (!strcmp(property, "Name") || !strcmp(property, "Zone")) {
            const size_t n = part(name, property[0] == 'N' ? 1u : 0u, &at);
            snprintf(piece, sizeof(piece), "%.*s", (int)(n < sizeof(piece) ? n : sizeof(piece) - 1u), at);
            word(out, piece);
        } else if (!strcmp(property, "Type")) { if (node != NONE) word(out, sf2_tree_attribute_or(q->stages, node, "Type", "")); }
        else unknown(q, "Battle", property);
        return;
    }
    if (!strcmp(function, "Item") || !strcmp(function, "Purchase")) {
        const uint32_t row = sf2_item_row(q->items, name);
        const Sf2AccountItem *mine = sf2_account_item(a, name, 0);
        if (!strcmp(property, "Quantity")) number(out, mine ? mine->count : 0);
        else if (!strcmp(property, "UpgradeLevel")) number(out, upgrade_level(q, name, row));
        else if (!strcmp(property, "Equipped")) {
            for (uint32_t i = 0; i < SF2_SLOTS; ++i) if (!strcmp(a->worn[i], name)) number(out, 1.0);
        } else if (!strcmp(property, "Name")) word(out, name);
        else if (!strcmp(property, "PaidItem") || !strcmp(property, "Type") || !strcmp(property, "SubType")) { if (row != NONE) word(out, sf2_tree_attribute_or(q->items, row, property, "")); }
        else if (!strcmp(property, "Price")) { if (row != NONE) number(out, (double)(sf2_coins_up(sf2_tree_long(q->items, row, property, 0), sf2_account_unit(a)) / sf2_account_unit(a))); }
        else if (!strcmp(property, "BonusPrice") || !strcmp(property, "Level")) { if (row != NONE) number(out, (double)sf2_tree_long(q->items, row, property, 0)); }
        else if (!strcmp(property, "Timeout") || !strcmp(property, "Failure")) number(out, 0.0);       /* nothing is delivered later */
        else unknown(q, function, property);
        return;
    }
    if (!strcmp(function, "Timer") && !strcmp(property, "Value")) { number(out, 0.0); return; }        /* those of the sales of the store: none runs here */
    if (!strcmp(function, "PackAssert")) { number(out, 1.0); return; }      /* the data of the port are all here */
    if (!strcmp(function, "SysInfo")) {                                     /* no store and no network */
        if (!strcmp(property, "OsName")) word(out, "3DS");
        else if (!strcmp(property, "DisplayWidth")) number(out, 400.0);    /* 0x4a305388: the screen in pixels; the top one of the 3DS */
        else if (!strcmp(property, "DisplayHeight")) number(out, 240.0);
        return;
    }
    unknown(q, function, property);
}

static void function_call(Sf2Quests *q, const char *text, size_t n, Sf2QuestValue *out, unsigned depth);

enum { ARGUMENTS = 6, CALLS = 6 };                                          /* quests.xml needs 4 and 4 */

static void room(Sf2Quests *q, unsigned count, const char *text) { if (count >= ARGUMENTS) unknown(q, "arguments", text); }

/* 0x4a2063ec. Between the outer brackets: words, and calls with their property, up to a comma each. Spaces and empty words go. */
static unsigned split(Sf2Quests *q, const char *text, size_t n, char (*out)[SF2_QUEST_TEXT], unsigned depth) {
    char one[SF2_QUEST_TEXT];
    Sf2QuestValue v;
    unsigned count = 0;
    size_t used = 0;
    for (size_t i = 0; i <= n; ++i) {
        if (i < n && text[i] == '?') {
            size_t end = i;
            int open = 0, closed = 0;
            for (; end < n; ++end) {                                        /* to the comma behind its last bracket */
                if (text[end] == '(') ++open;
                else if (text[end] == ')') { --open; closed = 1; }
                else if (text[end] == ',' && closed && open <= 0) break;
            }
            if (closed) {
                room(q, count, text);
                if (count < ARGUMENTS) {
                    function_call(q, text + i, end - i, &v, depth + 1u);
                    as_text(&v, out[count++], SF2_QUEST_TEXT);
                }
            }
            if (end == n) i = n;                                            /* a word before it without a comma comes last */
            else { i = end - 1u; continue; }
        }
        if (i < n && text[i] != ',' && text[i] != '(' && text[i] != ')') {
            if (used + 1u < sizeof(one)) one[used++] = text[i];
            continue;
        }
        if (!used) continue;
        one[used] = 0;
        used = 0;
        room(q, count, text);
        if (count == ARGUMENTS) continue;
        sf2_quest_value(q, one, &v);
        as_text(&v, out[count++], SF2_QUEST_TEXT);
    }
    return count;
}

/* 0x4a20565c: ?Name(arguments).Property, from the first bracket to the last one; the property is behind the last point. */
static void function_call(Sf2Quests *q, const char *text, size_t n, Sf2QuestValue *out, unsigned depth) {
    char name[32], property[32], arguments[ARGUMENTS][SF2_QUEST_TEXT];
    size_t open = 0, close = n, point = n, used = 0;
    number(out, 0.0);
    if (depth > CALLS) { unknown(q, "depth", text); return; }
    while (open < n && text[open] != '(') ++open;
    for (size_t i = open; i < n; ++i) {
        if (text[i] == ')') close = i;
        else if (text[i] == '.') point = i;
    }
    for (size_t i = 1; i < open; ++i) if (used + 1u < sizeof(name)) name[used++] = text[i];
    name[used] = 0;
    used = 0;
    if (close < n && point > close) for (size_t i = point + 1u; i < n; ++i) if (used + 1u < sizeof(property)) property[used++] = text[i];
    property[used] = 0;
    const unsigned count = open < n ? split(q, text + open + 1u, close - open - 1u, arguments, depth) : 0u;
    call(q, name, arguments, count, property, out);
}

/* The text without its spaces: 0x4a204470. */
static void squeeze(char *out, size_t size, const char *text) {
    size_t n = 0;
    for (; *text; ++text) if (*text != ' ' && n + 1u < size) out[n++] = *text;
    out[n] = 0;
}

static void evaluate(Sf2Quests *q, const char *expression, Sf2QuestValue *out, unsigned depth) {
    if (expression[0] == '_') {
        const char *v = expression[1] == '$' ? context(q, expression + 2) : sf2_account_variable(q->account, expression + 1);
        if (!v && expression[1] == '$') unknown(q, "variable", expression);
        literal(out, v ? v : expression);                                   /* one that was never set is the word of its own name */
    } else if (expression[0] == '?') {
        char text[2 * SF2_QUEST_TEXT];
        squeeze(text, sizeof(text), expression);
        function_call(q, text, strlen(text), out, 0);
        if (out->is_text && depth < CALLS) {
            copy(text, sizeof(text), out->text);
            evaluate(q, text, out, depth + 1u);
        }
    } else {
        literal(out, expression);
    }
}

void sf2_quest_value(Sf2Quests *q, const char *expression, Sf2QuestValue *out) { evaluate(q, expression, out, 0); }

void sf2_quest_string(Sf2Quests *q, const char *expression, char *out, size_t size) {
    Sf2QuestValue v;
    if (expression[0] != '_' && expression[0] != '?') { copy(out, size, expression); return; }
    sf2_quest_value(q, expression, &v);
    as_text(&v, out, size);
}

/* ---- conditions */

static int holds(Sf2Quests *q, const Sf2Tree *t, uint32_t node) {
    const char *tag = sf2_tree_tag(t, node);
    const int not = set(t, node, "Not");
    int result;
    if (!strcmp(tag, "Operator")) {
        const char *type = sf2_tree_attribute_or(t, node, "Type", "");
        const int any = !strcmp(type, "Or"), known = any || !strcmp(type, "And");
        result = known && !any;                                             /* without a Type: false */
        for (uint32_t c = known ? sf2_tree_child(t, node, NULL) : NONE; c != NONE; c = sf2_tree_next(t, c, NULL))
            if (holds(q, t, c) == any) { result = any; break; }
    } else {                                                                /* another tag: false for numbers, equality for words */
        Sf2QuestValue a, b;
        char text[2 * SF2_QUEST_TEXT];
        if (strcmp(tag, "Equal") && strcmp(tag, "Greater") && strcmp(tag, "GreaterEqual") && strcmp(tag, "Less") && strcmp(tag, "LessEqual")) unknown(q, "condition", tag);
        squeeze(text, sizeof(text), sf2_tree_attribute_or(t, node, "Value1", ""));
        sf2_quest_value(q, text, &a);
        squeeze(text, sizeof(text), sf2_tree_attribute_or(t, node, "Value2", ""));
        sf2_quest_value(q, text, &b);
        result = sf2_quest_compare(tag, &a, &b);
    }
    return not ? !result : result;
}

static int fits(Sf2Quests *q, const Sf2Tree *t, uint32_t quest) {
    const uint32_t all = sf2_tree_child(t, quest, "Conditions");
    if (all == NONE) return 1;
    for (uint32_t c = sf2_tree_child(t, all, NULL); c != NONE; c = sf2_tree_next(t, c, NULL)) if (!holds(q, t, c)) return 0;
    return 1;
}

/* ---- the queue */

static const char *name_of(const Sf2Quests *q, const Sf2QuestEntry *e) { return sf2_tree_attribute_or(q->files[e->file], e->node, "Name", ""); }

/* The running flag belongs to the quest (+0x1c): its double has it too. */
static int runs(const Sf2Quests *q, const Sf2QuestEntry *e) { return q->running && e->file == q->queue[0].file && e->node == q->queue[0].node; }

typedef struct { Sf2QuestEntry entry; int runs; } Place;
static int before(const Place *a, const Place *b) { return a->runs != b->runs ? a->runs : a->entry.priority > b->entry.priority; }

/* std::sort of the original, 0x4a2f3fb4: only for more than 16, and then quests of one Priority change places.
 * For up to 24 entries it never comes to its heap. */
static void partition(Place *e, uint32_t first, uint32_t last) {
    while (last - first > 16u) {
        const uint32_t middle = first + (last - first) / 2u, end = last - 1u;
        const Place pivot = before(&e[first], &e[middle])
            ? (before(&e[middle], &e[end]) ? e[middle] : before(&e[first], &e[end]) ? e[end] : e[first])
            : (before(&e[first], &e[end]) ? e[first] : before(&e[middle], &e[end]) ? e[end] : e[middle]);
        uint32_t low = first, high = last;
        for (;;) {
            while (before(&e[low], &pivot)) ++low;
            --high;
            while (before(&pivot, &e[high])) --high;
            if (low >= high) break;
            const Place other = e[low];
            e[low++] = e[high];
            e[high] = other;
        }
        partition(e, low, last);
        last = low;
    }
}
_Static_assert(SF2_QUEST_QUEUE <= 24, "a longer queue needs the heap of std::sort");

/* 0x4a2f4a9c */
static void sort(Sf2Quests *q) {
    Place e[SF2_QUEST_QUEUE];
    for (uint32_t i = 0; i < q->queued; ++i) { e[i].entry = q->queue[i]; e[i].runs = runs(q, &q->queue[i]); }
    partition(e, 0, q->queued);
    for (uint32_t i = 1; i < q->queued; ++i) {
        const Place one = e[i];
        uint32_t at = i;
        for (; at && before(&one, &e[at - 1u]); --at) e[at] = e[at - 1u];
        e[at] = one;
    }
    for (uint32_t i = 0; i < q->queued; ++i) q->queue[i] = e[i].entry;
}

static int enqueue(Sf2Quests *q, uint32_t file, uint32_t node) {
    if (q->queued == SF2_QUEST_QUEUE) { ++q->refused; return 0; }
    const Sf2QuestEntry e = {file, node, sf2_tree_integer(q->files[file], node, "Priority", 0), q->orders++};
    q->queue[q->queued++] = e;
    sort(q);
    return 1;
}

static int queued(const Sf2Quests *q, const char *name) {
    for (uint32_t i = 0; i < q->queued; ++i) if (!strcmp(name_of(q, &q->queue[i]), name)) return 1;
    return 0;
}

static void take_out(Sf2Quests *q, uint32_t i) {
    memmove(&q->queue[i], &q->queue[i + 1u], (q->queued - i - 1u) * sizeof(q->queue[0]));
    --q->queued;
}

/* word is one of the words of list, which | separates; an empty one is none. */
static int among(const char *list, const char *word) {
    const size_t n = strlen(word);
    if (!n) return 0;
    while (*list) {
        const char *end = list;
        while (*end && *end != '|') ++end;
        if ((size_t)(end - list) == n && !memcmp(list, word, n)) return 1;
        list = *end ? end + 1 : end;
    }
    return 0;
}

static int in_groups(const Sf2Quests *q, const Sf2QuestEntry *e, const char *names) {
    if (among(names, name_of(q, e))) return 1;
    const char *groups = sf2_tree_attribute_or(q->files[e->file], e->node, "Group", "");
    while (*groups) {
        char one[SF2_NAME];
        size_t n = 0;
        while (groups[n] && groups[n] != '|') ++n;
        snprintf(one, sizeof(one), "%.*s", (int)(n < sizeof(one) ? n : sizeof(one) - 1u), groups);
        if (among(names, one)) return 1;
        groups += n;
        if (*groups) ++groups;
    }
    return 0;
}

/* 0x4a2f4f34 walks over the old places of a list that gets shorter: behind every removed quest it looks at the one after the next,
 * and what it removes then is the next one. Without names all go; with names a quest can stay, or leave for its neighbour. */
static void clear(Sf2Quests *q, const char *names) {
    const uint32_t places = q->queued;
    const Sf2QuestEntry first = q->queue[0];
    const uint32_t running = q->running;
    for (uint32_t i = 0, kept = 0; i < places; ++i) {
        const Sf2QuestEntry *e = &q->queue[i];                              /* behind the end: what was there before */
        if ((running && e->file == first.file && e->node == first.node) || (names && !in_groups(q, e, names))) { ++kept; continue; }
        take_out(q, kept);
    }
}

int sf2_quests_event(Sf2Quests *q, const char *event) {
    int found = 0;
    for (uint32_t f = 0; f < q->file_count; ++f) {
        const Sf2Tree *t = q->files[f];
        for (uint32_t n = sf2_tree_child(t, 0, "Quest"); n != NONE; n = sf2_tree_next(t, n, "Quest")) {
            const uint32_t events = sf2_tree_child(t, n, "Events");
            if (events == NONE || sf2_tree_child(t, events, event) == NONE) continue;
            if (!set(t, n, "AllowDoubles") && queued(q, sf2_tree_attribute_or(t, n, "Name", ""))) continue;
            if (fits(q, t, n)) found |= enqueue(q, f, n);
            else if (found) sort(q);                                        /* 0x4a2f8460: it matters for more than 16 */
        }
    }
    return found;
}

void sf2_quests_init(Sf2Quests *q, Sf2Account *account, const Sf2Tree *stages, const Sf2Tree *items, const Sf2QuestHost *host) {
    memset(q, 0, sizeof(*q));
    q->account = account;
    q->stages = stages;
    q->items = items;
    q->rule_seed = account->seed;
    if (host) q->host = *host;
}

int sf2_quests_attach(Sf2Quests *q, const char *path, const Sf2Tree *tree) {
    for (uint32_t i = 0; i < q->file_count; ++i) if (!strcmp(q->paths[i], path)) return 1;
    if (!tree || q->file_count == SF2_QUEST_FILES) return 0;
    copy(q->paths[q->file_count], sizeof(q->paths[0]), path);
    q->files[q->file_count++] = tree;
    return 1;
}

int sf2_quests_enter(Sf2Quests *q, const char *fight) {
    char name[SF2_NAME];
    copy(name, sizeof(name), fight);                    /* it may be q->fight itself */
    copy(q->fight, sizeof(q->fight), name);
    q->result[0] = 0;
    if (sf2_quests_event(q, "FightEnter")) return 0;
    copy(q->pending_fight, sizeof(q->pending_fight), name);
    return 1;
}

/* The port has the data of every pack, so nothing is downloaded and ?PackAssert() is 1: the <Download Pack=...> of a quest such as
 * zone2_ForcedPackDownload never runs, and with it the <ToggleItems Label="ZONE_2"> of its <Success>, without which the shop hides every
 * thing of the act (PackLabel). A quest whose <Actions> start such a Download and whose other Conditions hold (?Fight(ZONE_1|BOSS_LYNX|6)
 * .WinCount, the conditions on _$ActionID and ?PackAssert left aside) turns on the labels of its <Success> here, as the download would. */
static int about_packs(const Sf2Tree *t, uint32_t node) {
    for (const char *which = "Value1"; which; which = which[5] == '1' ? "Value2" : NULL) {
        const char *v = sf2_tree_attribute_or(t, node, which, "");
        if (strstr(v, "_$ActionID") || strstr(v, "PackAssert")) return 1;
    }
    return 0;
}

void sf2_quests_packs(Sf2Quests *q) {
    for (uint32_t f = 0; f < q->file_count; ++f) {
        const Sf2Tree *t = q->files[f];
        for (uint32_t quest = sf2_tree_child(t, 0, "Quest"); quest != NONE; quest = sf2_tree_next(t, quest, "Quest")) {
            const uint32_t actions = sf2_tree_child(t, quest, "Actions"), load = actions == NONE ? NONE : sf2_tree_child(t, actions, "Download");
            const uint32_t success = load == NONE ? NONE : sf2_tree_child(t, load, "Success");
            if (success == NONE) continue;
            int open = 1;
            for (uint32_t l = sf2_tree_child(t, success, "ToggleItems"); l != NONE; l = sf2_tree_next(t, l, "ToggleItems"))
                open &= sf2_account_label(q->account, sf2_tree_attribute_or(t, l, "Label", "")) != 0;
            if (open) continue;
            const uint32_t all = sf2_tree_child(t, quest, "Conditions");
            int fit = 1;
            for (uint32_t c = all == NONE ? NONE : sf2_tree_child(t, all, NULL); c != NONE && fit; c = sf2_tree_next(t, c, NULL))
                if (!about_packs(t, c)) fit = holds(q, t, c);
            for (uint32_t l = fit ? sf2_tree_child(t, success, "ToggleItems") : NONE; l != NONE; l = sf2_tree_next(t, l, "ToggleItems"))
                sf2_account_toggle_label(q->account, sf2_tree_attribute_or(t, l, "Label", ""), !strcmp(sf2_tree_attribute_or(t, l, "Toggle", "on"), "on"));
        }
    }
}

void sf2_quests_fight_end(Sf2Quests *q, const char *fight, const char *result, uint32_t level_up) {
    copy(q->fight, sizeof(q->fight), fight);
    copy(q->result, sizeof(q->result), result);
    q->level_up = level_up;
    q->rule_seed = q->rule_seed * 1664525u + 1013904223u;                   /* the next fight draws its rules anew (Refresh="EachFight") */
    sf2_quests_packs(q);                                                    /* a won boss opens the things of the next act */
    (void)sf2_quests_event(q, "FightEnd");
}

int sf2_quests_change(Sf2Quests *q, const char *from, const char *to) {
    copy(q->scene_from, sizeof(q->scene_from), from);
    copy(q->scene_to, sizeof(q->scene_to), to);
    sf2_quests_packs(q);                                                    /* the interlude and the parts of act 7 open in the words behind a fight */
    return !sf2_quests_event(q, "ChangeTab") || strcmp(q->account->tutorial, "END");
}

/* ---- actions */

static void ask(Sf2Quests *q, Sf2QuestAsk what, uint32_t file, uint32_t node) { q->ask = what; q->ask_file = file; q->ask_node = node; }

static int descend(Sf2Quests *q, uint32_t file, uint32_t parent) {
    if (q->depth == SF2_QUEST_DEPTH) { ++q->refused; return 0; }
    q->levels[q->depth].file = file;
    q->levels[q->depth++].next = sf2_tree_child(q->files[file], parent, NULL);
    return 1;
}

static void attribute(Sf2Quests *q, const Sf2Tree *t, uint32_t node, const char *name, char *out, size_t size) {
    sf2_quest_string(q, sf2_tree_attribute_or(t, node, name, ""), out, size);
}

static double amount(Sf2Quests *q, const Sf2Tree *t, uint32_t node, const char *name) {
    Sf2QuestValue v;
    sf2_quest_value(q, sf2_tree_attribute_or(t, node, name, "0"), &v);
    return v.number;
}

/* Nothing to do here. ShowUpgrades: the shop of the port always shows them. ShowForge: the quest sets _ForgeEnabled itself, which says the
 * same. UpdateScene: the scenes of the port draw what the account has. SwitchToRaidsMap: no raids (docs/PORT_RULES.md). */
static const char *const kIgnored[] = {"ShowUpgrades", "ShowForge", "UpdateScene", "SwitchToRaidsMap", "ShowEclipseModeReplayTutorial"};

/* GiveCurrency 0x4a2cf0f4, TakeCurrency 0x4a2edd60 (it reads Type, Name and Value: 0x4a2ed0fc; nothing else). NULL: the Type is the name of
 * another currency, or Currency with a Name; those are kept with the variables. */
static int64_t *purse_of(Sf2Account *a, const char *type) { return !strcmp(type, "Bonus") ? &a->bonus : !strcmp(type, "Money") ? &a->money : NULL; }

static int64_t unit_of(const Sf2Account *a, const int64_t *purse) { return purse == &a->money ? sf2_account_unit(a) : 1; }

static int64_t other_currency(Sf2Account *a, const char *type, const char *name, int64_t by) {
    char key[SF2_NAME], text[24];
    snprintf(key, sizeof(key), "Currency_%s", !strcmp(type, "Currency") ? name : type);
    const char *now = sf2_account_variable(a, key);
    const int64_t sum = (now ? strtoll(now, NULL, 10) : 0) + by;
    if (by) {
        snprintf(text, sizeof(text), "%lld", (long long)sum);
        sf2_account_set(a, key, text);
    }
    return sum;
}

static void act(Sf2Quests *q, uint32_t file, uint32_t node);

static void for_one(Sf2Quests *q, uint32_t file, uint32_t quest, uint32_t actions, const char *row, const char *name) {
    const Sf2Tree *t = q->files[file];
    copy(q->iterator, sizeof(q->iterator), row);
    if (actions == NONE || !fits(q, t, quest)) return;
    for (uint32_t n = sf2_tree_child(t, actions, NULL); n != NONE; n = sf2_tree_next(t, n, NULL)) {
        act(q, file, n);
        if (q->ask != SF2_ASK_NOTHING) { unknown(q, "wait in", name); q->ask = SF2_ASK_NOTHING; }
    }
}

/* 0x4a2cb424: the quest Name, whose Conditions count anew for every row of the list, and whose Actions run at once. The lists of this game
 * are the items of the player and the battles of his map; what is delivered later does not exist in the port. Such a quest only sets
 * variables and shows or hides battles; an Action that would wait is told as unknown. */
static void foreach(Sf2Quests *q, const char *type, const char *name) {
    const Sf2Account *a = q->account;
    const int battles = !strcmp(type, "Battles");
    if (!battles && strcmp(type, "Items")) { if (strncmp(type, "Delivery", 8u)) unknown(q, "list", type); return; }
    for (uint32_t f = 0; f < q->file_count; ++f) {
        const Sf2Tree *t = q->files[f];
        const uint32_t quest = named(t, 0, "Quest", name, strlen(name));
        if (quest == NONE) continue;
        const uint32_t actions = sf2_tree_child(t, quest, "Actions");
        for (uint32_t i = 0; i < (battles ? a->battle_count : a->item_count); ++i) {
            char row[SF2_NAME];
            copy(row, sizeof(row), battles ? a->battles[i].name : a->items[i].name);
            for_one(q, f, quest, actions, row, name);
        }
        q->iterator[0] = 0;
        return;
    }
    unknown(q, "quest", name);
}

static void act(Sf2Quests *q, uint32_t file, uint32_t node) {
    const Sf2Tree *t = q->files[file];
    const char *tag = sf2_tree_tag(t, node);
    Sf2Account *a = q->account;
    char name[SF2_QUEST_TEXT], value[SF2_QUEST_TEXT];
    attribute(q, t, node, "Name", name, sizeof(name));
    {                                                                       /* 0x4a2fb534: every QuestAction plays its Sound when it starts */
        const char *sound = sf2_tree_attribute_or(t, node, "Sound", "");
        if (*sound && q->host.sound) q->host.sound(q->host.context, sound);
    }
    if (!strcmp(tag, "SetVariable")) {                                      /* 0x4a2f32f0: a plain Value is evaluated too, "" is 0 */
        Sf2QuestValue v;
        sf2_quest_value(q, sf2_tree_attribute_or(t, node, "Value", ""), &v);
        as_text(&v, value, sizeof(value));
        sf2_account_set(a, name, value);
    } else if (!strcmp(tag, "SetSessionSettings")) {                        /* SessionSettings of the save (0x4a290410); the port keeps them with the variables */
        attribute(q, t, node, "Value", value, sizeof(value));
        sf2_account_set(a, name, value);
    } else if (!strcmp(tag, "Dialog")) {
        ask(q, SF2_ASK_DIALOG, file, node);
    } else if (!strcmp(tag, "DialogCheckTickets")) {
        ask(q, SF2_ASK_TICKETS, file, node);
    } else if (!strcmp(tag, "ShowSetTutorial")) {
        copy(q->ask_text, sizeof(q->ask_text), q->set_item);
        ask(q, SF2_ASK_SET, file, node);
    } else if (!strcmp(tag, "ActScreen")) {
        ask(q, SF2_ASK_ACT, file, node);
    } else if (!strcmp(tag, "ShowVideo")) {
        copy(q->ask_text, sizeof(q->ask_text), name);
        ask(q, SF2_ASK_VIDEO, file, node);
    } else if (!strcmp(tag, "ShowCredits")) {
        ask(q, SF2_ASK_CREDITS, file, node);
    } else if (!strcmp(tag, "Wait")) {
        q->frames = (uint32_t)amount(q, t, node, "Frames");
        if (q->frames) ask(q, SF2_ASK_FRAMES, file, node);
    } else if (!strcmp(tag, "ChangeScene")) {
        attribute(q, t, node, "Destination", q->ask_text, sizeof(q->ask_text));
        ask(q, SF2_ASK_SCENE, file, node);
    } else if (!strcmp(tag, "OpenShop")) {
        attribute(q, t, node, "Tab", q->ask_text, sizeof(q->ask_text));
        attribute(q, t, node, "Item", q->ask_more, sizeof(q->ask_more));
        ask(q, SF2_ASK_SHOP, file, node);
    } else if (!strcmp(tag, "OpenForge") || !strcmp(tag, "ShowForgeTutorial")) {
        q->ask_text[0] = 0;
        if (tag[0] == 'O') attribute(q, t, node, "Recipe", q->ask_text, sizeof(q->ask_text));
        ask(q, SF2_ASK_FORGE, file, node);
    } else if (!strcmp(tag, "ChangePlayerAvatar")) {
        attribute(q, t, node, "Avatar", value, sizeof(value));                  /* <User Avatar> of the save: a variable no quest can name */
        sf2_account_set(a, SF2_AVATAR, value);
    } else if (!strcmp(tag, "Activate")) {
        attribute(q, t, node, "ActionID", q->action_id, sizeof(q->action_id));
        (void)sf2_quests_event(q, "Activate");
        q->action_id[0] = 0;
    } else if (!strcmp(tag, "ForceExecution")) {
        for (uint32_t f = 0; f < q->file_count; ++f) {
            const uint32_t quest = named(q->files[f], 0, "Quest", name, strlen(name));
            if (quest != NONE) { (void)enqueue(q, f, quest); break; }
        }
    } else if (!strcmp(tag, "ClearQuestQueue")) {
        clear(q, *name ? name : NULL);
    } else if (!strcmp(tag, "Fight")) {
        clear(q, NULL);
        if (*name) (void)sf2_quests_enter(q, name);
    } else if (!strcmp(tag, "ShowBattle") || !strcmp(tag, "HideBattle") || !strcmp(tag, "ToggleBattle")) {
        if (tag[0] == 'H') sf2_account_drop_battle(a, name);
        else if (tag[0] == 'T') {
            Sf2AccountBattle *row = sf2_account_battle(a, name, 0);
            if (row) row->hidden = strcmp(sf2_tree_attribute_or(t, node, "Toggle", "on"), "on") ? 1u : 0u;
        } else {
            Sf2AccountBattle *row = sf2_account_battle(a, name, 1);
            if (row) {
                row->locked = amount(q, t, node, "Locked") == 1.0;
                row->hidden = amount(q, t, node, "Hidden") == 1.0;
                row->replays = (uint32_t)amount(q, t, node, "ReplayCount");
            }
        }
        if (q->host.show_battle) q->host.show_battle(q->host.context, name, sf2_tree_integer(t, node, "Instant", 0) == 1);
    } else if (!strcmp(tag, "SetMapFocus")) {
        attribute(q, t, node, "Battle", name, sizeof(name));
        copy(a->focus, sizeof(a->focus), name);
        if (q->host.map_focus) q->host.map_focus(q->host.context, name, (uint32_t)amount(q, t, node, "Frames"));
    } else if (!strcmp(tag, "Denomination")) {                              /* 0x4a2aff30: how many digits the coins lose, and their new picture */
        attribute(q, t, node, "DenominationDigits", value, sizeof(value));
        sf2_account_set(a, "DenominationDigits", value);
        a->money = sf2_coins_up(a->money, sf2_account_unit(a));             /* 0x4a287fb0; the prices follow by themselves (sf2_shop_row) */
        attribute(q, t, node, "CoinIcon", value, sizeof(value));
        sf2_account_set(a, "CoinIcon", value);
    } else if (!strcmp(tag, "SetCurrentZone")) {
        copy(a->zone, sizeof(a->zone), name);
    } else if (!strcmp(tag, "Download")) {                                 /* every pack is here: what follows a download that succeeded */
        const uint32_t branch = sf2_tree_child(t, node, "Success");
        if (branch != NONE) (void)descend(q, file, branch);
    } else if (!strcmp(tag, "ToggleItems")) {
        attribute(q, t, node, "Label", name, sizeof(name));
        sf2_account_toggle_label(a, name, !strcmp(sf2_tree_attribute_or(t, node, "Toggle", "on"), "on"));
    } else if (!strcmp(tag, "AttachQuestFile")) {
        attribute(q, t, node, "File", name, sizeof(name));
        int here = 0;
        for (uint32_t i = 0; i < q->file_count; ++i) here |= !strcmp(q->paths[i], name);
        if (!here && !sf2_quests_attach(q, name, q->host.attach ? q->host.attach(q->host.context, name) : NULL)) unknown(q, "file", name);
    } else if (!strcmp(tag, "GiveItem")) {
        const int32_t count = (int32_t)amount(q, t, node, "Quantity");
        Sf2AccountItem *row = sf2_account_item(a, name, 1);
        if (row) row->count = row->count + count < 0 ? 0 : row->count + count;
        if (q->host.given) q->host.given(q->host.context, name, count);
    } else if (!strcmp(tag, "GiveCurrency")) {
        const char *type = sf2_tree_attribute_or(t, node, "Type", "");
        int64_t *purse = purse_of(a, type);
        if (purse) *purse += (int64_t)amount(q, t, node, "Value") * unit_of(a, purse);
        else if (*type) (void)other_currency(a, type, name, (int64_t)amount(q, t, node, "Value"));
    } else if (!strcmp(tag, "TakeCurrency")) {
        const char *type = sf2_tree_attribute_or(t, node, "Type", "");
        int64_t *purse = purse_of(a, type);
        const int64_t price = (int64_t)amount(q, t, node, "Value") * (purse ? unit_of(a, purse) : 1);
        /* 0x4a2ecbe0: no Type, no payment. So <TakeCurrency Money="450"> of the thief of zone 2 takes nothing in the original either. */
        const int paid = purse ? *purse >= price : *type && other_currency(a, type, name, 0) >= price;
        if (paid && purse) *purse -= price;
        else if (paid) (void)other_currency(a, type, name, -price);
        const uint32_t branch = sf2_tree_child(t, node, paid ? "Success" : "Error");
        if (branch != NONE) (void)descend(q, file, branch);
    } else if (!strcmp(tag, "Foreach")) {
        foreach(q, sf2_tree_attribute_or(t, node, "Type", ""), name);
    } else if (!strcmp(tag, "ResetDuelTimer")) {                            /* 0x4a29cddc: no fight of a PERIODIC battle has to be waited for */
        for (uint32_t i = 0; i < a->fight_count; ++i) {
            const uint32_t battle = sf2_stage_battle(q->stages, a->fights[i].name);
            if (battle != NONE && !strcmp(sf2_tree_attribute_or(q->stages, battle, "Type", ""), "PERIODIC")) a->fights[i].time = 0;
        }
    } else if (!strcmp(tag, "ResumeQuests")) {
        sf2_quests_resume(q);
    } else if (!strcmp(tag, "Checkpoint")) {
        if (q->host.save) q->host.save(q->host.context);
    } else if (!strcmp(tag, "ShowMapButton") || !strcmp(tag, "HideMapButton")) {   /* 0x38, 0x39 */
        if (tag[0] == 'S') {
            attribute(q, t, node, "Image", value, sizeof(value));
            if (q->host.map_button) q->host.map_button(q->host.context, name, value, (float)amount(q, t, node, "X"), (float)amount(q, t, node, "Y"));
        } else if (q->host.map_button) q->host.map_button(q->host.context, name, NULL, 0.0f, 0.0f);
    } else if (!strcmp(tag, "ToggleEclipseMode")) {                         /* 0x3a, 0x4a2c216c: the evaluated Toggle into the profile */
        attribute(q, t, node, "Toggle", value, sizeof(value));
        sf2_account_set(a, "PortEclipseMode", value);
        if (q->host.eclipse) q->host.eclipse(q->host.context, sf2_quests_eclipse(a));
    } else if (!strcmp(tag, "SetMapMask")) {                                /* 0x41 */
        attribute(q, t, node, "Color", value, sizeof(value));
        const uint32_t colour = (uint32_t)strtoul(value, NULL, 0);
        snprintf(value, sizeof(value), "0x%08lx", (unsigned long)colour);
        sf2_account_set(a, "PortMapMask", value);
        if (q->host.map_mask) q->host.map_mask(q->host.context, colour);
    } else if (!strcmp(tag, "ShowEclipseModeTutorial") || !strcmp(tag, "ShowEclipseModeSwitchBackTutorial")) {
        /* 0x3b 0x4a2c67a0, 0x3c: a hand over the button of the map until it is pressed; the quest of MapButtonPress does the rest */
        copy(q->ask_text, sizeof(q->ask_text), tag[15] == 'S' ? "EclipseModeOff" : "EclipseModeOn");
        ask(q, SF2_ASK_BUTTON, file, node);
    } else {
        for (size_t i = 0; i < sizeof(kIgnored) / sizeof(kIgnored[0]); ++i) if (!strcmp(tag, kIgnored[i])) return;
        unknown(q, "action", tag);
    }
}

void sf2_quests_step(Sf2Quests *q, int fighting) {
    if (q->ask == SF2_ASK_FRAMES && q->frames && !--q->frames) sf2_quests_answer(q, 0);
    if (!q->running) {
        if (!q->queued || fighting) return;
        q->running = 1u;
        ++q->started;
        q->depth = 0;
        const Sf2QuestEntry *e = &q->queue[0];
        const uint32_t actions = sf2_tree_child(q->files[e->file], e->node, "Actions");
        if (actions != NONE) (void)descend(q, e->file, actions);
    }
    /* Every Action ends at once, or asks and the rest waits. */
    while (q->ask == SF2_ASK_NOTHING && q->depth) {
        Sf2QuestLevel *level = &q->levels[q->depth - 1u];
        if (level->next == NONE) { --q->depth; continue; }
        const uint32_t node = level->next;
        level->next = sf2_tree_next(q->files[level->file], node, NULL);
        act(q, level->file, node);
    }
    if (q->ask == SF2_ASK_NOTHING) {                    /* 0x4a309788 */
        take_out(q, 0);
        q->running = 0;
        ++q->finished;
    }
}

void sf2_quests_answer(Sf2Quests *q, int button) {
    const Sf2QuestAsk asked = q->ask;
    q->ask = SF2_ASK_NOTHING;
    if (asked == SF2_ASK_TICKETS && button == SF2_BUTTON_RIGHT) {
        const uint32_t branch = sf2_tree_child(q->files[q->ask_file], q->ask_node, "Success");
        if (branch != NONE) (void)descend(q, q->ask_file, branch);
    }
    if (asked != SF2_ASK_DIALOG) return;
    static const char *const types[3] = {"Left", "Right", "Middle"};
    const Sf2Tree *t = q->files[q->ask_file];
    for (uint32_t b = sf2_tree_child(t, q->ask_node, "Button"); b != NONE; b = sf2_tree_next(t, b, "Button"))
        if (button >= 0 && button < 3 && !strcmp(sf2_tree_attribute_or(t, b, "Type", "Right"), types[button])) { (void)descend(q, q->ask_file, b); return; }
}

int sf2_quests_busy(const Sf2Quests *q) { return q->running || q->queued; }

int sf2_quests_map_button(Sf2Quests *q, const char *button) {
    copy(q->button, sizeof(q->button), button);
    return sf2_quests_event(q, "MapButtonPress");
}

void sf2_quests_eclipse_battles(Sf2Quests *q) {
    static const char *const updates[] = {"UnlockTournament_EclipseMode_Update", "UnlockChallenge_EclipseMode_Update", "UnlockBossFights_EclipseMode_Update"};
    const uint32_t zones = sf2_tree_child(q->stages, 0, "Zones");
    for (uint32_t f = 0; f < q->file_count; ++f) for (unsigned k = 0; k < sizeof(updates) / sizeof(updates[0]); ++k) {
        const uint32_t quest = named(q->files[f], 0, "Quest", updates[k], strlen(updates[k]));
        if (quest == NONE) continue;
        const uint32_t actions = sf2_tree_child(q->files[f], quest, "Actions");
        for (uint32_t z = zones == NONE ? NONE : sf2_tree_child(q->stages, zones, "Zone"); z != NONE; z = sf2_tree_next(q->stages, z, "Zone"))
            for (uint32_t b = sf2_tree_child(q->stages, z, "Battle"); b != NONE; b = sf2_tree_next(q->stages, b, "Battle")) {
                char row[SF2_NAME];
                const int n = snprintf(row, sizeof(row), "%s|%s|", sf2_tree_attribute_or(q->stages, z, "Name", ""), sf2_tree_attribute_or(q->stages, b, "Name", ""));
                if (n > 0 && (size_t)n < sizeof(row) && strstr(row, "_ECLIPSEMODE|")) for_one(q, f, quest, actions, row, updates[k]);
            }
    }
    q->iterator[0] = 0;
}

int sf2_quests_eclipse(const Sf2Account *a) {
    const char *mode = sf2_account_variable(a, "PortEclipseMode");
    return mode && !strcmp(mode, "On");
}

uint32_t sf2_quests_map_mask(const Sf2Account *a) {
    const char *mask = sf2_account_variable(a, "PortMapMask");
    return mask ? (uint32_t)strtoul(mask, NULL, 0) : 0u;
}

void sf2_quests_keep(Sf2Quests *q) {
    Sf2Account *a = q->account;
    a->quest_count = 0;
    for (uint32_t i = 0; i < q->queued && a->quest_count < SF2_ACCOUNT_QUESTS; ++i) {
        Sf2AccountQuest *row = &a->quests[a->quest_count++];
        memset(row, 0, sizeof(*row));
        copy(row->name, sizeof(row->name), name_of(q, &q->queue[i]));
        copy(row->fight, sizeof(row->fight), q->fight);
        copy(row->result, sizeof(row->result), q->result);
        row->level_up = q->level_up;
    }
}

void sf2_quests_resume(Sf2Quests *q) {
    Sf2Account *a = q->account;
    for (uint32_t i = 0; i < a->quest_count; ++i) {
        const Sf2AccountQuest *row = &a->quests[i];
        if (queued(q, row->name)) continue;
        for (uint32_t f = 0; f < q->file_count; ++f) {
            const uint32_t quest = named(q->files[f], 0, "Quest", row->name, strlen(row->name));
            if (quest == NONE) continue;
            if (sf2_tree_integer(q->files[f], quest, "Unresumable", 0) <= 0) {
                copy(q->fight, sizeof(q->fight), row->fight);
                copy(q->result, sizeof(q->result), row->result);
                q->level_up = row->level_up;
                (void)enqueue(q, f, quest);
            }
            break;
        }
    }
    a->quest_count = 0;
}
