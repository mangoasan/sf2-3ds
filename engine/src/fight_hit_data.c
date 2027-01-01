#include "sf2/fight_hit_data.h"

#include <string.h>

/* Reader of the SFHT file. Freestanding, deterministic, no allocation. */

#define COEFFICIENTS 7u
#define SETTINGS_WORDS (COEFFICIENTS * 3u + 12u)
#define EVENT_WORDS 7u
#define EFFECT_WORDS 3u
#define TARGET_WORDS 3u
#define FORMULA_WORDS 7u
#define CHARGE_WORDS 5u
#define FIGHTER_WORDS 5u
#define ATTRIBUTE_WORDS 3u
#define RULE_WORDS 4u
#define WEAPON_WORDS 6u

typedef struct {
    const uint8_t *at;          /* next word */
    const char *strings;
    uint32_t strings_size;
    uint32_t failed;
} Reader;

/* The arrays _open fills, in the order of the workspace. */
typedef struct {
    Sf2MoveConditionEvent *events;
    Sf2MoveCondition **conditions;
    Sf2FightHitEffectName *effects;
    Sf2PerkRatingAttrShift *targets;
    Sf2PerkRatingAlignFormula *formulas;
    Sf2PerkRatingMagicEntry *charges;
    Sf2PerkRatingIntAttr *attributes;
    Sf2PerkRatingAlignRule *rules;
} Arrays;

static uint32_t checksum(const uint8_t *data, size_t count)
{
    uint32_t crc = 0xffffffffu;
    for (size_t i = 0u; i < count; ++i) {
        crc ^= data[i];
        for (uint32_t k = 0u; k < 8u; ++k) crc = (crc >> 1) ^ (0xedb88320u & (0u - (crc & 1u)));
    }
    return ~crc;
}

static uint32_t word(Reader *r)
{
    uint32_t value;
    memcpy(&value, r->at, 4u);
    r->at += 4u;
    return value;
}

static float number(Reader *r)
{
    const uint32_t value = word(r);
    float f;
    memcpy(&f, &value, 4u);
    return f;
}

static Sf2ItemText text(Reader *r)
{
    const uint32_t offset = word(r), length = word(r);
    if (offset > r->strings_size || length > r->strings_size - offset) {
        r->failed = 1u;
        return (Sf2ItemText){"", 0u};
    }
    return (Sf2ItemText){r->strings + offset, length};
}

static Sf2MoveText move_text(Reader *r)
{
    const Sf2ItemText t = text(r);
    return (Sf2MoveText){t.data, (uint32_t)t.length};
}

static Sf2FightCoefficient coefficient(Reader *r)
{
    Sf2FightCoefficient c;
    c.attribute = text(r);
    c.base = number(r);
    return c;
}

static Sf2AnimResult header(const void *data, size_t size, Sf2FightHitsHeader *h)
{
    if (!data) return SF2_ANIM_ARGUMENT;
    if (size < sizeof(*h)) return SF2_ANIM_TRUNCATED;
    memcpy(h, data, sizeof(*h));
    if (h->magic != SF2_FIGHT_HITS_MAGIC || h->version != SF2_FIGHT_HITS_VERSION) return SF2_ANIM_FORMAT;
    if (h->size != size) return size < h->size ? SF2_ANIM_TRUNCATED : SF2_ANIM_FORMAT;
    if (h->weapon_count > 1u) return SF2_ANIM_FORMAT;
    const uint32_t counts[] = {h->move_count, h->event_count, h->effect_count, h->target_count, h->formula_count,
        h->charge_count, h->attribute_count, h->rule_count};
    for (uint32_t i = 0u; i < sizeof(counts) / sizeof(counts[0]); ++i)
        if (counts[i] > 0xffffu) return SF2_ANIM_FORMAT;
    const size_t words = SETTINGS_WORDS + (h->move_count + 3u) / 4u + (size_t)h->event_count * EVENT_WORDS +
        (size_t)h->effect_count * EFFECT_WORDS + (size_t)h->target_count * TARGET_WORDS +
        (size_t)h->formula_count * FORMULA_WORDS + (size_t)h->charge_count * CHARGE_WORDS +
        SF2_FIGHT_HITS_FIGHTERS * FIGHTER_WORDS + (size_t)h->attribute_count * ATTRIBUTE_WORDS +
        (size_t)h->rule_count * RULE_WORDS + (size_t)h->weapon_count * WEAPON_WORDS;
    return sizeof(*h) + words * 4u + h->strings_size == size ? SF2_ANIM_OK : SF2_ANIM_FORMAT;
}

static void *take(uint8_t *base, size_t *used, size_t count, size_t size)
{
    const size_t at = (*used + 7u) & ~(size_t)7u;
    *used = at + count * size;
    return base ? base + at : NULL;
}

static size_t arrange(Arrays *a, const Sf2FightHitsHeader *h, uint8_t *base)
{
    size_t used = 0u;
    a->events = take(base, &used, h->event_count, sizeof(*a->events));
    a->conditions = take(base, &used, h->event_count, sizeof(*a->conditions));
    a->effects = take(base, &used, h->effect_count, sizeof(*a->effects));
    a->targets = take(base, &used, h->target_count, sizeof(*a->targets));
    a->formulas = take(base, &used, h->formula_count, sizeof(*a->formulas));
    a->charges = take(base, &used, h->charge_count, sizeof(*a->charges));
    a->attributes = take(base, &used, h->attribute_count, sizeof(*a->attributes));
    a->rules = take(base, &used, h->rule_count, sizeof(*a->rules));
    return used;
}

Sf2AnimResult sf2_fight_hits_size(const void *data, size_t size, size_t *workspace)
{
    if (!workspace) return SF2_ANIM_ARGUMENT;
    *workspace = 0u;
    Sf2FightHitsHeader h;
    Sf2AnimResult rc = header(data, size, &h);
    if (rc != SF2_ANIM_OK) return rc;
    Arrays a;
    *workspace = arrange(&a, &h, NULL);
    return SF2_ANIM_OK;
}

static void read_settings(Reader *r, Sf2FightHitData *out)
{
    Sf2FightHitSettings *s = &out->settings;
    s->damage_factor = coefficient(r);
    s->block_damage = coefficient(r);
    s->critical_damage = coefficient(r);
    s->critical_chance = coefficient(r);
    s->lifesteal = coefficient(r);
    s->shock_critical = coefficient(r);
    s->shock_head = coefficient(r);
    s->shock_threshold = number(r);
    s->frame_reduction = number(r);
    s->loosening_delay = (int32_t)word(r);
    s->damage_factor_max = (int32_t)word(r);
    s->block_defense = text(r);
    s->default_defense = text(r);
    s->combo_hits = word(r);
    s->combo_time = word(r);
    s->counter_punches = word(r);
    out->rating.damage_doubling_range_bits = word(r);
}

/* The condition at offset of the SFMV image. */
static Sf2MoveCondition *condition_at(const void *image, const Sf2FightPackHeader *pack, uint32_t offset)
{
    if (offset < sizeof(*pack) || offset % sizeof(void *) || offset > pack->relocations ||
        pack->relocations - offset < sizeof(Sf2MoveCondition)) return NULL;
    Sf2MoveCondition *c = (Sf2MoveCondition *)(uintptr_t)((const uint8_t *)image + offset);
    return c->kind == SF2_MOVE_CONDITION_EVENT ? c : NULL;
}

Sf2AnimResult sf2_fight_hits_open(Sf2FightHitData *out, const Sf2FightPack *pack, const void *image,
    const void *data, size_t size, void *workspace, size_t workspace_size)
{
    if (!out || !pack || !image || !workspace || (uintptr_t)workspace % 8u) return SF2_ANIM_ARGUMENT;
    Sf2FightHitsHeader h;
    Sf2AnimResult rc = header(data, size, &h);
    if (rc != SF2_ANIM_OK) return rc;
    Sf2FightPackHeader of;
    memcpy(&of, image, sizeof(of));
    if (h.pack_checksum != of.checksum || h.move_count != pack->move_count ||
        checksum((const uint8_t *)data + sizeof(h), size - sizeof(h)) != h.checksum) return SF2_ANIM_FORMAT;
    Arrays a;
    if (arrange(&a, &h, workspace) > workspace_size) return SF2_ANIM_RANGE;

    Reader r = {(const uint8_t *)data + sizeof(h), (const char *)data + size - h.strings_size, h.strings_size, 0u};
    Sf2FightHitData d;
    memset(&d, 0, sizeof(d));
    d.rating.perk_aspect_parameter = (Sf2ItemText){"", 0u};
    read_settings(&r, &d);
    d.move_flags = r.at;
    r.at += (size_t)((h.move_count + 3u) / 4u) * 4u;
    for (uint32_t i = 0u; i < h.event_count; ++i) {
        a.conditions[i] = condition_at(image, &of, word(&r));
        a.events[i].type = word(&r);
        a.events[i].negate = word(&r);
        a.events[i].name = move_text(&r);
        a.events[i].type_name = move_text(&r);
        if (!a.conditions[i] || (a.events[i].type != 6u && a.events[i].type != 10u) || a.events[i].negate > 1u) return SF2_ANIM_FORMAT;
    }
    for (uint32_t i = 0u; i < h.effect_count; ++i) {
        a.effects[i].action = word(&r);
        a.effects[i].file = move_text(&r);
    }
    for (uint32_t i = 0u; i < h.target_count; ++i) {
        a.targets[i].name = text(&r);
        a.targets[i].shift_bits = word(&r);
    }
    for (uint32_t i = 0u; i < h.formula_count; ++i) {
        a.formulas[i].name = text(&r);
        a.formulas[i].damage_multiplier_bits = word(&r);
        a.formulas[i].net_damage_bits = word(&r);
        a.formulas[i].min_attr_diff_bits = word(&r);
        a.formulas[i].apply_to = text(&r);
    }
    for (uint32_t i = 0u; i < h.charge_count; ++i) {
        a.charges[i].name = text(&r);
        a.charges[i].base_bits = word(&r);
        a.charges[i].attribute = text(&r);
    }
    uint32_t attributes = 0u, rules = 0u;
    for (uint32_t i = 0u; i < SF2_FIGHT_HITS_FIGHTERS; ++i) {
        Sf2PerkRatingModel *f = &d.fighters[i];
        f->is_player = word(&r);
        d.wears_shock_weapon[i] = word(&r);
        (void)word(&r);
        f->attributes = a.attributes + attributes;
        f->attribute_count = word(&r);
        f->align_rules = a.rules + rules;
        f->align_rule_count = word(&r);
        if (f->attribute_count > h.attribute_count - attributes || f->align_rule_count > h.rule_count - rules)
            return SF2_ANIM_FORMAT;
        attributes += (uint32_t)f->attribute_count;
        rules += (uint32_t)f->align_rule_count;
    }
    if (attributes != h.attribute_count || rules != h.rule_count) return SF2_ANIM_FORMAT;
    for (uint32_t i = 0u; i < h.attribute_count; ++i) {
        a.attributes[i].name = text(&r);
        a.attributes[i].value = (int32_t)word(&r);
    }
    for (uint32_t i = 0u; i < h.rule_count; ++i) {
        a.rules[i].k_bits = word(&r);
        a.rules[i].shift_bits = word(&r);
        a.rules[i].priority = (int32_t)word(&r);
        a.rules[i].mode = word(&r);
    }
    if (h.weapon_count) {
        d.weapon.attribute = text(&r);
        d.weapon.value = (int32_t)word(&r);
        d.weapon.impulse.x = number(&r);
        d.weapon.impulse.y = number(&r);
        d.weapon.impulse.z = number(&r);
    }
    for (uint32_t i = 0u; h.weapon_count && i < SF2_FIGHT_HITS_FIGHTERS; ++i) {
        const size_t first = (size_t)(d.fighters[i].attributes - a.attributes);
        for (size_t k = first; k < first + d.fighters[i].attribute_count; ++k)
            if (a.attributes[k].name.length == d.weapon.attribute.length &&
                !memcmp(a.attributes[k].name.data, d.weapon.attribute.data, d.weapon.attribute.length)) {
                d.weapon_attributes[i] = &a.attributes[k];
                break;
            }
    }
    if (r.failed) return SF2_ANIM_FORMAT;
    d.rating.align_targets = a.targets;
    d.rating.align_target_count = h.target_count;
    d.rating.align_formulas = a.formulas;
    d.rating.align_formula_count = h.formula_count;
    d.rating.magic_entries = a.charges;
    d.rating.magic_entry_count = h.charge_count;
    d.effects = a.effects;
    d.effect_count = h.effect_count;
    d.events = a.events;
    d.conditions = a.conditions;
    d.event_count = h.event_count;
    *out = d;
    return SF2_ANIM_OK;
}

void sf2_fight_hits_bind(Sf2FightHitData *data, uint32_t bound)
{
    for (uint32_t i = 0u; data && i < data->event_count; ++i)
        data->conditions[i]->event = bound ? &data->events[i] : NULL;
}

Sf2MoveText sf2_fight_hits_effect(const Sf2FightHitData *data, const Sf2MoveUpdateAction *action)
{
    for (uint32_t i = 0u; data && action && i < data->effect_count; ++i)
        if (data->effects[i].action == action->id) return data->effects[i].file;
    return (Sf2MoveText){"", 0u};
}

_Static_assert(sizeof(Sf2FightHitsHeader) == 64, "FightHitsHeader layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveConditionEvent) == 24, "MoveConditionEvent ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveCurrentEvent) == 16, "MoveCurrentEvent ARM32");
