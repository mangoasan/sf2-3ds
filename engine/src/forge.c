#include "sf2/forge.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define NONE SF2_TREE_NONE

int sf2_forge_open(const Sf2Account *a)
{
    const char *v = sf2_account_variable(a, "ForgeEnabled");
    return v && atoi(v) >= 1;
}

int64_t sf2_forge_material(const Sf2Account *a, unsigned which)
{
    char key[32];
    snprintf(key, sizeof(key), "Currency_ForgeMaterial%u", which + 1u);
    const char *v = sf2_account_variable(a, key);
    return v ? strtoll(v, NULL, 10) : 0;
}

void sf2_forge_add(Sf2Account *a, unsigned which, int64_t by)
{
    if (!by) return;
    char key[32], text[24];
    snprintf(key, sizeof(key), "Currency_ForgeMaterial%u", which + 1u);
    snprintf(text, sizeof(text), "%lld", (long long)(sf2_forge_material(a, which) + by));
    sf2_account_set(a, key, text);
}

void sf2_forge_old_materials(Sf2Account *a)
{
    for (unsigned i = 0u; i < 2u; ++i) {
        char key[32];
        snprintf(key, sizeof(key), "PortForgeMaterial%u", i + 1u);
        const char *v = sf2_account_variable(a, key);
        const int64_t had = v ? strtoll(v, NULL, 10) : 0;
        if (!had) continue;
        sf2_forge_add(a, i, had);
        sf2_account_set(a, key, "0");
    }
}

/* ---- 0x4a280adc: the steps and the widths of the numbers are those of the code, floats between calls of double functions. */
static float share(float ln, float n, float power)
{
    return (1.0f - (1.0f + n * ln) * power) / (float)((double)ln * (double)ln);
}

static float geometric(float p, float n, float first)
{
    const float whole = (float)pow((double)p, (double)n), ln = (float)log((double)p);
    const float at = -(float)log((double)(1.0f - (1.0f - whole) * first)) / ln;
    float steps = (float)floor((double)at);
    const float middle = -(float)log((double)((ln + ln - p + 1.0f) / (p * ln))) / ln;
    if (!(at - steps < middle)) steps += 1.0f;
    return steps;
}

static int32_t rounded(float value)
{
    if (value == 0.0f) return 1;
    const int32_t digits = value < 0.0f ? 0 : (int32_t)((float)log10((double)value) + 1.0f);     /* a nan becomes 0 there */
    if (digits == 1) return (int32_t)value;
    int32_t scale = 1, n = (int32_t)value;
    if (digits > 2) {
        scale = (int32_t)(float)pow(10.0, (double)(digits - 2));
        n = (int32_t)(value / (float)scale);
    }
    const int32_t rest = n % 5;
    if (rest) n = (rest > 2 ? n + 5 : n) - rest;
    return scale * n;
}

int32_t sf2_forge_amount(float expected, float deviation, float decay, float first, float second)
{
    const int32_t middle = (int32_t)floor((double)expected), spread = (int32_t)floor((double)(expected * deviation) + 0.5);
    int32_t value = middle;
    if (decay > 0.0f) {
        const int32_t down = middle < spread ? middle : spread;
        const float low = (float)down, high = (float)spread;
        float p = 0.0f, from, to;
        if (decay < 1.0f) {
            p = (float)pow((double)decay, spread > 0 ? (double)(-1.0f / high) : -1.0);
            const float ln = (float)log((double)p);
            from = (float)middle - share(ln, low, (float)pow((double)p, (double)-low));
            to = (float)(middle + 1) + share(ln, low, (float)pow((double)p, (double)-high));    /* low here too, as the code has it */
        } else {
            from = (float)middle - low * 0.5f;
            to = (float)(middle + 1 + spread / 2);
        }
        const float below = 1.0f / ((expected - from) / (to - expected) + 1.0f);
        if (below < second) {
            if (decay < 1.0f) value = middle + 1 + (int32_t)geometric(p, -high, first);
            else value = (int32_t)((float)middle + 1.0f + (float)floor((double)(0.5f + high * first)));
        } else if (decay < 1.0f) value = middle - (int32_t)geometric(p, -low, first);
        else value = (int32_t)((float)middle - (float)floor((double)(0.5f + low * first)));
    }
    return rounded((float)value);
}

static float drawn(uint32_t *random)
{
    *random = *random * 1103515245u + 12345u;
    return (float)(*random >> 8) / 16777216.0f;
}

static float number(const Sf2Tree *t, uint32_t node, const char *name) { return strtof(sf2_tree_attribute_or(t, node, name, "0"), NULL); }

static int fits(const Sf2Tree *t, uint32_t row, uint32_t level, const char *min, const char *max)
{
    return (int32_t)level >= sf2_tree_integer(t, row, min, 0) && (int32_t)level <= sf2_tree_integer(t, row, max, 0x7fffffff);
}

/* 0x4a7063b8 */
static float base_value(const Sf2Tree *progress, const char *currency, uint32_t level)
{
    const uint32_t all = sf2_tree_child(progress, 0u, "CurrencyBaseValues");
    for (uint32_t c = all == NONE ? NONE : sf2_tree_child(progress, all, "Currency"); c != NONE; c = sf2_tree_next(progress, c, "Currency")) {
        if (strcmp(sf2_tree_attribute_or(progress, c, "Name", ""), currency)) continue;
        for (uint32_t l = sf2_tree_child(progress, c, "Level"); l != NONE; l = sf2_tree_next(progress, l, "Level"))
            if (fits(progress, l, level, "Min", "Max")) return (float)sf2_tree_long(progress, l, "Value", 0);
        break;
    }
    return 0.0f;
}

int64_t sf2_forge_currency(const Sf2Tree *t, const Sf2Tree *progress, uint32_t c, uint32_t level, uint32_t *random)
{
    const float expected = sf2_tree_attribute(t, c, "ExpectedValue") ? number(t, c, "ExpectedValue")
        : base_value(progress, sf2_tree_attribute_or(t, c, "Name", ""), level) * number(t, c, "ValueMultiplier");
    const float first = drawn(random), second = drawn(random);
    return sf2_forge_amount(expected, number(t, c, "DeviationCoefficient"), number(t, c, "DecayCoefficient"), first, second);
}

static void drop(const Sf2Tree *t, const Sf2Tree *progress, uint32_t parent, uint32_t level, uint32_t *random, int64_t out[SF2_DROPS])
{
    for (uint32_t c = sf2_tree_child(t, parent, "Currency"); c != NONE; c = sf2_tree_next(t, c, "Currency")) {
        const char *name = sf2_tree_attribute_or(t, c, "Name", "");
        const int ticket = !strcmp(name, "AscensionTicket");
        if (!ticket && (strncmp(name, "ForgeMaterial", 13u) || name[13] < '1' || name[13] > '3' || name[14])) continue;
        out[ticket ? SF2_DROP_TICKET : name[13] - '1'] += sf2_forge_currency(t, progress, c, level, random);
    }
    for (uint32_t l = sf2_tree_child(t, parent, "Level"); l != NONE; l = sf2_tree_next(t, l, "Level"))
        if (fits(t, l, level, "Min", "Max")) drop(t, progress, l, level, random, out);
}

void sf2_forge_drops(const Sf2Tree *t, const Sf2Tree *progress, uint32_t fight, uint32_t which, uint32_t level, int eclipse, uint32_t *random, int64_t out[SF2_DROPS])
{
    memset(out, 0, SF2_DROPS * sizeof(out[0]));
    const uint32_t all = sf2_tree_child(t, fight, "Rewards");
    uint32_t r = all == NONE ? NONE : sf2_tree_child(t, all, "Reward");
    if (r == NONE) return;
    for (uint32_t next; which && (next = sf2_tree_next(t, r, "Reward")) != NONE; --which) r = next;
    drop(t, progress, r, level, random, out);
    const uint32_t mode = sf2_tree_child(t, r, eclipse ? "EclipseModeReward" : "NormalModeReward");
    if (mode != NONE) drop(t, progress, mode, level, random, out);
}

/* ---- recipes */
uint32_t sf2_forge_recipe(const Sf2Tree *t, uint32_t which)
{
    uint32_t r = sf2_tree_child(t, 0u, "Recipe");
    while (r != NONE && which--) r = sf2_tree_next(t, r, "Recipe");
    return r;
}

static uint32_t row_of(const Sf2Tree *t, uint32_t recipe, const char *type)
{
    const uint32_t items = recipe == NONE ? NONE : sf2_tree_child(t, recipe, "Items");
    return items == NONE ? NONE : sf2_tree_find(t, items, "Item", "Type", type);
}

int sf2_forge_price(const Sf2Tree *t, uint32_t recipe, const char *type, uint32_t level, int64_t price[SF2_FORGE_MATERIALS])
{
    memset(price, 0, SF2_FORGE_MATERIALS * sizeof(price[0]));
    const uint32_t row = row_of(t, recipe, type), list = row == NONE ? NONE : sf2_tree_find(t, recipe, "Prices", "Name", sf2_tree_attribute_or(t, row, "Prices", ""));
    for (uint32_t p = list == NONE ? NONE : sf2_tree_child(t, list, "Price"); p != NONE; p = sf2_tree_next(t, p, "Price")) {
        if (sf2_tree_attribute(t, p, "Level") ? sf2_tree_integer(t, p, "Level", 0) != (int32_t)level : !fits(t, p, level, "MinLevel", "MaxLevel")) continue;
        for (unsigned i = 0u; i < SF2_FORGE_MATERIALS; ++i) {
            char key[16];
            snprintf(key, sizeof(key), "ForgeMaterial%u", i + 1u);
            price[i] = sf2_tree_long(t, p, key, 0);
        }
        return 1;
    }
    return 0;
}

int sf2_forge_pays(const Sf2Account *a, const int64_t price[SF2_FORGE_MATERIALS])
{
    for (unsigned i = 0u; i < SF2_FORGE_MATERIALS; ++i) if (sf2_forge_material(a, i) < price[i]) return 0;
    return 1;
}

int sf2_forge_has_set(const Sf2Tree *items, const Sf2Account *a, const char *name)
{
    if (!*name) return 1;
    const uint32_t sets = sf2_tree_child(items, 0u, "ItemSets"), set = sets == NONE ? NONE : sf2_tree_find(items, sets, "ItemSet", "Name", name);
    if (set == NONE) return 0;
    for (uint32_t i = sf2_tree_child(items, set, "Item"); i != NONE; i = sf2_tree_next(items, i, "Item")) {
        const char *thing = sf2_tree_attribute_or(items, i, "Name", "");
        uint32_t k = 0u;
        while (k < a->item_count && (strcmp(a->items[k].name, thing) || a->items[k].count <= 0)) ++k;
        if (k == a->item_count) return 0;
    }
    return 1;
}

static uint32_t choices(const Sf2Tree *t, const Sf2Tree *items, const Sf2Account *a, uint32_t recipe, const char *type, uint32_t nodes[SF2_FORGE_CHOICES])
{
    uint32_t n = 0u;
    if (row_of(t, recipe, type) == NONE) return 0u;
    for (uint32_t v = sf2_tree_child(t, recipe, "Variation"); v != NONE; v = sf2_tree_next(t, v, "Variation")) {
        const uint32_t conditions = sf2_tree_child(t, v, "Conditions"), given = sf2_tree_child(t, v, "Enchantments");
        int here = 1;                                       /* 0x4a69c12c: all of them */
        for (uint32_t c = conditions == NONE ? NONE : sf2_tree_child(t, conditions, NULL); c != NONE; c = sf2_tree_next(t, c, NULL))
            here &= !strcmp(sf2_tree_tag(t, c), "Item") && !strcmp(sf2_tree_attribute_or(t, c, "Type", ""), type);
        for (uint32_t p = !here || given == NONE ? NONE : sf2_tree_child(t, given, "Perk"); p != NONE && n < SF2_FORGE_CHOICES; p = sf2_tree_next(t, p, "Perk"))
            if (sf2_forge_has_set(items, a, sf2_tree_attribute_or(t, p, "ItemSet", ""))) nodes[n++] = p;
    }
    return n;
}

uint32_t sf2_forge_choices(const Sf2Tree *t, const Sf2Tree *items, const Sf2Account *a, uint32_t recipe, const char *type, const char *names[SF2_FORGE_CHOICES])
{
    uint32_t nodes[SF2_FORGE_CHOICES];
    const uint32_t n = choices(t, items, a, recipe, type, nodes);
    for (uint32_t i = 0u; i < n; ++i) names[i] = sf2_tree_attribute_or(t, nodes[i], "Name", "");
    return n;
}

/* 0x4a20f008: a whole number from low to high without high. */
static int32_t between(uint32_t *random, int32_t low, int32_t high)
{
    *random = *random * 1103515245u + 12345u;
    return high > low ? low + (int32_t)((*random >> 8) % (uint32_t)(high - low)) : low;
}

/* 0x4a69823c */
static int32_t aspect_scale(const Sf2Tree *t, uint32_t level)
{
    const uint32_t scale = sf2_tree_child(t, 0u, "AspectScale");
    for (uint32_t a = scale == NONE ? NONE : sf2_tree_child(t, scale, NULL); a != NONE; a = sf2_tree_next(t, a, NULL))
        if (sf2_tree_attribute(t, a, "Level") ? sf2_tree_integer(t, a, "Level", 0) == (int32_t)level : fits(t, a, level, "MinLevel", "MaxLevel")) return sf2_tree_integer(t, a, "Value", 0);
    return 0;
}

int sf2_forge_enchant(const Sf2Tree *t, const Sf2Tree *items, Sf2Account *a, uint32_t item, uint32_t recipe, uint32_t *random)
{
    if (item == NONE || recipe == NONE) return SF2_FORGE_NOTHING;
    const char *type = sf2_tree_attribute_or(items, item, "Type", ""), *name = sf2_tree_attribute_or(items, item, "Name", "");
    Sf2AccountItem *mine = sf2_account_item(a, name, 0);
    int64_t price[SF2_FORGE_MATERIALS];
    if (!mine || mine->count <= 0 || !sf2_forge_price(t, recipe, type, a->level, price)) return SF2_FORGE_NOTHING;
    if (!sf2_forge_pays(a, price)) return SF2_FORGE_POOR;
    Sf2ItemEnchantment had[4];
    const uint32_t old = sf2_item_enchantments(items, a, name, had, 4u);
    uint32_t nodes[SF2_FORGE_CHOICES], n = choices(t, items, a, recipe, type, nodes);
    while (n) {                                             /* 0x4a698a10: one it has is taken out and another one drawn */
        const uint32_t at = (uint32_t)between(random, 0, (int32_t)n);
        const char *perk = sf2_tree_attribute_or(t, nodes[at], "Name", "");
        int same = strlen(perk) >= SF2_NAME;
        for (uint32_t i = 0u; i < old; ++i) same |= !strcmp(had[i].name, perk);
        if (same) {
            memmove(&nodes[at], &nodes[at + 1u], (--n - at) * sizeof(nodes[0]));
            continue;
        }
        const uint32_t set = sf2_tree_child(t, nodes[at], "Set");
        const char *aspect = set == NONE ? "" : sf2_tree_attribute_or(t, set, "Aspect", "");
        int low = 0, high = 0;
        if (sscanf(aspect, "?RandomAspect[%d,%d]", &low, &high) != 2) low = high = 0;
        for (unsigned i = 0u; i < SF2_FORGE_MATERIALS; ++i) sf2_forge_add(a, i, -price[i]);
        if (*sf2_tree_attribute_or(t, nodes[at], "ItemSet", "")) {  /* of a set: no Aspect, the ordinary one stays */
            memset(mine->combo, 0, sizeof(mine->combo));
            strcpy(mine->combo, perk);
            return SF2_FORGE_DONE;
        }
        memset(mine->perk, 0, sizeof(mine->perk));
        strcpy(mine->perk, perk);
        mine->aspect = aspect_scale(t, a->level) + between(random, low, high + 1);
        return SF2_FORGE_DONE;
    }
    return SF2_FORGE_NOTHING;
}

uint32_t sf2_item_enchantments(const Sf2Tree *items, const Sf2Account *a, const char *item, Sf2ItemEnchantment *out, uint32_t capacity)
{
    const Sf2AccountItem *mine = NULL;
    for (uint32_t i = 0u; a && i < a->item_count && !mine; ++i) if (!strcmp(a->items[i].name, item)) mine = &a->items[i];
    uint32_t n = 0u;
    if (mine && mine->perk[0]) {
        if (n < capacity) out[n++] = (Sf2ItemEnchantment){mine->perk, NONE, mine->aspect};
    } else {
        const uint32_t all = sf2_tree_child(items, 0u, "Items"), row = all == NONE ? NONE : sf2_tree_find(items, all, "Item", "Name", item);
        const uint32_t list = row == NONE ? NONE : sf2_tree_child(items, row, "Enchantments");
        for (uint32_t p = list == NONE ? NONE : sf2_tree_child(items, list, "Perk"); p != NONE && n < capacity; p = sf2_tree_next(items, p, "Perk")) {
            const uint32_t set = sf2_tree_child(items, p, "Set");
            const char *name = sf2_tree_attribute_or(items, p, "Name", "");
            if (mine && !strcmp(mine->combo, name)) continue;
            out[n++] = (Sf2ItemEnchantment){name, p, set == NONE ? 0 : sf2_tree_integer(items, set, "Aspect", 0)};
        }
    }
    if (mine && mine->combo[0] && n < capacity) out[n++] = (Sf2ItemEnchantment){mine->combo, NONE, 0};
    return n;
}

int sf2_item_set_works(const Sf2Tree *items, const Sf2Account *a, const char (*worn)[SF2_NAME], const char *perk)
{
    static const uint32_t slots[5] = {SF2_SLOT_WEAPON, SF2_SLOT_ARMOR, SF2_SLOT_HELM, SF2_SLOT_RANGED, SF2_SLOT_MAGIC};
    uint32_t things = 0u;
    for (uint32_t i = 0u; i < 5u; ++i) {
        const char *name = worn ? worn[slots[i]] : a->worn[slots[i]];
        if (!*name) continue;
        Sf2ItemEnchantment e[8];
        const uint32_t n = sf2_item_enchantments(items, a, name, e, 8u);
        uint32_t k = 0u;
        while (k < n && strcmp(e[k].name, perk)) ++k;
        if (k == n) return 0;
        ++things;
    }
    return things != 0u;
}
