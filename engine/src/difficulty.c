#include "sf2/difficulty.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

#include "sf2/pow2.h"
#include "sf2/quest.h"
#include "sf2/shop.h"

/* SF2 1.9.38 0x4a2a7114 and what it calls. A statement has one product or one sum, so that no compiler joins two into a fused
 * one: the original rounds every step. */

static uint32_t bits(float f)
{
    uint32_t w;
    memcpy(&w, &f, 4u);
    return w;
}

static float number(uint32_t w)
{
    float f;
    memcpy(&f, &w, 4u);
    return f;
}

/* ------------------------------------------------------------ the library of the original */

/* 0x4a7a3838 scalbnf for a normal x in [0.5, 2]; as in pow2.c. */
static float scale(float x, int32_t n)
{
    const uint32_t w = bits(x);
    const int32_t k = (int32_t)(w >> 23) + n;
    if (k > 0xfe) return 1.0e+30f * 1.0e+30f;
    if (k > 0) return number((w & 0x807fffffu) | ((uint32_t)k << 23));
    if (k <= -23) return 1.0e-30f * 1.0e-30f;
    return number((w & 0x807fffffu) | ((uint32_t)(k + 25) << 23)) * 2.98023223877e-08f;
}

/* 0x4a7a1338 (fdlibm e_powf) for a normal x above 1 and y <= 0: the only call with another base than 2. */
static float power(float x, float y)
{
    static const float bp[2] = {1.0f, 1.5f}, dp_h[2] = {0.0f, 5.84960938e-01f}, dp_l[2] = {0.0f, 1.56322085e-06f};
    const uint32_t hy = bits(y), iy = hy & 0x7fffffffu;
    if (!iy) return 1.0f;
    if (iy > 0x7f800000u) return x + y;
    if (iy > 0x4d000000u) return 0.0f;
    if (iy == 0x3f800000u) return 1.0f / x;

    /* log2(x) = t1 + t2 */
    uint32_t ix = bits(x);
    int32_t n = (int32_t)(ix >> 23) - 127;
    const uint32_t j = ix & 0x007fffffu;
    uint32_t k = 0u;
    ix = j | 0x3f800000u;
    if (j > 0x1cc471u) {
        if (j < 0x5db3d7u) {
            k = 1u;
        } else {
            ++n;
            ix -= 0x00800000u;
        }
    }
    const float ax = number(ix);
    float u = ax - bp[k];
    float v = ax + bp[k];
    v = 1.0f / v;
    const float s = u * v;
    const float s_h = number(bits(s) & 0xfffff000u);
    float t_h = number(((ix >> 1) | 0x20000000u) + 0x00040000u + (k << 21));
    float t_l = t_h - bp[k];
    t_l = ax - t_l;
    float part = s_h * t_h;
    u = u - part;
    part = s_h * t_l;
    u = u - part;
    const float s_l = v * u;
    float s2 = s * s;
    float r = s2 * 2.0697501302e-01f;
    r = 2.3066075146e-01f + r;
    r = s2 * r;
    r = 2.7272811532e-01f + r;
    r = s2 * r;
    r = 3.3333334327e-01f + r;
    r = s2 * r;
    r = 4.2857143283e-01f + r;
    r = s2 * r;
    r = 6.0000002384e-01f + r;
    part = s2 * s2;
    r = part * r;
    part = s_h + s;
    part = s_l * part;
    r = r + part;
    s2 = s_h * s_h;
    t_h = 3.0f + s2;
    t_h = t_h + r;
    t_h = number(bits(t_h) & 0xfffff000u);
    t_l = t_h - 3.0f;
    t_l = t_l - s2;
    t_l = r - t_l;
    u = s_h * t_h;
    v = s_l * t_h;
    part = t_l * s;
    v = v + part;
    float p_h = u + v;
    p_h = number(bits(p_h) & 0xfffff000u);
    float p_l = p_h - u;
    p_l = v - p_l;
    const float z_h = 9.6179199219e-01f * p_h;
    float z_l = 4.7017383622e-06f * p_h;
    part = p_l * 9.6179670095e-01f;
    z_l = z_l + part;
    z_l = z_l + dp_l[k];
    const float t = (float)n;
    float t1 = z_h + z_l;
    t1 = t1 + dp_h[k];
    t1 = t1 + t;
    t1 = number(bits(t1) & 0xfffff000u);
    float t2 = t1 - t;
    t2 = t2 - dp_h[k];
    t2 = t2 - z_h;
    t2 = z_l - t2;

    /* 2 ^ (y * log2(x)) */
    const float y1 = number(hy & 0xfffff000u);
    p_l = y - y1;
    p_l = p_l * t1;
    part = y * t2;
    p_l = p_l + part;
    p_h = y1 * t1;
    float z = p_l + p_h;
    const int32_t jz = (int32_t)bits(z);
    const uint32_t magnitude = (uint32_t)jz & 0x7fffffffu;
    if (magnitude > 0x43160000u) return 0.0f;
    if (magnitude == 0x43160000u && p_l <= z - p_h) return 0.0f;
    int32_t m = 0;
    if (magnitude > 0x3f000000u) {
        m = jz + (int32_t)(0x00800000u >> ((magnitude >> 23) - 126u));
        const uint32_t e = (((uint32_t)m & 0x7fffffffu) >> 23) - 127u;
        const float whole = number((uint32_t)m & ~(0x007fffffu >> e));
        m = (int32_t)((((uint32_t)m & 0x007fffffu) | 0x00800000u) >> (23u - e));
        if (jz < 0) m = -m;
        p_h = p_h - whole;
        z = p_l + p_h;
    }
    const float h = number(bits(z) & 0xfffff000u);
    u = h * 6.9314575195e-01f;
    v = h - p_h;
    v = p_l - v;
    v = v * 6.9314718246e-01f;
    part = h * 1.4286065379e-06f;
    v = v + part;
    z = u + v;
    float w = z - u;
    w = v - w;
    const float square = z * z;
    float p = square * 4.1381369442e-08f;
    p = -1.6533901999e-06f + p;
    p = square * p;
    p = 6.6137559770e-05f + p;
    p = square * p;
    p = -2.7777778450e-03f + p;
    p = square * p;
    p = 1.6666667163e-01f + p;
    p = square * p;
    const float c = z - p;
    r = z * c;
    part = c - 2.0f;
    r = r / part;
    part = z * w;
    part = w + part;
    r = r - part;
    r = r - z;
    z = 1.0f - r;
    const uint32_t shifted = bits(z) + ((uint32_t)m << 23);
    if ((int32_t)shifted >> 23 <= 0) return scale(z, m);
    return number(shifted);
}

/* 0x4a79ea90 -> fdlibm e_logf for a normal x >= 1. */
static float logarithm(float x)
{
    uint32_t ix = bits(x);
    if (ix >= 0x7f800000u) return x + x;
    int32_t k = (int32_t)(ix >> 23) - 127;
    ix &= 0x007fffffu;
    const uint32_t up = (ix + (0x95f64u << 3)) & 0x00800000u;
    k += (int32_t)(up >> 23);
    const float f = number(ix | (up ^ 0x3f800000u)) - 1.0f;
    const float dk = (float)k;
    const float high = dk * 6.9313812256e-01f, low = dk * 9.0580006145e-06f;
    float part, r;
    if ((0x007fffffu & (15u + ix)) < 16u) {                     /* |f| < 2^-20 */
        if (f == 0.0f) return k ? high + low : 0.0f;
        part = 0.33333333333333333f * f;
        part = 0.5f - part;
        r = f * f;
        r = r * part;
        if (!k) return f - r;
        r = r - low;
        r = r - f;
        return high - r;
    }
    part = 2.0f + f;
    const float s = f / part;
    const float z = s * s;
    const float w = z * z;
    float t1 = w * 1.5313838422e-01f;
    t1 = 2.2222198546e-01f + t1;
    t1 = w * t1;
    t1 = 4.0000000596e-01f + t1;
    t1 = w * t1;
    float t2 = w * 1.4798198640e-01f;
    t2 = 1.8183572590e-01f + t2;
    t2 = w * t2;
    t2 = 2.8571429849e-01f + t2;
    t2 = w * t2;
    t2 = 6.6666668653e-01f + t2;
    t2 = z * t2;
    r = t2 + t1;
    const int32_t i = ((int32_t)ix - (int32_t)(0x6147au << 3)) | ((int32_t)(0x6b851u << 3) - (int32_t)ix);
    if (i > 0) {
        float half = 0.5f * f;
        half = half * f;
        part = half + r;
        if (!k) {
            part = s * part;
            part = half - part;
            return f - part;
        }
        part = s * part;
        part = part + low;
        part = half - part;
        part = part - f;
        return high - part;
    }
    part = f - r;
    part = s * part;
    if (!k) return f - part;
    part = part - low;
    part = part - f;
    return high - part;
}

/* 0x4a79e1e8(2.0, x) and the conversion to float after it. */
static float power_of_two(float x)
{
    return (float)pow(2.0, (double)x);
}

/* ------------------------------------------------------------ the formula */

/* vcvt.s32.f32: towards zero, saturating, 0 for NaN. */
static int32_t whole(float v)
{
    if (v != v) return 0;
    if (v >= 2147483648.0f) return INT32_MAX;
    if (v <= -2147483648.0f) return INT32_MIN;
    return (int32_t)v;
}

/* 0x4a6b6a5c: the best attack over one defense, after the leveling of the enemy. */
static float difference(const Sf2RatingSettings *s, const Sf2RatingFight *f, uint32_t enemy, const Sf2RatingDamage *d, const float shifts[SF2_RATING_ATTACKS],
                        uint32_t defense, int32_t value)
{
    const int32_t *attack = enemy ? f->enemy.numbers : f->player.numbers;
    const float against = (float)value;
    float outer = -1.0e35f;
    for (uint32_t a = 0; a < d->attack_count; ++a) {
        const uint32_t name = d->attacks[a].number;
        float strength = (float)attack[name];
        strength = strength + shifts[a];
        float best = enemy ? -1.0e35f : 1.0e35f;
        for (uint32_t i = 0; i < f->align_count; ++i) {
            const float k = f->aligns[i].factor;
            float expected = s->targets[name] - s->targets[defense];
            expected = expected * k;
            const float rest = 1.0f - k;
            float real = strength - against;
            real = real * rest;
            float now = expected + real;
            if (enemy) {
                now = now + f->aligns[i].shift;
                if (now > best) best = now;
            } else {
                now = now - f->aligns[i].shift;
                if (now < best) best = now;
            }
        }
        if (!enemy && name == s->formula_number && !(best < s->formula_minimum)) {
            float x = -best;
            x = x / s->damage_range;
            x = power(s->formula_multiplier, x);
            float y = 1.0f - s->formula_net;
            y = y * x;
            y = 1.0f - y;
            y = y / s->formula_net;
            y = logarithm(y);
            y = s->damage_range * y;
            best = y / 6.9314718246e-01f;
        }
        if (best > outer) outer = best;
    }
    return outer;
}

float sf2_rating_side(const Sf2RatingSettings *s, const Sf2RatingFight *f, uint32_t enemy)
{
    const Sf2RatingFighter *me = enemy ? &f->enemy : &f->player, *other = enemy ? &f->player : &f->enemy;
    const Sf2RatingChange *changes = f->changes[enemy];
    const uint32_t change_count = f->change_count[enemy];
    float total = 0.0f;
    for (uint32_t d = 0; d < s->damage_count; ++d) {
        const Sf2RatingDamage *damage = &s->damages[d];
        if (me->without & (1u << d)) continue;
        float shifts[SF2_RATING_ATTACKS];
        int32_t numbers[SF2_RATING_NUMBERS];
        memcpy(numbers, other->numbers, sizeof(numbers));
        for (uint32_t a = 0; a < damage->attack_count; ++a) shifts[a] = damage->attacks[a].shift;
        for (uint32_t c = 0; c < change_count; ++c) {
            for (uint32_t a = 0; a < damage->attack_count; ++a)     /* 0x4a6d4638: the first one only */
                if (damage->attacks[a].number == changes[c].number) {
                    shifts[a] = shifts[a] + changes[c].value;
                    break;
                }
            for (uint32_t i = 0; i < damage->defense_count; ++i)    /* 0x4a6d4704: in whole numbers */
                if (damage->defenses[i].number == changes[c].number) {
                    const float now = (float)numbers[changes[c].number];
                    numbers[changes[c].number] = whole(now + changes[c].value);
                }
        }
        float sum = 0.0f;
        for (uint32_t i = 0; i < damage->defense_count; ++i) {
            const uint32_t name = damage->defenses[i].number;
            float value = difference(s, f, enemy, damage, shifts, name, numbers[name]);
            value = value / s->damage_range;
            value = sf2_pow2f(value);
            value = value * damage->base;
            if (!(value < 1.0f)) value = 1.0f;
            value = value * damage->defenses[i].weight;
            sum = sum + value;
        }
        total = total + sum;
    }
    return total;
}

static int32_t factor_of(const Sf2RatingFighter *who, const Sf2RatingChange *changes, uint32_t count)
{
    int32_t value = who->numbers[SF2_RATING_FACTOR];                /* 0x4a6d487c */
    for (uint32_t c = 0; c < count; ++c)
        if (changes[c].number == SF2_RATING_FACTOR) {
            const float now = (float)value;
            value = whole(now + changes[c].value);
        }
    return value;
}

float sf2_rating_fight(const Sf2RatingSettings *s, const Sf2RatingFight *f)
{
    if (!f->enemies) return 0.0f;
    float rating[2];
    for (uint32_t enemy = 0; enemy < 2u; ++enemy) {
        rating[enemy] = f->rule_rating[enemy];
        if (rating[enemy] == 0.0f) rating[enemy] = f->own_rating[enemy];
        if (rating[enemy] < 0.0f) rating[enemy] = sf2_rating_side(s, f, enemy);
    }
    float more = 1.0f, less = 1.0f;
    for (uint32_t i = 0; i < f->need_count; ++i) {
        const int32_t lack = f->needs[i].needed - f->needs[i].has;
        if (lack <= 0) continue;
        float x = (float)lack;
        more = more * power_of_two(x / s->resistance_range);
        x = (float)-lack;
        less = less * power_of_two(x / s->resistance_range);
    }
    const int32_t over = factor_of(&f->enemy, f->changes[1], f->change_count[1]) - factor_of(&f->player, f->changes[0], f->change_count[0]);
    float x = (float)over;
    x = x * s->factor_base;
    float result = rating[1] / rating[0];
    result = result * power_of_two(x);
    result = result * more;
    result = result / less;
    x = (float)f->correction;
    x = x + f->rule_correction;
    x = x + x;
    x = x / s->damage_range;
    return result * power_of_two(x);
}

uint32_t sf2_rating_word(const Sf2RatingSettings *s, float rating)
{
    uint32_t best = 0;
    for (uint32_t i = 0; i < SF2_RATING_WORDS; ++i)
        if (s->words[i] < rating && s->words[best] < s->words[i]) best = i;
    return best;
}

/* ------------------------------------------------------------ the files */

static const char *const names[SF2_RATING_NUMBERS] = {"WeaponDamage", "UnarmedDamage", "RangedDamage", "MagicDamage", "BodyDefense", "HeadDefense",
                                                      "DamageFactor"};
static const char *const slots[SF2_SLOTS] = {"Skeleton", "Armor", "Helm", "Weapon", "Ranged", "Magic"};

static uint32_t number_of(const char *name)
{
    for (uint32_t i = 0; name && i < SF2_RATING_NUMBERS; ++i)
        if (!strcmp(names[i], name)) return i;
    return SF2_RATING_ANY;
}

static float real(const Sf2Tree *t, uint32_t node, const char *name)
{
    return number((uint32_t)sf2_tree_integer(t, node, name, 0));
}

int sf2_difficulty_open(Sf2Difficulty *d, const Sf2Tree *ratings, const Sf2Tree *items, const Sf2Tree *progress)
{
    if (!d || !ratings || !items || !progress) return 0;
    memset(d, 0, sizeof(*d));
    const Sf2Tree *t = ratings;
    Sf2RatingSettings *s = &d->settings;
    const uint32_t from = sf2_tree_child(t, 0, "Settings");
    if (from == SF2_TREE_NONE) return 0;
    s->damage_range = real(t, from, "DamageRange");
    s->resistance_range = real(t, from, "ResistanceRange");
    s->factor_base = real(t, from, "FactorBase");
    s->formula_number = SF2_RATING_ANY;
    uint32_t word = 0;
    for (uint32_t n = sf2_tree_child(t, from, NULL); n != SF2_TREE_NONE; n = sf2_tree_next(t, n, NULL)) {
        const char *tag = sf2_tree_tag(t, n);
        const uint32_t name = number_of(sf2_tree_attribute(t, n, "Name"));
        if (!strcmp(tag, "Target")) {
            if (name == SF2_RATING_ANY) return 0;
            s->targets[name] = real(t, n, "Value");
        } else if (!strcmp(tag, "Formula")) {
            if (name == SF2_RATING_ANY) return 0;
            s->formula_number = name;
            s->formula_multiplier = real(t, n, "Multiplier");
            s->formula_net = real(t, n, "Net");
            s->formula_minimum = real(t, n, "Minimum");
        } else if (!strcmp(tag, "Word")) {
            if (word == SF2_RATING_WORDS) return 0;
            s->words[word++] = real(t, n, "Over");
        } else if (!strcmp(tag, "Damage")) {
            if (s->damage_count == SF2_RATING_DAMAGES) return 0;
            Sf2RatingDamage *damage = &s->damages[s->damage_count++];
            damage->base = real(t, n, "Base");
            for (uint32_t c = sf2_tree_child(t, n, NULL); c != SF2_TREE_NONE; c = sf2_tree_next(t, c, NULL)) {
                const uint32_t what = number_of(sf2_tree_attribute(t, c, "Name"));
                if (what == SF2_RATING_ANY) return 0;
                if (!strcmp(sf2_tree_tag(t, c), "Attack")) {
                    if (damage->attack_count == SF2_RATING_ATTACKS) return 0;
                    damage->attacks[damage->attack_count++] = (Sf2RatingAttack){what, real(t, c, "Shift")};
                } else {
                    if (damage->defense_count == SF2_RATING_DEFENSES) return 0;
                    damage->defenses[damage->defense_count++] = (Sf2RatingDefense){what, real(t, c, "Weight")};
                }
            }
        }
    }
    if (word != SF2_RATING_WORDS || !s->damage_count || !(s->damage_range > 0.0f) || !(s->resistance_range > 0.0f)) return 0;
    d->ratings = ratings;
    d->items = items;
    d->progress = progress;
    return 1;
}

/* 0x4a6d41e0: which kinds of damage an item takes away. */
static uint32_t cancels(const Sf2Tree *t, const char *item)
{
    uint32_t mask = 0, d = 0;
    const uint32_t from = sf2_tree_child(t, 0, "Settings");
    for (uint32_t n = sf2_tree_child(t, from, "Damage"); n != SF2_TREE_NONE; n = sf2_tree_next(t, n, "Damage"), ++d) {
        const char *by = sf2_tree_attribute_or(t, n, "Without", "");
        if (*by && !strcmp(by, item)) mask |= 1u << d;
    }
    return mask;
}

static uint32_t fight_node(const Sf2Difficulty *d, const char *fight)
{
    const uint32_t all = sf2_tree_child(d->ratings, 0, "Fights");
    return all == SF2_TREE_NONE ? all : sf2_tree_find(d->ratings, all, "Fight", "Name", fight);
}

uint32_t sf2_difficulty_variants(const Sf2Difficulty *d, const char *fight)
{
    const uint32_t node = fight_node(d, fight);
    uint32_t count = 0;
    if (node == SF2_TREE_NONE) return 0;
    for (uint32_t e = sf2_tree_child(d->ratings, node, "Enemy"); e != SF2_TREE_NONE; e = sf2_tree_next(d->ratings, e, "Enemy")) ++count;
    return count;
}

static int read_enemy(const Sf2Tree *t, uint32_t node, const char drawn[SF2_SLOTS][SF2_NAME], uint32_t eclipse, Sf2RatingFight *f)
{
    f->enemies = 1u;
    for (uint32_t i = 0; i < SF2_RATING_NUMBERS; ++i) f->enemy.numbers[i] = sf2_tree_integer(t, node, names[i], 0);
    f->own_rating[0] = sf2_tree_attribute(t, node, "PlayerRating") ? real(t, node, "PlayerRating") : -1.0f;
    f->own_rating[1] = sf2_tree_attribute(t, node, "EnemyRating") ? real(t, node, "EnemyRating") : -1.0f;
    f->correction = sf2_tree_integer(t, node, "Correction", 0);
    for (uint32_t slot = 0; slot < SF2_SLOTS; ++slot)
        f->enemy.without |= cancels(t, drawn && drawn[slot][0] ? drawn[slot] : sf2_tree_attribute_or(t, node, slots[slot], ""));
    const uint32_t all = sf2_tree_child(t, 0, "Levelings");
    uint32_t set = all == SF2_TREE_NONE ? all : sf2_tree_child(t, all, "Leveling");
    const int32_t own = sf2_tree_integer(t, node, "Leveling", 0);
    for (int32_t n = eclipse ? sf2_tree_integer(t, node, "LevelingEclipse", own) : own; n > 0 && set != SF2_TREE_NONE; --n) set = sf2_tree_next(t, set, "Leveling");
    if (set == SF2_TREE_NONE) return 0;
    for (uint32_t a = sf2_tree_child(t, set, "Align"); a != SF2_TREE_NONE; a = sf2_tree_next(t, a, "Align")) {
        if (f->align_count == SF2_RATING_ALIGNS) return 0;
        f->aligns[f->align_count++] = (Sf2RatingAlign){real(t, a, "Factor"), real(t, a, "Shift")};
    }
    return 1;
}

/* 0x4a6d559c from the numbers of fight_player.h. */
static void totals(const Sf2FightPlayerNumbers *n, int32_t out[SF2_RATING_NUMBERS])
{
    memset(out, 0, SF2_RATING_NUMBERS * sizeof(out[0]));
    for (uint32_t i = 0; i < n->start.count; ++i) {
        const Sf2ItemText text = n->start.values[i].name;
        for (uint32_t k = 0; k < SF2_RATING_NUMBERS; ++k) {
            if (strlen(names[k]) != text.length || memcmp(names[k], text.data, text.length)) continue;
            uint32_t sum = (uint32_t)n->start.values[i].value + (uint32_t)n->gain.values[i].value * (uint32_t)n->level;
            for (uint32_t item = 0; item < n->item_count; ++item) sum += (uint32_t)n->items[item].values[i].value;
            out[k] = (int32_t)sum;
        }
    }
}

static int read_player(Sf2Difficulty *d, const Sf2Account *account, uint32_t rules, const char drawn[SF2_SLOTS][SF2_NAME], Sf2DifficultyReader reader)
{
    const Sf2Tree *t = d->ratings;
    Sf2RatingFighter *me = &d->fight.player;
    memset(d->given, 0, sizeof(d->given));
    if (reader == SF2_DIFFICULTY_PANEL)                             /* 4a6c3100: every item of the Rules, for whomever it is */
        for (uint32_t e = sf2_tree_child(t, rules, "Equip"); e != SF2_TREE_NONE; e = sf2_tree_next(t, e, "Equip")) {
            const uint32_t slot = (uint32_t)sf2_tree_integer(t, e, "Slot", SF2_SLOTS);
            const char *name = sf2_tree_attribute_or(t, e, "Name", "");
            if (slot < SF2_SLOTS && strlen(name) < SF2_NAME && sf2_tree_integer(t, e, "Counts", 1)) strcpy(d->given[slot], name);
        }
    if (!sf2_fight_player_read(&d->player, account, (const char (*)[SF2_NAME])d->given, d->items, d->progress)) return 0;
    totals(&d->player.numbers, me->numbers);

    for (uint32_t e = sf2_tree_child(t, rules, "Equip"); e != SF2_TREE_NONE; e = sf2_tree_next(t, e, "Equip")) {        /* 0x4a2a5838 */
        const uint32_t slot = (uint32_t)sf2_tree_integer(t, e, "Slot", SF2_SLOTS);
        const char *name = sf2_tree_attribute_or(t, e, "Name", "");
        if (slot < SF2_SLOTS && strlen(name) < SF2_NAME && sf2_tree_integer(t, e, "Player", 0)) strcpy(d->given[slot], name);
    }
    for (uint32_t slot = 0; slot < SF2_SLOTS; ++slot)
        me->without |= cancels(t, drawn && drawn[slot][0] ? drawn[slot] : d->given[slot][0] ? d->given[slot] : account->worn[slot]);
    return 1;
}

float sf2_difficulty_read(Sf2Difficulty *d, const Sf2Account *account, const char *fight, const char drawn[SF2_SLOTS][SF2_NAME], uint32_t variant,
                          Sf2DifficultyReader reader)
{
    if (!d || !d->ratings || !account || !fight) return -1.0f;
    const Sf2Tree *t = d->ratings;
    const uint32_t node = fight_node(d, fight), count = sf2_difficulty_variants(d, fight);
    Sf2RatingFight *f = &d->fight;
    if (node == SF2_TREE_NONE) return -1.0f;
    memset(f, 0, sizeof(*f));
    if (!count) return 0.0f;
    uint32_t enemy = sf2_tree_child(t, node, "Enemy");
    for (variant %= count; variant; --variant) enemy = sf2_tree_next(t, enemy, "Enemy");
    const uint32_t eclipse = sf2_quests_eclipse(account) ? 1u : 0u;      /* the mode of the account, 0x4a285a78 */
    if (!read_enemy(t, enemy, drawn, eclipse, f)) return -1.0f;
    f->rule_rating[0] = real(t, node, "PlayerRating");
    f->rule_rating[1] = real(t, node, "EnemyRating");
    f->rule_correction = real(t, node, "Correction");
    for (uint32_t c = sf2_tree_child(t, node, "Change"); c != SF2_TREE_NONE; c = sf2_tree_next(t, c, "Change")) {
        if ((uint32_t)sf2_tree_integer(t, c, "Eclipse", (int32_t)eclipse) != eclipse) continue;      /* 0x4a285a78 */
        const uint32_t side = (uint32_t)sf2_tree_integer(t, c, "Enemy", 0), name = number_of(sf2_tree_attribute(t, c, "Name"));
        if (side > 1u || f->change_count[side] == SF2_RATING_CHANGES) return -1.0f;
        if (name != SF2_RATING_ANY) f->changes[side][f->change_count[side]++] = (Sf2RatingChange){name, real(t, c, "Value")};
    }
    for (uint32_t r = sf2_tree_child(t, node, "Need"); r != SF2_TREE_NONE; r = sf2_tree_next(t, r, "Need")) {
        if (f->need_count == SF2_RATING_NEEDS) return -1.0f;
        f->needs[f->need_count++] = (Sf2RatingNeed){sf2_tree_integer(t, r, "Value", 0), d->resistance};
    }
    if (!read_player(d, account, node, drawn, reader)) return -1.0f;
    return sf2_rating_fight(&d->settings, f);
}
