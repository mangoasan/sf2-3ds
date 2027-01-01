#include "sf2/perk.h"
#include <string.h>

static int valid(Sf2ItemText t) { return t.data || !t.length; }
static int equal(Sf2ItemText a, Sf2ItemText b)
{
    return a.length == b.length && (!a.length || memcmp(a.data, b.data, a.length) == 0);
}
static uint32_t find(const Sf2PerkParameter *p, uint32_t count, Sf2ItemText name)
{
    for (uint32_t i = 0; i < count; ++i)
        if (equal(p[i].name, name)) return i;
    return UINT32_MAX;
}
static Sf2AnimResult validate(const Sf2PerkParameter *p, uint32_t count)
{
    if (!p && count) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0; i < count; ++i) {
        if (!valid(p[i].name) || !valid(p[i].value)) return SF2_ANIM_ARGUMENT;
        if (find(p, i, p[i].name) != UINT32_MAX) return SF2_ANIM_UNSUPPORTED;
    }
    return SF2_ANIM_OK;
}

static int less(Sf2ItemText a, Sf2ItemText b)
{
    size_t length = a.length < b.length ? a.length : b.length;
    int comparison = length ? memcmp(a.data, b.data, length) : 0;
    return comparison < 0 || (comparison == 0 && a.length < b.length);
}

static Sf2AnimResult instance_plan(Sf2PerkInstancePlan *out,
    const Sf2PerkDefinition *definitions, uint32_t count,
    const Sf2PerkRequest *request, Sf2PerkParameter *parameters, size_t capacity,
    int map)
{
    if (!out || !request || (!definitions && count) || !valid(request->name))
        return SF2_ANIM_ARGUMENT;
    if (request->has_set > 1 || request->has_rating > 1 ||
        (!request->has_set && request->parameter_count)) return SF2_ANIM_UNSUPPORTED;
    Sf2AnimResult status = validate(request->parameters, request->parameter_count);
    if (status != SF2_ANIM_OK) return status;
    uint32_t selected = UINT32_MAX;
    for (uint32_t i = 0; i < count; ++i) {
        if (!valid(definitions[i].name)) return SF2_ANIM_ARGUMENT;
        if (selected == UINT32_MAX && equal(definitions[i].name, request->name)) selected = i;
    }
    if (selected == UINT32_MAX) return SF2_ANIM_END;
    const Sf2PerkDefinition *base = definitions + selected;
    if (base->has_rating > 1) return SF2_ANIM_UNSUPPORTED;
    status = validate(base->parameters, base->parameter_count);
    if (status != SF2_ANIM_OK) return status;
    uint64_t needed = base->parameter_count;
    for (uint32_t i = 0; i < request->parameter_count; ++i)
        if (find(base->parameters, base->parameter_count, request->parameters[i].name) == UINT32_MAX)
            ++needed;
    if (needed > UINT32_MAX || needed > SIZE_MAX / sizeof(*parameters) || needed > capacity)
        return SF2_ANIM_RANGE;
    if (needed && !parameters) return SF2_ANIM_ARGUMENT;
    uint32_t written = 0;
    for (uint32_t i = 0; i < base->parameter_count; ++i) {
        uint32_t override = find(request->parameters, request->parameter_count, base->parameters[i].name);
        parameters[written++] = override == UINT32_MAX ? base->parameters[i] :
            (Sf2PerkParameter){base->parameters[i].name, request->parameters[override].value};
    }
    uint32_t appended = written;
    for (uint32_t i = 0; i < request->parameter_count; ++i) {
        if (find(base->parameters, base->parameter_count, request->parameters[i].name) != UINT32_MAX)
            continue;
        uint32_t position = written;
        if (map) {
            while (position > appended && less(request->parameters[i].name, parameters[position - 1].name)) {
                parameters[position] = parameters[position - 1];
                --position;
            }
        }
        parameters[position] = request->parameters[i];
        ++written;
    }
    *out = (Sf2PerkInstancePlan){selected, base->id, request->has_set || request->has_rating,
        request->has_rating && !base->has_rating, written};
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_perk_instance_plan(Sf2PerkInstancePlan *out,
    const Sf2PerkDefinition *definitions, uint32_t count,
    const Sf2PerkRequest *request, Sf2PerkParameter *parameters, size_t capacity)
{
    return instance_plan(out, definitions, count, request, parameters, capacity, 0);
}

Sf2AnimResult sf2_perk_map_instance_plan(Sf2PerkInstancePlan *out,
    const Sf2PerkDefinition *definitions, uint32_t count,
    const Sf2PerkRequest *request, Sf2PerkParameter *parameters, size_t capacity)
{
    if (!request) return SF2_ANIM_ARGUMENT;
    Sf2PerkRequest mapped = *request;
    mapped.has_set = 1;
    return instance_plan(out, definitions, count, &mapped, parameters, capacity, 1);
}

Sf2AnimResult sf2_perk_rating_parameter(Sf2ItemText *out, Sf2ItemText input,
    const Sf2PerkParameter *parameters, uint32_t count)
{
    if (!out || !valid(input)) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult status = validate(parameters, count);
    if (status != SF2_ANIM_OK) return status;
    if (!input.length) return SF2_ANIM_UNSUPPORTED;
    Sf2ItemText result = input;
    if (input.data[0] == '_') {
        ++result.data;
        --result.length;
        uint32_t index = find(parameters, count, result);
        if (index != UINT32_MAX) result = parameters[index].value;
    }
    *out = result;
    return SF2_ANIM_OK;
}
