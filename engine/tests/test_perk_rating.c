#include "sf2/perk_rating.h"

#include <assert.h>
#include <math.h>
#include <string.h>

static Sf2ItemText txt(const char *s) {
    Sf2ItemText t = {s, s ? strlen(s) : 0u};
    return t;
}

static uint32_t fbits(float f) {
    uint32_t b;
    memcpy(&b, &f, sizeof b);
    return b;
}

static float from_bits(uint32_t b) {
    float f;
    memcpy(&f, &b, sizeof f);
    return f;
}

int main(void) {
    /* 1. sf2_perk_rating_strtof */
    char scratch[32];
    uint32_t bits = 0xdeadbeefu;
    assert(sf2_perk_rating_strtof(txt("100"), scratch, sizeof scratch, &bits) == SF2_ANIM_OK);
    assert(bits == fbits(100.0f));
    assert(sf2_perk_rating_strtof(txt("Aspect"), scratch, sizeof scratch, &bits) == SF2_ANIM_OK);
    assert(bits == fbits(0.0f));
    assert(sf2_perk_rating_strtof(txt("-0.0"), scratch, sizeof scratch, &bits) == SF2_ANIM_OK);
    assert(bits == 0x80000000u);
    assert(sf2_perk_rating_strtof(txt("nan"), scratch, sizeof scratch, &bits) == SF2_ANIM_OK);
    assert(bits == 0x7fc00000u);
    assert(sf2_perk_rating_strtof(txt("-nan"), scratch, sizeof scratch, &bits) == SF2_ANIM_OK);
    assert(bits == 0x7fc00000u);
    bits = 0x12345678u;
    assert(sf2_perk_rating_strtof(txt("12345"), scratch, 5u, &bits) == SF2_ANIM_RANGE);
    assert(bits == 0x12345678u);
    assert(sf2_perk_rating_strtof((Sf2ItemText){NULL, 2u}, scratch, sizeof scratch, &bits) == SF2_ANIM_ARGUMENT);
    assert(sf2_perk_rating_strtof(txt("1"), NULL, sizeof scratch, &bits) == SF2_ANIM_ARGUMENT);
    assert(sf2_perk_rating_strtof(txt("1"), scratch, sizeof scratch, NULL) == SF2_ANIM_ARGUMENT);

    /* 2. sf2_perk_rating_aspect_curve */
    Sf2PerkRatingAspectCurve curve = {fbits(108.0f), fbits(1.2f), fbits(0.0f)};
    assert(sf2_perk_rating_aspect_curve(fbits(0.0f), &curve, &bits) == SF2_ANIM_OK);
    assert(fabsf(from_bits(bits) - 1.0f) < 1e-6f);
    assert(sf2_perk_rating_aspect_curve(fbits(108.0f), &curve, &bits) == SF2_ANIM_OK);
    assert(fabsf(from_bits(bits) - 1.1f) < 1e-6f);
    assert(sf2_perk_rating_aspect_curve(fbits(-108.0f), &curve, &bits) == SF2_ANIM_OK);
    assert(fabsf(from_bits(bits) - 0.5f) < 1e-6f);
    /* NaN takes >= 0 branch and propagates NaN */
    assert(sf2_perk_rating_aspect_curve(0x7fc00000u, &curve, &bits) == SF2_ANIM_OK);
    assert(isnan(from_bits(bits)));
    assert(sf2_perk_rating_aspect_curve(0u, NULL, &bits) == SF2_ANIM_ARGUMENT);
    assert(sf2_perk_rating_aspect_curve(0u, &curve, NULL) == SF2_ANIM_ARGUMENT);

    /* 3. sf2_perk_rating_has_item & collect_perks */
    Sf2ItemText tag_fire = txt("Fire");
    Sf2ItemText tag_ice = txt("Ice");
    Sf2PerkRatingPerk p_extra = {1u, 1u, 9u, NULL, 0u, NULL, 0u, &tag_fire, 1u};
    Sf2PerkRatingPerk p_item = {2u, 1u, 0u, NULL, 0u, NULL, 0u, &tag_ice, 1u};
    Sf2PerkRatingPerk p_ench_set = {3u, 0u, 0u, NULL, 0u, NULL, 0u, NULL, 0u};
    Sf2PerkRatingPerk p_ench_norm = {4u, 1u, 0u, NULL, 0u, NULL, 0u, NULL, 0u};
    Sf2PerkRatingPerk *extra_a[] = {&p_extra};
    Sf2PerkRatingPerk *item_perks[] = {&p_item};
    Sf2PerkRatingPerk *ench_perks[] = {&p_ench_set, &p_ench_norm};
    uint32_t set_active[] = {1u, 0u};
    Sf2PerkRatingItem items[2] = {
        {txt("Sword"), txt("Weapon"), 0u, 1u, item_perks, 1u, ench_perks, 2u, set_active},
        {txt("NoMagic"), txt("Armor"), 0u, 1u, NULL, 0u, ench_perks, 2u, set_active},
    };
    Sf2PerkRatingModel m;
    memset(&m, 0, sizeof m);
    m.is_player = 1u;
    m.items = items;
    m.item_count = 2u;
    m.extra_perks_a = extra_a;
    m.extra_perk_a_count = 1u;

    uint32_t found = 99u;
    assert(sf2_perk_rating_has_item(&m, txt("NoMagic"), &found) == SF2_ANIM_OK && found == 1u);
    assert(sf2_perk_rating_has_item(&m, txt("NoRanged"), &found) == SF2_ANIM_OK && found == 0u);
    assert(sf2_perk_rating_has_item(NULL, txt("NoMagic"), &found) == SF2_ANIM_ARGUMENT);

    Sf2PerkRatingPerk *collected[8];
    size_t count = 99u;
    /* Capacity too small must fail without mutating p_item.is_weapon or count */
    assert(sf2_perk_rating_collect_perks(&m, collected, 3u, &count) == SF2_ANIM_RANGE);
    assert(count == 99u && p_item.is_weapon == 0u);

    assert(sf2_perk_rating_collect_perks(&m, collected, 8u, &count) == SF2_ANIM_OK);
    /* extra(1) + sword(1) + sword ench(2) + armor ench_norm(1, set skipped on Armor) = 5 */
    assert(count == 5u);
    assert(collected[0] == &p_extra && collected[1] == &p_item && collected[2] == &p_ench_set &&
           collected[3] == &p_ench_norm && collected[4] == &p_ench_norm);
    assert(p_item.is_weapon == 1u);
    assert(p_ench_norm.is_weapon == 0u); /* last processed by Armor */

    /* Disabled tag filter */
    Sf2ItemText dis_tags[1] = {txt("Fire")};
    m.disabled_tags = dis_tags;
    m.disabled_tag_count = 1u;
    assert(sf2_perk_rating_collect_perks(&m, collected, 8u, &count) == SF2_ANIM_OK);
    assert(count == 4u && collected[0] == &p_item);

    /* Empty disabled tag removes ALL non-NULL perks (exact 0x4a6dac3c) */
    Sf2ItemText dis_empty[1] = {txt("")};
    m.disabled_tags = dis_empty;
    m.disabled_tag_count = 1u;
    assert(sf2_perk_rating_collect_perks(&m, collected, 8u, &count) == SF2_ANIM_OK);
    assert(count == 0u);

    /* 4. Full evaluateRating test + atomic workspace error */
    Sf2PerkRatingAttrShift dmg_attrs[1] = {{txt("WeaponDamage"), fbits(0.0f)}};
    Sf2PerkRatingAttrShift def_attrs[1] = {{txt("BodyDefense"), fbits(0.0f)}};
    Sf2PerkRatingDefenseRule def_rules[1] = {
        {txt("BodyDefense"), fbits(0.5f), txt(""), def_attrs, 1u},
    };
    Sf2PerkRatingDamageRule dmg_rules[2] = {
        {txt("IgnoredTag"), txt("Other"), txt(""), fbits(0.0f), fbits(0.1f), fbits(0.0f), fbits(0.0f), dmg_attrs, 1u, def_rules, 1u},
        {txt("Damage"), txt("Weapon"), txt(""), fbits(0.0f), fbits(0.1f), fbits(0.0f), fbits(0.0f), dmg_attrs, 1u, def_rules, 1u},
    };
    Sf2PerkRatingAttrShift targets[2] = {
        {txt("WeaponDamage"), fbits(12.0f)},
        {txt("BodyDefense"), fbits(12.0f)},
    };
    Sf2PerkRatingSettings settings;
    memset(&settings, 0, sizeof settings);
    settings.damage_doubling_range_bits = fbits(10.0f);
    settings.aspect = curve;
    settings.perk_aspect_parameter = txt("Aspect");
    settings.rules = dmg_rules;
    settings.rule_count = 2u;
    settings.align_targets = targets;
    settings.align_target_count = 2u;

    Sf2PerkRatingIntAttr atk_int[2] = {{txt("WeaponDamage"), 20}, {txt("EnchantmentResistance"), 10}};
    Sf2PerkRatingIntAttr def_int[2] = {{txt("BodyDefense"), 20}, {txt("EnchantmentResistance"), 10}};
    Sf2PerkRatingAlignRule align_rules[1] = {{fbits(0.0f), fbits(0.0f), 0, 2u}};

    Sf2PerkRatingEntry re_me = {txt("Me"), txt("Weapon"), txt("BodyDefense"), fbits(2.0f), txt("EnchantmentResistance")};
    Sf2PerkRatingParam rp_me = {txt("Aspect"), txt("10")};
    Sf2PerkRatingPerk perk_me = {10u, 1u, 0u, &re_me, 1u, &rp_me, 1u, NULL, 0u};
    Sf2PerkRatingPerk *atk_perks[] = {&perk_me};

    Sf2PerkRatingModel atk, def;
    memset(&atk, 0, sizeof atk);
    memset(&def, 0, sizeof def);
    atk.is_player = 1u;
    atk.attributes = atk_int;
    atk.attribute_count = 2u;
    atk.align_rules = align_rules;
    atk.align_rule_count = 1u;
    atk.extra_perks_a = atk_perks;
    atk.extra_perk_a_count = 1u;

    def.is_player = 0u;
    def.attributes = def_int;
    def.attribute_count = 2u;
    def.align_rules = align_rules;
    def.align_rule_count = 1u;

    Sf2PerkRatingAttrShift ws_dmg[4];
    Sf2PerkRatingIntAttr ws_def[8];
    Sf2PerkRatingPerk *ws_pa[8];
    Sf2PerkRatingPerk *ws_pb[8];
    char ws_num[64];
    Sf2PerkRatingWorkspace ws = {ws_dmg, 4u, ws_def, 8u, ws_pa, 8u, ws_pb, 8u, ws_num, sizeof ws_num};
    Sf2PerkRatingEnv env = {0u, 0u};

    bits = 0u;
    assert(sf2_perk_rating_evaluate(&settings, &env, &atk, &def, NULL, 0u, &ws, &bits) == SF2_ANIM_OK);
    /* base = 2^0 = 1.0, val = 0.1, Me mult=2 with diff=0 -> curve=1.0 -> factor=2.0 -> val=0.2, * weight 0.5 = 0.1 */
    assert(fabsf(from_bits(bits) - 0.1f) < 1e-6f);

    /* Insufficient workspace capacity fails atomically without writing out_bits */
    ws.defender_attr_capacity = 1u;
    bits = 0xabcdef01u;
    assert(sf2_perk_rating_evaluate(&settings, &env, &atk, &def, NULL, 0u, &ws, &bits) == SF2_ANIM_RANGE);
    assert(bits == 0xabcdef01u);

    /* 0 defense attributes returns SF2_ANIM_FORMAT */
    ws.defender_attr_capacity = 8u;
    def_rules[0].attribute_count = 0u;
    assert(sf2_perk_rating_evaluate(&settings, &env, &atk, &def, NULL, 0u, &ws, &bits) == SF2_ANIM_FORMAT);
    assert(bits == 0xabcdef01u);

    return 0;
}
