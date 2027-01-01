#include "sf2/perk_tree.h"

#include <stdio.h>
#include <string.h>

#define NONE SF2_TREE_NONE

/* What was taken at a level is kept as a variable, as PerkHistory of the original save. */
static void key_of(uint32_t level, char out[16]) { snprintf(out, 16, "PerkAt%u", (unsigned)(level % 1000u)); }

uint32_t sf2_perk_step(const Sf2Account *a, const char *name) {
    for (uint32_t i = 0; i < a->perk_count; ++i) if (!strcmp(a->perks[i].name, name)) return a->perks[i].level;
    return 0;
}

uint32_t sf2_perk_rows(const Sf2Tree *t, const Sf2Account *a, Sf2PerkRow *rows, uint32_t capacity) {
    const uint32_t tree = sf2_tree_child(t, 0, "PerkTree");
    uint32_t n = 0;
    int before = 1;                                         /* every row above was passed */
    if (tree == NONE) return 0;
    for (uint32_t l = sf2_tree_child(t, tree, "Level"); l != NONE && n < capacity; l = sf2_tree_next(t, l, "Level")) {
        Sf2PerkRow *row = &rows[n];
        char key[16];
        memset(row, 0, sizeof(*row));
        row->level = (uint32_t)sf2_tree_integer(t, l, "Value", 0);
        key_of(row->level, key);
        const char *taken = sf2_account_variable(a, key);
        const int here = before && !taken && row->level <= a->level;
        for (uint32_t o = sf2_tree_child(t, l, NULL); o != NONE && row->count < SF2_PERK_OPTIONS; o = sf2_tree_next(t, o, NULL)) {
            const uint32_t i = row->count++;
            row->options[i].name = sf2_tree_attribute_or(t, o, "Name", "");
            row->options[i].upgrade = !strcmp(sf2_tree_tag(t, o), "Upgrade");
            const uint32_t have = sf2_perk_step(a, row->options[i].name);
            const int mine = taken && !strcmp(taken, row->options[i].name);
            row->options[i].state = taken ? (mine ? SF2_PERK_LEARNED : SF2_PERK_PASSED) : here && (!row->options[i].upgrade || have) ? SF2_PERK_OPEN : SF2_PERK_CLOSED;
            row->options[i].step = have + (taken ? 0u : 1u);
            if (!row->options[i].step) row->options[i].step = 1u;
        }
        if (!taken) before = 0;
        ++n;
    }
    return n;
}

int sf2_perk_learn(const Sf2Tree *t, Sf2Account *a, uint32_t level, const char *name) {
    Sf2PerkRow rows[64];
    const uint32_t n = sf2_perk_rows(t, a, rows, 64u);
    char key[16];
    for (uint32_t i = 0; i < n; ++i) for (uint32_t o = 0; o < rows[i].count; ++o) {
        if (rows[i].level != level || rows[i].options[o].state != SF2_PERK_OPEN || strcmp(rows[i].options[o].name, name)) continue;
        uint32_t at = 0;
        while (at < a->perk_count && strcmp(a->perks[at].name, name)) ++at;
        if (at == SF2_ACCOUNT_PERKS || strlen(name) >= SF2_NAME || a->variable_count == SF2_ACCOUNT_VARIABLES) return 0;
        if (at == a->perk_count) {
            memset(&a->perks[at], 0, sizeof(a->perks[at]));
            strcpy(a->perks[at].name, name);
            ++a->perk_count;
        }
        ++a->perks[at].level;
        key_of(level, key);
        sf2_account_set(a, key, name);
        return 1;
    }
    return 0;
}

uint32_t sf2_perk_waiting(const Sf2Tree *t, const Sf2Account *a) {
    Sf2PerkRow rows[64];
    const uint32_t n = sf2_perk_rows(t, a, rows, 64u);
    uint32_t open = 0;
    for (uint32_t i = 0; i < n; ++i) {
        char key[16];
        key_of(rows[i].level, key);
        open += rows[i].level <= a->level && !sf2_account_variable(a, key);
    }
    return open;
}

const char *sf2_perk_description(const Sf2Tree *t, const char *name, uint32_t step) {
    const uint32_t all = sf2_tree_child(t, 0, "Perks"), perk = all == NONE ? all : sf2_tree_find(t, all, "Perk", "Name", name);
    if (perk == NONE) return NULL;
    for (uint32_t u = sf2_tree_child(t, perk, "UpgradeLevel"); u != NONE; u = sf2_tree_next(t, u, "UpgradeLevel"))
        if ((uint32_t)sf2_tree_integer(t, u, "Value", 0) == step) return sf2_tree_attribute(t, u, "Description");
    return NULL;
}
