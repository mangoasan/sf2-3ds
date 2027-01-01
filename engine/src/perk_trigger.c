#include "sf2/perk_trigger.h"
#include <string.h>
#include <stdlib.h>
#include <limits.h>
#include <math.h>
#include "sf2/perk_context.h"

uint32_t sf2_perk_predicate_result(uint32_t raw, uint32_t invert) {
    return invert ? ((raw ^ 1u) & 255u) : raw;
}
static int text_valid(Sf2ItemText t) { return t.length == 0 || t.data != NULL; }
static int equal(Sf2ItemText a, Sf2ItemText b) {
    return a.length == b.length && (!a.length || !memcmp(a.data, b.data, a.length));
}
static Sf2AnimResult lookup(Sf2PerkEventNamespace *map, const char *key,
                            Sf2PerkNamespaceEntry **out) {
    Sf2ItemText name = {key, strlen(key)};
    if (!map || map->count > map->capacity || (map->capacity && !map->entries))
        return SF2_ANIM_ARGUMENT;
    for (size_t i = 0; i < map->count; ++i) {
        if (!text_valid(map->entries[i].key)) return SF2_ANIM_ARGUMENT;
        if (equal(name, map->entries[i].key)) { *out = &map->entries[i]; return SF2_ANIM_OK; }
    }
    if (map->count == map->capacity) return SF2_ANIM_RANGE;
    Sf2PerkNamespaceEntry *entry = &map->entries[map->count++];
    memset(entry, 0, sizeof(*entry));
    entry->key = name;
    *out = entry;
    return SF2_ANIM_OK;
}
static Sf2AnimResult animation_matches(const Sf2PerkNamespaceEntry *entry,
                                       Sf2ItemText name, uint32_t *out) {
    if (!text_valid(name)) return SF2_ANIM_ARGUMENT;
    *out = 0;
    if (!name.length) { *out = 1; return SF2_ANIM_OK; }
    if (entry->kind == SF2_PERK_NS_NONE) return SF2_ANIM_OK;
    if (entry->kind != SF2_PERK_NS_ANIMATION) return SF2_ANIM_ARGUMENT;
    const Sf2PerkEventAnimation *a = entry->animation;
    if (!a) return SF2_ANIM_OK;
    if (!text_valid(a->name) || (a->count && !a->templates)) return SF2_ANIM_ARGUMENT;
    if (equal(name, a->name)) { *out = 1; return SF2_ANIM_OK; }
    for (size_t i = 0; i < a->count; ++i) {
        if (!text_valid(a->templates[i])) return SF2_ANIM_ARGUMENT;
        if (equal(name, a->templates[i])) { *out = 1; break; }
    }
    return SF2_ANIM_OK;
}
static float as_float(uint32_t bits) { float f; memcpy(&f, &bits, 4); return f; }
static uint32_t float_bits(float f) { uint32_t bits; memcpy(&bits, &f, 4); return bits; }
static int32_t signed_word(uint32_t v) {
    return v <= INT32_MAX ? (int32_t)v : (int32_t)((int64_t)v - 4294967296LL);
}
/* ARM VCVT.S32.F32, including saturation and NaN -> 0. */
static int32_t to_int(float v) {
    if (isnan(v)) return 0;
    if ((double)v >= 2147483647.0) return INT32_MAX;
    if ((double)v <= -2147483648.0) return INT32_MIN;
    return (int32_t)v;
}
typedef struct { Sf2PerkConditionRuntime *runtime; uint32_t selected; } Resolve;
static Sf2AnimResult condition_resolve(void *opaque, const Sf2PerkStringQuery *q,
    char *output, size_t capacity, size_t *length) {
    Resolve *r = opaque;
    return r->runtime->resolve ? r->runtime->resolve(r->runtime->resolve_context,
        r->selected, q, output, capacity, length) : SF2_ANIM_END;
}
static Sf2AnimResult expression(Sf2PerkPredicate *p, Sf2PerkConditionRuntime *r,
    int second, size_t *length) {
    if (!r || !p->condition || !r->first_output || !r->second_output ||
        !r->output_capacity) return SF2_ANIM_ARGUMENT;
    /* Interpreter binding belongs to the parent Perk, not Condition.Player. */
    Resolve resolve = {r, r->owner};
    return sf2_perk_string_run(second ? &p->condition->second : &p->condition->first,
        condition_resolve, &resolve, &r->workspace,
        second ? r->second_output : r->first_output, r->output_capacity, length);
}
static Sf2AnimResult bound_values(Sf2PerkPredicate *p, Sf2PerkConditionRuntime *r) {
    size_t length;
    Sf2AnimResult status = expression(p, r, 0, &length);
    if (status != SF2_ANIM_OK) return status;
    status = expression(p, r, 1, &length);
    if (status != SF2_ANIM_OK) return status;
    p->condition->min_bits = float_bits((float)strtod(r->first_output, NULL));
    p->condition->max_bits = float_bits((float)strtod(r->second_output, NULL));
    return SF2_ANIM_OK;
}
/* Nonempty Namespace is tried BEFORE Player. A miss inserts an empty list,
 * then falls back to the caller's local modifier vector. */
static Sf2AnimResult namespaced_mod(Sf2PerkPredicate *p,
    Sf2PerkConditionRuntime *r, uint32_t *found) {
    *found = 0;
    if (!p->condition) return SF2_ANIM_OK;
    Sf2ItemText ns = p->condition->namespace_name;
    if (!text_valid(ns) || !text_valid(p->name)) return SF2_ANIM_ARGUMENT;
    if (!ns.length) return SF2_ANIM_OK;
    if (!r || !r->namespaces) return SF2_ANIM_ARGUMENT;
    Sf2PerkModifierNamespaces *map = r->namespaces;
    if (map->count > map->capacity || (map->capacity && !map->entries)) return SF2_ANIM_ARGUMENT;
    size_t i;
    for (i = 0; i < map->count; ++i) {
        if (!text_valid(map->entries[i].name)) return SF2_ANIM_ARGUMENT;
        if (equal(map->entries[i].name, ns)) break;
    }
    if (i == map->count) {
        if (i == map->capacity) return SF2_ANIM_RANGE;
        map->entries[i] = (Sf2PerkModifierNamespace){ns, NULL, 0};
        ++map->count;
    }
    const Sf2PerkModifierNamespace *entry = &map->entries[i];
    if (entry->count && !entry->mods) return SF2_ANIM_ARGUMENT;
    for (size_t j = 0; j < entry->count; ++j) {
        if (!text_valid(entry->mods[j])) return SF2_ANIM_ARGUMENT;
        if (equal(p->name, entry->mods[j])) { *found = 1; break; }
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_start_count(Sf2PerkStarts *map,
    const Sf2PerkStartAccount *account, Sf2ItemText name, uint32_t *count) {
    if (!map || !count || !text_valid(name)) return SF2_ANIM_ARGUMENT;
    if (map->count > map->capacity || (map->capacity && !map->entries)) return SF2_ANIM_ARGUMENT;
    size_t i;
    for (i = 0; i < map->count; ++i) {
        if (!text_valid(map->entries[i].name)) return SF2_ANIM_ARGUMENT;
        if (equal(name, map->entries[i].name)) break;
    }
    if (i == map->count) {
        if (!account) return SF2_ANIM_UNSUPPORTED;
        if (account->count && !account->entries) return SF2_ANIM_ARGUMENT;
        if (i == map->capacity) return SF2_ANIM_RANGE;
        uint32_t value = 0;
        for (size_t j = 0; j < account->count; ++j) {
            if (!text_valid(account->entries[j].name)) return SF2_ANIM_ARGUMENT;
            if (equal(name, account->entries[j].name)) {
                value = account->entries[j].count;
                break;
            }
        }
        map->entries[i] = (Sf2PerkStartEntry){name, value};
        ++map->count;
    }
    *count = map->entries[i].count;
    return SF2_ANIM_OK;
}
static Sf2AnimResult perk_start(Sf2PerkPredicate *p, Sf2PerkConditionRuntime *r,
    uint32_t *out) {
    if (!r || !r->actors || r->owner >= r->actor_count) return SF2_ANIM_RANGE;
    const Sf2PerkConditionActor *a = &r->actors[r->owner];
    uint32_t raw = a->is_player & 255u;
    if (!raw) { *out = 1; return SF2_ANIM_OK; }
    /* Failed ModelInfo RTTI returns the retained RAW isPlayer byte. */
    if (!a->player_info) { *out = raw; return SF2_ANIM_OK; }
    uint32_t count;
    Sf2AnimResult status = sf2_perk_start_count(r->starts,r->start_account,p->name,&count);
    if (status != SF2_ANIM_OK) return status;
    *out = signed_word(count) > 0;
    return SF2_ANIM_OK;
}
static Sf2AnimResult condition_run(Sf2PerkPredicate *p,
    const Sf2PerkPredicateContext *c, uint32_t *out) {
    Sf2PerkConditionRuntime *r = c->conditions;
    Sf2PerkConditionData *d = p->condition;
    const Sf2PerkConditionActor *a = NULL;
    Sf2AnimResult status;
    size_t length;
    if (!r || !d) return SF2_ANIM_ARGUMENT;
    if (p->kind == SF2_PERK_CONDITION_START) return perk_start(p, r, out);
    if (p->kind == SF2_PERK_CONDITION_RANDOM || p->kind == SF2_PERK_CONDITION_COMPARE) {
        status = expression(p, r, 0, &length);
        if (status != SF2_ANIM_OK) return status;
        float value = (float)strtod(r->first_output, NULL);
        if (value == 0.0f) {
            double number;
            status = sf2_perk_numeric_text((Sf2ItemText){r->first_output, length},
                r->numeric_scratch, r->numeric_size, &number);
            /* Original invalid/empty RPN can log then dereference an empty
             * stack. Reject it safely; do not fabricate a predicate answer. */
            if (status != SF2_ANIM_OK) return status;
            value = (float)number;
        }
        if (p->kind == SF2_PERK_CONDITION_COMPARE) *out = to_int(value) > 0;
        else {
            uint32_t sample, scale = UINT32_C(0x42c80000);
            status = sf2_perk_uniform(r->random_state, &scale, &sample);
            if (status != SF2_ANIM_OK) return status;
            *out = value * 100.0f > as_float(sample);
        }
        return SF2_ANIM_OK;
    }
    if (!r->actors || p->selected >= r->actor_count) return SF2_ANIM_RANGE;
    a = &r->actors[p->selected];
    if (p->kind == SF2_PERK_CONDITION_ITEM) {
        if (!text_valid(p->name) || !text_valid(d->type) || !text_valid(d->subtype) ||
            (a->item_count && !a->items)) return SF2_ANIM_ARGUMENT;
        *out = 0;
        for (size_t i = 0; i < a->item_count; ++i) {
            const Sf2PerkConditionItem *item = &a->items[i];
            if (!text_valid(item->name) || !text_valid(item->type) || !text_valid(item->subtype))
                return SF2_ANIM_ARGUMENT;
            if ((!d->type.length || equal(d->type, item->type)) &&
                (!d->subtype.length || equal(d->subtype, item->subtype)) &&
                (!p->name.length || equal(p->name, item->name))) { *out = 1; break; }
        }
        return SF2_ANIM_OK;
    }
    if (p->kind == SF2_PERK_CONDITION_INTERVAL) {
        const Sf2PerkLiveIntervals *live = r->live_intervals ? &r->live_intervals[p->selected] : NULL;
        size_t count = live ? live->count : a->interval_count;
        if (!text_valid(p->name) || (count && !(live ? (const void *)live->records : (const void *)a->intervals))) return SF2_ANIM_ARGUMENT;
        if (live && (live->count > live->capacity || live->capacity > SIZE_MAX / sizeof *live->records)) return SF2_ANIM_RANGE;
        uint32_t name = !p->name.length, type = !p->value;
        for (size_t i = 0; i < count; ++i) {
            const Sf2PerkConditionInterval *interval = live ? live->records[i] : &a->intervals[i];
            if (!interval || !text_valid(interval->name)) return SF2_ANIM_ARGUMENT;
            name |= (uint32_t)equal(p->name, interval->name);
            type |= p->value == interval->type;
        }
        *out = name & type; return SF2_ANIM_OK;
    }
    if (p->kind == SF2_PERK_CONDITION_ROUND) {
        status = expression(p, r, 0, &length);
        if (status != SF2_ANIM_OK) return status;
        long number = strtol(r->first_output, NULL, 10);
        int32_t value = number > INT32_MAX ? INT32_MAX : number < INT32_MIN ? INT32_MIN : (int32_t)number;
        *out = value == signed_word(a->round); return SF2_ANIM_OK;
    }
    if (p->kind == SF2_PERK_CONDITION_ANIMATION) {
        if (!text_valid(p->name)) return SF2_ANIM_ARGUMENT;
        *out = 0;
        if (!a->animation) return SF2_ANIM_OK;
        /* Unlike Event's empty Name, this is a literal matcher argument. */
        if (!text_valid(a->animation->name) ||
            (a->animation->count && !a->animation->templates)) return SF2_ANIM_ARGUMENT;
        uint32_t match = (uint32_t)equal(p->name, a->animation->name);
        for (size_t i = 0; !match && i < a->animation->count; ++i) {
            if (!text_valid(a->animation->templates[i])) return SF2_ANIM_ARGUMENT;
            match = (uint32_t)equal(p->name, a->animation->templates[i]);
        }
        if (!match) return SF2_ANIM_OK;
    }
    if (p->kind == SF2_PERK_CONDITION_BULLETS && !text_valid(d->type)) return SF2_ANIM_ARGUMENT;
    Sf2ItemText magic = {"MagicBullet", 11}, raid = {"RaidChargeBullet", 16};
    if (p->kind == SF2_PERK_CONDITION_BULLETS && !equal(d->type, magic) && !equal(d->type, raid)) {
        *out = 0; return SF2_ANIM_OK;
    }
    if (p->kind != SF2_PERK_CONDITION_STYLE) {
        status = bound_values(p, r);
        if (status != SF2_ANIM_OK) return status;
    }
    float minimum = as_float(d->min_bits), maximum = as_float(d->max_bits), value;
    int32_t integer;
    if (p->kind == SF2_PERK_CONDITION_STYLE) integer = signed_word(a->style);
    else if (p->kind == SF2_PERK_CONDITION_COMBO) {
        size_t steps = 0; uint32_t root = p->selected;
        while (r->actors[root].parent != UINT32_MAX) {
            root = r->actors[root].parent;
            if (root >= r->actor_count || ++steps >= r->actor_count) return SF2_ANIM_RANGE;
        }
        integer = signed_word(r->actors[root].combo);
    } else if (p->kind == SF2_PERK_CONDITION_BULLETS) {
        uint32_t mb = r->live_magic ? r->live_magic[p->selected].magic_bullet : a->magic_bullet;
        integer = signed_word(equal(d->type, magic) ? mb : a->raid_bullet);
    } else {
        uint32_t hb = r->live_health ? r->live_health[p->selected].health_bits : a->health_bits;
        uint32_t cb = r->live_magic ? r->live_magic[p->selected].charge_bits : a->charge_bits;
        value = p->kind == SF2_PERK_CONDITION_HEALTH ? as_float(hb) :
            p->kind == SF2_PERK_CONDITION_PAIN ? as_float(a->pain_bits) :
            p->kind == SF2_PERK_CONDITION_CHARGE ? as_float(cb) : (float)signed_word(a->frame);
        *out = !(!d->min_absent && value < minimum) && !(!d->max_absent && value > maximum);
        return SF2_ANIM_OK;
    }
    *out = !(!d->min_absent && integer < to_int(minimum)) && !(!d->max_absent && integer > to_int(maximum));
    return SF2_ANIM_OK;
}
static Sf2AnimResult event_run(Sf2PerkPredicate *p, const Sf2PerkPredicateContext *c,
                               uint32_t *out) {
    const Sf2PerkPredicateEvent *e = c->event;
    const Sf2PerkEventFilter *f = p->filter;
    Sf2PerkNamespaceEntry *v[6];
    Sf2AnimResult status;
    uint32_t raw;
    if (!e) return SF2_ANIM_ARGUMENT;
    if (p->kind >= SF2_PERK_EVENT_ANIMATION && !f) return SF2_ANIM_ARGUMENT;
    if (p->kind == SF2_PERK_EVENT_MOD_EXPIRES) {
        if (!text_valid(f->namespace_name) || !text_valid(e->namespace_name) ||
            !text_valid(p->name)) return SF2_ANIM_ARGUMENT;
        /* Explicit Namespace bypasses both identity and event-code checks. */
        if (f->namespace_name.length) {
            if (!equal(f->namespace_name, e->namespace_name)) { *out = 0; return SF2_ANIM_OK; }
            goto payload;
        }
    }
    if ((p->player == 1 && e->emitter != e->target) ||
        (p->player == 2 && e->emitter == e->target) || e->code != p->value) {
        *out = 0; return SF2_ANIM_OK;
    }
payload:
    if (p->kind == SF2_PERK_EVENT_CODE) { *out = 1; return SF2_ANIM_OK; }
    if (p->kind == SF2_PERK_EVENT_STAGE) {
        *out = !p->parameter || p->parameter == e->stage; return SF2_ANIM_OK;
    }
    if (!e->has_namespace) { *out = 0; return SF2_ANIM_OK; }
    if (p->kind == SF2_PERK_EVENT_FRAME) {
        if (!p->parameter) { *out = 1; return SF2_ANIM_OK; }
        status = lookup(c->event_namespace, "StepFrame", &v[0]);
        if (status != SF2_ANIM_OK) return status;
        if (v[0]->kind != SF2_PERK_NS_NONE && v[0]->kind != SF2_PERK_NS_WORD)
            return SF2_ANIM_ARGUMENT;
        /* Signed 64-bit remainder avoids INT_MIN/-1 C overflow. */
        int64_t frame = v[0]->word & 0x80000000u ? (int64_t)v[0]->word - 4294967296LL : v[0]->word;
        int64_t step = p->parameter & 0x80000000u ? (int64_t)p->parameter - 4294967296LL : p->parameter;
        *out = frame % step == 0; return SF2_ANIM_OK;
    }
    if (p->kind == SF2_PERK_EVENT_ANIMATION) {
        status = lookup(c->event_namespace, "Animation", &v[0]);
        return status == SF2_ANIM_OK ? animation_matches(v[0], p->name, out) : status;
    }
    if (p->kind == SF2_PERK_EVENT_MOD_EXPIRES) {
        status = lookup(c->event_namespace, "ModExpires", &v[0]);
        if (status != SF2_ANIM_OK) return status;
        status = lookup(c->event_namespace, "ParentPerk", &v[1]);
        if (status != SF2_ANIM_OK) return status;
        if (v[1]->kind != SF2_PERK_NS_NONE && v[1]->kind != SF2_PERK_NS_PERK)
            return SF2_ANIM_ARGUMENT;
        raw = v[1]->word == f->parent_perk;
        if (v[0]->kind == SF2_PERK_NS_NONE) raw = 0;
        else if (v[0]->kind != SF2_PERK_NS_TEXT || !text_valid(v[0]->text))
            return SF2_ANIM_ARGUMENT;
        else if (p->name.length) raw = raw && (uint32_t)equal(p->name, v[0]->text);
        *out = raw; return SF2_ANIM_OK;
    }
    if (p->kind == SF2_PERK_EVENT_HIT) {
        static const char *const keys[] = {"Animation", "Defense", "Critical", "Shock", "Block", "Damage"};
        static const uint32_t kinds[] = {SF2_PERK_NS_ANIMATION, SF2_PERK_NS_TEXT,
            SF2_PERK_NS_BYTE, SF2_PERK_NS_BYTE, SF2_PERK_NS_BYTE, SF2_PERK_NS_FLOAT};
        for (size_t i = 0; i < 6; ++i) {
            status = lookup(c->event_namespace, keys[i], &v[i]);
            if (status != SF2_ANIM_OK) return status;
            if (i && v[i]->kind != kinds[i]) return SF2_ANIM_ARGUMENT;
        }
        if (!text_valid(p->name) || !text_valid(v[1]->text)) return SF2_ANIM_ARGUMENT;
        raw = !p->name.length || equal(p->name, v[1]->text);
        if (raw) {
            status = animation_matches(v[0], f->animation, &raw);
            if (status != SF2_ANIM_OK) return status;
        }
        raw = raw && ((f->critical & 0x80000000u) || f->critical == (v[2]->word & 255u)) &&
            ((f->shock & 0x80000000u) || f->shock == (v[3]->word & 255u)) &&
            ((f->block & 0x80000000u) || f->block == (v[4]->word & 255u));
        float damage = as_float(v[5]->word), min = as_float(f->damage_min_bits), max = as_float(f->damage_max_bits);
        /* ARM rejects only ordered damage<min / damage>max. Unordered
         * comparisons pass, including NaN damage or a NaN bound. */
        *out = raw && !(min > -1.0f && damage < min) && !(max > -1.0f && damage > max);
        return SF2_ANIM_OK;
    }
    return SF2_ANIM_UNSUPPORTED;
}
static Sf2AnimResult run(Sf2PerkPredicate *p, const Sf2PerkPredicateContext *c,
                         uint32_t *out, unsigned depth) {
    uint32_t raw = 0, selected;
    if (!p || !c || !out || depth >= 32 || (c->actor_count && !c->actors) ||
        (c->mod_count && !c->mods)) return SF2_ANIM_ARGUMENT;
    if (p->kind < 1 || p->kind > 23) return SF2_ANIM_UNSUPPORTED;
    if (p->kind <= SF2_PERK_EVENT_FRAME ||
        (p->kind >= SF2_PERK_EVENT_ANIMATION && p->kind <= SF2_PERK_EVENT_MOD_EXPIRES)) {
        Sf2AnimResult status = event_run(p, c, &raw);
        if (status != SF2_ANIM_OK) return status;
    } else {
        if (p->kind == SF2_PERK_CONDITION_START) return condition_run(p, c, out);
        if (p->kind == SF2_PERK_CONDITION_MOD) {
            Sf2AnimResult status = namespaced_mod(p, c->conditions, &raw);
            if (status != SF2_ANIM_OK) return status;
            if (raw) { *out = raw; return SF2_ANIM_OK; }
        }
        selected = c->me;
        if (p->player == 2) {
            if (selected >= c->actor_count) return SF2_ANIM_RANGE;
            selected = c->actors[selected].enemy;
        } else if (p->player != 1) {
            if (p->kind != SF2_PERK_CONDITION_OPERATOR &&
                p->kind != SF2_PERK_CONDITION_RANDOM && p->kind != SF2_PERK_CONDITION_COMPARE) {
                *out = 0; return SF2_ANIM_OK;
            }
            selected = p->selected;
        }
        int actor_optional = (p->kind == SF2_PERK_CONDITION_MOD ||
            p->kind == SF2_PERK_CONDITION_OPERATOR ||
            p->kind == SF2_PERK_CONDITION_RANDOM ||
            p->kind == SF2_PERK_CONDITION_COMPARE);
        if (p->player == 1 || p->player == 2) {
            if (selected >= c->actor_count && !(actor_optional && p->player == 1 && selected == UINT32_MAX))
                return SF2_ANIM_RANGE;
            p->selected = selected;
        }
        switch (p->kind) {
        case SF2_PERK_CONDITION_AREA: raw = c->actors[selected].area & 255u; break;
        case SF2_PERK_CONDITION_STAGE: raw = !p->value || c->actors[selected].stage == p->value; break;
        case SF2_PERK_CONDITION_MOD:
            if (!text_valid(p->name)) return SF2_ANIM_ARGUMENT;
            for (size_t i = 0; i < c->mod_count; ++i) {
                if (!text_valid(c->mods[i])) return SF2_ANIM_ARGUMENT;
                if (equal(p->name, c->mods[i])) { raw = 1; break; }
            }
            break;
        case SF2_PERK_CONDITION_OPERATOR:
            if (p->count && !p->children) return SF2_ANIM_ARGUMENT;
            raw = p->value != 1;
            for (size_t i = 0; i < p->count; ++i) {
                uint32_t child;
                Sf2AnimResult status = run(&p->children[i], c, &child, depth + 1);
                if (status != SF2_ANIM_OK) return status;
                child = sf2_perk_predicate_result(child, p->children[i].invert);
                if (p->value == 2 && !child) { raw = 0; break; }
                if (p->value == 1 && child) { raw = 1; break; }
            }
            break;
        default: {
            Sf2AnimResult status = condition_run(p, c, &raw);
            if (status != SF2_ANIM_OK) return status;
            break;
        }
        }
    }
    *out = raw;
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_predicate_run(Sf2PerkPredicate *p,
    const Sf2PerkPredicateContext *c, uint32_t *raw) { return run(p, c, raw, 0); }
static Sf2AnimResult fold(Sf2PerkPredicate *p, size_t count,
    const Sf2PerkPredicateContext *c, uint32_t *result, int events) {
    if (!result || !c || (count && !p)) return SF2_ANIM_ARGUMENT;
    for (size_t i = 0; i < count; ++i) {
        uint32_t raw;
        Sf2AnimResult status = run(&p[i], c, &raw, 0);
        if (status != SF2_ANIM_OK) return status;
        raw = sf2_perk_predicate_result(raw, p[i].invert);
        if ((events && raw) || (!events && !raw)) { *result = events ? 1u : 0u; return SF2_ANIM_OK; }
    }
    *result = events ? 0u : 1u;
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_trigger_events(Sf2PerkPredicate *p, size_t n,
    const Sf2PerkPredicateContext *c, uint32_t *r) { return fold(p, n, c, r, 1); }
Sf2AnimResult sf2_perk_trigger_conditions(Sf2PerkPredicate *p, size_t n,
    const Sf2PerkPredicateContext *c, uint32_t *r) { return fold(p, n, c, r, 0); }
