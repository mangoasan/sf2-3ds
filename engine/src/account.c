#include "sf2/account.h"

#include <stdlib.h>
#include <string.h>

static int put(char *out, size_t size, const char *text) {
    const size_t n = strlen(text);
    const size_t kept = n < size ? n : size - 1u;
    memcpy(out, text, kept);
    memset(out + kept, 0, size - kept);
    return n < size;
}

static const char *const kSlots[SF2_SLOTS] = {"Skeleton", "Armor", "Helm", "Weapon", "Ranged", "Magic"};

int sf2_account_new(Sf2Account *a, const Sf2Tree *t, uint32_t seed) {
    uint32_t at = sf2_tree_child(t, 0, "Warriors");
    at = at == SF2_TREE_NONE ? at : sf2_tree_child(t, at, "Warrior");
    if (at == SF2_TREE_NONE) return 0;
    memset(a, 0, sizeof(*a));
    a->seed = seed ? seed : 1u;
    a->money = sf2_tree_integer(t, at, "Money", 0);
    a->bonus = sf2_tree_integer(t, at, "Bonus", 0);
    a->experience = sf2_tree_integer(t, at, "Experience", 0);
    a->level = (uint32_t)sf2_tree_integer(t, at, "Level", 1);
    put(a->tutorial, sizeof(a->tutorial), sf2_tree_attribute_or(t, at, "Tutorial", "END"));
    put(a->zone, sizeof(a->zone), sf2_tree_attribute_or(t, at, "CurrentZone", "ZONE_1"));
    for (uint32_t i = 0; i < SF2_SLOTS; ++i) put(a->worn[i], SF2_NAME, sf2_tree_attribute_or(t, at, kSlots[i], ""));
    a->sound = a->music = 1u;
    const uint32_t items = sf2_tree_child(t, at, "Items"), battles = sf2_tree_child(t, at, "Battles");
    if (items == SF2_TREE_NONE || battles == SF2_TREE_NONE) return 0;
    for (uint32_t i = sf2_tree_child(t, items, "Item"); i != SF2_TREE_NONE; i = sf2_tree_next(t, i, "Item")) {
        Sf2AccountItem *row = sf2_account_item(a, sf2_tree_attribute_or(t, i, "Name", ""), 1);
        if (row) row->count = sf2_tree_integer(t, i, "Count", 1);
    }
    for (uint32_t i = sf2_tree_child(t, battles, "Battle"); i != SF2_TREE_NONE; i = sf2_tree_next(t, i, "Battle"))
        sf2_account_battle(a, sf2_tree_attribute_or(t, i, "Name", ""), 1);
    return !a->lost;
}

const char *sf2_account_variable(const Sf2Account *a, const char *name) {
    for (uint32_t i = 0; i < a->variable_count; ++i) if (!strcmp(a->variables[i].name, name)) return a->variables[i].value;
    return NULL;
}

void sf2_account_set(Sf2Account *a, const char *name, const char *value) {
    uint32_t i = 0;
    while (i < a->variable_count && strcmp(a->variables[i].name, name)) ++i;
    if (i == a->variable_count) {
        if (i == SF2_ACCOUNT_VARIABLES || strlen(name) >= SF2_NAME) { ++a->lost; return; }
        ++a->variable_count;
        put(a->variables[i].name, SF2_NAME, name);
    }
    if (!put(a->variables[i].value, SF2_VALUE, value)) ++a->lost;
}

/* ZONE_1|Tournament and ZONE_1|Tournament| are one battle. */
static int battle_name(char out[SF2_NAME], const char *name) {
    const size_t n = strlen(name);
    if (!n || n + 2u > SF2_NAME) return 0;
    put(out, SF2_NAME, name);
    if (out[n - 1u] != '|') out[n] = '|';
    return 1;
}

Sf2AccountBattle *sf2_account_battle(Sf2Account *a, const char *name, int make) {
    char full[SF2_NAME];
    if (!battle_name(full, name)) { a->lost += make ? 1u : 0u; return NULL; }
    for (uint32_t i = 0; i < a->battle_count; ++i) if (!strcmp(a->battles[i].name, full)) return &a->battles[i];
    if (!make) return NULL;
    if (a->battle_count == SF2_ACCOUNT_BATTLES) { ++a->lost; return NULL; }
    Sf2AccountBattle *row = &a->battles[a->battle_count++];
    memset(row, 0, sizeof(*row));
    put(row->name, SF2_NAME, full);
    return row;
}

void sf2_account_drop_battle(Sf2Account *a, const char *name) {
    Sf2AccountBattle *row = sf2_account_battle(a, name, 0);
    if (!row) return;
    const size_t after = (size_t)(a->battles + a->battle_count - (row + 1));
    memmove(row, row + 1, after * sizeof(*row));
    --a->battle_count;
}

Sf2AccountFight *sf2_account_fight(Sf2Account *a, const char *name, int make) {
    for (uint32_t i = 0; i < a->fight_count; ++i) if (!strcmp(a->fights[i].name, name)) return &a->fights[i];
    if (!make) return NULL;
    if (a->fight_count == SF2_ACCOUNT_FIGHTS || strlen(name) >= SF2_NAME) { ++a->lost; return NULL; }
    Sf2AccountFight *row = &a->fights[a->fight_count++];
    memset(row, 0, sizeof(*row));
    put(row->name, SF2_NAME, name);
    return row;
}

Sf2AccountItem *sf2_account_item(Sf2Account *a, const char *name, int make) {
    for (uint32_t i = 0; i < a->item_count; ++i) if (!strcmp(a->items[i].name, name)) return &a->items[i];
    if (!make) return NULL;
    if (a->item_count == SF2_ACCOUNT_ITEMS || !*name || strlen(name) >= SF2_NAME) { ++a->lost; return NULL; }
    Sf2AccountItem *row = &a->items[a->item_count++];
    memset(row, 0, sizeof(*row));
    put(row->name, SF2_NAME, name);
    return row;
}

int64_t sf2_account_unit(const Sf2Account *a) {
    const char *digits = sf2_account_variable(a, "DenominationDigits");
    int64_t unit = 1;
    for (long n = digits ? strtol(digits, NULL, 10) : 0; n > 0 && unit < 1000000000000000LL; --n) unit *= 10;
    return unit;
}

int64_t sf2_coins_up(int64_t coins, int64_t unit) { return unit > 1 && coins % unit > 0 ? coins - coins % unit + unit : coins; }

int sf2_account_label(const Sf2Account *a, const char *name) {
    for (uint32_t i = 0; i < a->label_count; ++i) if (!strcmp(a->labels[i].name, name)) return 1;
    return 0;
}

void sf2_account_toggle_label(Sf2Account *a, const char *name, int on) {
    for (uint32_t i = 0; i < a->label_count; ++i) {
        if (strcmp(a->labels[i].name, name)) continue;
        if (!on) a->labels[i] = a->labels[--a->label_count];
        return;
    }
    if (!on) return;
    if (a->label_count == SF2_ACCOUNT_LABELS || strlen(name) >= SF2_NAME) { ++a->lost; return; }
    put(a->labels[a->label_count++].name, SF2_NAME, name);
}

int64_t sf2_account_threshold(const Sf2Tree *t, uint32_t level) {
    const uint32_t all = sf2_tree_child(t, 0, "Thresholds");
    if (all == SF2_TREE_NONE) return 0;
    for (uint32_t i = sf2_tree_child(t, all, "Threshold"); i != SF2_TREE_NONE; i = sf2_tree_next(t, i, "Threshold"))
        if (sf2_tree_integer(t, i, "Level", 0) == (int32_t)level) return sf2_tree_integer(t, i, "Exp", 0);
    return 0;
}

#define MAXIMUM_EXPERIENCE 30000000                     /* MaximumExperience of internalSettings.xml */
#define NO_THRESHOLD 2000000000                         /* behind the table */

uint32_t sf2_account_experience(Sf2Account *a, const Sf2Tree *progress, int64_t gain) {
    const uint32_t before = a->level, all = sf2_tree_child(progress, 0, "Thresholds");
    uint32_t last = 0, level = before;
    if (all != SF2_TREE_NONE) for (uint32_t i = sf2_tree_child(progress, all, "Threshold"); i != SF2_TREE_NONE; i = sf2_tree_next(progress, i, "Threshold")) ++last;
    int64_t now = a->experience + gain, limit = sf2_account_threshold(progress, level);
    if (limit <= 0) limit = NO_THRESHOLD;
    while (now >= limit) {
        now -= limit;
        if (now > MAXIMUM_EXPERIENCE) now = MAXIMUM_EXPERIENCE;             /* what is left after a level, not the sum */
        limit = sf2_account_threshold(progress, ++level);
        if (limit <= 0) limit = NO_THRESHOLD;
    }
    const uint32_t won = level > last ? 0u : level - before;                /* past the table the original tells nobody */
    if (level > last && last) level = last;
    if (level == last && level > 1u) now = sf2_account_threshold(progress, level - 1u);     /* the last level stays full */
    a->level = level;
    a->experience = now;
    return won;
}

/* One walk over the fields for writing and for reading: the order cannot differ. */
typedef struct { uint8_t *out; const uint8_t *in; size_t at, size; int bad; } Stream;

static void bytes(Stream *s, void *value, size_t n) {
    if (s->bad || s->size - s->at < n) { s->bad = 1; return; }
    if (s->out) memcpy(s->out + s->at, value, n);
    else memcpy(value, s->in + s->at, n);
    s->at += n;
}
static void text(Stream *s, char *value, size_t size) {
    uint32_t n = s->out ? (uint32_t)strlen(value) : 0u;
    bytes(s, &n, 1u);
    if (s->bad || n >= size) { s->bad = 1; return; }
    bytes(s, value, n);
    if (!s->out) memset(value + n, 0, size - n);
}
static void table(Stream *s, uint32_t *count, uint32_t most) {
    bytes(s, count, 4u);
    if (*count > most) { s->bad = 1; if (!s->out) *count = 0; }
}
#define FIELD(x) bytes(s, &(x), sizeof(x))
#define TEXT(x) text(s, (x), sizeof(x))

static void walk(Stream *s, Sf2Account *a, uint32_t version) {
    TEXT(a->tutorial); TEXT(a->zone); TEXT(a->focus); TEXT(a->language);
    for (uint32_t i = 0; i < SF2_SLOTS; ++i) TEXT(a->worn[i]);
    FIELD(a->money); FIELD(a->bonus); FIELD(a->experience); FIELD(a->level); FIELD(a->seed);
    FIELD(a->sound); FIELD(a->music); FIELD(a->film); FIELD(a->lost);
    table(s, &a->variable_count, SF2_ACCOUNT_VARIABLES);
    for (uint32_t i = 0; i < a->variable_count && !s->bad; ++i) { TEXT(a->variables[i].name); TEXT(a->variables[i].value); }
    table(s, &a->battle_count, SF2_ACCOUNT_BATTLES);
    for (uint32_t i = 0; i < a->battle_count && !s->bad; ++i) {
        TEXT(a->battles[i].name); FIELD(a->battles[i].locked); FIELD(a->battles[i].hidden); FIELD(a->battles[i].replays);
    }
    table(s, &a->fight_count, SF2_ACCOUNT_FIGHTS);
    for (uint32_t i = 0; i < a->fight_count && !s->bad; ++i) {
        Sf2AccountFight *f = &a->fights[i];
        TEXT(f->name); FIELD(f->wins); FIELD(f->losses); FIELD(f->level); FIELD(f->time);
    }
    table(s, &a->item_count, SF2_ACCOUNT_ITEMS);
    for (uint32_t i = 0; i < a->item_count && !s->bad; ++i) { TEXT(a->items[i].name); FIELD(a->items[i].count); FIELD(a->items[i].upgrade); }
    table(s, &a->perk_count, SF2_ACCOUNT_PERKS);
    for (uint32_t i = 0; i < a->perk_count && !s->bad; ++i) { TEXT(a->perks[i].name); FIELD(a->perks[i].level); }
    table(s, &a->label_count, SF2_ACCOUNT_LABELS);
    for (uint32_t i = 0; i < a->label_count && !s->bad; ++i) TEXT(a->labels[i].name);
    table(s, &a->quest_count, SF2_ACCOUNT_QUESTS);
    for (uint32_t i = 0; i < a->quest_count && !s->bad; ++i) {
        Sf2AccountQuest *q = &a->quests[i];
        TEXT(q->name); TEXT(q->fight); TEXT(q->result); FIELD(q->level_up);
    }
    if (version < 2u) return;
    table(s, &a->counter_count, SF2_ACCOUNT_COUNTERS);
    for (uint32_t i = 0; i < a->counter_count && !s->bad; ++i) { TEXT(a->counters[i].name); FIELD(a->counters[i].value); }
    table(s, &a->feat_count, SF2_ACCOUNT_FEATS);
    for (uint32_t i = 0; i < a->feat_count && !s->bad; ++i) { TEXT(a->feats[i].name); FIELD(a->feats[i].taken); }
    if (version < 3u) return;
    for (uint32_t i = 0; i < a->item_count && !s->bad; ++i) { TEXT(a->items[i].perk); FIELD(a->items[i].aspect); }
    if (version < 4u) return;
    for (uint32_t i = 0; i < a->item_count && !s->bad; ++i) TEXT(a->items[i].combo);
}

size_t sf2_account_write(const Sf2Account *a, uint8_t *data, size_t capacity) {
    if (capacity < SF2_DATA_HEADER) return 0;
    Stream s = {data + SF2_DATA_HEADER, NULL, 0, capacity - SF2_DATA_HEADER, 0};
    Sf2Account *same;
    memcpy(&same, &a, sizeof(same));                    /* writing only reads it */
    walk(&s, same, SF2_SAVE_VERSION);
    if (s.bad) return 0;
    Sf2DataHeader h = {{'S', 'F', '2', 'D'}, {'S', 'A', 'V', 'E'}, SF2_SAVE_VERSION, (uint32_t)s.at, sf2_data_crc32(0, s.out, s.at), {0, 0, 0}};
    memcpy(data, &h, sizeof(h));
    return s.at + SF2_DATA_HEADER;
}

Sf2DataResult sf2_account_read(Sf2Account *a, Sf2Account *scratch, const uint8_t *data, size_t size) {
    const uint8_t *payload;
    uint32_t n;
    uint32_t version = SF2_SAVE_VERSION;
    Sf2DataResult r = sf2_data_check(data, size, "SAVE", version, &payload, &n);
    while (r == SF2_DATA_VERSION && --version) r = sf2_data_check(data, size, "SAVE", version, &payload, &n);
    if (r != SF2_DATA_OK) return r;
    Sf2DataHeader h;
    memcpy(&h, data, sizeof(h));
    if (h.reserved[0] || h.reserved[1] || h.reserved[2]) return SF2_DATA_DAMAGED;      /* the checksum does not cover them */
    memset(scratch, 0, sizeof(*scratch));
    Stream s = {NULL, payload, 0, n, 0};
    walk(&s, scratch, version);
    if (s.bad || s.at != n || !scratch->level) return SF2_DATA_DAMAGED;
    *a = *scratch;
    return SF2_DATA_OK;
}
