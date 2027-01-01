#include "sf2/fight_player.h"

#include <stdlib.h>
#include <string.h>

#include "sf2/quest.h"
#include "sf2/rule_draw.h"
#include "sf2/shop.h"

/* 0x4a4b9c40 -> 0x4a28c194: one of the things of this Type the player has, each with the same chance (the generator is the one of the port). */
static uint32_t acquired(const Sf2Tree *stages, const Sf2Tree *items, uint32_t rule, uint32_t chance, char worn[SF2_SLOTS][SF2_NAME], uint32_t *own, const Sf2Account *account)
{
    const char *type = sf2_tree_attribute_or(stages, rule, "Type", ""), *name = NULL;
    const int32_t slot = sf2_shop_slot(type);
    uint32_t seen = 0u;
    if (slot < 0) return 0u;
    for (uint32_t i = 0u; i < account->item_count; ++i) {
        const uint32_t node = account->items[i].count > 0 ? sf2_item_row(items, account->items[i].name) : SF2_TREE_NONE;
        if (node == SF2_TREE_NONE || strcmp(sf2_tree_attribute_or(items, node, "Type", ""), type)) continue;
        chance = chance * 1664525u + 1013904223u;
        if ((chance >> 8) % ++seen == 0u) name = account->items[i].name;
    }
    if (!name || strlen(name) >= SF2_NAME) return 0u;
    strcpy(worn[slot], name);
    *own = sf2_tree_integer(stages, rule, "NoAttributeChange", 0) ? *own | 1u << slot : *own & ~(1u << slot);
    return 1u;
}

static uint32_t equip(const Sf2Tree *stages, const Sf2Tree *items, uint32_t rules, int one, uint32_t round, uint32_t *random, char worn[SF2_SLOTS][SF2_NAME], uint32_t *own, uint32_t eclipse,
    const Sf2Account *account)
{
    uint32_t count = 0, given = 0;
    for (uint32_t r = sf2_tree_child(stages, rules, NULL); r != SF2_TREE_NONE; r = sf2_tree_next(stages, r, NULL)) ++count;
    if (!count) return 0;
    uint32_t drawn = 0;
    if (one) {
        const int again = !strcmp(sf2_tree_attribute_or(stages, rules, "Refresh", ""), "EachRound");
        drawn = sf2_rule_draw(count, again ? round : 0u, !sf2_tree_integer(stages, rules, "NoDoubles", 0), random);
    }
    count = 0;
    for (uint32_t r = sf2_tree_child(stages, rules, NULL); r != SF2_TREE_NONE; r = sf2_tree_next(stages, r, NULL), ++count) {
        const char *tag = sf2_tree_tag(stages, r);
        if ((one && count != drawn) || !sf2_tree_rule_in_mode(stages, r, eclipse)) continue;
        if (!strcmp(tag, "RandomRule")) given += equip(stages, items, r, 1, round, random, worn, own, eclipse, account);
        else if (!strcmp(tag, "ComplexRule")) given += equip(stages, items, r, 0, round, random, worn, own, eclipse, account);
        else if (account && !strcmp(tag, "RandomAquiredItem") && strcmp(sf2_tree_attribute_or(stages, r, "ApplyTo", "Player"), "Bot"))
            given += acquired(stages, items, r, *random + 2654435761u * round, worn, own, account);
        else if (!strcmp(tag, "EquipItem") && strcmp(sf2_tree_attribute_or(stages, r, "ApplyTo", "Player"), "Bot")) {
            const char *name = sf2_tree_attribute_or(stages, r, "Name", "");
            const uint32_t node = sf2_item_row(items, name);
            const int32_t slot = node == SF2_TREE_NONE ? -1 : sf2_shop_slot(sf2_tree_attribute_or(items, node, "Type", ""));
            if (slot < 0 || strlen(name) >= SF2_NAME) continue;
            strcpy(worn[slot], name);
            *own = sf2_tree_integer(stages, r, "NoAttributeChange", 0) ? *own | 1u << slot : *own & ~(1u << slot);
            ++given;
        }
    }
    return given;
}

uint32_t sf2_fight_player_equip(const Sf2Tree *stages, const Sf2Tree *items, const char *name, uint32_t *random, char worn[SF2_SLOTS][SF2_NAME])
{
    return sf2_fight_player_equip_round(stages, items, name, 0u, random, worn, NULL);
}

uint32_t sf2_fight_player_equip_round(const Sf2Tree *stages, const Sf2Tree *items, const char *name, uint32_t round, uint32_t *random, char worn[SF2_SLOTS][SF2_NAME], uint32_t *own)
{
    return sf2_fight_player_equip_mode(stages, items, name, round, random, worn, own, 0u);
}

uint32_t sf2_fight_player_equip_mode(const Sf2Tree *stages, const Sf2Tree *items, const char *name, uint32_t round, uint32_t *random, char worn[SF2_SLOTS][SF2_NAME], uint32_t *own, uint32_t eclipse)
{
    return sf2_fight_player_equip_owned(stages, items, name, round, random, worn, own, eclipse, NULL);
}

uint32_t sf2_fight_player_equip_owned(const Sf2Tree *stages, const Sf2Tree *items, const char *name, uint32_t round, uint32_t *random, char worn[SF2_SLOTS][SF2_NAME], uint32_t *own, uint32_t eclipse, const Sf2Account *account)
{
    uint32_t battle = SF2_TREE_NONE, given = 0, kept = 0;
    memset(worn, 0, SF2_SLOTS * sizeof(worn[0]));
    const uint32_t fight = sf2_stage_fight(stages, name, &battle);
    const uint32_t from[2] = {battle, fight};
    for (unsigned i = 0; i < 2u; ++i) {
        const uint32_t rules = from[i] == SF2_TREE_NONE ? SF2_TREE_NONE : sf2_tree_child(stages, from[i], "Rules");
        if (rules != SF2_TREE_NONE) given += equip(stages, items, rules, 0, round, random, worn, &kept, eclipse, account);
    }
    if (own) *own = kept;
    return given;
}

int sf2_fight_player_read(Sf2FightPlayer *p, const Sf2Account *a, const char given[SF2_SLOTS][SF2_NAME], const Sf2Tree *items, const Sf2Tree *progress)
{
    return sf2_fight_player_read_own(p, a, given, 0u, items, progress);
}

int sf2_fight_player_read_own(Sf2FightPlayer *p, const Sf2Account *a, const char given[SF2_SLOTS][SF2_NAME], uint32_t own, const Sf2Tree *items, const Sf2Tree *progress)
{
    if (!p || !a || !items || !progress) return 0;
    memset(p, 0, sizeof(*p));
    const uint32_t start = sf2_tree_child(progress, 0, "StartingAttributes"), gain = sf2_tree_child(progress, 0, "LevelAttributeGain");
    if (start == SF2_TREE_NONE || gain == SF2_TREE_NONE) return 0;
    const uint32_t first = progress->nodes[start].attribute, count = progress->nodes[start + 1u].attribute - first;
    if (count > SF2_FIGHT_PLAYER_NAMES) return 0;
    for (uint32_t i = 0; i < count; ++i) {
        const char *name = progress->strings + progress->attributes[first + i].name;
        const Sf2ItemText text = {name, (uint32_t)strlen(name)};
        p->start[i] = (Sf2PerkRatingIntAttr){text, sf2_tree_integer(progress, start, name, 0)};
        p->gain[i] = (Sf2PerkRatingIntAttr){text, sf2_tree_integer(progress, gain, name, 0)};
        for (uint32_t slot = 0; slot < SF2_SLOTS; ++slot) {
            p->worn[slot][i] = (Sf2PerkRatingIntAttr){text, 0};
            const int lent = given && given[slot][0] && !(own & 1u << slot);
            const uint32_t node = sf2_item_row(items, lent ? given[slot] : a->worn[slot]);
            if (node == SF2_TREE_NONE) continue;
            uint32_t upgrade = 0;
            for (uint32_t k = 0; k < a->item_count && !lent; ++k)
                if (!strcmp(a->items[k].name, a->worn[slot])) upgrade = a->items[k].upgrade;
            p->worn[slot][i].value = sf2_item_attribute(items, node, upgrade, name);
        }
    }
    for (uint32_t slot = 0; slot < SF2_SLOTS; ++slot) p->items[slot] = (Sf2FightAttributeList){p->worn[slot], count};
    p->numbers = (Sf2FightPlayerNumbers){{p->start, count}, {p->gain, count}, (int32_t)a->level, p->items, SF2_SLOTS, NULL, 0u};
    return 1;
}
