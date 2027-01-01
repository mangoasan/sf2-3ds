#include "sf2/fight_attributes.h"

#include <string.h>

/* SF2 1.9.38 0x4a6d559c and 0x4a4ad378 for the player. Sums wrap as the
 * original's 32-bit integers do. */

static int same(Sf2ItemText a, Sf2ItemText b)
{
    return a.length == b.length && (!a.length || !memcmp(a.data, b.data, a.length));
}

static int valid(const Sf2FightAttributeList *l) { return l->values || !l->count; }

/* 0x4a251f5c: the first value of that name, 0 without one. */
static uint32_t value_of(const Sf2FightAttributeList *l, Sf2ItemText name)
{
    for (uint32_t i = 0u; i < l->count; ++i)
        if (same(l->values[i].name, name)) return (uint32_t)l->values[i].value;
    return 0u;
}

/* vcvt.s32.f32: towards zero, saturating, 0 for NaN. */
static int32_t whole(float v)
{
    if (v != v) return 0;
    if (v >= 2147483648.0f) return INT32_MAX;
    if (v <= -2147483648.0f) return INT32_MIN;
    return (int32_t)v;
}

Sf2AnimResult sf2_fight_player_attributes(Sf2FightHitData *d, uint32_t fighter, const Sf2FightPlayerNumbers *p)
{
    if (!d || !p || fighter >= SF2_FIGHT_HITS_FIGHTERS || !valid(&p->start) || !valid(&p->gain) ||
        (!p->items && p->item_count) || (!p->rules && p->rule_count)) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0u; i < p->item_count; ++i)
        if (!valid(&p->items[i])) return SF2_ANIM_ARGUMENT;
    const Sf2PerkRatingModel *f = &d->fighters[fighter];
    for (size_t k = 0u; k < f->attribute_count; ++k) {
        /* The rows are in the caller's workspace of _open (sf2/fight_hit_data.h). */
        Sf2PerkRatingIntAttr *row = (Sf2PerkRatingIntAttr *)(uintptr_t)&f->attributes[k];
        uint32_t total = 0u;
        for (uint32_t i = 0u; i < p->item_count; ++i) total += value_of(&p->items[i], row->name);
        total += value_of(&p->start, row->name);
        total += value_of(&p->gain, row->name) * (uint32_t)p->level;
        int32_t value;
        memcpy(&value, &total, sizeof(value));
        for (uint32_t i = 0u; i < p->rule_count; ++i)
            if (same(p->rules[i].name, row->name)) value = whole((float)value + p->rules[i].value);
        row->value = value;
    }
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_session_set_attributes(Sf2FightSession *s, uint32_t fighter, const Sf2FightPlayerNumbers *p)
{
    if (!s || !s->struck || s->failed || s->frames) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = sf2_fight_player_attributes(&s->hit_data, fighter, p);
    if (rc == SF2_ANIM_OK && s->armed && s->weapons.fighters[fighter].attribute)
        s->weapons.fighters[fighter].full = s->weapons.fighters[fighter].attribute->value;
    return rc;
}
