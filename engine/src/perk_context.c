#include "sf2/perk_context.h"
#include <math.h>
#include <errno.h>
#include <limits.h>
#include <stdlib.h>
#include <string.h>

static int is(Sf2ItemText t, const char *s)
{
    size_t n = strlen(s);
    return t.length == n && (!n || !memcmp(t.data, s, n));
}

static Sf2AnimResult text(Sf2ItemText t, char *out, size_t cap, size_t *n)
{
    if (!t.data && t.length) return SF2_ANIM_ARGUMENT;
    if (t.length >= cap) return SF2_ANIM_RANGE;
    if (t.length) memcpy(out, t.data, t.length);
    out[t.length] = 0; *n = t.length;
    return SF2_ANIM_OK;
}

static float real(uint32_t bits)
{
    float v; memcpy(&v, &bits, 4); return v;
}

static int32_t arm_signed(float x)
{
    if (isnan(x)) return 0;
    if ((double)x >= 2147483647.0) return INT32_MAX;
    if ((double)x <= -2147483648.0) return INT32_MIN;
    return (int32_t)x;
}

Sf2AnimResult sf2_perk_round(uint32_t *bits, const uint32_t *input, int32_t digits, uint32_t mode)
{
    if (!bits || !input) return SF2_ANIM_ARGUMENT;
    if (mode > 3) return SF2_ANIM_RANGE;
    float x = real(*input), factor = (float)pow(10.0, (double)digits);
    float v = mode == 1 ? -x : mode == 3 ? -fabsf(x) : x;
    float y = (float)arm_signed(v * factor) / factor;
    if (mode != 2 && v < y && v < 0.0f) {
        uint32_t neg_bits = 0U - (uint32_t)digits;
        int32_t neg_digits; memcpy(&neg_digits, &neg_bits, 4);
        y = (float)((double)y - pow(10.0, (double)neg_digits));
    }
    if (mode == 1) y = -y;
    if (mode == 3) y = -(y * (x > 0.0f ? 1.0f : -1.0f));
    memcpy(bits, &y, 4); return SF2_ANIM_OK;
}

static Sf2AnimResult argument(Sf2ItemText arg, double *value)
{
    if (!arg.data && arg.length) return SF2_ANIM_ARGUMENT;
    if (arg.length >= 352) return SF2_ANIM_RANGE;
    char text[352];
    if (arg.length) memcpy(text, arg.data, arg.length);
    text[arg.length] = 0; *value = strtod(text, NULL);
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_perk_uniform(uint32_t *state, const uint32_t *scale, uint32_t *bits)
{
    if (!state || !scale || !bits || state == bits || state == scale) return SF2_ANIM_ARGUMENT;
    uint32_t s = (*state * UINT32_C(0x41c64e6d) + UINT32_C(0x3039)) & UINT32_C(0x7fffffff);
    float a = (float)s / 2147483648.0f;
    s = (s * UINT32_C(0x41c64e6d) + UINT32_C(0x3039)) & UINT32_C(0x7fffffff);
    float b = (float)s / 2147483648.0f;
    float v = real(*scale) * (a + b / 2147483648.0f);
    memcpy(bits, &v, 4); *state = s;
    return SF2_ANIM_OK;
}

static Sf2AnimResult selected(const Sf2PerkContext *s, const Sf2PerkStringQuery *q, uint32_t *out)
{
    const Sf2PerkStringNumbers *n = &s->queries.numbers;
    uint32_t i = n->me;
    if (i != UINT32_MAX && (i >= n->actor_count || !n->actors)) return SF2_ANIM_RANGE;
    if (i != UINT32_MAX && is(q->value, "Enemy")) i = n->actors[i].enemy;
    if (i != UINT32_MAX && i >= n->actor_count) return SF2_ANIM_RANGE;
    *out = i; return SF2_ANIM_OK;
}

Sf2AnimResult sf2_perk_hit_base(const Sf2PerkHit *h, uint32_t *bits)
{
    if (!h || !bits) return SF2_ANIM_ARGUMENT;
    float block = 1.0f, critical = 1.0f;
    if (h->block) block = (float)pow(2.0, (double)((float)h->block_attribute * real(h->block_scale)));
    if (h->critical && h->enemy != UINT32_MAX)
        critical = (float)pow(2.0, (double)((float)h->critical_attribute * real(h->critical_scale)));
    float damage = real(h->base_damage) * block * critical;
    memcpy(bits, &damage, 4);
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_perk_context_resolve(void *context,
    const Sf2PerkStringQuery *q, char *out, size_t cap, size_t *n)
{
    if (!context || !q || !out || !n || (!q->name.data && q->name.length) ||
        (!q->property.data && q->property.length) || (!q->value.data && q->value.length))
        return SF2_ANIM_ARGUMENT;
    if (q->kind != 1) return SF2_ANIM_END;
    Sf2PerkContext *s = context;
    double value; int32_t precision = 0;
    if (is(q->name, "UniformFloatRandom")) {
        uint32_t scale = UINT32_C(0x3f800000), bits;
        Sf2AnimResult r = sf2_perk_uniform(&s->random_state, &scale, &bits);
        if (r) return r;
        value = (double)real(bits); precision = 16;
    } else if (is(q->name, "RoundParameter")) {
        if (!s->queries.fight_present) return SF2_ANIM_END;
        uint32_t bits;
        if (is(q->property, "Number")) bits = s->round_number;
        else if (is(q->property, "TimeLeft")) bits = s->time_left;
        else if (is(q->property, "TimePassed")) bits = s->time_passed;
        else if (is(q->property, "RoundTime")) bits = s->round_time;
        else return SF2_ANIM_END;
        int32_t v; memcpy(&v, &bits, 4); value = (double)v;
    } else if (is(q->name, "Hit")) {
        if (!s->queries.fight_present || !s->hit.present) return SF2_ANIM_END;
        const Sf2PerkHit *h = &s->hit;
        if (is(q->property, "Player")) {
            uint32_t i; Sf2AnimResult r = selected(s, q, &i);
            if (r) return r;
            return text(i == h->player ? (Sf2ItemText){"Me", 2} : (Sf2ItemText){"Enemy", 5}, out, cap, n);
        }
        if (is(q->property, "DefenseAttribute")) return text(h->defense_attribute, out, cap, n);
        if (is(q->property, "Animations")) {
            if (!h->animations && h->animation_count) return SF2_ANIM_ARGUMENT;
            size_t total = 0;
            for (uint32_t i = 0; i < h->animation_count; ++i) {
                Sf2ItemText a = h->animations[i];
                if (!a.data && a.length) return SF2_ANIM_ARGUMENT;
                if (total == SIZE_MAX || a.length > SIZE_MAX - total - (i != 0)) return SF2_ANIM_RANGE;
                total += a.length + (i != 0);
            }
            if (total >= cap) return SF2_ANIM_RANGE;
            size_t pos = 0;
            for (uint32_t i = 0; i < h->animation_count; ++i) {
                if (i) out[pos++] = '|';
                if (h->animations[i].length) memcpy(out + pos, h->animations[i].data, h->animations[i].length);
                pos += h->animations[i].length;
            }
            out[pos] = 0; *n = pos; return SF2_ANIM_OK;
        }
        if (is(q->property, "Block")) value = h->block != 0;
        else if (is(q->property, "Critical")) value = h->critical != 0;
        else if (is(q->property, "Shock")) value = h->shock != 0;
        else if (is(q->property, "Damage")) { value = (double)real(h->damage); precision = -1; }
        else if (is(q->property, "BaseDamage")) {
            uint32_t bits;
            Sf2AnimResult r = sf2_perk_hit_base(h, &bits);
            if (r) return r;
            value = (double)real(bits); precision = 7;
        } else return SF2_ANIM_END;
    } else if (is(q->name, "Round")) {
        if ((!q->arguments && q->argument_count)) return SF2_ANIM_ARGUMENT;
        uint32_t mode = 2;
        if (q->argument_count < 1 || q->argument_count > 3)
            return text((Sf2ItemText){"RoundingError", 13}, out, cap, n);
        for (uint32_t i = 0; i < q->argument_count; ++i)
            if (!q->arguments[i].data && q->arguments[i].length) return SF2_ANIM_ARGUMENT;
        if (q->argument_count == 3) {
            if (is(q->arguments[2], "floor")) mode = 0;
            else if (is(q->arguments[2], "ceil")) mode = 1;
            else if (is(q->arguments[2], "trunc")) mode = 2;
            else if (is(q->arguments[2], "inf")) mode = 3;
            else return text((Sf2ItemText){"RoundingError", 13}, out, cap, n);
        }
        double x, digits = 0;
        Sf2AnimResult r = argument(q->arguments[0], &x);
        if (r) return r;
        if (q->argument_count > 1) {
            Sf2ItemText arg = q->arguments[1];
            if (!arg.data && arg.length) return SF2_ANIM_ARGUMENT;
            if (arg.length >= 352) return SF2_ANIM_RANGE;
            char temp[352];
            if (arg.length) memcpy(temp, arg.data, arg.length);
            temp[arg.length] = 0;
            /* Original atoi decimal prefix; refuse overflowing text. */
            errno = 0;
            long v = strtol(temp, NULL, 10);
            if (errno == ERANGE || v < INT32_MIN || v > INT32_MAX) return SF2_ANIM_RANGE;
            digits = (double)v;
        }
        float input = (float)x; uint32_t raw, bits;
        memcpy(&raw, &input, 4);
        r = sf2_perk_round(&bits, &raw, (int32_t)digits, mode);
        if (r) return r;
        value = (double)real(bits); precision = -1;
    } else if (is(q->name, "StringInArray")) {
        /* 4a219140 skips empty fields. Split the rounded value rather than
         * q->arguments: it retains parentheses around negative numbers. */
        Sf2ItemText parts[2] = {{0}}; size_t pos = 0;
        for (uint32_t i = 0; i < 2; ++i) {
            while (pos < q->value.length && q->value.data[pos] == ',') ++pos;
            size_t start = pos;
            while (pos < q->value.length && q->value.data[pos] != ',') ++pos;
            parts[i] = (Sf2ItemText){q->value.data ? q->value.data + start : NULL, pos - start};
        }
        value = 0;
        if (parts[1].length) for (size_t i = 0; i < parts[0].length;) {
            if (parts[0].data[i] == '|') { ++i; continue; }
            size_t start = i;
            while (i < parts[0].length && parts[0].data[i] != '|') ++i;
            if (i - start == parts[1].length && !memcmp(parts[0].data + start, parts[1].data, i - start)) value = 1;
        }
    } else return sf2_perk_queries_resolve(&s->queries, q, out, cap, n);
    return sf2_perk_format_number(&value, precision, out, cap, n);
}
