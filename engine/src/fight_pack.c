#include "sf2/fight_pack.h"

#include <string.h>

/* Loader of the SFMV image. Freestanding, deterministic, no allocation. */

static uint32_t checksum(const uint8_t *data, size_t count)
{
    static const uint32_t table[16] = {
        0x00000000u, 0x1db71064u, 0x3b6e20c8u, 0x26d930acu, 0x76dc4190u, 0x6b6b51f4u, 0x4db26158u, 0x5005713cu,
        0xedb88320u, 0xf00f9344u, 0xd6d6a3e8u, 0xcb61b38cu, 0x9b64c2b0u, 0x86d3d2d4u, 0xa00ae278u, 0xbdbdf21cu};
    uint32_t crc = 0xffffffffu;
    for (size_t i = 0u; i < count; ++i) {
        crc ^= data[i];
        crc = (crc >> 4) ^ table[crc & 15u];
        crc = (crc >> 4) ^ table[crc & 15u];
    }
    return ~crc;
}

static Sf2AnimResult relocate(uint8_t *image, const Sf2FightPackHeader *h)
{
    const size_t width = sizeof(void *);
    uint32_t previous = 0u;
    for (uint32_t i = 0u; i < h->relocation_count; ++i) {
        uint32_t at;
        uintptr_t value;
        memcpy(&at, image + h->relocations + i * 4u, 4u);
        if (at < sizeof(*h) || at % width || at > h->relocations - width || (i && at <= previous))
            return SF2_ANIM_FORMAT;
        previous = at;
        memcpy(&value, image + at, width);
        if (value < sizeof(*h) || value >= h->relocations) return SF2_ANIM_FORMAT;
        value += (uintptr_t)image;
        memcpy(image + at, &value, width);
    }
    return SF2_ANIM_OK;
}

static uint32_t larger(uint32_t a, uint32_t b) { return a > b ? a : b; }

/* Opens the readers and measures what playing the Moves needs. */
static Sf2AnimResult finish(Sf2FightPack *p)
{
    for (uint32_t i = 0u; i < p->clip_count; ++i) {
        Sf2Animation *clip = &p->clips[i];
        if (!clip->data) continue;              /* sf2_fight_pack_give_clip */
        Sf2AnimResult rc = sf2_anim_open(clip, clip->data, clip->size);
        if (rc != SF2_ANIM_OK) return rc;
    }
    for (uint32_t i = 0u; i < p->attack_count; ++i) {
        Sf2Attacks *set = &p->attacks[i];
        Sf2AnimResult rc = sf2_attacks_open(set, set->data, set->size);
        if (rc != SF2_ANIM_OK) return rc;
        uint32_t parts = 0u;
        for (uint32_t a = 0u; a < set->attack_count; ++a) {
            Sf2Attack attack;
            rc = sf2_attack_at(set, a, &attack);
            if (rc != SF2_ANIM_OK) return rc;
            parts += attack.parts.count;
        }
        p->list_capacity = larger(p->list_capacity, parts);
    }
    for (uint32_t i = 0u; i < p->move_count; ++i) {
        const Sf2FightMove *m = &p->moves[i];
        if (!m->update || !m->pose || !m->update->select.play || !m->update->select.play->fields ||
            !m->names.count || !p->registry[i])
            return SF2_ANIM_FORMAT;
        const Sf2ModelAnimationMove *play = m->update->select.play->fields;
        if (play->id != i + 1u || play->end_frame < play->first_frame || m->pose->interval_count > 0xffffu)
            return SF2_ANIM_FORMAT;
        p->working_frames = larger(p->working_frames, play->end_frame - play->first_frame + 3u);
        p->max_nodes = larger(p->max_nodes, play->node_count);
        p->curve_samples = larger(p->curve_samples, (uint32_t)play->mid_frames + 1u);
        p->list_capacity = larger(p->list_capacity, larger(m->pose->interval_count, m->pose->action_count));
    }
    if (!p->stance || p->stance > p->move_count || !p->loadout || !p->delays || !p->list_capacity)
        return SF2_ANIM_FORMAT;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_pack_open(Sf2FightPack **out, void *image, size_t size)
{
    static const uint32_t layouts[SF2_FIGHT_PACK_LAYOUTS] = {
        (uint32_t)sizeof(Sf2FightPack), (uint32_t)sizeof(Sf2FightMove), (uint32_t)sizeof(Sf2MoveUpdateMove),
        (uint32_t)sizeof(Sf2MoveSoundAction), (uint32_t)sizeof(Sf2MovePointMove), (uint32_t)sizeof(Sf2MovePointPair),
        (uint32_t)sizeof(Sf2MoveCondition), (uint32_t)sizeof(Sf2MoveProducerMove)};
    if (!out) return SF2_ANIM_ARGUMENT;
    *out = NULL;
    if (!image || (uintptr_t)image % 8u) return SF2_ANIM_ARGUMENT;
    if (size < sizeof(Sf2FightPackHeader)) return SF2_ANIM_TRUNCATED;
    Sf2FightPackHeader h;
    memcpy(&h, image, sizeof(h));
    if (h.magic != SF2_FIGHT_PACK_MAGIC || h.version != SF2_FIGHT_PACK_VERSION) return SF2_ANIM_FORMAT;
    if (h.size != size) return SF2_ANIM_TRUNCATED;
    if (h.pointer_size != sizeof(void *) || memcmp(h.layouts, layouts, sizeof(layouts))) return SF2_ANIM_UNSUPPORTED;
    if (h.relocations % 4u || h.relocations > size || (size - h.relocations) / 4u != h.relocation_count ||
        (size - h.relocations) % 4u || h.relocations < sizeof(h) + sizeof(Sf2FightPack) || h.root < sizeof(h) ||
        h.root % 8u || h.root > h.relocations - sizeof(Sf2FightPack))
        return SF2_ANIM_FORMAT;
    uint8_t *bytes = image;
    if (checksum(bytes + sizeof(h), size - sizeof(h)) != h.checksum) return SF2_ANIM_FORMAT;
    memset(bytes, 0, 4u);                       /* from here on the image is consumed */
    Sf2AnimResult rc = relocate(bytes, &h);
    if (rc != SF2_ANIM_OK) return rc;
    Sf2FightPack *pack = (Sf2FightPack *)(void *)(bytes + h.root);
    rc = finish(pack);
    if (rc == SF2_ANIM_OK) *out = pack;
    return rc;
}

Sf2AnimResult sf2_fight_pack_give_clip(Sf2FightPack *pack, uint32_t n, const void *data)
{
    if (!pack) return SF2_ANIM_ARGUMENT;
    if (n >= pack->clip_count) return SF2_ANIM_RANGE;
    Sf2Animation *clip = &pack->clips[n];
    const size_t size = clip->size;
    const Sf2AnimResult rc = data ? sf2_anim_open(clip, data, size) : SF2_ANIM_OK;
    if (!data || rc != SF2_ANIM_OK) *clip = (Sf2Animation){NULL, size, 0u, 0u};
    return rc;
}

Sf2AnimResult sf2_fight_pack_choose(Sf2FightPack *pack, Sf2FightPackLoadouts *l, uint32_t a, uint32_t b)
{
    if (!pack || !l) return SF2_ANIM_ARGUMENT;
    if (!l->all) {
        l->all = pack->loadout;
        l->count = pack->loadout_count;
        l->unarmed = pack->unarmed;
    }
    if (!l->unarmed || a >= l->unarmed || b >= l->unarmed || l->count < 2u * l->unarmed) return SF2_ANIM_RANGE;
    const uint32_t numbers[4] = {a, b, a + l->unarmed, b + l->unarmed};
    for (uint32_t i = 0u; i < 4u; ++i) l->chosen[i] = l->all[numbers[i]];
    pack->loadout = l->chosen;
    pack->loadout_count = 4u;
    pack->unarmed = 2u;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_pack_choose_child(Sf2FightPack *pack, Sf2FightPackLoadouts *l, uint32_t child, uint32_t *number)
{
    if (!pack || !l || !number || pack->loadout != l->chosen) return SF2_ANIM_ARGUMENT;
    if (child >= l->count || pack->loadout_count >= SF2_FIGHT_PACK_CHOSEN) return SF2_ANIM_RANGE;
    *number = pack->loadout_count;
    l->chosen[pack->loadout_count++] = l->all[child];
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_pack_choose_more(Sf2FightPack *pack, Sf2FightPackLoadouts *l, uint32_t fighter, uint32_t from)
{
    if (!pack || !l || pack->loadout != l->chosen || fighter > 1u) return SF2_ANIM_ARGUMENT;
    if (from >= l->count) return SF2_ANIM_RANGE;
    const Sf2MoveLockContext *more = &l->all[from];
    for (uint32_t n = fighter; n < 4u; n += 2u) {
        Sf2MoveLockContext *c = &l->chosen[n];
        uint32_t count = c->item_count;
        if (count > SF2_FIGHT_PACK_ITEMS) return SF2_ANIM_RANGE;
        for (uint32_t i = 0u; i < count; ++i) l->items[n][i] = c->items[i];
        for (uint32_t i = 0u; i < more->item_count; ++i) {
            const Sf2MoveText type = more->items[i].type;
            uint32_t k = 0u;
            while (k < count && (l->items[n][k].type.length != type.length || memcmp(l->items[n][k].type.data, type.data, type.length))) ++k;
            if (k < count) continue;
            if (count == SF2_FIGHT_PACK_ITEMS) return SF2_ANIM_RANGE;
            l->items[n][count++] = more->items[i];
        }
        c->items = l->items[n];
        c->item_count = count;
    }
    return SF2_ANIM_OK;
}

static Sf2AnimResult add_perk(Sf2MoveTextList *his, Sf2MoveText *own, Sf2MoveText perk)
{
    uint32_t k = 0u;
    while (k < his->count && (his->items[k].length != perk.length || memcmp(his->items[k].data, perk.data, perk.length))) ++k;
    if (k < his->count) return SF2_ANIM_OK;
    if (his->count >= SF2_FIGHT_PACK_PERKS) return SF2_ANIM_RANGE;
    if (his->items != own)
        for (k = 0u; k < his->count; ++k) own[k] = his->items[k];
    own[his->count] = perk;
    his->items = own;
    ++his->count;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_pack_choose_perk(Sf2FightPack *pack, Sf2FightPackLoadouts *l, uint32_t fighter, Sf2MoveText perk)
{
    if (!pack || !l || pack->loadout != l->chosen || fighter > 1u || !perk.data || !perk.length) return SF2_ANIM_ARGUMENT;
    for (uint32_t n = fighter; n < 4u; n += 2u) {
        Sf2AnimResult rc = add_perk(&l->chosen[n].perks, l->perks[n], perk);
        if (rc == SF2_ANIM_OK) rc = add_perk(&l->chosen[n ^ 1u].enemy_perks, l->against[n ^ 1u], perk);
        if (rc != SF2_ANIM_OK) return rc;
    }
    return SF2_ANIM_OK;
}

static void reset_point(Sf2MovePoint *point)
{
    sf2_move_point_unbind(point);
    memset(point->base, 0, sizeof(point->base));
}

static void reset_conditions(const Sf2MoveCondition *const *conditions, uint32_t count)
{
    for (uint32_t i = 0u; i < count; ++i) {
        const Sf2MoveCondition *c = conditions[i];
        reset_conditions(c->children, c->child_count);
        if ((c->kind == 2u || c->kind == 0x16u) && c->points) {        /* Distance, Direction */
            Sf2MovePointPair *pair = (Sf2MovePointPair *)(uintptr_t)c->points;
            reset_point(&pair->a);
            reset_point(&pair->b);
        }
    }
}

static void reset_events(Sf2MoveProducerEventSpec *events, uint32_t count)
{
    for (uint32_t i = 0u; i < count; ++i) events[i].linked_model = NULL;
}

void sf2_fight_pack_reset(Sf2FightPack *pack)
{
    if (!pack) return;
    for (uint32_t i = 0u; i < pack->action_count; ++i) pack->actions[i].action.linked_model = NULL;
    for (uint32_t i = 0u; i < pack->move_count; ++i) {
        const Sf2MovePointMove *m = (const Sf2MovePointMove *)(const void *)pack->registry[i];
        Sf2MoveAlignNodes *nodes = m->registry.nodes;
        if (nodes) nodes->pivot = nodes->pivot_mirror = nodes->position = nodes->position_mirror = -1;
        reset_events(m->registry.move->events, m->registry.move->event_count);
        reset_conditions(m->registry.move->conditions, m->registry.move->condition_count);
        reset_conditions(m->tactics, m->tactic_count);
        for (uint32_t p = 0u; p < m->point_count; ++p) reset_point(m->points[p]);
    }
    for (uint32_t i = 0u; i < pack->trigger_count; ++i) {
        const Sf2MovePointTrigger *t = (const Sf2MovePointTrigger *)(const void *)pack->triggers[i];
        reset_events(t->registry.trigger->events, t->registry.trigger->event_count);
        reset_conditions(t->registry.trigger->conditions, t->registry.trigger->condition_count);
        for (uint32_t p = 0u; p < t->point_count; ++p) reset_point(t->points[p]);
    }
}

uint32_t sf2_fight_pack_find(const Sf2FightPack *pack, const char *name)
{
    if (!pack || !name) return 0u;
    const size_t length = strlen(name);
    for (uint32_t i = 0u; i < pack->move_count; ++i) {
        const Sf2MoveText *text = pack->moves[i].names.items;
        if (text->length == length && !memcmp(text->data, name, length)) return i + 1u;
    }
    return 0u;
}

Sf2AnimResult sf2_fight_pack_directions(const Sf2FightPack *pack, const void *image,
    const void *data, size_t size, Sf2MoveSetDirection *out, uint32_t capacity)
{
    if (!pack || !image || !data || !out) return SF2_ANIM_ARGUMENT;
    if (pack->move_count > capacity) return SF2_ANIM_RANGE;
    Sf2FightPackHeader header;
    Sf2FightDirectionsHeader h;
    memcpy(&header, image, sizeof(header));
    if (size < sizeof(h)) return SF2_ANIM_TRUNCATED;
    memcpy(&h, data, sizeof(h));
    if (h.magic != SF2_FIGHT_DIRECTIONS_MAGIC || h.version != SF2_FIGHT_DIRECTIONS_VERSION ||
        h.move_count != pack->move_count || h.pack_checksum != header.checksum ||
        size != sizeof(h) + h.move_count) return SF2_ANIM_FORMAT;
    const uint8_t *turns = (const uint8_t *)data + sizeof(h);
    for (uint32_t i = 0u; i < h.move_count; ++i) {
        const Sf2MovePointMove *move = (const Sf2MovePointMove *)(const void *)pack->registry[i];
        if (turns[i] >= SF2_FIGHT_TURN_COUNT || move->point_count < 2u) return SF2_ANIM_FORMAT;
        out[i] = (Sf2MoveSetDirection){NULL, NULL, 0u};
        if (turns[i] != SF2_FIGHT_TURN_NONE)
            out[i] = (Sf2MoveSetDirection){move->points[0], move->points[1], (uint32_t)turns[i] - 1u};
    }
    return SF2_ANIM_OK;
}

_Static_assert(sizeof(Sf2FightDirectionsHeader) == 16, "FightDirectionsHeader layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveSetDirection) == 12, "MoveSetDirection ARM32");
_Static_assert(sizeof(Sf2FightPackHeader) == 64, "FightPackHeader layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightPack) == 80, "FightPack ARM32");
