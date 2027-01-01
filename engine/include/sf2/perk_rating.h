#ifndef SF2_PERK_RATING_H
#define SF2_PERK_RATING_H

#include <stddef.h>
#include <stdint.h>

#include "sf2/animation.h"
#include "sf2/item.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Portable Perk Rating Evaluation (0x4a6d8638 / 0x4a6d9644 / 0x4a6da818 /
 * 0x4a6b6a5c / 0x4a6b7258 / 0x4a6d70b8 / 0x4a6d41e0 / 0x4a6d4638 / 0x4a6d4704).
 * All arrays and workspace buffers are caller-owned; zero heap allocation. */

typedef struct Sf2PerkRatingAttrShift {
    Sf2ItemText name;
    uint32_t shift_bits;
} Sf2PerkRatingAttrShift;

typedef struct Sf2PerkRatingDefenseRule {
    Sf2ItemText name;
    uint32_t weight_bits;
    Sf2ItemText cancelling_item;
    const Sf2PerkRatingAttrShift *attributes;
    size_t attribute_count;
} Sf2PerkRatingDefenseRule;

typedef struct Sf2PerkRatingDamageRule {
    Sf2ItemText tag;
    Sf2ItemText name;
    Sf2ItemText cancelling_item;
    uint32_t average_quantity_bits;
    uint32_t average_base_damage_bits;
    uint32_t recharge_rate_bits;
    uint32_t magic_recharge_rate_bits;
    const Sf2PerkRatingAttrShift *attributes;
    size_t attribute_count;
    const Sf2PerkRatingDefenseRule *defenses;
    size_t defense_count;
} Sf2PerkRatingDamageRule;

typedef struct Sf2PerkRatingAspectCurve {
    uint32_t doubling_range_bits;
    uint32_t limit_bits;
    uint32_t antilimit_bits;
} Sf2PerkRatingAspectCurve;

typedef struct Sf2PerkRatingAlignFormula {
    Sf2ItemText name;
    uint32_t damage_multiplier_bits;
    uint32_t net_damage_bits;
    uint32_t min_attr_diff_bits;
    Sf2ItemText apply_to;
} Sf2PerkRatingAlignFormula;

typedef struct Sf2PerkRatingMagicEntry {
    Sf2ItemText name;
    uint32_t base_bits;
    Sf2ItemText attribute;
} Sf2PerkRatingMagicEntry;

typedef struct Sf2PerkRatingSettings {
    uint32_t impossible_ratio_bits;
    uint32_t easy_ratio_bits;
    uint32_t damage_doubling_range_bits;
    Sf2PerkRatingAspectCurve aspect;
    Sf2ItemText perk_aspect_parameter;
    const Sf2PerkRatingDamageRule *rules;
    size_t rule_count;
    const Sf2PerkRatingAttrShift *align_targets;
    size_t align_target_count;
    const Sf2PerkRatingAlignFormula *align_formulas;
    size_t align_formula_count;
    const Sf2PerkRatingMagicEntry *magic_entries;
    size_t magic_entry_count;
} Sf2PerkRatingSettings;

typedef struct Sf2PerkRatingEntry {
    Sf2ItemText player;
    Sf2ItemText damage;
    Sf2ItemText defense;
    uint32_t multiplier_bits;
    Sf2ItemText enemy_attribute;
} Sf2PerkRatingEntry;

typedef struct Sf2PerkRatingParam {
    Sf2ItemText key;
    Sf2ItemText value;
} Sf2PerkRatingParam;

typedef struct Sf2PerkRatingPerk {
    uint32_t id;
    uint32_t kind;
    uint32_t is_weapon;
    const Sf2PerkRatingEntry *ratings;
    size_t rating_count;
    const Sf2PerkRatingParam *params;
    size_t param_count;
    const Sf2ItemText *tags;
    size_t tag_count;
} Sf2PerkRatingPerk;

typedef struct Sf2PerkRatingItem {
    Sf2ItemText name;
    Sf2ItemText type;
    uint32_t is_custom_or_disabled;
    uint32_t account_has_item;
    Sf2PerkRatingPerk *const *perks;
    size_t perk_count;
    Sf2PerkRatingPerk *const *enchant_perks;
    size_t enchant_perk_count;
    const uint32_t *enchant_set_active;
} Sf2PerkRatingItem;

typedef struct Sf2PerkRatingAlignRule {
    uint32_t k_bits;
    uint32_t shift_bits;
    int32_t priority;
    uint32_t mode;
} Sf2PerkRatingAlignRule;

typedef struct Sf2PerkRatingIntAttr {
    Sf2ItemText name;
    int32_t value;
} Sf2PerkRatingIntAttr;

typedef struct Sf2PerkRatingModel {
    uint32_t is_player;
    const Sf2PerkRatingIntAttr *attributes;
    size_t attribute_count;
    const Sf2PerkRatingAlignRule *align_rules;
    size_t align_rule_count;
    const Sf2PerkRatingItem *items;
    size_t item_count;
    Sf2PerkRatingPerk *const *extra_perks_a;
    size_t extra_perk_a_count;
    Sf2PerkRatingPerk *const *extra_perks_b;
    size_t extra_perk_b_count;
    Sf2PerkRatingPerk *const *extra_perks_c;
    size_t extra_perk_c_count;
    const Sf2ItemText *disabled_tags;
    size_t disabled_tag_count;
} Sf2PerkRatingModel;

typedef struct Sf2PerkRatingEnv {
    uint32_t eclipse_on;
    uint32_t raid_mode;
} Sf2PerkRatingEnv;

typedef struct Sf2PerkRatingWorkspace {
    Sf2PerkRatingAttrShift *damage_attrs;
    size_t damage_attr_capacity;
    Sf2PerkRatingIntAttr *defender_attrs;
    size_t defender_attr_capacity;
    Sf2PerkRatingPerk **perks_a;
    size_t perks_a_capacity;
    Sf2PerkRatingPerk **perks_b;
    size_t perks_b_capacity;
    void *numeric_scratch;
    size_t numeric_scratch_size;
} Sf2PerkRatingWorkspace;

typedef struct Sf2PerkRatingAlignOutput {
    uint32_t diff_bits;
    uint32_t target_diff_bits;
    uint32_t k_bits;
    uint32_t shift_bits;
} Sf2PerkRatingAlignOutput;

/* Exact 0x4a2176ac -> 0x4a7afb40 (strtof: strtod prefix, NaN -> 0x7fc00000). */
Sf2AnimResult sf2_perk_rating_strtof(
    Sf2ItemText text, void *scratch, size_t scratch_size, uint32_t *out_bits);

/* Exact 0x4a6da818 aspect scaling curve. */
Sf2AnimResult sf2_perk_rating_aspect_curve(
    uint32_t diff_bits, const Sf2PerkRatingAspectCurve *curve, uint32_t *out_bits);

/* Exact 0x4a6d41e0 cancelling-item check over model->items. */
Sf2AnimResult sf2_perk_rating_has_item(
    const Sf2PerkRatingModel *model, Sf2ItemText item_name, uint32_t *out_found);

/* Exact 0x4a6d70b8 perk collection (updates perk->is_weapon and filters disabled tags). */
Sf2AnimResult sf2_perk_rating_collect_perks(
    const Sf2PerkRatingModel *model,
    Sf2PerkRatingPerk **out_perks, size_t capacity, size_t *out_count);

/* Exact 0x4a6b6a5c attribute difference calculation. */
Sf2AnimResult sf2_perk_rating_attr_diff(
    uint32_t is_player,
    const Sf2PerkRatingModel *attacker,
    const Sf2PerkRatingModel *defender,
    const Sf2PerkRatingAttrShift *damage_attrs, size_t damage_attr_count,
    Sf2ItemText defense_attr_name,
    const Sf2PerkRatingSettings *settings,
    const Sf2PerkRatingEnv *env,
    Sf2PerkRatingAlignOutput *out);

/* Exact 0x4a6b7258 damage scale: powf(2.0f, diff / damage_doubling_range). */
Sf2AnimResult sf2_perk_rating_damage_scale(
    uint32_t is_player,
    const Sf2PerkRatingModel *attacker,
    const Sf2PerkRatingModel *defender,
    const Sf2PerkRatingAttrShift *damage_attrs, size_t damage_attr_count,
    Sf2ItemText defense_attr_name,
    const Sf2PerkRatingSettings *settings,
    const Sf2PerkRatingEnv *env,
    uint32_t *out_bits);

/* Exact 0x4a6d9644 top-level combat & perk rating evaluation. */
Sf2AnimResult sf2_perk_rating_evaluate(
    const Sf2PerkRatingSettings *settings,
    const Sf2PerkRatingEnv *env,
    const Sf2PerkRatingModel *attacker,
    const Sf2PerkRatingModel *defender,
    const Sf2PerkRatingAttrShift *deltas, size_t delta_count,
    Sf2PerkRatingWorkspace *workspace,
    uint32_t *out_bits);

#ifdef __cplusplus
}
#endif

#endif
