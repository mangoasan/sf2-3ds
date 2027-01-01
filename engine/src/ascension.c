#include "sf2/ascension.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "sf2/forge.h"
#include "sf2/quest.h"

#define NONE SF2_TREE_NONE

static int64_t kept(const Sf2Account *a, const char *prefix, const char *name)
{
    char key[SF2_NAME];
    snprintf(key, sizeof(key), "%s%s", prefix, name);
    const char *v = sf2_account_variable(a, key);
    return v ? strtoll(v, NULL, 10) : 0;
}

static void keep(Sf2Account *a, const char *prefix, const char *name, int64_t value)
{
    char key[SF2_NAME], text[24];
    snprintf(key, sizeof(key), "%s%s", prefix, name);
    snprintf(text, sizeof(text), "%lld", (long long)value);
    sf2_account_set(a, key, text);
}

int64_t sf2_currency(const Sf2Account *a, const char *name) { return kept(a, "Currency_", name); }
void sf2_currency_add(Sf2Account *a, const char *name, int64_t by) { if (by) keep(a, "Currency_", name, sf2_currency(a, name) + by); }

int32_t sf2_ascension_cost(const Sf2Tree *t, uint32_t fight)
{
    const uint32_t rules = fight == NONE ? NONE : sf2_tree_child(t, fight, "Rules");
    for (uint32_t r = rules == NONE ? NONE : sf2_tree_child(t, rules, "CurrencyCost"); r != NONE; r = sf2_tree_next(t, r, "CurrencyCost"))
        if (!strcmp(sf2_tree_attribute_or(t, r, "Name", ""), SF2_TICKET)) return sf2_tree_integer(t, r, "Value", 0);
    return 0;
}

/* ---- the resistance */
int32_t sf2_resistance(const Sf2Account *a, const char *name) { return (int32_t)kept(a, "Port", name); }

void sf2_resistance_add(Sf2Account *a, const char *name, int32_t by)
{
    if (!by) return;
    const int32_t sum = sf2_resistance(a, name) + by, least = sum < 0 ? 0 : sum;
    keep(a, "Port", name, least < SF2_RESISTANCE_MOST ? least : SF2_RESISTANCE_MOST);
}

static uint32_t rules_of(const Sf2Tree *t, uint32_t node) { return node == NONE ? NONE : sf2_tree_child(t, node, "Rules"); }

int32_t sf2_resistance_asked(const Sf2Tree *t, uint32_t battle, uint32_t fight)
{
    const uint32_t from[2] = {rules_of(t, battle), rules_of(t, fight)};
    int32_t most = -1;
    for (uint32_t i = 0u; i < 2u; ++i)
        for (uint32_t r = from[i] == NONE ? NONE : sf2_tree_child(t, from[i], "Resistance"); r != NONE; r = sf2_tree_next(t, r, "Resistance")) {
            const int32_t value = sf2_tree_integer(t, r, "Value", 0), asked = value < 0 ? 0 : value;       /* 0x4a4bc984 */
            if (asked > most) most = asked;
        }
    return most;
}

void sf2_resistance_factors(const Sf2Tree *t, uint32_t battle, uint32_t fight, const Sf2Account *a, float out[2])
{
    const uint32_t from[2] = {rules_of(t, battle), rules_of(t, fight)};
    out[0] = out[1] = 1.0f;
    for (uint32_t i = 0u; i < 2u; ++i)
        for (uint32_t r = from[i] == NONE ? NONE : sf2_tree_child(t, from[i], "Resistance"); r != NONE; r = sf2_tree_next(t, r, "Resistance")) {
            const int32_t value = sf2_tree_integer(t, r, "Value", 0), asked = value < 0 ? 0 : value;
            const int32_t has = sf2_resistance(a, sf2_tree_attribute_or(t, r, "Name", ""));
            if (has >= asked) continue;
            out[1] = out[1] * (float)pow(2.0, (double)((float)(asked - has) / 500.0f));    /* ResistanceDoublingRange, 0x4a90cbc0 */
            out[0] = out[0] * (float)pow(2.0, (double)((float)(has - asked) / 500.0f));
        }
}

static uint32_t reward_of(const Sf2Tree *t, uint32_t fight, uint32_t number)
{
    const uint32_t all = fight == NONE ? NONE : sf2_tree_child(t, fight, "Rewards");
    uint32_t r = all == NONE ? NONE : sf2_tree_child(t, all, "Reward");
    for (uint32_t next; r != NONE && number && (next = sf2_tree_next(t, r, "Reward")) != NONE; --number) r = next;
    return r;
}

int32_t sf2_resistance_reward(const Sf2Tree *t, uint32_t fight, uint32_t number)
{
    const uint32_t r = reward_of(t, fight, number), row = r == NONE ? NONE : sf2_tree_child(t, r, "Resistance");
    return row == NONE ? 0 : sf2_tree_integer(t, row, "Value", 0);
}

/* ---- the wheel */
static int fits(const Sf2Tree *t, uint32_t row, uint32_t level)     /* 0x4a282ec4 */
{
    const int32_t least = sf2_tree_integer(t, row, "Min", -1), most = sf2_tree_integer(t, row, "Max", -1);
    return (least < 0 || (int32_t)level >= least) && (most < 0 || (int32_t)level <= most);
}

static void collect(Sf2Lottery *l, const Sf2Account *a, uint32_t slot)
{
    const char *cancelling = sf2_tree_attribute_or(l->stages, slot, "CancellingItem", "");
    for (uint32_t i = 0u; *cancelling && i < a->item_count; ++i)
        if (a->items[i].count > 0 && !strcmp(a->items[i].name, cancelling)) return;
    if (l->count == SF2_LOTTERY_SLOTS) return;
    for (uint32_t i = 0u; i < l->all_count; ++i) if (l->all[i] == slot) l->amounts[l->count] = l->drawn[i];
    l->slots[l->count++] = slot;
}

void sf2_lottery_slots(Sf2Lottery *l, const Sf2Account *a)
{
    const Sf2Tree *t = l->stages;
    l->count = 0u;
    for (uint32_t c = sf2_tree_child(t, l->node, NULL); c != NONE; c = sf2_tree_next(t, c, NULL)) {
        if (!strcmp(sf2_tree_tag(t, c), "Slot")) collect(l, a, c);
        else if (!strcmp(sf2_tree_tag(t, c), "Level") && fits(t, c, a->level))
            for (uint32_t s = sf2_tree_child(t, c, "Slot"); s != NONE; s = sf2_tree_next(t, s, "Slot")) collect(l, a, s);
    }
}

int64_t sf2_lottery_money(int64_t base, double multiplier)
{
    const int64_t value = (int64_t)((double)base * multiplier);
    if (!value) return 1;
    const int32_t digits = (int32_t)((float)log10((double)(float)value) + 1.0f);
    if (digits == 1) return value;
    const int64_t scale = digits < 3 ? 1 : (int64_t)(float)pow(10.0, (double)(digits - 2));
    int32_t n = (int32_t)(value / scale);
    const int32_t rest = n % 5;
    if (rest) n = rest < 3 ? n - rest : n + 5 - rest;
    return scale * n;
}

/* 0x4a7064a0 */
static int64_t base_money(const Sf2Tree *t, uint32_t level)
{
    const uint32_t all = sf2_tree_child(t, 0u, "MoneyBaseValues");
    for (uint32_t l = all == NONE ? NONE : sf2_tree_child(t, all, "Level"); l != NONE; l = sf2_tree_next(t, l, "Level"))
        if ((int32_t)level >= sf2_tree_integer(t, l, "Min", 0) && (int32_t)level <= sf2_tree_integer(t, l, "Max", 0x7fffffff)) return sf2_tree_long(t, l, "Value", 0);
    return 0;
}

static int64_t amount_of(const Sf2Lottery *l, const Sf2Account *a, uint32_t slot, uint32_t *random)
{
    const Sf2Tree *t = l->stages;
    uint32_t c = sf2_tree_child(t, slot, "Money");
    if (c != NONE) {
        const char *times = sf2_tree_attribute(t, c, "ValueMultiplier");
        return sf2_lottery_money(times ? base_money(l->progress, a->level) : sf2_tree_long(t, c, "Value", 0), times ? strtod(times, NULL) : 1.0);
    }
    c = sf2_tree_child(t, slot, "Currency");
    return c == NONE ? 0 : sf2_forge_currency(t, l->progress, c, a->level, random);
}

int sf2_lottery_open(Sf2Lottery *l, const Sf2Tree *stages, const Sf2Tree *items, const Sf2Tree *progress, const Sf2Account *a, uint32_t fight, uint32_t number,
    uint32_t *random)
{
    const uint32_t r = reward_of(stages, fight, number), node = r == NONE ? NONE : sf2_tree_child(stages, r, "Lottery");
    memset(l, 0, sizeof(*l));
    if (node == NONE) return 0;
    l->stages = stages;
    l->items = items;
    l->progress = progress;
    l->node = node;
    sf2_lottery_slots(l, a);                    /* a thing he has now does not come back while the wheel stands: the first list has every slot */
    l->all_count = l->count;
    for (uint32_t i = 0u; i < l->count; ++i) {
        l->all[i] = l->slots[i];
        l->amounts[i] = l->drawn[i] = amount_of(l, a, l->slots[i], random);
        if (sf2_tree_child(stages, l->slots[i], "Money") != NONE) l->amounts[i] = l->drawn[i] = sf2_coins_up(l->drawn[i], sf2_account_unit(a));     /* 0x4a389f54 */
    }
    return 1;
}

int32_t sf2_lottery_price(uint32_t spins) { return spins > 11u ? 55 : (int32_t)spins * 5; }

int sf2_lottery_spin(Sf2Lottery *l, Sf2Account *a, uint32_t *random, Sf2LotteryPrize *prize)
{
    const Sf2Tree *t = l->stages;
    const int32_t price = sf2_lottery_price(l->spins);
    memset(prize, 0, sizeof(*prize));
    sf2_lottery_slots(l, a);
    if (!l->count || a->bonus < price) return 0;
    a->bonus -= price;
    ++l->spins;
    *random = *random * 1103515245u + 12345u;
    prize->slot = (*random >> 8) % l->count;
    const uint32_t slot = l->slots[prize->slot];
    uint32_t c = sf2_tree_child(t, slot, "Item");
    if (c != NONE) {
        prize->kind = SF2_PRIZE_ITEM;
        prize->name = sf2_tree_attribute_or(t, c, "Name", "");
        prize->amount = sf2_stage_give_thing(t, c, l->items, a) ? 1 : 0;
    } else if ((c = sf2_tree_child(t, slot, "Money")) != NONE) {
        prize->kind = SF2_PRIZE_MONEY;
        prize->name = "Money";
        prize->amount = l->amounts[prize->slot];
        a->money += prize->amount;
    } else if ((c = sf2_tree_child(t, slot, "Currency")) != NONE) {
        prize->kind = SF2_PRIZE_CURRENCY;
        prize->name = sf2_tree_attribute_or(t, c, "Name", "");
        prize->amount = l->amounts[prize->slot];
        sf2_currency_add(a, prize->name, prize->amount);
    }
    return 1;
}
