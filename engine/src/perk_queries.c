#include "sf2/perk_queries.h"
#include <string.h>

static int same(Sf2ItemText a, Sf2ItemText b)
{
    return a.length == b.length && (!a.length || !memcmp(a.data, b.data, a.length));
}

static int is(Sf2ItemText text, const char *name)
{
    return same(text, (Sf2ItemText){name, strlen(name)});
}

static Sf2AnimResult selected(const Sf2PerkQueries *s, const Sf2PerkStringQuery *q, uint32_t *out)
{
    if (s->numbers.actor_count != s->actor_count ||
        (!s->numbers.actors && s->actor_count) || (!s->actors && s->actor_count))
        return SF2_ANIM_ARGUMENT;
    uint32_t index = s->numbers.me;
    if (index == UINT32_MAX) return SF2_ANIM_END;
    if (index >= s->actor_count) return SF2_ANIM_RANGE;
    if (is(q->value, "Enemy")) index = s->numbers.actors[index].enemy;
    if (index == UINT32_MAX) return SF2_ANIM_END;
    if (index >= s->actor_count) return SF2_ANIM_RANGE;
    *out = index;
    return SF2_ANIM_OK;
}

static Sf2AnimResult validate(const Sf2PerkNamedNumber *values, uint32_t count, int unique)
{
    if (!values && count) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0; i < count; ++i) {
        Sf2ItemText name = values[i].name;
        if (!name.data && name.length) return SF2_ANIM_ARGUMENT;
        if (name.length && memchr(name.data, 0, name.length)) return SF2_ANIM_UNSUPPORTED;
        if (unique) for (uint32_t j = 0; j < i; ++j)
            if (same(name, values[j].name)) return SF2_ANIM_FORMAT;
    }
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_perk_queries_resolve(void *context,
    const Sf2PerkStringQuery *q, char *output, size_t capacity, size_t *length)
{
    if (!context || !q || !output || !length || (!q->name.data && q->name.length) ||
        (!q->property.data && q->property.length) || (!q->value.data && q->value.length) ||
        (!q->arguments && q->argument_count)) return SF2_ANIM_ARGUMENT;
    const Sf2PerkQueries *s = context;
    if (q->kind != 1) return SF2_ANIM_END;
    double value;
    int32_t precision = 0;
    if (is(q->name, "CurrentFight")) {
        if (!s->fight_present || !is(q->property, "isRaid")) return SF2_ANIM_END;
        value = s->fight_type == 0x15 ? 1.0 : 0.0;
    } else if (is(q->name, "PlayerAttribute") || is(q->name, "Variable")) {
        uint32_t index;
        Sf2AnimResult status = selected(s, q, &index);
        int variable = is(q->name, "Variable");
        if (status) return variable && status == SF2_ANIM_END ? SF2_ANIM_RANGE : status;
        const Sf2PerkActorQueries *actor = s->actors + index;
        if (!variable && !actor->info_present) return SF2_ANIM_END;
        const Sf2PerkNamedNumber *values = variable ? actor->variables : actor->attributes;
        uint32_t count = variable ? actor->variable_count : actor->attribute_count;
        status = validate(values, count, variable);
        if (status) return status;
        if (variable && !q->argument_count) return SF2_ANIM_RANGE;
        Sf2ItemText name = variable ? q->arguments[0] : q->property;
        if (!name.data && name.length) return SF2_ANIM_ARGUMENT;
        uint32_t bits = 0, found = 0;
        for (uint32_t i = 0; i < count; ++i) if (same(values[i].name, name)) {
            bits = values[i].bits; found = 1; break;
        }
        if (variable) {
            if (!found) {
                if (!capacity) return SF2_ANIM_RANGE;
                output[0] = 0; *length = 0;
                return SF2_ANIM_OK;
            }
            float number; memcpy(&number, &bits, 4);
            value = (double)number; precision = 7;
        } else {
            int32_t number; memcpy(&number, &bits, 4);
            value = (double)number;
        }
    } else return sf2_perk_string_numbers((void *)&s->numbers, q, output, capacity, length);
    return sf2_perk_format_number(&value, precision, output, capacity, length);
}
