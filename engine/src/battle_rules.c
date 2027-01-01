#include "sf2/battle_rules.h"

#include <stdlib.h>
#include <string.h>

#include "sf2/fight_perks.h"
#include "sf2/rule_draw.h"
#include "sf2/fight_triggers.h"

#define NONE SF2_TREE_NONE

static Sf2AnimResult node_of(const Sf2FightSession *s, uint32_t fighter, const char *name, const Sf2SceneNode **out)
{
    const Sf2ModelRuntime *r = &s->fighters[fighter].runtime;
    const size_t size = strlen(name);
    for (uint32_t i = 0u; i < r->node_count; ++i) {
        const char *text = NULL;
        size_t length = 0u;
        if (sf2_model_scene_text(r->asset, r->nodes[i].name, &text, &length) == SF2_SCENE_OK && length == size && !memcmp(text, name, size)) {
            *out = &r->nodes[i];
            return SF2_ANIM_OK;
        }
    }
    return SF2_ANIM_FORMAT;
}

static float number(const Sf2Tree *t, uint32_t row, const char *name, float otherwise)
{
    const char *text = sf2_tree_attribute(t, row, name);
    return text ? strtof(text, NULL) : otherwise;
}

static Sf2AnimResult add_node(Sf2BattleRules *b, Sf2BattleRule *rule, const Sf2Tree *t, uint32_t row, const char *name)
{
    if (rule->node_count == SF2_BATTLE_RULE_NODES) return SF2_ANIM_RANGE;
    const uint32_t k = rule->node_count++;
    rule->least[k] = number(t, row, "Min", -1.0e35f);
    rule->most[k] = number(t, row, "Max", 1.0e35f);
    return node_of(b->session, rule->fighter, sf2_tree_attribute_or(t, row, name, ""), &rule->nodes[k]);
}

/* One of the words of a list, or otherwise. */
static int32_t word_of(const char *text, const char *const *words, int32_t count, int32_t otherwise)
{
    for (int32_t i = 0; i < count; ++i) if (!strcmp(words[i], text)) return i;
    return otherwise;
}

static int is_for(const Sf2Tree *t, uint32_t row, uint32_t fighter)
{
    const char *to = sf2_tree_attribute_or(t, row, "ApplyTo", "");
    return !*to || !strcmp(to, "All") || !strcmp(to, fighter ? "Bot" : "Player");
}

/* <AlignTargetAttributes> of internalSettings.xml (0x4a90cee4): 0x4a4adb14 gives every AttributesRule a row for each, 0, and 0x4a4ad738 adds
 * the WarriorPower of the rule to all of them. tools/verify-battle-rules.py compares the names with the file. */
static const char *const kPowered[] = {"WeaponDamage", "UnarmedDamage", "BodyDefense", "HeadDefense", "RangedDamage", "MagicDamage", "EnchantmentResistance"};

/* 0x4a4ad378 for a rule that was drawn: vcvt.s32.f32 of the sum, for every attribute of the fighter that it names. */
static void change_attributes(Sf2FightSession *s, const Sf2Tree *t, uint32_t row, uint32_t fighter)
{
    const Sf2PerkRatingModel *f = &s->hit_data.fighters[fighter];
    for (size_t k = 0u; k < f->attribute_count; ++k) {
        Sf2PerkRatingIntAttr *a = (Sf2PerkRatingIntAttr *)(uintptr_t)&f->attributes[k];     /* in the workspace of the session */
        char name[48];
        if (a->name.length >= sizeof(name)) continue;
        memcpy(name, a->name.data, a->name.length);
        name[a->name.length] = 0;
        float more = number(t, row, name, 0.0f);
        if (word_of(name, kPowered, sizeof(kPowered) / sizeof(kPowered[0]), -1) >= 0) more += number(t, row, "WarriorPower", 0.0f);
        else if (!sf2_tree_attribute(t, row, name)) continue;
        const float value = (float)a->value + more;
        a->value = value >= 2147483648.0f ? INT32_MAX : value <= -2147483648.0f ? INT32_MIN : (int32_t)value;
    }
    if (s->weapons.fighters[fighter].attribute) s->weapons.fighters[fighter].full = s->weapons.fighters[fighter].attribute->value;
}

/* The answers of 0x4a238424 and 0x4a23831c: -1 without the word. */
static int32_t wanted(const Sf2Tree *t, uint32_t row, const char *name)
{
    const char *text = sf2_tree_attribute(t, row, name);
    return text ? *text && strchr("1tTyY", *text) != NULL : -1;
}

static uint32_t has_name(const Sf2MoveTextList *names, const char *name)
{
    const size_t size = strlen(name);
    for (uint32_t k = 0u; k < names->count; ++k)
        if (names->items[k].length == size && !memcmp(names->items[k].data, name, size)) return 1u;
    return 0u;
}

/* 0x4a4af2a4: every Move with this name whose Attacks no earlier rule for the same fighter has marked. A Factor or a RepeatFactor (0x4a4705b0)
 * that is neither 0 nor 1 stands nowhere in stages.xml. */
static void vain_moves(Sf2BattleRules *b, const Sf2Tree *t, uint32_t r, uint32_t fighter)
{
    const float factor = number(t, r, "Factor", 1.0f);
    const Sf2Fight *f = &b->session->fight;
    uint8_t *flags = (uint8_t *)(uintptr_t)b->session->hits.move_flags;     /* the file of the fight, in the memory of the caller */
    if ((factor != 0.0f && factor != 1.0f) || number(t, r, "RepeatFactor", 1.0f) != 1.0f || !flags) { ++b->unknown; return; }
    const uint8_t told = SF2_FIGHT_MOVE_TOLD(!fighter), vain = SF2_FIGHT_MOVE_VAIN(!fighter);
    const char *name = sf2_tree_attribute_or(t, r, "Animation", "");
    for (uint32_t m = 0u; m < f->move_count; ++m) {
        if (flags[m] & told || !has_name(&f->moves[m].names, name)) continue;
        flags[m] = (uint8_t)(flags[m] | told | (factor == 0.0f ? vain : 0u));
    }
}

static Sf2AnimResult read_animations(Sf2BattleRule *rule, const Sf2Tree *t, uint32_t row)
{
    for (uint32_t n = sf2_tree_child(t, row, "Animation"); n != NONE; n = sf2_tree_next(t, n, "Animation")) {
        if (rule->move_count == SF2_BATTLE_RULE_MOVES) return SF2_ANIM_RANGE;
        const char *name = sf2_tree_attribute_or(t, n, "Name", "");
        rule->moves[rule->move_count++] = (Sf2MoveText){name, (uint32_t)strlen(name)};
    }
    return SF2_ANIM_OK;
}

static Sf2AnimResult read_rules(Sf2BattleRules *b, const Sf2Tree *t, uint32_t rules, int one, int nested, uint32_t *drawn);

/* Which one of a <RandomRule> is on. */
static uint32_t chosen_of(const Sf2Tree *t, uint32_t rules, uint32_t count, uint32_t round, uint32_t *drawn)
{
    const int again = !strcmp(sf2_tree_attribute_or(t, rules, "Refresh", ""), "EachRound");
    return sf2_rule_draw(count, again ? round : 0u, !sf2_tree_integer(t, rules, "NoDoubles", 0), drawn);
}

/* One rule for one fighter. */
static Sf2AnimResult read_one(Sf2BattleRules *b, const Sf2Tree *t, uint32_t r, const char *tag, uint32_t fighter)
{
    const char *name = sf2_tree_attribute_or(t, r, "Name", "");
    if (!strcmp(tag, "NoAnimation")) {
        if (b->forbidden_count[fighter] == SF2_BATTLE_RULE_NAMES) return SF2_ANIM_RANGE;
        b->forbidden[fighter][b->forbidden_count[fighter]++] = (Sf2MoveText){name, (uint32_t)strlen(name)};
        return SF2_ANIM_OK;
    }
    if (!strcmp(tag, "RemoveInterval")) {
        if (strcmp(sf2_tree_attribute_or(t, r, "Type", ""), "Block")) ++b->unknown;
        else b->no_block[fighter] = 1u;
        return SF2_ANIM_OK;
    }
    if (!strcmp(tag, "NoHealthBar")) { b->no_bar[fighter] = 1u; return SF2_ANIM_OK; }
    if (!strcmp(tag, "Invulnerability")) { b->invulnerable[fighter] = 1u; return SF2_ANIM_OK; }
    if (!strcmp(tag, "DamageFactor")) { vain_moves(b, t, r, fighter); return SF2_ANIM_OK; }
    if (!strcmp(tag, "RechargeMagicEachRound")) { b->recharge[fighter] = 1u; return SF2_ANIM_OK; }
    static const struct { const char *tag; uint32_t kind; } kinds[] = {{"HotGround", SF2_BATTLE_HOT_GROUND}, {"Ringout", SF2_BATTLE_RINGOUT}, {"Regeneration", SF2_BATTLE_REGENERATION},
        {"LoseFall", SF2_BATTLE_LOSE_FALL}, {"Lifesteal", SF2_BATTLE_LIFESTEAL}, {"WinStyle", SF2_BATTLE_WIN_STYLE}, {"WinCombo", SF2_BATTLE_WIN_COMBO},
        {"WinShock", SF2_BATTLE_WIN_SHOCK}};
    uint32_t kind = SF2_BATTLE_RULE_NONE;
    for (size_t i = 0u; i < sizeof(kinds) / sizeof(kinds[0]); ++i) if (!strcmp(tag, kinds[i].tag)) kind = kinds[i].kind;
    if (b->count == SF2_BATTLE_RULES) return SF2_ANIM_RANGE;
    if (sf2_tree_attribute(t, r, "Sequence") || sf2_tree_integer(t, r, "WeaponStrike", 0) || (sf2_tree_integer(t, r, "Death", 0) && kind != SF2_BATTLE_HOT_GROUND && kind != SF2_BATTLE_RINGOUT)) { ++b->unknown; return SF2_ANIM_OK; }
    Sf2BattleRule *rule = &b->rows[b->count++];
    *rule = (Sf2BattleRule){.kind = kind, .fighter = fighter, .death = sf2_tree_integer(t, r, "Death", 0) != 0};
    if (kind == SF2_BATTLE_REGENERATION) {
        rule->frames = number(t, r, "FramesAfterHit", 0.0f);
        rule->rate = number(t, r, "Rate", 0.0f);
        return SF2_ANIM_OK;
    }
    if (kind == SF2_BATTLE_LIFESTEAL) {
        rule->rate = number(t, r, "DamagePart", 0.0f);
        return SF2_ANIM_OK;
    }
    if (kind == SF2_BATTLE_WIN_STYLE) {
        static const char *const styles[6] = {"Turtle", "Hard", "Brutal", "Aggressive", "Crazy", "Fantastic"};
        rule->value = word_of(sf2_tree_attribute_or(t, r, "Type", ""), styles, 6, 0);
        return SF2_ANIM_OK;
    }
    if (kind == SF2_BATTLE_WIN_SHOCK) return SF2_ANIM_OK;       /* 0x4a4c50f8 reads nothing more */
    if (kind == SF2_BATTLE_WIN_COMBO) {
        rule->value = sf2_tree_integer(t, r, "Value", 0);
        return SF2_ANIM_OK;
    }
    if (kind == SF2_BATTLE_RINGOUT || kind == SF2_BATTLE_LOSE_FALL) {
        if (strcmp(sf2_tree_attribute_or(t, r, "Axis", ""), kind == SF2_BATTLE_RINGOUT ? "X" : "Y")) { --b->count; ++b->unknown; return SF2_ANIM_OK; }
        if (kind == SF2_BATTLE_RINGOUT) return add_node(b, rule, t, r, "Node");
        const Sf2AnimResult rc = read_animations(rule, t, r);
        if (rc != SF2_ANIM_OK) return rc;
        rule->least[0] = number(t, r, "Min", -1.0e5f);
        rule->most[0] = number(t, r, "Max", 1.0e5f);
        rule->with_center = !strcmp(sf2_tree_attribute_or(t, r, "Node", ""), "COM");        /* the special node of the model: the port keeps it apart */
        return rule->with_center ? SF2_ANIM_OK : add_node(b, rule, t, r, "Node");
    }
    rule->frames = number(t, r, "Frames", 0.0f);
    for (uint32_t n = sf2_tree_child(t, r, "Node"); n != NONE; n = sf2_tree_next(t, n, "Node")) {
        if (strcmp(sf2_tree_attribute_or(t, n, "Axis", ""), "Y")) return SF2_ANIM_UNSUPPORTED;
        const Sf2AnimResult rc = add_node(b, rule, t, n, "Name");
        if (rc != SF2_ANIM_OK) return rc;
    }
    return read_animations(rule, t, r);
}

/* One rule for the fight as a whole. 1: it was one. */
static int read_whole(Sf2BattleRules *b, const Sf2Tree *t, uint32_t r, const char *tag)
{
    Sf2FightSession *s = b->session;
    if (!strcmp(tag, "Points")) {                               /* 0x4a4b8ee4 */
        static const char *const types[2] = {"Contest", "Score"}, *const places[2] = {"HeadDefense", "BodyDefense"};
        b->has_points = 1u;
        b->point_rule.type = (uint32_t)word_of(sf2_tree_attribute_or(t, r, "Type", "Contest"), types, 2, 0);
        b->point_rule.defense = (uint32_t)word_of(sf2_tree_attribute_or(t, r, "Defense", ""), places, 2, SF2_BATTLE_POINTS_ANY);
        b->point_rule.most = sf2_tree_integer(t, r, "Max", 0);
        b->point_rule.block = wanted(t, r, "Block");
        b->point_rule.critical = wanted(t, r, "Critical");
        b->point_rule.shock = wanted(t, r, "Shock");
    } else if (!strcmp(tag, "TimeOutWin")) {                    /* 0x4a4c4b64: always for the player */
        if (b->count == SF2_BATTLE_RULES) ++b->unknown;
        else b->rows[b->count++] = (Sf2BattleRule){.kind = SF2_BATTLE_TIME_OUT_WIN};
    } else if (!strcmp(tag, "Darkness")) {                      /* 0x4a4afb78 */
        static const char *const parts[4] = {"LightLasting", "DarkOn", "DarkLasting", "LightOn"};
        int32_t sum = 0;
        for (uint32_t i = 0u; i < 4u; ++i) b->dark_until[i] = sum += sf2_tree_integer(t, r, parts[i], 0);
        b->has_dark = 1u;
    } else if (!strcmp(tag, "ChangeFight")) {                   /* 0x4a4ae044: -1, nothing changes */
        const int32_t rounds = sf2_tree_integer(t, r, "Rounds", -1), seconds = sf2_tree_integer(t, r, "RoundTime", -1);
        if (rounds > 0) s->rules.rounds = (uint32_t)rounds;
        if (seconds > 0) {
            s->rules.seconds = s->round.seconds = seconds;
            s->round.ticks = seconds * 60;                      /* the first round has begun already */
        }
    } else if (!strcmp(tag, "SetTactic")) b->tactic = sf2_tree_attribute(t, r, "Name");
    else if (!strcmp(tag, "InvertJoystick")) b->inverted = 1u;
    else if (!strcmp(tag, "RandomArea")) {                      /* 0x4a4ba320, 0x4a4ba1a4 */
        Sf2BattleArea *a = &b->area;
        static const char *const parts[4] = {"FadeIn", "FramesOn", "FadeOut", "FramesOff"};     /* what the names say is not what they do */
        int32_t sum = 0;
        if (a->present) ++b->unknown;
        a->present = 1u;
        a->image = sf2_tree_attribute_or(t, r, "Image", "");
        a->icon = sf2_tree_attribute_or(t, r, "Icon", "");
        a->width = number(t, r, "Width", 0.0f);
        for (uint32_t i = 0u; i < 4u; ++i) a->until[i] = sum += sf2_tree_integer(t, r, parts[i], 0);
        a->in_step = 255.0f / (float)(a->until[1] - a->until[0]);
        a->out_step = 255.0f / (float)(a->until[3] - a->until[2]);
        const Sf2AnimWall *wall = &b->session->live[0]->animation.loop.wall;        /* Wall and Width - Wall of the location */
        a->least = wall->wall_at_e0 - b->middle + a->width * 0.5f;
        a->most = wall->wall_at_e4 - b->middle - a->width * 0.5f;
    }
    else return 0;
    return 1;
}

/* nested: the rules of a <RandomRule> or a <ComplexRule>; tools/sf2_weapons.py puts the Attributes and the Tactic of the others into the files,
 * but never those with Eclipse="1" or with a Round: they come from here when the mode is on or the round has come. */
static Sf2AnimResult read_rules(Sf2BattleRules *b, const Sf2Tree *t, uint32_t rules, int one, int nested, uint32_t *drawn)
{
    uint32_t count = 0u, chosen = 0u;
    for (uint32_t r = sf2_tree_child(t, rules, NULL); r != NONE; r = sf2_tree_next(t, r, NULL)) ++count;
    if (!count) return SF2_ANIM_OK;
    if (one) chosen = chosen_of(t, rules, count, b->round, drawn);      /* the steps of sf2_fight_player_equip */
    count = 0u;
    for (uint32_t r = sf2_tree_child(t, rules, NULL); r != NONE; r = sf2_tree_next(t, r, NULL), ++count) {
        const char *tag = sf2_tree_tag(t, r), *name = sf2_tree_attribute_or(t, r, "Name", "");
        Sf2AnimResult rc = SF2_ANIM_OK;
        if ((one && count != chosen) || !sf2_tree_rule_in_mode(t, r, b->eclipse)) continue;
        /* 0x4a4bdf54: a rule with Round="6" works in the sixth round alone; every fight that has one gives a round to each of six opponents. */
        const int32_t only = sf2_tree_integer(t, r, "Round", 0);
        if (only && only != (int32_t)b->round + 1) continue;
        if (!strcmp(tag, "RandomRule")) {
            if (drawn) rc = read_rules(b, t, r, 1, 1, drawn);
            else ++b->unknown;
        } else if (!strcmp(tag, "ComplexRule")) rc = read_rules(b, t, r, 0, 1, drawn);
        else if (!strcmp(tag, "Attributes")) {
            const int here = nested || only || sf2_tree_integer(t, r, "Eclipse", 0) == 1;
            for (uint32_t i = 0u; i < 2u && here; ++i) if (is_for(t, r, i)) change_attributes(b->session, t, r, i);
        } else if (!nested && !strcmp(tag, "SetTactic")) continue;
        else if (read_whole(b, t, r, tag)) continue;
        else if (!strcmp(tag, "NoButton")) {
            static const char *const buttons[4] = {"Punch", "Kick", "Ranged", "Magic"};
            uint32_t k = 0u;
            while (k < 4u && strcmp(buttons[k], name)) ++k;
            if (k == 4u) ++b->unknown;
            else b->removed_buttons |= 1u << k;                 /* 0x4a4c0ffc: of the controller of the player, whatever ApplyTo says */
        } else {
            static const char *const known[] = {"NoAnimation", "RemoveInterval", "HotGround", "Ringout", "Regeneration", "LoseFall", "Lifesteal", "WinStyle", "WinCombo", "WinShock", "NoHealthBar", "Invulnerability",
                                                "RechargeMagicEachRound", "DamageFactor"};
            if (word_of(tag, known, sizeof(known) / sizeof(known[0]), -1) < 0) continue;        /* what other parts of the port read: RequireItem, EquipItem, Perk ... */
            for (uint32_t i = 0u; i < 2u && rc == SF2_ANIM_OK; ++i) if (is_for(t, r, i)) rc = read_one(b, t, r, tag, i);
        }
        if (rc != SF2_ANIM_OK) return rc;
    }
    return SF2_ANIM_OK;
}

static uint32_t find_perks(const Sf2Tree *t, uint32_t rules, int one, int nested, uint32_t *drawn, uint32_t eclipse, uint32_t round, uint32_t side, uint32_t *nodes, uint32_t n, uint32_t capacity)
{
    uint32_t count = 0u, chosen = 0u;
    for (uint32_t r = sf2_tree_child(t, rules, NULL); r != NONE; r = sf2_tree_next(t, r, NULL)) ++count;
    if (!count) return n;
    if (one) chosen = chosen_of(t, rules, count, round, drawn);         /* the same step as in read_rules */
    count = 0u;
    for (uint32_t r = sf2_tree_child(t, rules, NULL); r != NONE; r = sf2_tree_next(t, r, NULL), ++count) {
        const char *tag = sf2_tree_tag(t, r);
        if ((one && count != chosen) || !sf2_tree_rule_in_mode(t, r, eclipse)) continue;
        if (!strcmp(tag, "RandomRule")) n = find_perks(t, r, 1, 1, drawn, eclipse, round, side, nodes, n, capacity);
        else if (!strcmp(tag, "ComplexRule")) n = find_perks(t, r, 0, nested, drawn, eclipse, round, side, nodes, n, capacity);
        else if (nested && !strcmp(tag, "Perk") && is_for(t, r, side) && n < capacity) nodes[n++] = r;
    }
    return n;
}

uint32_t sf2_battle_rules_perks(const Sf2Tree *stages, uint32_t battle, uint32_t fight, uint32_t drawn, uint32_t eclipse, uint32_t side, uint32_t *nodes, uint32_t capacity)
{
    return sf2_battle_rules_perks_round(stages, battle, fight, drawn, eclipse, 0u, side, nodes, capacity);
}

uint32_t sf2_battle_rules_perks_round(const Sf2Tree *stages, uint32_t battle, uint32_t fight, uint32_t drawn, uint32_t eclipse, uint32_t round, uint32_t side, uint32_t *nodes, uint32_t capacity)
{
    const uint32_t from[2] = {battle, fight};
    uint32_t n = 0u;
    for (uint32_t i = 0u; stages && nodes && side < 2u && i < 2u; ++i) {
        const uint32_t rules = from[i] == NONE ? NONE : sf2_tree_child(stages, from[i], "Rules");
        if (rules != NONE) n = find_perks(stages, rules, 0, 0, &drawn, eclipse != 0u, round, side, nodes, n, capacity);
    }
    return n;
}

static void renew(Sf2BattleRule *r)
{
    r->seconds = (int32_t)(r->frames / 60.0f);
    r->counted = 0.0f;
}

void sf2_battle_rules_round(Sf2BattleRules *b)
{
    for (uint32_t i = 0u; b && i < 2u; ++i)
        if (b->recharge[i]) sf2_fight_start_charge(&b->session->hits, &b->session->hurt[i], b->session->live[i]);
    for (uint32_t i = 0u; b && i < b->count; ++i) {
        Sf2BattleRule *r = &b->rows[i];
        r->renewed = r->ticks = r->listed = 0u;
        r->move = NULL;
        r->counted = 0.0f;
        if (r->kind == SF2_BATTLE_HOT_GROUND) renew(r);
    }
    if (!b) return;
    b->points[0] = b->points[1] = 0;                            /* 0x4a4b8af4 */
    b->dark_frame = 0;
    b->darkness = 0.0f;
    b->area.frame = 0;                                          /* 0x4a4ba1a4: the place stays */
    b->area.alpha = 0.0f;
    b->area.on = 0u;
    for (uint32_t i = 0u; i < 2u; ++i) b->session->hurt[i].invulnerable = (uint8_t)b->invulnerable[i];      /* 0x4a4c07a8 -> 0x4a4c014c */
}

/* 0x4a4c0210: why the round ends (+0x754) and who has won it. The last rule that fires in a frame is the one that counts. */
static void end_round(Sf2BattleRules *b, uint32_t reason, uint32_t winner)
{
    b->session->round.reserved[0] = (uint8_t)reason;
    b->session->round.reserved[1] = (uint8_t)winner;
}

/* Reason 5: 0x4a4090c0 asks the healths, not the rule. */
static void change_health(Sf2BattleRules *b, uint32_t fighter, float by)
{
    Sf2FightSession *s = b->session;
    sf2_fight_change_health(&s->hurt[fighter], s->live[fighter], by / (float)(s->fight.factor ? s->fight.factor : 1u));
    if (s->hurt[fighter].health <= 0.0f) end_round(b, 5u, s->hurt[1].health < s->hurt[0].health ? 0u : 1u);
}

static void count_point(Sf2BattleRules *b, uint32_t attacker, const Sf2HitRecord *h)
{
    const int32_t is[3] = {h->block != 0u, h->critical != 0u, h->shock != 0u}, want[3] = {b->point_rule.block, b->point_rule.critical, b->point_rule.shock};
    for (uint32_t i = 0u; i < 3u; ++i) if (want[i] >= 0 && want[i] != is[i]) return;
    if (b->point_rule.defense != SF2_BATTLE_POINTS_ANY && (b->point_rule.defense == SF2_BATTLE_POINTS_HEAD) != (h->head != 0u)) return;
    if (++b->points[attacker] >= b->point_rule.most && b->point_rule.type == SF2_BATTLE_SCORE) end_round(b, 2u, b->points[0] >= b->point_rule.most ? 0u : 1u);
}

void sf2_battle_rules_hit(Sf2BattleRules *b, uint32_t fighter, const Sf2HitRecord *h)
{
    if (!b || !b->session || fighter > 1u || !h) return;
    const uint32_t attacker = fighter ^ 1u, open = b->session->round.running;
    for (uint32_t i = 0u; i < b->count; ++i) {
        Sf2BattleRule *r = &b->rows[i];
        if (r->kind == SF2_BATTLE_REGENERATION && r->fighter == fighter) r->counted = 0.0f;
        if (!open || r->fighter != attacker) continue;
        if (r->kind == SF2_BATTLE_WIN_COMBO && !h->block && (int32_t)b->session->hurt[attacker].combo.shown >= r->value) end_round(b, 2u, attacker);
        if (r->kind == SF2_BATTLE_WIN_SHOCK && h->shock) end_round(b, 2u, attacker);         /* 0x4a4c50f0: +0x216 of the one who was hit */
        if (r->kind == SF2_BATTLE_LIFESTEAL && h->damage * r->rate != 0.0f) change_health(b, attacker, h->damage * r->rate);
    }
    if (open && b->has_points) count_point(b, attacker, h);
}

void sf2_battle_rules_style(Sf2BattleRules *b, uint32_t fighter, int32_t style)
{
    for (uint32_t i = 0u; b && i < b->count && b->session->round.running; ++i)
        if (b->rows[i].kind == SF2_BATTLE_WIN_STYLE && b->rows[i].fighter == fighter && style >= b->rows[i].value) end_round(b, 2u, fighter);
}

void sf2_battle_rules_time_over(Sf2BattleRules *b)
{
    if (!b) return;
    for (uint32_t i = 0u; i < b->count; ++i) if (b->rows[i].kind == SF2_BATTLE_TIME_OUT_WIN) end_round(b, 2u, 0u);
    if (b->has_points) end_round(b, 2u, b->point_rule.type == SF2_BATTLE_SCORE ? (b->points[0] >= b->point_rule.most ? 0u : 1u) : b->points[0] > b->points[1] ? 0u : 1u);
}

/* 0x4a4acdc8: the Move has one of these names (0x4a44a834 collects the Moves of each). */
static uint32_t is_listed(const Sf2BattleRule *r, const Sf2FightModel *m)
{
    const Sf2MoveTextList *names = m->current ? &m->current->names : NULL;
    for (uint32_t i = 0u; i < r->move_count; ++i) {
        for (uint32_t k = 0u; names && k < names->count; ++k)
            if (names->items[k].length == r->moves[i].length && !memcmp(names->items[k].data, r->moves[i].data, r->moves[i].length)) return 1u;
        /* Event 7 of 0x4a4b6e78: a fall without a Move of the list, of the physics alone. */
        if (r->kind == SF2_BATTLE_LOSE_FALL && m->state.gates.physics_active && r->moves[i].length == 8u && !memcmp(r->moves[i].data, "Physical", 8u)) return 1u;
    }
    return 0u;
}

/* 0x4a4b05d0, event 1 (and what event 4 leaves for it). 1: the time is over. */
static uint32_t burn(Sf2BattleRule *r, const Sf2FightModel *m, uint32_t factor)
{
    const uint32_t ticks = m->animation.loop.player.ticks;
    if (m->current != r->move || ticks < r->ticks) {            /* event 4: another Move, or the same one again */
        r->move = m->current;
        r->renewed = 0u;
        r->listed = is_listed(r, m);
    }
    r->ticks = ticks;
    uint32_t low = !r->listed;                                  /* +0x85: in any other Move the time runs, however high he is */
    for (uint32_t k = 0u; k < r->node_count && !low; ++k) {
        const float y = -r->nodes[k]->position.y;
        low = y < r->most[k] && y > r->least[k];
    }
    if (!low) {
        if (!r->renewed) {
            renew(r);
            r->renewed = 1u;
        }
        return 0u;
    }
    r->counted += 1.0f / (float)factor;
    if (r->counted >= 60.0f) {
        r->counted = 0.0f;
        if (r->seconds > 0) --r->seconds;
    }
    return r->seconds < 1;
}

/* 0x4a4afc84. */
static void darken(Sf2BattleRules *b)
{
    const int32_t t = ++b->dark_frame, *u = b->dark_until;
    if (t <= u[0]) b->darkness = 0.0f;
    else if (t <= u[1]) b->darkness = (float)(t - u[0]) * (255.0f / (float)(u[1] - u[0]));
    else if (t <= u[2]) b->darkness = 255.0f;
    else if (t <= u[3]) b->darkness = 255.0f - (float)(t - u[2]) * (255.0f / (float)(u[3] - u[2]));
    else {
        b->dark_frame = 0;
        b->darkness = 0.0f;
    }
}

/* 0x4a4ba218. */
static void move_area(Sf2BattleArea *a)
{
    const int32_t t = ++a->frame, *u = a->until;
    a->on = t > u[0] && t <= u[3];
    if (t <= u[0]) a->alpha = 0.0f;
    else if (t <= u[1]) a->alpha = (float)(t - u[0]) * a->in_step;
    else if (t <= u[2]) a->alpha = 255.0f;
    else if (t <= u[3]) a->alpha = 255.0f - (float)(t - u[2]) * a->out_step;
    else {
        a->frame = 0;
        a->alpha = 0.0f;
        a->random = a->random * 1103515245u + 12345u;           /* 0x4a20ef08: evenly between both, by the generator of the port */
        a->position = a->least + (a->most - a->least) * ((float)(a->random >> 16) / 65536.0f);
    }
}

Sf2AnimResult sf2_battle_rules_area(Sf2BattleRules *b, struct Sf2FightTriggers *triggers)
{
    if (!b || !b->area.present) return SF2_ANIM_OK;
    Sf2BattleArea *a = &b->area;
    for (uint32_t i = 0u; i < 2u; ++i) {
        const Sf2ModelRuntime *r = b->session->live[i]->runtime;
        if (r->primary_node >= r->node_count) return SF2_ANIM_ARGUMENT;
        const float x = r->nodes[r->primary_node].position.x, half = a->width * 0.5f;
        const uint32_t inside = a->on && a->position - half + b->middle <= x && x <= half + a->position + b->middle;
        if (inside == a->inside[i]) continue;
        a->inside[i] = inside;
        const Sf2AnimResult rc = triggers ? sf2_fight_triggers_area(triggers, i, inside) : SF2_ANIM_OK;
        if (rc != SF2_ANIM_OK) return rc;
    }
    return SF2_ANIM_OK;
}

void sf2_battle_rules_frame(Sf2BattleRules *b)
{
    if (!b) return;
    if (b->has_dark) darken(b);
    if (b->area.present) move_area(&b->area);
    Sf2FightSession *s = b->session;
    const uint32_t factor = s->fight.factor ? s->fight.factor : 1u;
    for (uint32_t i = 0u; i < b->count && !s->round.reserved[0]; ++i) {
        Sf2BattleRule *r = &b->rows[i];
        uint32_t lost = 0u;
        if (r->kind == SF2_BATTLE_REGENERATION) {
            r->counted += 1.0f;
            if (r->counted >= r->frames) change_health(b, r->fighter, r->rate);
        } else if (r->kind == SF2_BATTLE_RINGOUT) {
            const float x = r->nodes[0]->position.x - b->middle;
            lost = x > r->most[0] || x < r->least[0];
        } else if (r->kind == SF2_BATTLE_LOSE_FALL) {
            const Sf2FightModel *m = s->live[r->fighter];
            const float y = -(r->with_center ? m->runtime->com_position.y : r->nodes[0]->position.y);
            lost = is_listed(r, m) && (y > r->most[0] || y < r->least[0]);
        } else if (r->kind == SF2_BATTLE_HOT_GROUND) lost = burn(r, s->live[r->fighter], factor);
        if (lost && r->death) {                                 /* 0x4a49726c: the health alone, +0x106 stays */
            const uint8_t dead = s->hurt[r->fighter].dead;
            sf2_fight_change_health(&s->hurt[r->fighter], s->live[r->fighter], -s->hurt[r->fighter].health);
            s->hurt[r->fighter].dead = dead;
        }
        if (lost) end_round(b, r->kind == SF2_BATTLE_RINGOUT ? 4u : 2u, r->fighter ^ 1u);       /* +0x754 and the rule that names the winner */
    }
}

Sf2AnimResult sf2_battle_rules_begin(Sf2BattleRules *b, Sf2FightSession *s, const Sf2Tree *stages, uint32_t battle, uint32_t fight, float middle, const uint32_t *drawn)
{
    return sf2_battle_rules_begin_mode(b, s, stages, battle, fight, middle, drawn, 0u);
}

Sf2AnimResult sf2_battle_rules_begin_mode(Sf2BattleRules *b, Sf2FightSession *s, const Sf2Tree *stages, uint32_t battle, uint32_t fight, float middle, const uint32_t *drawn, uint32_t eclipse)
{
    return sf2_battle_rules_begin_round(b, s, stages, battle, fight, middle, drawn, eclipse, 0u);
}

Sf2AnimResult sf2_battle_rules_begin_round(Sf2BattleRules *b, Sf2FightSession *s, const Sf2Tree *stages, uint32_t battle, uint32_t fight, float middle, const uint32_t *drawn, uint32_t eclipse, uint32_t round)
{
    if (!b || !s || !stages) return SF2_ANIM_ARGUMENT;
    if (!s->armed || !s->staged) return SF2_ANIM_UNSUPPORTED;
    memset(b, 0, sizeof(*b));
    b->session = s;
    b->eclipse = eclipse != 0u;
    b->round = round;
    b->area.random = (drawn ? *drawn : 1u) + round * 2654435761u;
    s->hits.eclipse = b->eclipse;                               /* the <Delta Eclipse=...> of the AttributesAlign: 0x4a6b6a5c, 0x4a6b7258 */
    b->middle = middle;
    uint8_t *flags = (uint8_t *)(uintptr_t)s->hits.move_flags;
    for (uint32_t m = 0u; flags && m < s->fight.move_count; ++m) if (flags[m] & SF2_FIGHT_MOVE_RULED) flags[m] = (uint8_t)(flags[m] & ~SF2_FIGHT_MOVE_RULED);
    uint32_t random = drawn ? *drawn : 0u;
    const uint32_t from[2] = {battle, fight};
    for (uint32_t i = 0u; i < 2u; ++i) {
        const uint32_t rules = from[i] == NONE ? NONE : sf2_tree_child(stages, from[i], "Rules");
        const Sf2AnimResult rc = rules == NONE ? SF2_ANIM_OK : read_rules(b, stages, rules, 0, 0, drawn ? &random : NULL);
        if (rc != SF2_ANIM_OK) return rc;
    }
    for (uint32_t i = 0u; i < 2u; ++i) {
        if (b->no_block[i]) s->hurt[i].perks = (uint8_t)(s->hurt[i].perks | SF2_FIGHT_PERK_NO_BLOCK);
        if (!b->forbidden_count[i]) continue;
        const Sf2AnimResult rc = sf2_fight_weapon_forbid(&s->weapons, &s->fight, s->thinking ? &s->ai : NULL, i, b->forbidden[i], b->forbidden_count[i]);
        if (rc != SF2_ANIM_OK) return rc;
    }
    sf2_battle_rules_round(b);
    s->weapons.rules = b->count || b->has_points || b->has_dark || b->area.present || b->invulnerable[0] || b->invulnerable[1] || b->recharge[0] || b->recharge[1] ? b : NULL;
    return SF2_ANIM_OK;
}
