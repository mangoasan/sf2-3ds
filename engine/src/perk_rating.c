#include "sf2/perk_rating.h"
#include "sf2/pow2.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

static float f32_from_bits(uint32_t b) {
    float v;
    memcpy(&v, &b, sizeof v);
    return v;
}

static uint32_t bits_from_f32(float v) {
    uint32_t b;
    memcpy(&b, &v, sizeof b);
    return b;
}

static int text_valid(Sf2ItemText t) {
    return t.length == 0u || t.data != NULL;
}

static int text_eq(Sf2ItemText a, Sf2ItemText b) {
    return a.length == b.length &&
           (a.length == 0u || memcmp(a.data, b.data, a.length) == 0);
}

static int text_eq_cstr(Sf2ItemText a, const char *s) {
    size_t n = strlen(s);
    return a.length == n && (n == 0u || memcmp(a.data, s, n) == 0);
}

static int find_int_attr(const Sf2PerkRatingIntAttr *attrs, size_t count, Sf2ItemText name, int32_t *out) {
    for (size_t i = 0u; i < count; ++i) {
        if (text_eq(attrs[i].name, name)) {
            if (out) *out = attrs[i].value;
            return 1;
        }
    }
    return 0;
}

static Sf2AnimResult set_int_attr(
    Sf2PerkRatingIntAttr *attrs, size_t *count, size_t capacity,
    Sf2ItemText name, int32_t value) {
    for (size_t i = 0u; i < *count; ++i) {
        if (text_eq(attrs[i].name, name)) {
            attrs[i].value = value;
            return SF2_ANIM_OK;
        }
    }
    if (*count >= capacity) return SF2_ANIM_RANGE;
    attrs[*count].name = name;
    attrs[*count].value = value;
    *count += 1u;
    return SF2_ANIM_OK;
}

static float find_align_target(const Sf2PerkRatingSettings *settings, Sf2ItemText name) {
    for (size_t i = 0u; i < settings->align_target_count; ++i) {
        if (text_eq(settings->align_targets[i].name, name)) {
            return f32_from_bits(settings->align_targets[i].shift_bits);
        }
    }
    return 0.0f;
}

static const Sf2PerkRatingAlignFormula *find_align_formula(
    const Sf2PerkRatingSettings *settings, Sf2ItemText name) {
    for (size_t i = 0u; i < settings->align_formula_count; ++i) {
        if (text_eq(settings->align_formulas[i].name, name)) {
            return &settings->align_formulas[i];
        }
    }
    return NULL;
}

static float magic_base(const Sf2PerkRatingSettings *settings, const char *key) {
    for (size_t i = 0u; i < settings->magic_entry_count; ++i) {
        if (text_eq_cstr(settings->magic_entries[i].name, key)) {
            return f32_from_bits(settings->magic_entries[i].base_bits);
        }
    }
    return 0.0f;
}

static float magic_scaled(
    const Sf2PerkRatingSettings *settings, const Sf2PerkRatingModel *model, const char *key) {
    for (size_t i = 0u; i < settings->magic_entry_count; ++i) {
        if (text_eq_cstr(settings->magic_entries[i].name, key)) {
            float base = f32_from_bits(settings->magic_entries[i].base_bits);
            int32_t attr_val = 0;
            if (!find_int_attr(model->attributes, model->attribute_count,
                               settings->magic_entries[i].attribute, &attr_val)) {
                return base;
            }
            return (float)attr_val * base;
        }
    }
    return 0.0f;
}

static Sf2ItemText perk_find_param(const Sf2PerkRatingPerk *perk, Sf2ItemText key) {
    for (size_t i = 0u; i < perk->param_count; ++i) {
        if (text_eq(perk->params[i].key, key)) {
            return perk->params[i].value;
        }
    }
    return key;
}

static int perk_has_tag(const Sf2PerkRatingPerk *perk, Sf2ItemText tag) {
    if (!perk) return 0;
    /* Exact 0x4a6dac3c: empty tag string matches every non-NULL perk. */
    if (tag.length == 0u) return 1;
    for (size_t i = 0u; i < perk->tag_count; ++i) {
        if (text_eq(perk->tags[i], tag)) return 1;
    }
    return 0;
}

static Sf2AnimResult validate_perk(const Sf2PerkRatingPerk *p) {
    if (!p) return SF2_ANIM_OK;
    if ((p->rating_count && !p->ratings) || (p->param_count && !p->params) ||
        (p->tag_count && !p->tags)) return SF2_ANIM_ARGUMENT;
    for (size_t i = 0u; i < p->rating_count; ++i) {
        if (!text_valid(p->ratings[i].player) || !text_valid(p->ratings[i].damage) ||
            !text_valid(p->ratings[i].defense) || !text_valid(p->ratings[i].enemy_attribute)) {
            return SF2_ANIM_ARGUMENT;
        }
    }
    for (size_t i = 0u; i < p->param_count; ++i) {
        if (!text_valid(p->params[i].key) || !text_valid(p->params[i].value)) {
            return SF2_ANIM_ARGUMENT;
        }
    }
    for (size_t i = 0u; i < p->tag_count; ++i) {
        if (!text_valid(p->tags[i])) return SF2_ANIM_ARGUMENT;
    }
    return SF2_ANIM_OK;
}

static Sf2AnimResult validate_model(const Sf2PerkRatingModel *m) {
    if (!m) return SF2_ANIM_ARGUMENT;
    if ((m->attribute_count && !m->attributes) || (m->align_rule_count && !m->align_rules) ||
        (m->item_count && !m->items) || (m->extra_perk_a_count && !m->extra_perks_a) ||
        (m->extra_perk_b_count && !m->extra_perks_b) ||
        (m->extra_perk_c_count && !m->extra_perks_c) ||
        (m->disabled_tag_count && !m->disabled_tags)) {
        return SF2_ANIM_ARGUMENT;
    }
    for (size_t i = 0u; i < m->attribute_count; ++i) {
        if (!text_valid(m->attributes[i].name)) return SF2_ANIM_ARGUMENT;
    }
    for (size_t i = 0u; i < m->item_count; ++i) {
        const Sf2PerkRatingItem *it = &m->items[i];
        if (!text_valid(it->name) || !text_valid(it->type)) return SF2_ANIM_ARGUMENT;
        if ((it->perk_count && !it->perks) || (it->enchant_perk_count && !it->enchant_perks)) {
            return SF2_ANIM_ARGUMENT;
        }
        for (size_t j = 0u; j < it->perk_count; ++j) {
            Sf2AnimResult s = validate_perk(it->perks[j]);
            if (s) return s;
        }
        for (size_t j = 0u; j < it->enchant_perk_count; ++j) {
            Sf2AnimResult s = validate_perk(it->enchant_perks[j]);
            if (s) return s;
        }
    }
    for (size_t i = 0u; i < m->extra_perk_a_count; ++i) {
        Sf2AnimResult s = validate_perk(m->extra_perks_a[i]);
        if (s) return s;
    }
    for (size_t i = 0u; i < m->extra_perk_b_count; ++i) {
        Sf2AnimResult s = validate_perk(m->extra_perks_b[i]);
        if (s) return s;
    }
    for (size_t i = 0u; i < m->extra_perk_c_count; ++i) {
        Sf2AnimResult s = validate_perk(m->extra_perks_c[i]);
        if (s) return s;
    }
    for (size_t i = 0u; i < m->disabled_tag_count; ++i) {
        if (!text_valid(m->disabled_tags[i])) return SF2_ANIM_ARGUMENT;
    }
    return SF2_ANIM_OK;
}

static Sf2AnimResult validate_settings(const Sf2PerkRatingSettings *settings) {
    if (!settings || !text_valid(settings->perk_aspect_parameter)) return SF2_ANIM_ARGUMENT;
    if ((settings->rule_count && !settings->rules) ||
        (settings->align_target_count && !settings->align_targets) ||
        (settings->align_formula_count && !settings->align_formulas) ||
        (settings->magic_entry_count && !settings->magic_entries)) {
        return SF2_ANIM_ARGUMENT;
    }
    for (size_t i = 0u; i < settings->align_target_count; ++i) {
        if (!text_valid(settings->align_targets[i].name)) return SF2_ANIM_ARGUMENT;
    }
    for (size_t i = 0u; i < settings->align_formula_count; ++i) {
        if (!text_valid(settings->align_formulas[i].name) ||
            !text_valid(settings->align_formulas[i].apply_to)) {
            return SF2_ANIM_ARGUMENT;
        }
    }
    for (size_t i = 0u; i < settings->magic_entry_count; ++i) {
        if (!text_valid(settings->magic_entries[i].name) ||
            !text_valid(settings->magic_entries[i].attribute)) {
            return SF2_ANIM_ARGUMENT;
        }
    }
    for (size_t i = 0u; i < settings->rule_count; ++i) {
        const Sf2PerkRatingDamageRule *r = &settings->rules[i];
        if (!text_valid(r->tag) || !text_valid(r->name) || !text_valid(r->cancelling_item)) {
            return SF2_ANIM_ARGUMENT;
        }
        if ((r->attribute_count && !r->attributes) || (r->defense_count && !r->defenses)) {
            return SF2_ANIM_ARGUMENT;
        }
        for (size_t j = 0u; j < r->attribute_count; ++j) {
            if (!text_valid(r->attributes[j].name)) return SF2_ANIM_ARGUMENT;
        }
        for (size_t j = 0u; j < r->defense_count; ++j) {
            const Sf2PerkRatingDefenseRule *d = &r->defenses[j];
            if (!text_valid(d->name) || !text_valid(d->cancelling_item)) return SF2_ANIM_ARGUMENT;
            if (d->attribute_count && !d->attributes) return SF2_ANIM_ARGUMENT;
            for (size_t k = 0u; k < d->attribute_count; ++k) {
                if (!text_valid(d->attributes[k].name)) return SF2_ANIM_ARGUMENT;
            }
        }
    }
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_perk_rating_strtof(
    Sf2ItemText text, void *scratch, size_t scratch_size, uint32_t *out_bits) {
    if (!out_bits || !text_valid(text) || !scratch) return SF2_ANIM_ARGUMENT;
    if (text.length >= scratch_size) return SF2_ANIM_RANGE;
    char *buf = (char *)scratch;
    if (text.length) memcpy(buf, text.data, text.length);
    buf[text.length] = '\0';
    double d = strtod(buf, NULL);
    /* Exact 0x4a7afb40: NaN -> canonical 0x7fc00000, else (float)d. */
    uint32_t res = isnan(d) ? 0x7fc00000u : bits_from_f32((float)d);
    *out_bits = res;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_perk_rating_aspect_curve(
    uint32_t diff_bits, const Sf2PerkRatingAspectCurve *curve, uint32_t *out_bits) {
    if (!curve || !out_bits) return SF2_ANIM_ARGUMENT;
    float diff = f32_from_bits(diff_bits);
    float dr = f32_from_bits(curve->doubling_range_bits);
    float limit = f32_from_bits(curve->limit_bits);
    float antilimit = f32_from_bits(curve->antilimit_bits);
    float out;
    /* Exact 0x4a6da818: vcmpe.f32 s16, #0; blt <neg>. Ordered < 0 takes neg;
     * >= 0 or NaN takes the positive branch. Non-fused vmls.f32 semantics. */
    if (diff < 0.0f) {
        double p = pow(2.0, (double)(diff / dr));
        out = antilimit + (float)p;
    } else {
        double p = pow(2.0, (double)((-diff) / dr));
        float span = limit - 1.0f;
        float prod = span * (float)p;
        out = limit - prod;
    }
    *out_bits = bits_from_f32(out);
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_perk_rating_has_item(
    const Sf2PerkRatingModel *model, Sf2ItemText item_name, uint32_t *out_found) {
    if (!model || !out_found || !text_valid(item_name)) return SF2_ANIM_ARGUMENT;
    if (model->item_count && !model->items) return SF2_ANIM_ARGUMENT;
    for (size_t i = 0u; i < model->item_count; ++i) {
        if (!text_valid(model->items[i].name)) return SF2_ANIM_ARGUMENT;
    }
    for (size_t i = 0u; i < model->item_count; ++i) {
        if (text_eq(model->items[i].name, item_name)) {
            *out_found = 1u;
            return SF2_ANIM_OK;
        }
    }
    *out_found = 0u;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_perk_rating_collect_perks(
    const Sf2PerkRatingModel *model,
    Sf2PerkRatingPerk **out_perks, size_t capacity, size_t *out_count) {
    if (!out_count || (capacity && !out_perks)) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult s = validate_model(model);
    if (s) return s;

    /* Compute required capacity before mutating outputs or perk->is_weapon. */
    size_t needed = model->extra_perk_a_count + model->extra_perk_b_count + model->extra_perk_c_count;
    if (needed < model->extra_perk_a_count) return SF2_ANIM_RANGE;
    for (size_t i = 0u; i < model->item_count; ++i) {
        const Sf2PerkRatingItem *it = &model->items[i];
        if (it->perk_count > SIZE_MAX - needed) return SF2_ANIM_RANGE;
        needed += it->perk_count;
        if ((it->is_custom_or_disabled & 0xffu) == 0u &&
            (model->is_player & 0xffu) != 0u && it->account_has_item != 0u) {
            int is_weapon = text_eq_cstr(it->type, "Weapon");
            for (size_t j = 0u; j < it->enchant_perk_count; ++j) {
                Sf2PerkRatingPerk *ep = it->enchant_perks[j];
                if (!ep) continue;
                if (ep->kind == 0u) {
                    uint32_t set_ok = it->enchant_set_active ? it->enchant_set_active[j] : 0u;
                    if (is_weapon && set_ok != 0u) {
                        if (needed == SIZE_MAX) return SF2_ANIM_RANGE;
                        needed += 1u;
                    }
                } else {
                    if (needed == SIZE_MAX) return SF2_ANIM_RANGE;
                    needed += 1u;
                }
            }
        }
    }
    if (needed > capacity) return SF2_ANIM_RANGE;

    size_t n = 0u;
    for (size_t i = 0u; i < model->extra_perk_a_count; ++i) out_perks[n++] = model->extra_perks_a[i];
    for (size_t i = 0u; i < model->extra_perk_b_count; ++i) out_perks[n++] = model->extra_perks_b[i];
    for (size_t i = 0u; i < model->extra_perk_c_count; ++i) out_perks[n++] = model->extra_perks_c[i];

    for (size_t i = 0u; i < model->item_count; ++i) {
        const Sf2PerkRatingItem *it = &model->items[i];
        uint32_t is_weapon = text_eq_cstr(it->type, "Weapon") ? 1u : 0u;
        for (size_t j = 0u; j < it->perk_count; ++j) {
            Sf2PerkRatingPerk *p = it->perks[j];
            if (p) p->is_weapon = is_weapon;
            out_perks[n++] = p;
        }
        if ((it->is_custom_or_disabled & 0xffu) == 0u &&
            (model->is_player & 0xffu) != 0u && it->account_has_item != 0u) {
            for (size_t j = 0u; j < it->enchant_perk_count; ++j) {
                Sf2PerkRatingPerk *ep = it->enchant_perks[j];
                if (!ep) continue;
                if (ep->kind == 0u) {
                    uint32_t set_ok = it->enchant_set_active ? it->enchant_set_active[j] : 0u;
                    if (is_weapon && set_ok != 0u) {
                        ep->is_weapon = is_weapon;
                        out_perks[n++] = ep;
                    }
                } else {
                    ep->is_weapon = is_weapon;
                    out_perks[n++] = ep;
                }
            }
        }
    }

    /* Exact 0x4a6d4ba8: remove all perks matching each disabled tag in order. */
    for (size_t t = 0u; t < model->disabled_tag_count; ++t) {
        Sf2ItemText tag = model->disabled_tags[t];
        for (;;) {
            size_t found = n;
            for (size_t i = 0u; i < n; ++i) {
                if (perk_has_tag(out_perks[i], tag)) {
                    found = i;
                    break;
                }
            }
            if (found == n) break;
            if (found + 1u < n) {
                memmove(&out_perks[found], &out_perks[found + 1u],
                        (n - found - 1u) * sizeof(Sf2PerkRatingPerk *));
            }
            n -= 1u;
        }
    }

    *out_count = n;
    return SF2_ANIM_OK;
}

static Sf2AnimResult attr_diff_internal(
    uint32_t is_player,
    const Sf2PerkRatingModel *attacker,
    const Sf2PerkRatingIntAttr *def_attrs, size_t def_attr_count,
    const Sf2PerkRatingModel *defender_for_align,
    const Sf2PerkRatingAttrShift *damage_attrs, size_t damage_attr_count,
    Sf2ItemText defense_attr_name,
    const Sf2PerkRatingSettings *settings,
    const Sf2PerkRatingEnv *env,
    Sf2PerkRatingAlignOutput *out) {
    /* Exact 0x4a6b6a5c. */
    const float neg_big = f32_from_bits(0xf99a130cu); /* -1e35f */
    const float pos_big = f32_from_bits(0x799a130cu); /* +1e35f */
    const float ln2_f32 = f32_from_bits(0x3f317218u); /* 0.6931471824645996f */

    float def_target = find_align_target(settings, defense_attr_name);
    float out_target_diff = (def_target == 0.0f) ? 0.0f : (0.0f - def_target);
    /* Wait: check 0x4a6b6ae4..0x4a6b6ae8: if found, s22 = 0.0f - s19; if not found, s22 = 0.0f.
     * Note if found with value 0.0f, 0.0f - 0.0f = +0.0f; if -0.0f, 0.0f - (-0.0f) = +0.0f. */
    int def_target_found = 0;
    for (size_t i = 0u; i < settings->align_target_count; ++i) {
        if (text_eq(settings->align_targets[i].name, defense_attr_name)) {
            def_target = f32_from_bits(settings->align_targets[i].shift_bits);
            out_target_diff = 0.0f - def_target;
            def_target_found = 1;
            break;
        }
    }
    if (!def_target_found) {
        def_target = 0.0f;
        out_target_diff = 0.0f;
    }

    int32_t def_int = 0;
    (void)find_int_attr(def_attrs, def_attr_count, defense_attr_name, &def_int);
    float def_val = (float)def_int;

    const Sf2PerkRatingModel *align_src = (is_player == 0u) ? attacker : defender_for_align;
    int32_t max_prio = -2000000000;
    int has_max_prio = 0;
    for (size_t i = 0u; i < align_src->align_rule_count; ++i) {
        if (max_prio < align_src->align_rules[i].priority) {
            max_prio = align_src->align_rules[i].priority;
        }
        has_max_prio = 1;
    }

    float outer_best = neg_big;
    float out_shift = 0.0f;
    float out_k = 0.0f;
    uint32_t eclipse = env ? (env->eclipse_on != 0u ? 1u : 0u) : 0u;
    uint32_t raid = env ? (env->raid_mode != 0u ? 1u : 0u) : 0u;
    float dmg_dr = f32_from_bits(settings->damage_doubling_range_bits);

    for (size_t i = 0u; i < damage_attr_count; ++i) {
        int32_t atk_int = 0;
        (void)find_int_attr(attacker->attributes, attacker->attribute_count,
                            damage_attrs[i].name, &atk_int);
        float atk_val = (float)atk_int + f32_from_bits(damage_attrs[i].shift_bits);
        float atk_target = find_align_target(settings, damage_attrs[i].name);

        float best = (is_player == 0u) ? neg_big : pos_big;
        if (has_max_prio) {
            for (size_t j = 0u; j < align_src->align_rule_count; ++j) {
                const Sf2PerkRatingAlignRule *rule = &align_src->align_rules[j];
                if (rule->priority != max_prio) continue;
                int allow = 0;
                if (eclipse) {
                    if (rule->mode == 0u || rule->mode == 2u || raid != 0u) allow = 1;
                } else {
                    if (rule->mode == 1u || rule->mode == 2u || raid != 0u) allow = 1;
                }
                if (!allow) continue;
                float k = f32_from_bits(rule->k_bits);
                float shift = f32_from_bits(rule->shift_bits);
                float term1 = (atk_target - def_target) * k;
                float one_minus_k = 1.0f - k;
                float raw_diff = atk_val - def_val;
                float term2 = raw_diff * one_minus_k;
                float blended = term1 + term2;
                if (is_player == 0u) {
                    float cand = blended + shift;
                    /* vcmpe.f32 s15, s16; vmovgt */
                    if (cand > best) {
                        best = cand;
                        out_shift = shift;
                        out_k = k;
                    }
                } else {
                    float cand = blended - shift;
                    /* vcmpe.f32 s15, s16; vmovmi */
                    if (cand < best) {
                        best = cand;
                        out_shift = shift;
                        out_k = k;
                    }
                }
            }
        }

        const Sf2PerkRatingAlignFormula *formula = find_align_formula(settings, damage_attrs[i].name);
        if (formula) {
            float min_diff = f32_from_bits(formula->min_attr_diff_bits);
            /* Exact 0x4a6b6edc..0x4a6b6ef8: vcmpe s16, s18; blt skip. */
            if (!(best < min_diff)) {
                uint32_t apply_player = text_eq_cstr(formula->apply_to, "Player") ? 1u : 0u;
                if (apply_player == is_player) {
                    float dmg_mult = f32_from_bits(formula->damage_multiplier_bits);
                    float net_dmg = f32_from_bits(formula->net_damage_bits);
                    float exp_arg = (-best) / dmg_dr;
                    float p = sf2_powf(dmg_mult, exp_arg);      /* 4a6b70fc */
                    float one_minus_net = 1.0f - net_dmg;
                    float prod = one_minus_net * p;
                    float numer = 1.0f - prod;
                    float ratio = numer / net_dmg;
                    float lg = sf2_logf(ratio);                 /* 4a6b7114 */
                    best = (dmg_dr * lg) / ln2_f32;
                }
            }
        }

        /* Exact 0x4a6b6f0c..0x4a6b6f28: vcmpe s16, s21; vsubgt / vmovgt */
        if (best > outer_best) {
            out_target_diff = atk_target - def_target;
            outer_best = best;
        }
    }

    out->diff_bits = bits_from_f32(outer_best);
    out->target_diff_bits = bits_from_f32(out_target_diff);
    out->k_bits = bits_from_f32(out_k);
    out->shift_bits = bits_from_f32(out_shift);
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_perk_rating_attr_diff(
    uint32_t is_player,
    const Sf2PerkRatingModel *attacker,
    const Sf2PerkRatingModel *defender,
    const Sf2PerkRatingAttrShift *damage_attrs, size_t damage_attr_count,
    Sf2ItemText defense_attr_name,
    const Sf2PerkRatingSettings *settings,
    const Sf2PerkRatingEnv *env,
    Sf2PerkRatingAlignOutput *out) {
    if (!out || !text_valid(defense_attr_name) || (damage_attr_count && !damage_attrs)) {
        return SF2_ANIM_ARGUMENT;
    }
    for (size_t i = 0u; i < damage_attr_count; ++i) {
        if (!text_valid(damage_attrs[i].name)) return SF2_ANIM_ARGUMENT;
    }
    Sf2AnimResult s = validate_settings(settings);
    if (s) return s;
    s = validate_model(attacker);
    if (s) return s;
    s = validate_model(defender);
    if (s) return s;
    return attr_diff_internal(is_player & 0xffu, attacker,
                              defender->attributes, defender->attribute_count, defender,
                              damage_attrs, damage_attr_count, defense_attr_name,
                              settings, env, out);
}

Sf2AnimResult sf2_perk_rating_damage_scale(
    uint32_t is_player,
    const Sf2PerkRatingModel *attacker,
    const Sf2PerkRatingModel *defender,
    const Sf2PerkRatingAttrShift *damage_attrs, size_t damage_attr_count,
    Sf2ItemText defense_attr_name,
    const Sf2PerkRatingSettings *settings,
    const Sf2PerkRatingEnv *env,
    uint32_t *out_bits) {
    if (!out_bits) return SF2_ANIM_ARGUMENT;
    Sf2PerkRatingAlignOutput align;
    Sf2AnimResult s = sf2_perk_rating_attr_diff(
        is_player, attacker, defender, damage_attrs, damage_attr_count,
        defense_attr_name, settings, env, &align);
    if (s) return s;
    float diff = f32_from_bits(align.diff_bits);
    float dr = f32_from_bits(settings->damage_doubling_range_bits);
    float scale = sf2_pow2f(diff / dr);
    *out_bits = bits_from_f32(scale);
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_perk_rating_evaluate(
    const Sf2PerkRatingSettings *settings,
    const Sf2PerkRatingEnv *env,
    const Sf2PerkRatingModel *attacker,
    const Sf2PerkRatingModel *defender,
    const Sf2PerkRatingAttrShift *deltas, size_t delta_count,
    Sf2PerkRatingWorkspace *workspace,
    uint32_t *out_bits) {
    if (!out_bits || !workspace || (delta_count && !deltas)) return SF2_ANIM_ARGUMENT;
    for (size_t i = 0u; i < delta_count; ++i) {
        if (!text_valid(deltas[i].name)) return SF2_ANIM_ARGUMENT;
    }
    Sf2AnimResult s = validate_settings(settings);
    if (s) return s;
    s = validate_model(attacker);
    if (s) return s;
    s = validate_model(defender);
    if (s) return s;

    if ((workspace->damage_attr_capacity && !workspace->damage_attrs) ||
        (workspace->defender_attr_capacity && !workspace->defender_attrs) ||
        (workspace->perks_a_capacity && !workspace->perks_a) ||
        (workspace->perks_b_capacity && !workspace->perks_b) ||
        (workspace->numeric_scratch_size && !workspace->numeric_scratch)) {
        return SF2_ANIM_ARGUMENT;
    }

    const float missing_attr_val = f32_from_bits(0xf99a130cu); /* -1e35f from 0x4a6d4174 */
    float dr = f32_from_bits(settings->damage_doubling_range_bits);
    float total = 0.0f;

    for (size_t ri = 0u; ri < settings->rule_count; ++ri) {
        const Sf2PerkRatingDamageRule *rule = &settings->rules[ri];
        if (!text_eq_cstr(rule->tag, "Damage")) continue;

        uint32_t cancelled = 0u;
        s = sf2_perk_rating_has_item(attacker, rule->cancelling_item, &cancelled);
        if (s) return s;
        if (cancelled) continue;

        if (rule->attribute_count > workspace->damage_attr_capacity) return SF2_ANIM_RANGE;
        if (rule->attribute_count) {
            memcpy(workspace->damage_attrs, rule->attributes,
                   rule->attribute_count * sizeof(Sf2PerkRatingAttrShift));
        }

        /* Exact 0x4a6d4638: add delta shift to first matching damage attribute. */
        for (size_t di = 0u; di < delta_count; ++di) {
            float add = f32_from_bits(deltas[di].shift_bits);
            for (size_t ai = 0u; ai < rule->attribute_count; ++ai) {
                if (text_eq(workspace->damage_attrs[ai].name, deltas[di].name)) {
                    float cur = f32_from_bits(workspace->damage_attrs[ai].shift_bits);
                    workspace->damage_attrs[ai].shift_bits = bits_from_f32(cur + add);
                    break;
                }
            }
        }

        /* Clone defender attributes into workspace (exact 0x4a6d8cdc scope for rating). */
        if (defender->attribute_count > workspace->defender_attr_capacity) return SF2_ANIM_RANGE;
        size_t def_attr_count = defender->attribute_count;
        if (def_attr_count) {
            memcpy(workspace->defender_attrs, defender->attributes,
                   def_attr_count * sizeof(Sf2PerkRatingIntAttr));
        }

        /* Exact 0x4a6d4704: for each delta, for every matching attribute across all defenses,
         * read int from defender clone, add delta float, truncate to int, write back. */
        for (size_t di = 0u; di < delta_count; ++di) {
            float add = f32_from_bits(deltas[di].shift_bits);
            for (size_t dfi = 0u; dfi < rule->defense_count; ++dfi) {
                const Sf2PerkRatingDefenseRule *def = &rule->defenses[dfi];
                for (size_t ai = 0u; ai < def->attribute_count; ++ai) {
                    if (text_eq(def->attributes[ai].name, deltas[di].name)) {
                        int32_t cur = 0;
                        (void)find_int_attr(workspace->defender_attrs, def_attr_count,
                                            deltas[di].name, &cur);
                        int32_t updated = (int32_t)((float)cur + add);
                        s = set_int_attr(workspace->defender_attrs, &def_attr_count,
                                         workspace->defender_attr_capacity,
                                         deltas[di].name, updated);
                        if (s) return s;
                    }
                }
            }
        }

        float rule_sum = 0.0f;
        for (size_t dfi = 0u; dfi < rule->defense_count; ++dfi) {
            const Sf2PerkRatingDefenseRule *def = &rule->defenses[dfi];
            if (def->attribute_count == 0u) return SF2_ANIM_FORMAT;

            /* Exact 0x4a6d9884: checks cancelling_item against ATTACKER (param_1). */
            uint32_t def_cancelled = 0u;
            s = sf2_perk_rating_has_item(attacker, def->cancelling_item, &def_cancelled);
            if (s) return s;
            if (def_cancelled) continue;

            Sf2PerkRatingAlignOutput align;
            s = attr_diff_internal(attacker->is_player & 0xffu, attacker,
                                   workspace->defender_attrs, def_attr_count, defender,
                                   workspace->damage_attrs, rule->attribute_count,
                                   def->attributes[0].name, settings, env, &align);
            if (s) return s;

            float base = sf2_pow2f(f32_from_bits(align.diff_bits) / dr);
            float val = base * f32_from_bits(rule->average_base_damage_bits);
            /* Exact 0x4a6d98c8..0x4a6d98d0: vcmpe s16, #1.0; vmovpl -> clamp >= 1.0 or NaN. */
            if (!(val < 1.0f)) val = 1.0f;

            /* Attacker perks (Me) */
            size_t atk_perk_count = 0u;
            s = sf2_perk_rating_collect_perks(attacker, workspace->perks_a,
                                              workspace->perks_a_capacity, &atk_perk_count);
            if (s) return s;

            for (size_t pi = 0u; pi < atk_perk_count; ++pi) {
                const Sf2PerkRatingPerk *perk = workspace->perks_a[pi];
                if (!perk) continue;
                for (size_t rti = 0u; rti < perk->rating_count; ++rti) {
                    const Sf2PerkRatingEntry *re = &perk->ratings[rti];
                    if (!text_eq_cstr(re->player, "Me")) continue;
                    if (re->damage.length != 0u && !text_eq(re->damage, rule->name)) continue;
                    if (re->defense.length != 0u && !text_eq(re->defense, def->name)) continue;

                    float aspect_val = 0.0f;
                    if (settings->perk_aspect_parameter.length != 0u) {
                        Sf2ItemText pval = perk_find_param(perk, settings->perk_aspect_parameter);
                        uint32_t abits = 0u;
                        s = sf2_perk_rating_strtof(pval, workspace->numeric_scratch,
                                                   workspace->numeric_scratch_size, &abits);
                        if (s) return s;
                        aspect_val = f32_from_bits(abits);
                    }

                    int32_t enemy_int = 0;
                    float enemy_attr = find_int_attr(workspace->defender_attrs, def_attr_count,
                                                     re->enemy_attribute, &enemy_int)
                                       ? (float)enemy_int
                                       : missing_attr_val;
                    uint32_t cbits = 0u;
                    s = sf2_perk_rating_aspect_curve(bits_from_f32(aspect_val - enemy_attr),
                                                     &settings->aspect, &cbits);
                    if (s) return s;
                    float curve = f32_from_bits(cbits);
                    float mult = f32_from_bits(re->multiplier_bits);
                    float span = mult - 1.0f;
                    float prod = span * curve;
                    float factor = 1.0f + prod;
                    val = val * factor;
                }
            }

            /* Defender perks (Enemy) */
            size_t def_perk_count = 0u;
            s = sf2_perk_rating_collect_perks(defender, workspace->perks_b,
                                              workspace->perks_b_capacity, &def_perk_count);
            if (s) return s;

            for (size_t pi = 0u; pi < def_perk_count; ++pi) {
                const Sf2PerkRatingPerk *perk = workspace->perks_b[pi];
                if (!perk) continue;
                for (size_t rti = 0u; rti < perk->rating_count; ++rti) {
                    const Sf2PerkRatingEntry *re = &perk->ratings[rti];
                    if (!text_eq_cstr(re->player, "Enemy")) continue;
                    if (re->damage.length != 0u && !text_eq(re->damage, rule->name)) continue;
                    if (re->defense.length != 0u && !text_eq(re->defense, def->name)) continue;

                    float aspect_val = 0.0f;
                    if (settings->perk_aspect_parameter.length != 0u) {
                        Sf2ItemText pval = perk_find_param(perk, settings->perk_aspect_parameter);
                        uint32_t abits = 0u;
                        s = sf2_perk_rating_strtof(pval, workspace->numeric_scratch,
                                                   workspace->numeric_scratch_size, &abits);
                        if (s) return s;
                        aspect_val = f32_from_bits(abits);
                    }

                    /* Exact 0x4a6d9cd8: Enemy loop ALSO reads EnemyAttribute from defender clone. */
                    int32_t enemy_int = 0;
                    float enemy_attr = find_int_attr(workspace->defender_attrs, def_attr_count,
                                                     re->enemy_attribute, &enemy_int)
                                       ? (float)enemy_int
                                       : missing_attr_val;
                    uint32_t cbits = 0u;
                    s = sf2_perk_rating_aspect_curve(bits_from_f32(aspect_val - enemy_attr),
                                                     &settings->aspect, &cbits);
                    if (s) return s;
                    float curve = f32_from_bits(cbits);
                    float mult = f32_from_bits(re->multiplier_bits);
                    float span = mult - 1.0f;
                    float prod = span * curve;
                    float factor = 1.0f + prod;
                    val = val / factor;
                }
            }

            float weighted = val * f32_from_bits(def->weight_bits);
            rule_sum = rule_sum + weighted;
        }

        /* Exact 0x4a6d9ff4..0x4a6da054: MagicRechargeRate > 0.0f (ble skips <= 0 or NaN). */
        float mrr = f32_from_bits(rule->magic_recharge_rate_bits);
        if (mrr > 0.0f) {
            float pain_base = magic_base(settings, "PainRecharge");
            float dmg_base = magic_base(settings, "DamageRecharge");
            float pain_val = magic_scaled(settings, attacker, "PainRecharge");
            float dmg_val = magic_scaled(settings, attacker, "DamageRecharge");
            float term_dmg = dmg_base * dmg_val;
            float term_pain = pain_base * pain_val;
            float combined = term_dmg + term_pain;
            float scaled_mrr = mrr * combined;
            rule_sum = rule_sum * scaled_mrr;
        }

        total = total + rule_sum;
    }

    *out_bits = bits_from_f32(total);
    return SF2_ANIM_OK;
}
