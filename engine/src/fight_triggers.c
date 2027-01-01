#include "sf2/fight_triggers.h"
#include "sf2/perk_expression.h"
#include "sf2/perk_handlers.h"

#include <stddef.h>
#include <stdlib.h>
#include <string.h>

/* Perks in the frame of a fight: definitions from a TREE file, live fields for perk_manager.h. No allocation. */

#define FIGHTERS SF2_FIGHT_SESSION_FIGHTERS
#define NONE SF2_TREE_NONE
#define NOBODY UINT32_MAX
enum {
    QUERY = 512, DEPTH = 8, SCRATCH = sizeof(void *) == 4 ? 8192 : 16384,   /* one run of an expression */
    NUMERIC = 8192, TEXT = 512, PROGRAM = 16384, VALUES = 16, ATTRIBUTES = 24, PARAMETERS = 12, COUNTED = 64, RING = 16,
    EVENT_KEYS = 16, NAMESPACE_RECORDS = 16, EXPIRED = 128, ICONS = 24, ADDS = 32, PATHS = 2048, MATCHED = 16, MODS = 128, MOVE_NAMES = 24
};
enum { ROUND_STAGE_START = 1u, EVERY_FRAME = 2u, ANIMATION_START = 9u, ANIMATION_END = 10u, MAGIC_CHARGED = 8u, MOD_EXPIRES = 11u, AREA_ENTER = 12u, AREA_EXIT = 13u };

typedef struct {
    const char *image, *perk, *stack;
    uint32_t show, gone;
} Icon;

struct Sf2FightTriggers {
    Sf2PerkManager manager;                 /* first: sf2_fight_triggers_of */
    Sf2FightSession *session;
    const Sf2Tree *tree;
    uint32_t stored;                        /* bytes taken from the caller */
    uint32_t step;                          /* Fight +0x828 */
    uint32_t attacker, target;              /* of the last hit, Fight +0x1f4 */
    uint32_t needs_animation, needs_intervals, state_total;
    float regeneration;                     /* <Regeneration Base> */
    const Sf2FightTacticName *tactic_names;
    uint32_t tactic_count;

    Sf2PerkModFight fight;
    Sf2PerkModRuntime runtime;
    Sf2PerkConditionRuntime conditions;
    Sf2PerkContext context;
    Sf2PerkHandlers handlers;
    Sf2PerkHandlerActor places[FIGHTERS];   /* for ?CoordX: the one node a query names, and the walls */
    Sf2PerkPositionNode asked[FIGHTERS];

    Sf2PerkActorEntry *actors[FIGHTERS], entries[FIGHTERS];
    Sf2PerkObserver observer;
    Sf2PerkFightEventQueue queue;
    Sf2PerkFightQueueItem expired[EXPIRED], *expired_order[EXPIRED];
    uint32_t actor_ids[FIGHTERS], last_present[FIGHTERS];
    Sf2ItemText last_names[FIGHTERS];

    Sf2PerkEventNamespace names;
    Sf2PerkNamespaceEntry keys[EVENT_KEYS];
    Sf2PerkPredicateActor predicate_actors[FIGHTERS];
    Sf2PerkConditionActor condition_actors[FIGHTERS];
    Sf2PerkActorNumbers numbers[FIGHTERS];
    Sf2PerkActorQueries queries[FIGHTERS];
    Sf2PerkModActor mod_actors[FIGHTERS];
    Sf2PerkModVariables variables[FIGHTERS];        /* ModelObject +0x50 */
    Sf2PerkHitFields hits[FIGHTERS];
    Sf2PerkEventAnimation animations[FIGHTERS], striking, playing;
    Sf2ItemText animation_names[FIGHTERS][MOVE_NAMES], striking_names[MOVE_NAMES], playing_names[MOVE_NAMES];
    Sf2PerkConditionInterval *intervals[FIGHTERS];
    uint32_t interval_capacity;

    Sf2PerkModNamespaces namespaces;
    Sf2PerkProvoke provoke;
    const Sf2PerkProvokeTrigger *matched[MATCHED];
    Sf2PerkStarts starts;
    Sf2PerkStartAccount account;
    Sf2PerkModStartUsage usage;

    Sf2PerkLiveIntervals live[FIGHTERS];
    Sf2PerkVisibilityEntry seen[FIGHTERS];
    Sf2PerkVisibility visibility;
    Sf2PerkTactics tactics;
    uint32_t chosen[FIGHTERS];              /* number of the new Tactic + 1 */
    Sf2PerkImpulse impulses[FIGHTERS];      /* ModelObject +0x764, +0x774: Sf2FightHitModel.impulse_scale, .extra_damage */
    uint32_t extra[FIGHTERS];
    Sf2PerkCooldownActor cooled[FIGHTERS];  /* +0x721.. */
    Sf2PerkCooldown cooldown;
    uint32_t counted[FIGHTERS][COUNTED];  /* +0x1d0: Perks that added damage to this hit, for the statistics */

    Sf2PerkModEffects effects;
    Sf2PerkIconPanel panels[FIGHTERS];
    Sf2PerkIcon shown[FIGHTERS][ICONS];     /* what the modifiers write; icons[] beside it holds the rest */
    Icon icons[FIGHTERS][ICONS];
    Sf2PerkIconAdd adds[FIGHTERS][ADDS];
    char paths[FIGHTERS][PATHS];

    char first[QUERY], second[QUERY];
    _Alignas(8) unsigned char scratch[SCRATCH];
    _Alignas(8) unsigned char numeric[NUMERIC];
};

/* ------------------------------------------------------------ memory */

/* base NULL only measures; the texts read last stay in ring then. */
typedef struct {
    unsigned char *base;
    size_t used;
    uint32_t turn;
    char ring[RING][TEXT];
} Arena;

static void *take(Arena *a, size_t count, size_t size)
{
    const size_t at = (a->used + 7u) & ~(size_t)7u;
    a->used = at + (count ? count : 1u) * size;
    return a->base ? a->base + at : NULL;
}
#define TAKE(count, type) take(a, (count), sizeof(type))

static Sf2ItemText span(const char *s) { return (Sf2ItemText){s ? s : "", s ? strlen(s) : 0u}; }
static int same(Sf2ItemText a, Sf2ItemText b) { return a.length == b.length && (!a.length || !memcmp(a.data, b.data, a.length)); }
static int is(Sf2ItemText a, const char *b) { return same(a, span(b)); }

/* ------------------------------------------------------------ definitions */

/* One Perk object: a definition with its values. */
typedef struct {
    const Sf2Tree *tree;
    uint32_t node, identity, id;
    Sf2PerkParameter values[VALUES];
    uint32_t value_count;
} Source;

static Sf2AnimResult put_value(Source *s, Sf2ItemText name, Sf2ItemText value)
{
    uint32_t i = 0u;
    while (i < s->value_count && !same(s->values[i].name, name)) ++i;
    if (i == VALUES) return SF2_ANIM_RANGE;
    s->values[i] = (Sf2PerkParameter){name, value};
    if (i == s->value_count) ++s->value_count;
    return SF2_ANIM_OK;
}

static Sf2AnimResult put_set(Source *s, uint32_t parent)
{
    const uint32_t set = sf2_tree_child(s->tree, parent, "Set");
    for (uint32_t k = set == NONE ? 1u : s->tree->nodes[set].attribute; set != NONE && k < s->tree->nodes[set + 1u].attribute; ++k) {
        const Sf2TreeAttribute *t = &s->tree->attributes[k];
        Sf2AnimResult rc = put_value(s, span(s->tree->strings + t->name), span(s->tree->strings + t->value));
        if (rc != SF2_ANIM_OK) return rc;
    }
    return SF2_ANIM_OK;
}

/* 0x4a6e1a84 / 0x4a6e16fc: <Set> of the definition, of the step, of the caller. */
static Sf2AnimResult source_of(Source *s, const Sf2Tree *tree, const Sf2FightPerk *perk)
{
    memset(s, 0, sizeof(*s));
    s->tree = tree;
    if (!perk->name || (perk->set_count && !perk->set)) return SF2_ANIM_ARGUMENT;
    s->node = sf2_tree_find(tree, 0u, "Perk", "Name", perk->name);
    if (s->node == NONE) return SF2_ANIM_END;
    s->id = (uint32_t)sf2_tree_integer(tree, s->node, "ID", -1);
    Sf2AnimResult rc = put_set(s, s->node);
    if (rc == SF2_ANIM_OK && perk->upgrade) {
        uint32_t step = sf2_tree_child(tree, s->node, "UpgradeLevel");
        while (step != NONE && (uint32_t)sf2_tree_integer(tree, step, "Value", 0) != perk->upgrade)
            step = sf2_tree_next(tree, step, "UpgradeLevel");
        if (step == NONE) return SF2_ANIM_END;
        rc = put_set(s, step);
    }
    for (uint32_t i = 0u; i < perk->set_count && rc == SF2_ANIM_OK; ++i) rc = put_value(s, perk->set[i].name, perk->set[i].value);
    return rc;
}

/* An attribute after 0x4a6e0a30, in the memory of the fight; absent: length 0 and present 0. */
static Sf2AnimResult attribute(Arena *a, const Source *s, uint32_t node, const char *name, Sf2ItemText *out, uint32_t *present)
{
    const char *raw = sf2_tree_attribute(s->tree, node, name);
    if (present) *present = raw != NULL;
    *out = (Sf2ItemText){"", 0u};
    if (!raw || !*raw) return SF2_ANIM_OK;
    char text[TEXT], scratch[2u * TEXT];
    size_t length;
    Sf2AnimResult rc = sf2_perk_expand_expression(span(raw), s->values, s->value_count, text, sizeof(text), &length, scratch, sizeof(scratch));
    if (rc != SF2_ANIM_OK) return rc;
    char *kept = TAKE(length + 1u, char);
    if (!kept) kept = a->ring[a->turn++ % RING];
    memcpy(kept, text, length + 1u);
    *out = (Sf2ItemText){kept, length};
    return SF2_ANIM_OK;
}

static Sf2AnimResult integer(const Source *s, uint32_t node, const char *name, uint32_t otherwise, uint32_t *out)
{
    char text[TEXT], scratch[2u * TEXT];
    const char *raw = sf2_tree_attribute(s->tree, node, name);
    size_t length;
    *out = otherwise;
    if (!raw) return SF2_ANIM_OK;
    Sf2AnimResult rc = sf2_perk_expand_expression(span(raw), s->values, s->value_count, text, sizeof(text), &length, scratch, sizeof(scratch));
    return rc == SF2_ANIM_OK ? sf2_perk_cooldown_integer((Sf2ItemText){text, length}, out) : rc;
}

static Sf2AnimResult number(const Source *s, uint32_t node, const char *name, uint32_t otherwise, uint32_t *out)
{
    char text[TEXT], scratch[2u * TEXT], digits[TEXT];
    const char *raw = sf2_tree_attribute(s->tree, node, name);
    size_t length;
    *out = otherwise;
    if (!raw) return SF2_ANIM_OK;
    Sf2AnimResult rc = sf2_perk_expand_expression(span(raw), s->values, s->value_count, text, sizeof(text), &length, scratch, sizeof(scratch));
    return rc == SF2_ANIM_OK ? sf2_perk_xml_float((Sf2ItemText){text, length}, digits, sizeof(digits), out) : rc;
}

/* The queries this module answers with live fields. */
static uint32_t answered(Sf2ItemText t)
{
    static const char *const names[] = {"Root", "Compare", "Hit", "PlayerParameter", "Aspect", "CurrentFight", "PlayerAttribute", "Variable", "Abs", "UniformFloatRandom", "CoordX"},
        *const properties[] = {"Damage", "BaseDamage", "Health", "DamageConverter", "DefaultPerksAspect", "isPlayer", "isRaid", "EnchantmentResistance"};
    for (size_t i = 0u; i < t.length; ++i) {
        if (t.data[i] != '?' && !(t.data[i] == '.' && i && t.data[i - 1u] == ']')) continue;
        const int query = t.data[i] == '?';
        size_t end = i + 1u;
        while (end < t.length && ((t.data[end] >= 'A' && t.data[end] <= 'Z') || (t.data[end] >= 'a' && t.data[end] <= 'z'))) ++end;
        const Sf2ItemText word = {t.data + i + 1u, end - i - 1u};
        uint32_t found = 0u;
        for (uint32_t k = 0u; k < (query ? sizeof(names) / sizeof(names[0]) : sizeof(properties) / sizeof(properties[0])); ++k) found |= (uint32_t)is(word, query ? names[k] : properties[k]);
        if (!found) return 0u;
    }
    return 1u;
}

static Sf2AnimResult fitting(Sf2ItemText text, size_t *size)
{
    _Alignas(8) unsigned char trial[PROGRAM];
    for (*size = 64u; *size <= PROGRAM; *size += 64u) {
        Sf2PerkStringProgram program;
        const Sf2PerkStringWorkspace w = {trial, *size, QUERY, DEPTH};
        const Sf2AnimResult rc = sf2_perk_string_compile(&program, text, &w);
        if (rc != SF2_ANIM_RANGE) return rc;
    }
    return SF2_ANIM_RANGE;
}

/* 0x4a20c18c on the text of an attribute, or the state of its constructor. */
static Sf2AnimResult compile(Arena *a, Sf2PerkStringProgram *program, Sf2ItemText text, uint32_t present)
{
    size_t size;
    if (!answered(text)) return SF2_ANIM_UNSUPPORTED;
    Sf2AnimResult rc = fitting(text, &size);
    if (rc != SF2_ANIM_OK) return rc;
    unsigned char *memory = TAKE(size, unsigned char);
    if (!memory) return SF2_ANIM_OK;
    const Sf2PerkStringWorkspace w = {memory, size, QUERY, DEPTH};
    return present ? sf2_perk_string_compile(program, text, &w) : sf2_perk_string_init(program, &w);
}

static uint32_t stage_number(Sf2ItemText name)
{
    return is(name, "StartStance") ? 1u : is(name, "Fight") ? 2u : is(name, "EndStance") ? 3u : 0u;
}

static Sf2AnimResult common(Arena *a, const Source *s, uint32_t node, Sf2PerkPredicate *p)
{
    Sf2ItemText player;
    uint32_t negate;
    Sf2AnimResult rc = attribute(a, s, node, "Player", &player, NULL);
    if (rc == SF2_ANIM_OK) rc = integer(s, node, "Not", 0u, &negate);
    if (rc != SF2_ANIM_OK) return rc;
    p->player = !player.length || is(player, "Me") ? 1u : is(player, "Enemy") ? 2u : 0u;
    p->invert = negate && negate <= INT32_MAX;
    p->selected = NOBODY;
    return SF2_ANIM_OK;
}

/* 0x4a6efbbc. */
static Sf2AnimResult read_event(Arena *a, const Source *s, uint32_t node, Sf2PerkPredicate *p)
{
    const Sf2ItemText tag = span(sf2_tree_tag(s->tree, node));
    Sf2AnimResult rc = common(a, s, node, p);
    if (rc != SF2_ANIM_OK) return rc;
    if (is(tag, "RoundStageStart")) {
        Sf2ItemText name;
        rc = attribute(a, s, node, "Name", &name, NULL);
        p->kind = SF2_PERK_EVENT_STAGE;
        p->value = ROUND_STAGE_START;
        p->parameter = stage_number(name);
        return rc;
    }
    if (is(tag, "EveryFrame")) {
        p->kind = SF2_PERK_EVENT_FRAME;
        p->value = EVERY_FRAME;
        return integer(s, node, "Step", 0u, &p->parameter);
    }
    if (is(tag, "ModExpires")) {
        Sf2PerkEventFilter f = {.parent_perk = s->identity};
        rc = attribute(a, s, node, "Name", &p->name, NULL);
        if (rc == SF2_ANIM_OK) rc = attribute(a, s, node, "Namespace", &f.namespace_name, NULL);
        if (rc == SF2_ANIM_OK && f.namespace_name.length) return SF2_ANIM_UNSUPPORTED;
        Sf2PerkEventFilter *kept = TAKE(1u, Sf2PerkEventFilter);
        if (kept) *kept = f;
        p->filter = kept;
        p->kind = SF2_PERK_EVENT_MOD_EXPIRES;
        p->value = MOD_EXPIRES;
        return rc;
    }
    if (is(tag, "AnimationStart") || is(tag, "AnimationEnd")) {
        Sf2PerkEventFilter *kept = TAKE(1u, Sf2PerkEventFilter);
        if (kept) *kept = (Sf2PerkEventFilter){.parent_perk = s->identity};
        p->filter = kept;
        p->kind = SF2_PERK_EVENT_ANIMATION;
        p->value = is(tag, "AnimationStart") ? ANIMATION_START : ANIMATION_END;
        return attribute(a, s, node, "Name", &p->name, NULL);
    }
    if (is(tag, "AreaEnter") || is(tag, "AreaExit")) {
        p->kind = SF2_PERK_EVENT_CODE;
        p->value = is(tag, "AreaEnter") ? AREA_ENTER : AREA_EXIT;
        return SF2_ANIM_OK;
    }
    if (is(tag, "MagicCharged")) {                          /* 0x4a6f2a50: no fields */
        p->kind = SF2_PERK_EVENT_CODE;
        p->value = MAGIC_CHARGED;
        return SF2_ANIM_OK;
    }
    p->value = is(tag, "HitPreCrit") ? 5u : is(tag, "HitPostCrit") ? 6u : is(tag, "PostHit") ? 7u : 0u;
    if (!p->value) return SF2_ANIM_UNSUPPORTED;
    p->kind = SF2_PERK_EVENT_HIT;
    Sf2PerkEventFilter f = {0};
    rc = attribute(a, s, node, "Defense", &p->name, NULL);
    if (rc == SF2_ANIM_OK) rc = attribute(a, s, node, "Animation", &f.animation, NULL);
    if (rc == SF2_ANIM_OK) rc = integer(s, node, "Block", UINT32_MAX, &f.block);
    if (rc == SF2_ANIM_OK) rc = integer(s, node, "Critical", UINT32_MAX, &f.critical);
    if (rc == SF2_ANIM_OK) rc = integer(s, node, "Shock", UINT32_MAX, &f.shock);
    if (rc == SF2_ANIM_OK) rc = number(s, node, "DamageMin", 0xbf800000u, &f.damage_min_bits);
    if (rc == SF2_ANIM_OK) rc = number(s, node, "DamageMax", 0xbf800000u, &f.damage_max_bits);
    f.parent_perk = s->identity;
    Sf2PerkEventFilter *kept = TAKE(1u, Sf2PerkEventFilter);
    if (kept) *kept = f;
    p->filter = kept;
    return rc;
}

typedef struct { uint32_t animation, intervals, namespaces, variables, items; } Needs;

/* 0x4a6eb734 passes over a tag it does not know; perks.xml has one: <AnimationStart> among the conditions of MindThrow. */
static int passed_over(const Source *s, uint32_t node) { return is(span(sf2_tree_tag(s->tree, node)), "AnimationStart"); }

static uint32_t conditions_of(const Source *s, uint32_t parent)
{
    uint32_t n = 0u;
    for (uint32_t c = parent == NONE ? NONE : sf2_tree_child(s->tree, parent, NULL); c != NONE; c = sf2_tree_next(s->tree, c, NULL)) n += !passed_over(s, c);
    return n;
}

/* 0x4a6f93d4. */
static Sf2AnimResult read_condition(Arena *a, const Source *s, uint32_t node, Sf2PerkPredicate *p, Needs *needs, uint32_t depth)
{
    static const char *const compare[] = {"Equal", "Greater", "GreaterEqual", "Less", "LessEqual"};
    const Sf2ItemText tag = span(sf2_tree_tag(s->tree, node));
    Sf2AnimResult rc = common(a, s, node, p);
    if (rc != SF2_ANIM_OK) return rc;
    if (is(tag, "RoundStage")) {
        Sf2ItemText name;
        rc = attribute(a, s, node, "Name", &name, NULL);
        p->kind = SF2_PERK_CONDITION_STAGE;
        p->value = stage_number(name);
        return rc;
    }
    if (is(tag, "InTheArea")) {
        p->kind = SF2_PERK_CONDITION_AREA;
        return SF2_ANIM_OK;
    }
    if (is(tag, "Operator")) {
        Sf2ItemText type;
        if (depth >= 8u) return SF2_ANIM_RANGE;
        rc = attribute(a, s, node, "Type", &type, NULL);
        p->kind = SF2_PERK_CONDITION_OPERATOR;
        p->value = is(type, "Or") ? 1u : is(type, "And") ? 2u : 0u;
        p->count = conditions_of(s, node);
        Sf2PerkPredicate *children = TAKE(p->count, Sf2PerkPredicate);
        uint32_t i = 0u;
        for (uint32_t c = sf2_tree_child(s->tree, node, NULL); c != NONE && rc == SF2_ANIM_OK; c = sf2_tree_next(s->tree, c, NULL)) {
            Sf2PerkPredicate one = {0};
            if (passed_over(s, c)) continue;
            rc = read_condition(a, s, c, &one, needs, depth + 1u);
            if (children) children[i] = one;
            ++i;
        }
        p->children = children;
        return rc;
    }
    Sf2PerkConditionData d = {0};
    if (is(tag, "ModExists")) {
        rc = attribute(a, s, node, "Name", &p->name, NULL);
        if (rc == SF2_ANIM_OK) rc = attribute(a, s, node, "Namespace", &d.namespace_name, NULL);
        needs->namespaces += d.namespace_name.length != 0u;
        p->kind = SF2_PERK_CONDITION_MOD;
    } else if (is(tag, "PerkStart")) {
        p->name = span(sf2_tree_attribute_or(s->tree, s->node, "Name", ""));
        p->kind = SF2_PERK_CONDITION_START;
    } else if (is(tag, "Random")) {
        Sf2ItemText chance;
        rc = attribute(a, s, node, "Chance", &chance, NULL);
        if (rc == SF2_ANIM_OK) rc = compile(a, &d.first, chance, 1u);
        p->kind = SF2_PERK_CONDITION_RANDOM;
    } else if (is(tag, "Health") || is(tag, "CurrentAnimation")) {
        const uint32_t animation = (uint32_t)is(tag, "CurrentAnimation");
        Sf2ItemText low, high;
        uint32_t has_low = 0u, has_high = 0u;
        if (animation) rc = attribute(a, s, node, "Name", &p->name, NULL);
        if (rc == SF2_ANIM_OK) rc = attribute(a, s, node, "Min", &low, &has_low);
        if (rc == SF2_ANIM_OK) rc = attribute(a, s, node, "Max", &high, &has_high);
        if (rc == SF2_ANIM_OK) rc = compile(a, &d.first, low, has_low);
        if (rc == SF2_ANIM_OK) rc = compile(a, &d.second, high, has_high);
        d.min_absent = !has_low;
        d.max_absent = !has_high;
        needs->animation |= animation;
        p->kind = animation ? SF2_PERK_CONDITION_ANIMATION : SF2_PERK_CONDITION_HEALTH;
    } else if (is(tag, "CurrentInterval")) {
        rc = attribute(a, s, node, "Name", &p->name, NULL);
        if (rc == SF2_ANIM_OK) rc = attribute(a, s, node, "Type", &d.type, NULL);
        p->value = is(d.type, "Attack") ? 4u : is(d.type, "Block") ? 5u : is(d.type, "Invulnerable") ? 6u : is(d.type, "Invisible") ? 7u : 0u;
        needs->intervals = 1u;
        p->kind = SF2_PERK_CONDITION_INTERVAL;
    } else if (is(tag, "Item")) {                           /* 0x4a6ea0ac */
        rc = attribute(a, s, node, "Name", &p->name, NULL);
        if (rc == SF2_ANIM_OK) rc = attribute(a, s, node, "Type", &d.type, NULL);
        if (rc == SF2_ANIM_OK) rc = attribute(a, s, node, "SubType", &d.subtype, NULL);
        /* The fighters of the port know their armour and helmet as models only; perks.xml asks for the bare magic and nothing else. */
        if (rc == SF2_ANIM_OK && !is(p->name, "NoMagic")) return SF2_ANIM_UNSUPPORTED;
        needs->items = 1u;
        p->kind = SF2_PERK_CONDITION_ITEM;
    } else if (is(tag, "Round")) {
        Sf2ItemText number;
        uint32_t given = 0u;
        rc = attribute(a, s, node, "Number", &number, &given);
        if (rc == SF2_ANIM_OK) rc = compile(a, &d.first, number, given);
        p->kind = SF2_PERK_CONDITION_ROUND;
    } else {
        uint32_t k = 0u;
        while (k < 5u && !is(tag, compare[k])) ++k;
        if (k == 5u) return SF2_ANIM_UNSUPPORTED;
        Sf2ItemText left, right;
        char text[2u * TEXT + 32u];
        rc = attribute(a, s, node, "Value1", &left, NULL);
        if (rc == SF2_ANIM_OK) rc = attribute(a, s, node, "Value2", &right, NULL);
        if (rc != SF2_ANIM_OK) return rc;
        /* ?Compare[Value1,Value2,Tag] */
        size_t n = 0u;
        const Sf2ItemText parts[6] = {span("?Compare["), left, span(","), right, span(","), tag};
        for (uint32_t i = 0u; i < 6u; ++i) {
            if (parts[i].length) memcpy(text + n, parts[i].data, parts[i].length);
            n += parts[i].length;
        }
        text[n++] = ']';
        rc = compile(a, &d.first, (Sf2ItemText){text, n}, 1u);
        p->kind = SF2_PERK_CONDITION_COMPARE;
    }
    if (rc != SF2_ANIM_OK) return rc;
    Sf2PerkConditionData *kept = TAKE(1u, Sf2PerkConditionData);
    if (kept) *kept = d;
    p->condition = kept;
    return SF2_ANIM_OK;
}

/* 0x4a6e49d8. */
static Sf2AnimResult read_action(Arena *a, const Source *s, uint32_t node, const Sf2ItemText *definitions, uint32_t definition_count,
                                 Sf2PerkModData **out, Needs *needs)
{
    Sf2PerkParameter given[PARAMETERS], chosen[ATTRIBUTES];
    char digits[TEXT];
    const uint32_t first = s->tree->nodes[node].attribute, count = s->tree->nodes[node + 1u].attribute - first;
    if (count > PARAMETERS) return SF2_ANIM_RANGE;
    Sf2PerkModRequest r = {span(sf2_tree_tag(s->tree, node)), {"", 0u}, {"", 0u}, {"", 0u}, {"", 0u}, given, count, digits, sizeof(digits)};
    Sf2AnimResult rc = SF2_ANIM_OK;
    for (uint32_t i = 0u; i < count && rc == SF2_ANIM_OK; ++i) {
        const char *name = s->tree->strings + s->tree->attributes[first + i].name;
        given[i].name = span(name);
        rc = attribute(a, s, node, name, &given[i].value, NULL);
        if (!strcmp(name, "Player")) r.player = given[i].value;
        else if (!strcmp(name, "Name")) r.name = given[i].value;
        else if (!strcmp(name, "Namespace")) r.namespace_name = given[i].value;
        else if (!strcmp(name, "Frames")) r.frames = given[i].value;
    }
    Sf2PerkModData d = {0};
    if (rc == SF2_ANIM_OK) rc = sf2_perk_mod_payload(&d.payload, &r, definitions, definition_count, chosen, ATTRIBUTES);
    if (rc != SF2_ANIM_OK) return rc == SF2_ANIM_END ? SF2_ANIM_UNSUPPORTED : rc;
    const uint32_t kind = d.payload.kind;
    /* ModIcon, ModAttributes, ClearMods, ModFlag, DisableInterval, SetHit, SetModFrames, ApplyModEffect, ModInvisibility, SetTactic, ModVariable,
     * SetVariable, Provoke of its own Triggers, SetCooldown, ChangeImpulse, ChangeAdditionalDamageValue. */
    if (kind != 1u && kind != 3u && kind != 4u && kind != 5u && kind != 6u && kind != 9u && kind != 10u && kind != 11u && kind != 15u && kind != 16u && kind != 17u && kind != 18u && kind != 19u && kind != 20u && kind != 22u &&
        !(kind == 13u && d.payload.player == 1u))
        return SF2_ANIM_UNSUPPORTED;
    needs->intervals |= kind == 6u;
    needs->variables += kind == 17u || kind == 18u;
    if (!d.payload.player) return SF2_ANIM_UNSUPPORTED;         /* both: no target */
    needs->namespaces += d.payload.namespace_name.length != 0u;
    if (d.payload.frames.length) rc = compile(a, &d.frames, d.payload.frames, 1u);
    if (rc == SF2_ANIM_OK && kind == 10u) rc = compile(a, &d.set_frames, d.payload.frames, 1u);
    Sf2PerkModAttribute *own = d.payload.attribute_count ? TAKE(d.payload.attribute_count, Sf2PerkModAttribute) : NULL;
    for (size_t i = 0u; i < d.payload.attribute_count && rc == SF2_ANIM_OK; ++i) {
        Sf2PerkModAttribute one = {chosen[i].name, {0}};
        rc = compile(a, &one.expression, chosen[i].value, 1u);
        if (own) own[i] = one;
    }
    if (rc != SF2_ANIM_OK) return rc;
    d.attributes = own;
    d.owner = NOBODY;
    d.perk_id = s->id;
    d.perk_identity = s->identity;
    d.perk_name = span(sf2_tree_attribute_or(s->tree, s->node, "Name", ""));
    d.perk_icon_dir = span("image/skills/");
    d.perk_default_icon = span(sf2_tree_attribute_or(s->tree, s->node, "Image", ""));
    *out = TAKE(1u, Sf2PerkModData);
    if (*out) **out = d;
    return SF2_ANIM_OK;
}

static uint32_t children_of(const Sf2Tree *t, uint32_t node)
{
    uint32_t n = 0u;
    for (uint32_t c = node == NONE ? NONE : sf2_tree_child(t, node, NULL); c != NONE; c = sf2_tree_next(t, c, NULL)) ++n;
    return n;
}

typedef struct {
    Sf2PerkDef def;
    uint32_t actions;                   /* of all Triggers */
} Built;

/* 0x4a6db8ac for every <Trigger> of a Perk. */
static Sf2AnimResult read_perk(Arena *a, const Source *s, const Sf2ItemText *definitions, uint32_t definition_count, Built *out, Needs *needs)
{
    const Sf2Tree *t = s->tree;
    Sf2AnimResult rc = SF2_ANIM_OK;
    uint32_t count = 0u, n = 0u;
    for (uint32_t k = sf2_tree_child(t, s->node, "Trigger"); k != NONE; k = sf2_tree_next(t, k, "Trigger")) ++count;
    Sf2PerkDefTrigger *triggers = TAKE(count, Sf2PerkDefTrigger);
    *out = (Built){{s->identity, span(sf2_tree_attribute_or(t, s->node, "Name", "")), triggers, count}, 0u};
    for (uint32_t k = sf2_tree_child(t, s->node, "Trigger"); k != NONE && rc == SF2_ANIM_OK; k = sf2_tree_next(t, k, "Trigger"), ++n) {
        const uint32_t events = sf2_tree_child(t, k, "Events"), conditions = sf2_tree_child(t, k, "Conditions"), actions = sf2_tree_child(t, k, "Actions");
        Sf2PerkDefTrigger one = {s->identity, span(sf2_tree_attribute_or(t, k, "Name", "")), NULL, children_of(t, events), NULL,
                                 conditions_of(s, conditions), NULL, children_of(t, actions)};
        one.events = TAKE(one.event_count, Sf2PerkPredicate);
        one.conditions = TAKE(one.condition_count, Sf2PerkPredicate);
        Sf2PerkModData **data = TAKE(one.action_count, Sf2PerkModData *);
        one.actions = data;
        uint32_t i = 0u;
        for (uint32_t c = one.event_count ? sf2_tree_child(t, events, NULL) : NONE; c != NONE && rc == SF2_ANIM_OK; c = sf2_tree_next(t, c, NULL), ++i) {
            Sf2PerkPredicate p = {0};
            rc = read_event(a, s, c, &p);
            if (one.events) one.events[i] = p;
        }
        i = 0u;
        for (uint32_t c = one.condition_count ? sf2_tree_child(t, conditions, NULL) : NONE; c != NONE && rc == SF2_ANIM_OK; c = sf2_tree_next(t, c, NULL)) {
            Sf2PerkPredicate p = {0};
            if (passed_over(s, c)) continue;
            rc = read_condition(a, s, c, &p, needs, 0u);
            if (one.conditions) one.conditions[i] = p;
            ++i;
        }
        i = 0u;
        for (uint32_t c = one.action_count ? sf2_tree_child(t, actions, NULL) : NONE; c != NONE && rc == SF2_ANIM_OK; c = sf2_tree_next(t, c, NULL), ++i) {
            Sf2PerkModData *d = NULL;
            rc = read_action(a, s, c, definitions, definition_count, &d, needs);
            if (data) data[i] = d;
        }
        out->actions += (uint32_t)one.action_count;
        if (triggers) triggers[n] = one;
    }
    return rc;
}

static Sf2AnimResult read_attribute_names(const Sf2Tree *t, Sf2ItemText *out, uint32_t *count)
{
    const uint32_t table = sf2_tree_child(t, 0u, "Attributes");
    *count = 0u;
    for (uint32_t k = table == NONE ? NONE : sf2_tree_child(t, table, "Attribute"); k != NONE; k = sf2_tree_next(t, k, "Attribute")) {
        if (*count == ATTRIBUTES) return SF2_ANIM_RANGE;
        out[(*count)++] = span(sf2_tree_attribute_or(t, k, "Name", ""));
    }
    return *count ? SF2_ANIM_OK : SF2_ANIM_FORMAT;
}

uint32_t sf2_fight_perk_known(const Sf2Tree *tree, const char *name)
{
    Arena a = {0};
    Source s;
    Built built;
    Needs needs = {0};
    Sf2ItemText names[ATTRIBUTES];
    uint32_t count;
    const Sf2FightPerk perk = {name, 0u, NULL, 0u};
    return tree && name && read_attribute_names(tree, names, &count) == SF2_ANIM_OK && source_of(&s, tree, &perk) == SF2_ANIM_OK &&
        read_perk(&a, &s, names, count, &built, &needs) == SF2_ANIM_OK;
}

/* ------------------------------------------------------------ live fields */

static int32_t mod_attribute_of(const Sf2PerkModActor *a, Sf2ItemText name)
{
    for (size_t i = 0u; i < a->count; ++i)
        if (same(a->attributes[i].name, name)) {
            int32_t v;
            memcpy(&v, &a->attributes[i].bits, 4u);
            return v;
        }
    return 0;
}

/* What ?CoordX[Player,Object,name] reads now: nodes by their name, walls from the ModelState +0x118 of the one who asks. The perks of 1.9.38
 * ask for Nodes and Wall only; every other Object finds an empty scene and is refused. */
static void place(Sf2FightTriggers *t, const Sf2PerkStringQuery *q)
{
    const Sf2ItemText name = q->argument_count > 2u ? q->arguments[2] : (Sf2ItemText){"", 0u};
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        const Sf2FightFighter *f = &t->session->fighters[i];
        const Sf2MoveContextPrepared *x = &f->owned.context.prepared;
        Sf2PerkHandlerActor *a = &t->places[i];
        *a = (Sf2PerkHandlerActor){.scene = {.nodes = &t->asked[i], .cached_node = UINT32_MAX}, .facing = {x->condition.direction, x->signs[1], x->signs[2]},
                                   .wall_offset_facing = x->signs[0], .child_position = x->model_kind};
        for (uint32_t k = 0u; k < 3u; ++k)
            a->positions[k] = (Sf2PerkPositionRecord){{x->data[k].word_260, x->data[k].reserved_4, x->data[k].word_264, x->data[k].reserved_c}, UINT32_MAX, UINT32_MAX, UINT32_MAX};
        for (uint32_t n = 0u; n < f->names.node_count; ++n) {
            if (!same((Sf2ItemText){f->names.names[n].data, f->names.names[n].length}, name)) continue;
            t->asked[i].name = name;
            memcpy(t->asked[i].position, &f->points.nodes[n].position, sizeof(t->asked[i].position));
            a->scene.node_count = 1u;
            break;
        }
    }
}

/* 0x4a6e0360 behind the resolver of an expression: the owner of the Perk asks. */
static Sf2AnimResult resolve(void *context, uint32_t owner, const Sf2PerkStringQuery *q, char *out, size_t capacity, size_t *length)
{
    Sf2FightTriggers *t = context;
    uint32_t *random = &t->session->manager.random_state;
    t->context.queries.numbers.me = owner;
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {                  /* an Action before this one may have added a row */
        t->queries[i].variable_count = (uint32_t)t->variables[i].count;
        t->queries[i].attribute_count = (uint32_t)t->mod_actors[i].count;
    }
    if (t->target < FIGHTERS) {                                 /* SetHit / ModAttributes in the same event change the live hit */
        const Sf2PerkHitFields *h = &t->hits[t->target];
        Sf2PerkHit *hit = &t->context.hit;
        hit->block = h->block;
        hit->critical = h->critical;
        hit->shock = h->shock;
        hit->damage = h->damage_bits;
        hit->block_attribute = mod_attribute_of(&t->mod_actors[t->target], t->session->hit_data.settings.block_damage.attribute);
        hit->critical_attribute = mod_attribute_of(&t->mod_actors[t->attacker], t->session->hit_data.settings.critical_damage.attribute);
    }
    if (is(q->name, "CoordX")) place(t, q);
    t->context.random_state = *random;
    const Sf2AnimResult rc = sf2_perk_handlers_resolve(&t->handlers, q, out, capacity, length);
    *random = t->context.random_state;
    return rc;
}

static uint32_t words_of(float v) { uint32_t w; memcpy(&w, &v, 4u); return w; }
static float real(uint32_t w) { float v; memcpy(&v, &w, 4u); return v; }

static Sf2AnimResult names_of(const Sf2FightTriggers *t, uint32_t move, Sf2PerkEventAnimation *animation, Sf2ItemText *names)
{
    const Sf2Fight *fight = &t->session->fight;
    *animation = (Sf2PerkEventAnimation){{"", 0u}, names, 0u};
    if (!move) return SF2_ANIM_OK;
    if (move > fight->move_count) return SF2_ANIM_RANGE;
    const Sf2MoveTextList *list = &fight->moves[move - 1u].names;       /* +0xa8, with the own name +0x7c */
    if (list->count > MOVE_NAMES) return SF2_ANIM_RANGE;
    for (uint32_t i = 0u; i < list->count; ++i) names[i] = (Sf2ItemText){list->items[i].data, list->items[i].length};
    animation->count = list->count;
    if (list->count) animation->name = names[0];
    return SF2_ANIM_OK;
}

static int32_t attribute_of(const Sf2PerkRatingModel *info, Sf2ItemText name)
{
    for (size_t i = 0u; i < info->attribute_count; ++i)
        if (same(info->attributes[i].name, name)) return info->attributes[i].value;
    return 0;
}

static Sf2PerkRatingIntAttr *rows_of(const Sf2FightTriggers *t, uint32_t i)
{
    return (Sf2PerkRatingIntAttr *)(uintptr_t)t->session->hit_data.fighters[i].attributes;     /* ours since _give */
}

/* The fields the predicates and Actions of one call may read. */
static Sf2AnimResult fill(Sf2FightTriggers *t)
{
    Sf2FightSession *s = t->session;
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        const Sf2MoveContextModel *c = &s->fighters[i].owned.model;
        const Sf2FightHitModel *h = &s->hurt[i];
        const Sf2FightModel *m = s->live[i];
        const uint32_t health = words_of(h->health);
        t->predicate_actors[i].stage = (uint32_t)c->round_stage;
        Sf2PerkConditionActor *a = &t->condition_actors[i];
        a->health_bits = t->numbers[i].health_bits = health;
        a->round = s->round.number;                             /* Fight +0x274 */
        a->animation = NULL;
        if (t->needs_animation && m->animation.move) {          /* 0x4a44efd8 */
            Sf2AnimResult rc = names_of(t, m->animation.move, &t->animations[i], t->animation_names[i]);
            if (rc != SF2_ANIM_OK) return rc;
            a->animation = &t->animations[i];
        }
        if (t->needs_animation) {                               /* 0x4a494b78 */
            const Sf2AnimPlayer *p = &m->animation.loop.player;
            a->frame = m->state.gates.physics_active ? m->state.members.visual_word_34 : !m->animation.move ? UINT32_MAX :
                p->physics ? p->groups : (p->groups > 2u ? p->groups - 2u : 0u) + p->first_frame;
        }
        a->interval_count = 0u;
        for (uint32_t k = 0u; t->needs_intervals && m->current && k < m->animation.loop.active_count; ++k) {
            const Sf2MoveLiveInterval *v = &m->current->intervals[m->storage.active[k]];
            if (k == t->interval_capacity) return SF2_ANIM_RANGE;
            t->intervals[i][k] = (Sf2PerkConditionInterval){{v->name.data, v->name.length}, v->type};
            t->live[i].records[k] = &t->intervals[i][k];
            a->interval_count = k + 1u;
        }
        t->live[i].count = a->interval_count;
        t->numbers[i].damage_converter_bits = words_of(h->rating_scale);        /* +0x6ac */
        for (uint32_t k = 0u; k < 3u; ++k) t->impulses[i].bits[k] = words_of(h->impulse_scale[k]);
        t->extra[i] = words_of(h->extra_damage);
        const Sf2PerkRatingModel *info = &s->hit_data.fighters[i];
        Sf2PerkModActor *mod = &t->mod_actors[i];
        for (size_t k = 0u; k < info->attribute_count; ++k)
            mod->attributes[k] = (Sf2PerkNamedNumber){info->attributes[k].name, (uint32_t)info->attributes[k].value};
        mod->count = info->attribute_count;
        t->queries[i] = (Sf2PerkActorQueries){.info_present = 1u, .attributes = mod->attributes, .attribute_count = (uint32_t)mod->count,
            .variables = t->variables[i].values, .variable_count = (uint32_t)t->variables[i].count};
    }
    if (t->target < FIGHTERS) {
        const Sf2HitRecord *r = &s->hurt[t->target].record;
        t->hits[t->target] = (Sf2PerkHitFields){words_of(r->damage), words_of(r->total), r->block, r->critical, r->shock, r->disarm};
        Sf2PerkHit *q = &t->context.hit;
        q->present = r->present;
        q->player = t->target;
        q->enemy = t->attacker;
        q->block = r->block;
        q->critical = r->critical;
        q->shock = r->shock;
        q->damage = words_of(r->damage);
        q->base_damage = words_of(r->base);
        q->block_attribute = attribute_of(&s->hit_data.fighters[t->target], s->hit_data.settings.block_damage.attribute);
        q->critical_attribute = attribute_of(&s->hit_data.fighters[t->attacker], s->hit_data.settings.critical_damage.attribute);
        q->defense_attribute = r->defense;
    }
    return SF2_ANIM_OK;
}

static uint32_t live_record(const Sf2FightTriggers *t, const Sf2PerkModRecord *rec)
{
    for (uint32_t i = 0u; i < FIGHTERS; ++i)
        for (size_t s = 0u; s < t->entries[i].state_count; ++s) {
            const Sf2PerkModState *active = &t->entries[i].states[s]->active;
            for (size_t k = 0u; k < active->count; ++k)
                if (active->records[k] == rec) return 1u;
        }
    return 0u;
}

static void add_icons(Sf2FightTriggers *t)
{
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        Sf2PerkIconPanel *panel = &t->panels[i];
        for (size_t k = 0u; k < panel->add_count; ++k) {
            if (panel->count == panel->capacity) {              /* the oldest one gives its place */
                memmove(t->shown[i], t->shown[i] + 1, (ICONS - 1u) * sizeof(t->shown[i][0]));
                memmove(t->icons[i], t->icons[i] + 1, (ICONS - 1u) * sizeof(t->icons[i][0]));
                --panel->count;
            }
            const Sf2PerkModRecord *rec = panel->adds[k].record;
            const Sf2PerkModData *d = rec->data;
            const uint32_t active = live_record(t, rec);
            t->shown[i][panel->count] = (Sf2PerkIcon){rec, 1u, active, active ^ 1u};
            t->icons[i][panel->count] = (Icon){.image = d->payload.icon_image.length ? d->payload.icon_image.data : d->perk_default_icon.data,
                .perk = d->perk_name.data, .stack = d->payload.icon_stack.data, .show = d->payload.icon_show_expiration};
            ++panel->count;
        }
        panel->add_count = panel->path_used = 0u;
    }
}

/* 0x4a443294 writes ModelObject +0x634 -> +0x6c; what the port keeps of a Tactic beside it follows. */
static Sf2AnimResult give_tactic(Sf2FightTriggers *t, uint32_t i)
{
    Sf2FightSession *s = t->session;
    const uint32_t number = t->chosen[i];
    t->chosen[i] = 0u;
    if (!number || !s->thinking || !s->minds[i].tactic) return SF2_ANIM_OK;
    const Sf2Tactic *tactic = t->tactic_names[number - 1u].tactic;
    s->minds[i].tactic = tactic;
    s->rules.memory[i] = tactic->memory;
    s->hurt[i].half_life = tactic->half_life;
    return sf2_fight_ai_weigh(&s->fight, &s->minds[i]);
}

/* What the Actions changed, and 0x4a407634. */
static Sf2AnimResult publish(Sf2FightTriggers *t)
{
    Sf2FightSession *s = t->session;
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        const Sf2PerkModActor *mod = &t->mod_actors[i];
        Sf2PerkRatingIntAttr *rows = rows_of(t, i);
        for (size_t k = 0u; k < mod->count; ++k) {
            rows[k].name = mod->attributes[k].name;
            memcpy(&rows[k].value, &mod->attributes[k].bits, 4u);
        }
        s->hit_data.fighters[i].attribute_count = mod->count;
        t->queries[i].variable_count = (uint32_t)t->variables[i].count;
        for (uint32_t k = 0u; k < 3u; ++k) s->hurt[i].impulse_scale[k] = real(t->impulses[i].bits[k]);
        s->hurt[i].extra_damage = real(t->extra[i]);
        Sf2FightModel *m = s->live[i];
        if (t->needs_intervals && m->current && t->live[i].count < m->animation.loop.active_count) {        /* DisableInterval; the order stays */
            for (size_t k = 0u; k < t->live[i].count; ++k) m->storage.active[k] = m->storage.active[t->live[i].records[k] - t->intervals[i]];
            m->animation.loop.active_count = (uint32_t)t->live[i].count;
        }
        const Sf2AnimResult given = give_tactic(t, i);
        if (given != SF2_ANIM_OK) return given;
    }
    if (t->target < FIGHTERS) {
        Sf2HitRecord *r = &s->hurt[t->target].record;
        const Sf2PerkHitFields *h = &t->hits[t->target];
        r->damage = real(h->damage_bits);
        r->total = real(h->raw_damage_bits);
        r->block = (uint8_t)h->block;
        r->critical = (uint8_t)h->critical;
        r->shock = (uint8_t)h->shock;
        r->disarm = (uint8_t)h->disarm;
    }
    add_icons(t);
    Sf2AnimResult rc = SF2_ANIM_OK;
    for (size_t k = 0u; k < t->queue.queue_count && rc == SF2_ANIM_OK; ++k) {
        const Sf2PerkFightQueueItem *item = t->queue.queue[k];
        Sf2MoveEventPayload payload = {0};
        payload.first = s->models[item->actor];
        payload.expired_name = (Sf2MoveText){item->data_text.data, (uint32_t)item->data_text.length};
        rc = sf2_move_manager_post(&s->manager, 15u, &payload, 0u);
    }
    t->queue.queue_count = t->queue.pool_count = 0u;
    return rc;
}

/* ------------------------------------------------------------ records */

static void follow(Sf2PerkModRecord **at, size_t count, const Sf2PerkModRecord *from, Sf2PerkModRecord *to)
{
    for (size_t i = 0u; i < count; ++i)
        if (at[i] == from) at[i] = to;
}

static uint32_t holds(Sf2PerkModRecord *const *at, size_t count, const Sf2PerkModRecord *r)
{
    for (size_t i = 0u; i < count; ++i)
        if (at[i] == r) return 1u;
    return 0u;
}

/* The pool of a state only grows (perk_modifier.h). Between two calls the records nobody holds are dropped and the others
 * move together; the original frees them in 0x4a6fb054 and 0x4a6fee54. */
static void tidy(Sf2FightTriggers *t)
{
    Sf2PerkModState *retired = &t->fight.retired;
    for (uint32_t n = 0u; n < t->state_total; ++n) {
        Sf2PerkModPerkState *s = t->manager.state_pool[n];
        if (s->used * 2u <= s->capacity) continue;
        size_t kept = 0u;
        for (size_t k = 0u; k < s->used; ++k) {
            Sf2PerkModRecord *from = &s->pool[k], *to = &s->pool[kept];
            uint32_t live = holds(s->active.records, s->active.count, from) || holds(retired->records, retired->count, from);
            for (size_t i = 0u; i < t->namespaces.count && !live; ++i)
                live = holds(t->namespaces.entries[i].values.records, t->namespaces.entries[i].values.count, from);
            for (uint32_t i = 0u; i < FIGHTERS; ++i)
                for (size_t q = 0u; q < t->panels[i].count; ++q)
                    if (t->shown[i][q].record == from) t->shown[i][q].record = live ? to : NULL;
            if (!live) continue;
            if (from != to) {
                *to = *from;
                follow(s->active.records, s->active.count, from, to);
                follow(retired->records, retired->count, from, to);
                for (size_t i = 0u; i < t->namespaces.count; ++i)
                    follow(t->namespaces.entries[i].values.records, t->namespaces.entries[i].values.count, from, to);
            }
            ++kept;
        }
        s->used = kept;
    }
}

/* ------------------------------------------------------------ calls */

static uint32_t heard(const Sf2FightTriggers *t, uint32_t code)
{
    for (uint32_t i = 0u; i < FIGHTERS; ++i)
        if (t->entries[i].buckets[code - 1u].count) return 1u;
    return 0u;
}

static Sf2AnimResult deliver(Sf2FightTriggers *t, uint32_t emitter, uint32_t code, uint32_t use_namespace)
{
    tidy(t);
    Sf2AnimResult rc = fill(t);
    if (rc == SF2_ANIM_OK) rc = sf2_perk_manager_deliver(&t->manager, &t->runtime, emitter, code, use_namespace, NULL);
    const Sf2AnimResult after = publish(t);
    return rc == SF2_ANIM_OK ? after : rc;
}

static Sf2AnimResult set_key(Sf2FightTriggers *t, const char *key, Sf2PerkNamespaceEntry value)
{
    Sf2PerkNamespaceEntry *slot;
    Sf2AnimResult rc = sf2_perk_mod_event_slot(&t->names, key, &slot);
    if (rc != SF2_ANIM_OK) return rc;
    value.key = slot->key;
    *slot = value;
    return SF2_ANIM_OK;
}

static uint32_t busy(const Sf2FightTriggers *t)
{
    if (t->fight.retired.count) return 1u;
    for (uint32_t i = 0u; i < FIGHTERS; ++i)
        for (size_t k = 0u; k < t->entries[i].state_count; ++k)
            if (t->entries[i].states[k]->active.count) return 1u;
    return 0u;
}

static uint32_t stands(const Sf2PerkIcon *icon) { return icon->active && icon->record; }

/* Icons that were taken away fade for a while; the others keep their clock in the record. */
static void age_icons(Sf2FightTriggers *t)
{
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        size_t kept = 0u;
        for (size_t k = 0u; k < t->panels[i].count; ++k) {
            if (!stands(&t->shown[i][k]) && ++t->icons[i][k].gone > SF2_FIGHT_ICON_FADE) continue;
            t->icons[i][kept] = t->icons[i][k];
            t->shown[i][kept++] = t->shown[i][k];
        }
        t->panels[i].count = kept;
    }
}

Sf2AnimResult sf2_fight_triggers_update(Sf2FightTriggers *t)
{
    if (!busy(t)) return SF2_ANIM_OK;
    tidy(t);
    Sf2AnimResult rc = fill(t);
    if (rc == SF2_ANIM_OK) rc = sf2_perk_manager_update(&t->manager, &t->runtime);
    const Sf2AnimResult after = publish(t);
    return rc == SF2_ANIM_OK ? after : rc;
}

Sf2AnimResult sf2_fight_triggers_every_frame(Sf2FightTriggers *t, const Sf2FightModel *model)
{
    if (!heard(t, EVERY_FRAME)) return SF2_ANIM_OK;
    uint32_t i = 0u;
    while (i < FIGHTERS && t->session->live[i] != model) ++i;
    if (i == FIGHTERS) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = set_key(t, "StepFrame", (Sf2PerkNamespaceEntry){.kind = SF2_PERK_NS_WORD, .word = t->step});
    return rc == SF2_ANIM_OK ? deliver(t, i, EVERY_FRAME, 1u) : rc;
}

Sf2AnimResult sf2_fight_triggers_animation(Sf2FightTriggers *t, const Sf2FightModel *model, uint32_t ended)
{
    const uint32_t code = ended ? ANIMATION_END : ANIMATION_START;
    if (!heard(t, code)) return SF2_ANIM_OK;
    const Sf2Fight *fight = &t->session->fight;
    uint32_t i = 0u;
    while (i < FIGHTERS && t->session->live[i] != model) ++i;
    if (i == FIGHTERS || !model->current) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = names_of(t, (uint32_t)(model->current - fight->moves) + 1u, &t->playing, t->playing_names);
    if (rc == SF2_ANIM_OK) rc = set_key(t, "Animation", (Sf2PerkNamespaceEntry){.kind = SF2_PERK_NS_ANIMATION, .animation = &t->playing});
    return rc == SF2_ANIM_OK ? deliver(t, i, code, 1u) : rc;
}

void sf2_fight_triggers_step(Sf2FightTriggers *t) { ++t->step; }

/* 0x4a497588. */
static void cool(Sf2FightTriggers *t, uint32_t i)
{
    for (uint32_t k = 0u; k < 4u; ++k) {
        Sf2PerkCooldownSlot *slot = &t->cooled[i].slots[k];
        float elapsed;
        memcpy(&elapsed, &slot->elapsed_bits, 4u);
        if (!slot->active || elapsed == 1.0f) continue;
        elapsed = 1.0f / (float)(slot->frames * t->session->fight.factor) + elapsed;
        if (elapsed > 1.0f) elapsed = 1.0f;
        slot->elapsed_bits = words_of(elapsed);
    }
}

uint32_t sf2_fight_session_cooldown(const Sf2FightSession *s, uint32_t fighter, uint32_t key, float *part)
{
    const Sf2FightTriggers *t = s ? sf2_fight_triggers_of(s->fight.perks) : NULL;
    if (!t || fighter >= FIGHTERS || (key != 13u && key != 14u && key != 15u && key != 17u)) return 0u;
    const Sf2PerkCooldownSlot *slot = &t->cooled[fighter].slots[key == 17u ? 3u : key - 13u];
    if (part) memcpy(part, &slot->elapsed_bits, 4u);
    return slot->active;
}

void sf2_fight_triggers_regenerate(Sf2FightTriggers *t, const Sf2FightModel *model)
{
    Sf2FightSession *s = t->session;
    uint32_t i = 0u;
    while (i < FIGHTERS && s->live[i] != model) ++i;
    if (i == FIGHTERS) return;
    cool(t, i);
    const int32_t rate = attribute_of(&s->hit_data.fighters[i], span("RegenerationRate"));
    if (!rate) return;
    const float by = (float)rate * t->regeneration * s->hurt[i ^ 1u].rating_scale;
    if (by == 0.0f || (!(by > 0.0f) && s->hurt[i].invulnerable) || s->hits.no_damage) return;
    sf2_fight_change_health(&s->hurt[i], s->live[i], by);
}

uint32_t sf2_fight_triggers_queries_offset(void) { return (uint32_t)offsetof(Sf2FightTriggers, queries); }

uint32_t sf2_fight_session_visible(const Sf2FightSession *s, uint32_t fighter)
{
    const Sf2FightTriggers *t = s ? sf2_fight_triggers_of(s->fight.perks) : NULL;
    return !t || fighter >= FIGHTERS || t->seen[fighter].visible;
}

Sf2AnimResult sf2_fight_triggers_end_frame(Sf2FightTriggers *t)
{
    age_icons(t);
    return sf2_perk_manager_end_frame(&t->manager, &t->runtime);
}

Sf2AnimResult sf2_fight_triggers_stage(Sf2FightTriggers *t, uint32_t fighter)
{
    if (fighter >= FIGHTERS) return SF2_ANIM_ARGUMENT;
    return heard(t, ROUND_STAGE_START) ? deliver(t, fighter, ROUND_STAGE_START, 0u) : SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_triggers_area(Sf2FightTriggers *t, uint32_t fighter, uint32_t inside)
{
    if (fighter >= FIGHTERS) return SF2_ANIM_ARGUMENT;
    t->predicate_actors[fighter].area = inside != 0u;
    const uint32_t code = inside ? AREA_ENTER : AREA_EXIT;
    return heard(t, code) ? deliver(t, fighter, code, 0u) : SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_triggers_charged(Sf2FightTriggers *t, uint32_t fighter)
{
    if (fighter >= FIGHTERS) return SF2_ANIM_ARGUMENT;
    return heard(t, MAGIC_CHARGED) ? deliver(t, fighter, MAGIC_CHARGED, 0u) : SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_triggers_reset(Sf2FightTriggers *t)
{
    tidy(t);
    Sf2AnimResult rc = fill(t);
    if (rc == SF2_ANIM_OK) rc = sf2_perk_manager_reset(&t->manager, &t->runtime);
    const Sf2AnimResult after = publish(t);
    return rc == SF2_ANIM_OK ? after : rc;
}

void sf2_fight_triggers_hit_begins(Sf2FightTriggers *t, uint32_t attacker, uint32_t target)
{
    t->attacker = attacker;
    t->target = t->runtime.hit_actor = target;
    t->mod_actors[target].damage_count = 0u;                /* 4a499868: +0x1d4 = +0x1d0 */
}

Sf2AnimResult sf2_fight_triggers_hit(Sf2FightTriggers *t, uint32_t code)
{
    if (code < 5u || code > 7u || t->target >= FIGHTERS || t->attacker >= FIGHTERS) return SF2_ANIM_ARGUMENT;
    if (!heard(t, code)) return SF2_ANIM_OK;
    const Sf2HitRecord *r = &t->session->hurt[t->target].record;
    Sf2AnimResult rc = names_of(t, r->move, &t->striking, t->striking_names);
    const struct { const char *key; Sf2PerkNamespaceEntry value; } keys[6] = {                  /* the order of 0x4a40ed54 */
        {"Defense", {.kind = SF2_PERK_NS_TEXT, .text = r->defense}},
        {"Animation", {.kind = SF2_PERK_NS_ANIMATION, .animation = &t->striking}},
        {"Critical", {.kind = SF2_PERK_NS_BYTE, .word = r->critical}},
        {"Shock", {.kind = SF2_PERK_NS_BYTE, .word = r->shock}},
        {"Block", {.kind = SF2_PERK_NS_BYTE, .word = r->block}},
        {"Damage", {.kind = SF2_PERK_NS_FLOAT, .word = words_of(r->damage)}}};
    for (uint32_t i = 0u; i < 6u && rc == SF2_ANIM_OK; ++i) rc = set_key(t, keys[i].key, keys[i].value);
    return rc == SF2_ANIM_OK ? deliver(t, t->target, code, 1u) : rc;
}

uint32_t sf2_fight_session_icons(const Sf2FightSession *s, uint32_t fighter, Sf2FightIcon *out, uint32_t capacity)
{
    const Sf2FightTriggers *t = s ? sf2_fight_triggers_of(s->fight.perks) : NULL;
    if (!t || fighter >= FIGHTERS || !out) return 0u;
    uint32_t n = 0u;
    for (size_t k = 0u; k < t->panels[fighter].count && n < capacity; ++k) {
        const Icon *i = &t->icons[fighter][k];
        const Sf2PerkIcon *p = &t->shown[fighter][k];
        const uint32_t here = stands(p);
        out[n++] = (Sf2FightIcon){i->image, i->perk, i->stack, here ? (int32_t)p->record->frames : 0, here ? real(p->record->elapsed_bits) : 0.0f,
            i->show, p->pulse_count, here ? 0u : i->gone + 1u};
    }
    return n;
}

/* ------------------------------------------------------------ building */

/* What grows with the Perks: for both passes. */
static Sf2AnimResult arrange(Arena *a, Sf2FightTriggers *t, const Sf2FightSession *session, const Sf2FightPerks *perks)
{
    const Sf2Tree *tree = perks->definitions;
    const uint32_t total = perks->counts[0] + perks->counts[1], lists = session->pack ? session->pack->list_capacity : 0u;
    Sf2ItemText *names = TAKE(ATTRIBUTES, Sf2ItemText), own_names[ATTRIBUTES];
    uint32_t name_count, triggers = 0u, owned = 0u;
    Sf2AnimResult rc = read_attribute_names(tree, own_names, &name_count);
    if (rc != SF2_ANIM_OK) return rc;
    if (names) memcpy(names, own_names, name_count * sizeof(*names));
    const Sf2ItemText *definitions = names ? names : own_names;

    Built *built = TAKE(total, Built);
    const Sf2PerkDef **lists_of[FIGHTERS];
    for (uint32_t i = 0u; i < FIGHTERS; ++i) lists_of[i] = TAKE(perks->counts[i], const Sf2PerkDef *);
    Sf2PerkModParent *parents = TAKE(total, Sf2PerkModParent);
    Sf2PerkModPerkState *states = TAKE(total, Sf2PerkModPerkState), **pool = TAKE(total, Sf2PerkModPerkState *);
    Needs needs = {0};
    size_t records = 0u;
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        uint32_t own_triggers = 0u;
        for (uint32_t k = 0u; k < perks->counts[i]; ++k, ++owned) {
            const Sf2FightPerk *perk = &perks->perks[i][k];
            Source s;
            Built one;
            rc = source_of(&s, tree, perk);
            /* 0x4a256af0: the definition itself is one object for both fighters, a Perk with values of its own is private. */
            const uint32_t shared = !perk->upgrade && !perk->set_count;
            s.identity = shared ? s.node + 1u : tree->count + 2u + owned;
            if (rc == SF2_ANIM_OK) rc = read_perk(a, &s, definitions, name_count, &one, &needs);
            if (rc != SF2_ANIM_OK) return rc;
            const size_t room = 24u + 8u * one.actions;
            Sf2PerkModRecord **active = TAKE(room, Sf2PerkModRecord *), **pending = TAKE(room, Sf2PerkModRecord *);
            Sf2PerkModRecord *all = TAKE(room, Sf2PerkModRecord);
            Sf2ItemText *old = TAKE(room, Sf2ItemText);
            records += room;
            own_triggers += (uint32_t)one.def.trigger_count;
            triggers += (uint32_t)one.def.trigger_count;
            if (!built) continue;
            built[owned] = one;
            lists_of[i][k] = &built[owned].def;
            parents[owned] = (Sf2PerkModParent){s.identity, NOBODY};
            states[owned] = (Sf2PerkModPerkState){NOBODY, 0u, 0u, {active, 0u, room}, {pending, 0u, room}, all, 0u, room, old, 0u, room};
            pool[owned] = &states[owned];
        }
        Sf2PerkAssoc *assocs = TAKE(perks->counts[i], Sf2PerkAssoc);
        Sf2PerkModPerkState **mine = TAKE(perks->counts[i], Sf2PerkModPerkState *);
        const Sf2PerkDefTrigger **buckets = TAKE((size_t)own_triggers * SF2_PERK_EVENT_BUCKET_COUNT, const Sf2PerkDefTrigger *);
        Sf2PerkConditionInterval *intervals = TAKE(lists, Sf2PerkConditionInterval);
        const Sf2PerkConditionInterval **live = TAKE(lists, const Sf2PerkConditionInterval *);
        const size_t room = session->hit_data.fighters[i].attribute_count + name_count;
        Sf2PerkNamedNumber *numbers = TAKE(room, Sf2PerkNamedNumber);
        Sf2PerkRatingIntAttr *rows = TAKE(room, Sf2PerkRatingIntAttr);
        uint32_t *credited = TAKE(total, uint32_t);
        Sf2PerkModDescription *described = TAKE(2u * MODS, Sf2PerkModDescription);
        Sf2MoveMod *mods = TAKE(MODS, Sf2MoveMod);
        if (!t) continue;
        Sf2PerkActorEntry *e = &t->entries[i];
        *e = (Sf2PerkActorEntry){.actor = i, .assocs = assocs, .assoc_capacity = perks->counts[i], .states = mine, .state_capacity = perks->counts[i]};
        for (uint32_t b = 0u; b < SF2_PERK_EVENT_BUCKET_COUNT; ++b)
            e->buckets[b] = (Sf2PerkTriggerBucket){buckets + (size_t)b * own_triggers, 0u, own_triggers};
        t->intervals[i] = intervals;
        t->live[i] = (Sf2PerkLiveIntervals){live, 0u, lists};
        t->mod_actors[i] = (Sf2PerkModActor){i ^ 1u, t->session->fighters[i].owned.model.player_one, numbers, 0u, room, credited, 0u, total};
        Sf2PerkRatingModel *info = &t->session->hit_data.fighters[i];
        memcpy(rows, info->attributes, info->attribute_count * sizeof(*rows));
        Sf2PerkRatingIntAttr **weapon = &t->session->hit_data.weapon_attributes[i];
        if (*weapon) *weapon = rows + (*weapon - info->attributes);
        if (t->session->weapons.fighters[i].attribute) t->session->weapons.fighters[i].attribute = *weapon;
        info->attributes = rows;
        t->session->fighters[i].owned.storage = (Sf2MoveContextModStorage){described, MODS, described + MODS, MODS, mods, MODS};
    }

    Sf2PerkProvokeTrigger *provoked = TAKE(triggers, Sf2PerkProvokeTrigger);
    Sf2PerkModRecord **retired = TAKE(records, Sf2PerkModRecord *);
    const size_t spaces = needs.namespaces;
    Sf2PerkModNamespace *entries = TAKE(spaces, Sf2PerkModNamespace);
    Sf2PerkModRecord **members = TAKE(spaces * NAMESPACE_RECORDS, Sf2PerkModRecord *);
    Sf2PerkModifierNamespace *views = TAKE(spaces, Sf2PerkModifierNamespace);
    Sf2ItemText *member_names = TAKE(spaces * NAMESPACE_RECORDS, Sf2ItemText), *local = TAKE(records, Sf2ItemText);
    Sf2PerkStartEntry *starts = TAKE(total, Sf2PerkStartEntry);
    Sf2PerkNamedNumber *variables[FIGHTERS];
    for (uint32_t i = 0u; i < FIGHTERS; ++i) variables[i] = TAKE(needs.variables, Sf2PerkNamedNumber);
    if (!t) return SF2_ANIM_OK;
    for (uint32_t i = 0u; i < FIGHTERS; ++i) t->variables[i] = (Sf2PerkModVariables){variables[i], 0u, needs.variables};
    uint32_t n = 0u;
    for (uint32_t p = 0u; p < total; ++p) {
        uint32_t repeated = 0u;                             /* a shared object has its Triggers once */
        for (uint32_t q = 0u; q < p; ++q) repeated |= built[q].def.perk_identity == built[p].def.perk_identity;
        for (size_t k = 0u; k < built[p].def.trigger_count && !repeated; ++k) {
            const Sf2PerkDefTrigger *d = &built[p].def.triggers[k];
            provoked[n++] = (Sf2PerkProvokeTrigger){d->perk_identity, d->name, d->conditions, d->condition_count, d->actions, d->action_count};
        }
    }
    for (size_t i = 0u; i < spaces; ++i)
        entries[i].values = (Sf2PerkModState){members + i * NAMESPACE_RECORDS, 0u, NAMESPACE_RECORDS};
    t->needs_animation = needs.animation;
    t->needs_intervals = needs.intervals;
    t->interval_capacity = lists;
    t->state_total = total;
    t->namespaces = (Sf2PerkModNamespaces){entries, 0u, spaces};
    t->starts = (Sf2PerkStarts){starts, 0u, total};

    Sf2PerkModFight *f = &t->fight;
    t->names = (Sf2PerkEventNamespace){t->keys, 0u, EVENT_KEYS};
    *f = (Sf2PerkModFight){.event_namespace = &t->names, .actors = t->predicate_actors, .actor_count = FIGHTERS, .states = pool, .state_count = total,
        .retired = {retired, 0u, records}, .local_names = local, .namespace_names = member_names, .local_capacity = records,
        .namespace_capacity = spaces * NAMESPACE_RECORDS, .namespace_views = views, .namespace_view_capacity = spaces, .parents = parents, .parent_count = total};
    t->manager = (Sf2PerkManager){.actors = t->actors, .actor_capacity = FIGHTERS, .entry_pool = t->entries, .entry_capacity = FIGHTERS,
        .state_pool = pool, .state_capacity = total, .observers = &t->observer, .observer_capacity = 1u};
    rc = sf2_perk_manager_init(&t->manager, f);
    t->provoke = (Sf2PerkProvoke){.triggers = provoked, .trigger_count = n, .actor_entries = t->actor_ids, .actor_entry_count = FIGHTERS,
        .matched = t->matched, .matched_capacity = MATCHED};
    for (uint32_t i = 0u; i < FIGHTERS && rc == SF2_ANIM_OK; ++i) rc = sf2_perk_manager_add_actor(&t->manager, i, lists_of[i], perks->counts[i]);
    return rc;
}

static Sf2AnimResult valid(const Sf2FightSession *s, const Sf2FightPerks *p)
{
    if (!s || !p || !s->struck || s->failed || s->frames) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0u; i < FIGHTERS; ++i)
        if ((!p->perks[i] && p->counts[i]) || p->counts[i] > 64u) return SF2_ANIM_ARGUMENT;
    if (p->counts[0] + p->counts[1] && (!p->definitions || !p->definitions->nodes)) return SF2_ANIM_ARGUMENT;
    if ((!p->tactics && p->tactic_count) || p->tactic_count > 64u) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0u; i < p->tactic_count; ++i)
        if (!p->tactics[i].name || !p->tactics[i].tactic) return SF2_ANIM_ARGUMENT;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_perks_size(const Sf2FightSession *s, const Sf2FightPerks *perks, size_t *size)
{
    if (!size) return SF2_ANIM_ARGUMENT;
    *size = 0u;
    Sf2AnimResult rc = valid(s, perks);
    if (rc != SF2_ANIM_OK || !(perks->counts[0] + perks->counts[1])) return rc;
    Arena arena = {0}, *a = &arena;
    (void)TAKE(1u, Sf2FightTriggers);
    rc = arrange(a, NULL, s, perks);
    (void)TAKE(perks->tactic_count, Sf2PerkTacticEntry);
    if (rc == SF2_ANIM_OK) *size = a->used;
    return rc;
}

static const Sf2PerkConditionItem bare_magic = {{"NoMagic", 7u}, {"Magic", 5u}, {"", 0u}};

Sf2AnimResult sf2_fight_session_give_perks(Sf2FightSession *s, const Sf2FightPerks *perks, void *memory, size_t size)
{
    size_t need;
    Sf2AnimResult rc = sf2_fight_perks_size(s, perks, &need);
    if (rc != SF2_ANIM_OK || !need) return rc;
    if (!memory || (uintptr_t)memory % 8u || sf2_fight_triggers_of(s->fight.perks)) return SF2_ANIM_ARGUMENT;
    if (size < need) return SF2_ANIM_RANGE;
    memset(memory, 0, need);
    Arena arena = {.base = memory}, *a = &arena;
    Sf2FightTriggers *t = TAKE(1u, Sf2FightTriggers);
    t->session = s;
    t->tree = perks->definitions;
    t->attacker = t->target = NOBODY;
    t->tactic_names = perks->tactics;
    t->tactic_count = perks->tactic_count;
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        t->actor_ids[i] = i;
        t->predicate_actors[i] = (Sf2PerkPredicateActor){i ^ 1u, 0u, 0u};
        /* player_info: the ModelInfo is a RaidModelParameters, whose account counts the starts of a Perk (0x4a6e9a9c); only a raid (QuestInfo
         * type 0x15) makes one, 0x4a6c3dc0 -> 0x4a702ca8. In every other fight PerkStart is true for the player too. */
        t->condition_actors[i] = (Sf2PerkConditionActor){.parent = NOBODY, .is_player = s->fighters[i].owned.model.player_one, .player_info = 0u,
            .intervals = NULL};
        /* <DefaultItems> of internalSettings.xml: who has no magic holds NoMagic. */
        const Sf2MoveLockContext *worn = s->weapons.fighters[i].armed;
        uint32_t magic = 0u;
        for (uint32_t k = 0u; worn && k < worn->item_count; ++k) magic |= (uint32_t)is((Sf2ItemText){worn->items[k].type.data, worn->items[k].type.length}, "Magic");
        if (!magic) {
            t->condition_actors[i].items = &bare_magic;
            t->condition_actors[i].item_count = 1u;
        }
        t->numbers[i] = (Sf2PerkActorNumbers){.parent = NOBODY, .enemy = i ^ 1u, .is_player = s->fighters[i].owned.model.player_one};
        t->seen[i] = (Sf2PerkVisibilityEntry){.actor = i, .visible = 1u};
        t->panels[i] = (Sf2PerkIconPanel){t->shown[i], 0u, ICONS, t->adds[i], 0u, ADDS, t->paths[i], 0u, PATHS};
    }
    rc = arrange(a, t, s, perks);
    if (rc != SF2_ANIM_OK) return rc;
    Sf2PerkTacticEntry *names = TAKE(perks->tactic_count, Sf2PerkTacticEntry);
    for (uint32_t i = 0u; i < perks->tactic_count; ++i) names[i] = (Sf2PerkTacticEntry){span(perks->tactics[i].name), i + 1u};
    t->stored = (uint32_t)a->used;

    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        t->condition_actors[i].intervals = t->intervals[i];
        t->mod_actors[i].damage_perks = t->counted[i];
        t->mod_actors[i].damage_capacity = COUNTED;
    }
    const uint32_t first = s->fighters[0].owned.model.player_one & 0xffu ? 0u : 1u;
    t->effects = (Sf2PerkModEffects){&t->panels[first], &t->panels[first ^ 1u]};
    t->queue = (Sf2PerkFightEventQueue){t->expired, 0u, EXPIRED, t->expired_order, 0u, EXPIRED, t->actor_ids, t->last_present, t->last_names, FIGHTERS};
    const Sf2PerkObserver listener = {SF2_PERK_OBSERVER_FIGHT_MOD_EXPIRES, SF2_FIGHT_TRIGGERS_ID, &t->queue};
    rc = sf2_perk_manager_observer_attach(&t->manager, &listener);
    t->context = (Sf2PerkContext){.queries = {.numbers = {.actors = t->numbers, .actor_count = FIGHTERS}, .actors = t->queries, .actor_count = FIGHTERS,
        .fight_present = 1u, .fight_type = 1u}};
    const uint32_t regeneration = sf2_tree_child(t->tree, 0u, "Regeneration"), aspect = sf2_tree_child(t->tree, 0u, "Aspect");
    if (regeneration != NONE) t->regeneration = strtof(sf2_tree_attribute_or(t->tree, regeneration, "Base", "0"), NULL);
    if (aspect != NONE) {                                       /* 0x4a6dcae0 */
        static const char *const keys[3] = {"DoublingRange", "Limit", "Antilimit"};
        for (uint32_t i = 0u; i < 3u; ++i) t->context.queries.numbers.aspect_settings[i] = words_of(strtof(sf2_tree_attribute_or(t->tree, aspect, keys[i], "0"), NULL));
        t->context.queries.numbers.aspect_defined = 1u;
    }
    memcpy(&t->context.hit.block_scale, &s->hit_data.settings.block_damage.base, 4u);
    memcpy(&t->context.hit.critical_scale, &s->hit_data.settings.critical_damage.base, 4u);
    t->handlers = (Sf2PerkHandlers){.base = &t->context, .actors = t->places, .actor_count = FIGHTERS, .numeric_scratch = t->numeric, .numeric_scratch_size = sizeof(t->numeric)};
    t->conditions = (Sf2PerkConditionRuntime){.actors = t->condition_actors, .actor_count = FIGHTERS, .random_state = &s->manager.random_state,
        .starts = &t->starts, .resolve = resolve, .resolve_context = t, .workspace = {t->scratch, sizeof(t->scratch), QUERY, DEPTH},
        .first_output = t->first, .second_output = t->second, .output_capacity = QUERY, .numeric_scratch = t->numeric,
        .numeric_size = sizeof(t->numeric), .start_account = &t->account};
    t->visibility = (Sf2PerkVisibility){t->seen, FIGHTERS};
    t->tactics = (Sf2PerkTactics){names, perks->tactic_count, 0u, t->chosen, FIGHTERS};
    t->runtime = (Sf2PerkModRuntime){.expressions = &t->conditions, .actors = t->mod_actors, .actor_count = FIGHTERS, .namespaces = &t->namespaces,
        .fight_present = 1u, .fight = &t->fight, .start_usage = &t->usage, .hits = t->hits, .hit_actor = NOBODY, .provoke = &t->provoke,
        .effects = &t->effects, .intervals = t->live, .variables = t->variables, .visibility = &t->visibility, .tactics = &t->tactics, .impulses = t->impulses,
        .additional_damage_values = t->extra, .cooldown = &t->cooldown};
    t->cooldown = (Sf2PerkCooldown){.actors = t->cooled, .actor_count = FIGHTERS};
    if (rc == SF2_ANIM_OK) s->fight.perks = &t->manager;
    return rc;
}
