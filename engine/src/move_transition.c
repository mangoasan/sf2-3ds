#include "sf2/move_points.h"

/* SF2 1.9.38 Move transitions 0x4a483b00 / 0x4a47ffe0 and the predicates
 * CurrentAnimation 0x4a45973c, CurrentInterval 0x4a45b390, Operator
 * 0x4a45cfb4, RoundStage 0x4a4634fc, ModExists 0x4a461cc0, Keys
 * 0x4a45c438, Name 0x4a462434, Player 0x4a463218, RoundResult 0x4a463a78,
 * Bullets 0x4a459248, Health 0x4a45b0a4, PhysicsFrameNumber 0x4a462f30,
 * and, through move_points.c, Distance 0x4a45a83c and Direction 0x4a459cdc.
 * Freestanding: no libc string functions; no allocation. */

/* 0x4a7a8dc0 (memcmp) after the callers' explicit length test. */
static int text_equal(const Sf2MoveText *a, const Sf2MoveText *b)
{
    if (a->length != b->length) return 0;
    for (uint32_t i = 0; i < a->length; ++i) {
        if (a->data[i] != b->data[i]) return 0;
    }
    return 1;
}

static int text_valid(const Sf2MoveText *text)
{
    return text->data || !text->length;
}

static int list_valid(const Sf2MoveTextList *list)
{
    if (!list->items) return !list->count;
    for (uint32_t i = 0; i < list->count; ++i) {
        if (!text_valid(&list->items[i])) return 0;
    }
    return 1;
}

static Sf2AnimResult validate_keys(const Sf2KeyInfo *keys, int capacity)
{
    const Sf2KeyList *lists[3] = {&keys->tap, &keys->hold, &keys->release};
    for (uint32_t i = 0; i < 3u; ++i) {
        if (!lists[i]->values && lists[i]->count) return SF2_ANIM_ARGUMENT;
        if (capacity && lists[i]->count > SF2_MOVE_CONDITION_KEYS_CAPACITY) return SF2_ANIM_UNSUPPORTED;
    }
    return SF2_ANIM_OK;
}

/* validate_condition flags: bit 0 out, a Keys condition is present; bit 1
 * in, Distance and Direction may appear; bit 2 in, Event may appear. */
#define NEED_KEYS 1u
#define ALLOW_POINTS 2u
#define ALLOW_EVENT 4u

/* need_keys: validate_condition flags. */
static Sf2AnimResult validate_context(const Sf2MoveConditionContext *context, uint32_t need_keys)
{
    if (!context) return SF2_ANIM_ARGUMENT;
    if (need_keys & NEED_KEYS) {
        if (!context->keys) return SF2_ANIM_ARGUMENT;   /* 4a45c438: ldr r3,[r1]; ldrb [r3,#0x40] */
        Sf2AnimResult rc = validate_keys(context->keys, 1);
        if (rc != SF2_ANIM_OK) return rc;
    }
    if (!context->intervals && context->interval_count) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0; i < context->interval_count; ++i) {
        if (!text_valid(&context->intervals[i].name)) return SF2_ANIM_ARGUMENT;
    }
    if (!list_valid(&context->moves)) return SF2_ANIM_ARGUMENT;
    if (!text_valid(&context->model_name)) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0; i < 4u; ++i) {
        if (!list_valid(&context->animations[i])) return SF2_ANIM_ARGUMENT;
    }
    for (uint32_t i = 0; i < 2u; ++i) {
        const Sf2MoveModList *mods = &context->mods[i];
        if (!mods->items && mods->count) return SF2_ANIM_ARGUMENT;
        for (uint32_t j = 0; j < mods->count; ++j) {
            if (!text_valid(&mods->items[j].perk) || !text_valid(&mods->items[j].name)) return SF2_ANIM_ARGUMENT;
        }
    }
    return SF2_ANIM_OK;
}

static Sf2AnimResult validate_condition(const Sf2MoveCondition *condition, uint32_t depth, uint32_t *flags)
{
    if (!condition) return SF2_ANIM_ARGUMENT;
    if (depth >= SF2_MOVE_CONDITION_MAX_DEPTH) return SF2_ANIM_UNSUPPORTED;
    switch (condition->kind) {
    case SF2_MOVE_CONDITION_CURRENT_ANIMATION:
        if (condition->has_name && !text_valid(&condition->name)) return SF2_ANIM_ARGUMENT;
        return SF2_ANIM_OK;
    case SF2_MOVE_CONDITION_CURRENT_INTERVAL:
    case SF2_MOVE_CONDITION_ROUND_STAGE:
    case SF2_MOVE_CONDITION_NAME:
        return text_valid(&condition->name) ? SF2_ANIM_OK : SF2_ANIM_ARGUMENT;
    case SF2_MOVE_CONDITION_MOD_EXISTS:
        return text_valid(&condition->name) && text_valid(&condition->perk) ? SF2_ANIM_OK : SF2_ANIM_ARGUMENT;
    case SF2_MOVE_CONDITION_ROUND_RESULT:
        return condition->type <= 2u && condition->round_type <= 2u ? SF2_ANIM_OK : SF2_ANIM_ARGUMENT;
    case SF2_MOVE_CONDITION_BULLETS:
        /* other types log "unknown bullet type" and read no count: not ported */
        return condition->type <= 1u ? SF2_ANIM_OK : SF2_ANIM_UNSUPPORTED;
    case SF2_MOVE_CONDITION_HEALTH:
    case SF2_MOVE_CONDITION_PHYSICS_FRAME:
        return SF2_ANIM_OK;
    case SF2_MOVE_CONDITION_PLAYER:
        /* +0x14 is a bool byte: the ctor stores (Number == 1) */
        return condition->type <= 1u ? SF2_ANIM_OK : SF2_ANIM_ARGUMENT;
    case SF2_MOVE_CONDITION_KEYS: {
        if (!condition->keys) return SF2_ANIM_ARGUMENT;
        Sf2AnimResult rc = validate_keys(&condition->keys->direct, 0);
        if (rc == SF2_ANIM_OK) rc = validate_keys(&condition->keys->mirrored, 0);
        if (rc == SF2_ANIM_OK) *flags |= NEED_KEYS;
        return rc;
    }
    case SF2_MOVE_CONDITION_DISTANCE:
    case SF2_MOVE_CONDITION_DIRECTION:
        return (*flags & ALLOW_POINTS) && condition->points ? SF2_ANIM_OK : SF2_ANIM_UNSUPPORTED;
    case SF2_MOVE_CONDITION_EVENT:
        /* A Hit, or the end of a named Animation (KatanaHeavySlash asks for AssistantBigNaginataPlayer). Without a name it is not ported. */
        if (!(*flags & ALLOW_EVENT) || !condition->event || condition->player != 1u ||
            (condition->event->type != 6u && (condition->event->type != 10u || !condition->event->name.length)))
            return SF2_ANIM_UNSUPPORTED;
        return text_valid(&condition->event->name) && text_valid(&condition->event->type_name) ? SF2_ANIM_OK :
            SF2_ANIM_ARGUMENT;
    case SF2_MOVE_CONDITION_OPERATOR:
        if (!condition->children && condition->child_count) return SF2_ANIM_ARGUMENT;
        for (uint32_t i = 0; i < condition->child_count; ++i) {
            Sf2AnimResult rc = validate_condition(condition->children[i], depth + 1u, flags);
            if (rc != SF2_ANIM_OK) return rc;
        }
        return SF2_ANIM_OK;
    default:
        /* Other Move-Condition kinds of factory 0x4a465374 are not ported. */
        return SF2_ANIM_UNSUPPORTED;
    }
}

static Sf2AnimResult validate_list(const Sf2MoveCondition *const *conditions, uint32_t count, uint32_t *flags)
{
    if (!conditions && count) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0; i < count; ++i) {
        Sf2AnimResult rc = validate_condition(conditions[i], 0u, flags);
        if (rc != SF2_ANIM_OK) return rc;
    }
    return SF2_ANIM_OK;
}

typedef struct {
    uint32_t predicates;
    uint32_t diagnostics;
    const Sf2MovePointContext *points;  /* set when Distance/Direction may run */
    const Sf2MoveCurrentEvent *event;   /* set when Event may run */
    Sf2AnimResult error;                /* first refusal of a point */
} Counters;

#define NO_POINTS {0u, 0u, 0, 0, SF2_ANIM_OK}

static uint32_t evaluate(const Sf2MoveCondition *c, const Sf2MoveConditionContext *x, Counters *n);

/* 0x4a45973c */
static uint32_t current_animation(const Sf2MoveCondition *c, const Sf2MoveConditionContext *x, Counters *n)
{
    uint32_t value;
    if (!c->has_name) {
        /* 4a459760: physics byte of the selected model. */
        uint8_t byte;
        if (c->player == 2u) {
            byte = x->physics[1];
        } else if (c->player == 3u) {
            byte = x->physics[2];
        } else {
            if (c->player != 1u) ++n->diagnostics;   /* "getAnimationNames - wrong type" */
            byte = x->physics[0];
        }
        value = (uint32_t)(c->physics == byte);
    } else {
        const Sf2MoveTextList *list;
        switch (c->player) {
        case 2u: list = &x->animations[1]; break;
        case 3u: list = &x->animations[2]; break;
        case 4u: list = &x->animations[3]; break;
        case 1u: list = &x->animations[0]; break;
        default:
            ++n->diagnostics;
            list = &x->animations[0];
            break;
        }
        static const char move_tag[5] = {'$', 'M', 'o', 'v', 'e'};
        const Sf2MoveText move_text = {move_tag, 5u};
        value = 0u;
        if (text_equal(&c->name, &move_text)) {
            /* 4a4597f8: the first current animation name among the Move names +0x14. */
            if (list->count && x->moves.count) {
                for (uint32_t i = 0; i < x->moves.count; ++i) {
                    if (text_equal(&list->items[0], &x->moves.items[i])) {
                        value = 1u;
                        break;
                    }
                }
            }
        } else if (!c->no_animation) {
            for (uint32_t i = 0; i < list->count; ++i) {
                if (text_equal(&list->items[i], &c->name)) {
                    value = 1u;
                    break;
                }
            }
        } else {
            /* "$NoAnimation$": the selected name list is empty. */
            value = (uint32_t)(list->count == 0u);
        }
    }
    if (c->negate) value = (value ^ 1u) & 0xffu;
    return value;
}

/* 0x4a45b390 */
static uint32_t current_interval(const Sf2MoveCondition *c, const Sf2MoveConditionContext *x)
{
    uint32_t matched = 0u;
    if (x->interval_count) {
        if (c->type == 0u) {
            if (!c->name.length) {
                matched = 1u;
            } else {
                for (uint32_t i = 0; i < x->interval_count; ++i) {
                    if (text_equal(&x->intervals[i].name, &c->name)) {
                        matched = 1u;
                        break;
                    }
                }
            }
        } else {
            for (uint32_t i = 0; i < x->interval_count; ++i) {
                if (x->intervals[i].type != c->type) continue;
                if (!c->name.length || text_equal(&x->intervals[i].name, &c->name)) {
                    matched = 1u;
                    break;
                }
            }
        }
    }
    return c->negate ? matched ^ 1u : matched;
}

/* 0x4a4634fc: ctx+0xa4 selects the literal compared with Name +0x14
 * (length, then 0x4a7a8dc0); no match for other stages. */
static uint32_t round_stage(const Sf2MoveCondition *c, const Sf2MoveConditionContext *x)
{
    static const char start[11] = {'S', 't', 'a', 'r', 't', 'S', 't', 'a', 'n', 'c', 'e'};
    static const char fight[5] = {'F', 'i', 'g', 'h', 't'};
    static const char end[9] = {'E', 'n', 'd', 'S', 't', 'a', 'n', 'c', 'e'};
    static const char try_on[5] = {'T', 'r', 'y', 'O', 'n'};
    Sf2MoveText literal = {NULL, 0u};
    switch (x->round_stage) {
    case 1: literal = (Sf2MoveText){start, 11u}; break;    /* 4a463584 */
    case 2: literal = (Sf2MoveText){fight, 5u}; break;     /* 4a46354c */
    case 3: literal = (Sf2MoveText){end, 9u}; break;       /* 4a463520 */
    case 7: literal = (Sf2MoveText){try_on, 5u}; break;    /* 4a4635dc */
    default: break;
    }
    uint32_t matched = literal.data && text_equal(&c->name, &literal) ? 1u : 0u;
    return c->negate ? matched ^ 1u : matched;
}

/* 0x4a461cc0: the mod vector of the Player (Me +0xc8, Enemy +0xd4, Both
 * the two concatenated by 0x4a45dba4 / 0x4a45f29c, otherwise none); an
 * empty Perk +0x20 compares Name with the mod name +0xc only, otherwise
 * Perk with the mod Perk +0x0 and then Name with +0xc. */
static uint32_t mod_exists(const Sf2MoveCondition *c, const Sf2MoveConditionContext *x)
{
    uint32_t first = 0u, last = 0u;
    switch (c->player) {
    case 1u: first = 0u; last = 1u; break;
    case 2u: first = 1u; last = 2u; break;
    case 5u: first = 0u; last = 2u; break;
    default: break;
    }
    uint32_t found = 0u;
    for (uint32_t k = first; k < last && !found; ++k) {
        const Sf2MoveModList *mods = &x->mods[k];
        for (uint32_t i = 0; i < mods->count; ++i) {
            const Sf2MoveMod *mod = &mods->items[i];
            if (c->perk.length && !text_equal(&mod->perk, &c->perk)) continue;
            if (text_equal(&mod->name, &c->name)) {
                found = 1u;
                break;
            }
        }
    }
    return c->negate ? found ^ 1u : found;
}

/* 0x4a45cfb4 */
/* 0x4a462434: memcmp over the shorter length, then equal lengths; Not. */
static uint32_t name_eval(const Sf2MoveCondition *c, const Sf2MoveConditionContext *x)
{
    uint32_t value = text_equal(&c->name, &x->model_name) ? 1u : 0u;
    return c->negate ? value ^ 1u : value;
}

/* 0x4a463218: byte +0x14 == ModelConditions byte +0xa9; Not. */
static uint32_t player_eval(const Sf2MoveCondition *c, const Sf2MoveConditionContext *x)
{
    uint32_t value = (uint8_t)c->type == x->player_one ? 1u : 0u;
    return c->negate ? value ^ 1u : value;
}

/* 0x4a463a78. r1 is the plain result, r3 the one returned under Not. */
static uint32_t round_result(const Sf2MoveCondition *c, const Sf2MoveConditionContext *x)
{
    uint32_t r1, r3;
    int check_type = 0;
    if (!x->round_over) {                  /* ldrb [ctx,#0xb8] == 0 */
        r3 = 1u;
        r1 = 0u;
    } else {
        r3 = x->round_over;
        r1 = 0u;
        if (c->type == 0u) {
            check_type = 1;
        } else if (x->round_won) {         /* ldrb [ctx,#0xb9] */
            if (c->type == 1u) check_type = 1;   /* Victory */
            else r3 = x->round_won;
        } else if (c->type == 2u) {         /* Defeat */
            check_type = 1;
        }
        if (check_type) {
            if (c->round_type == 0u) {
                r3 = 0u;
                r1 = 1u;
            } else if ((uint32_t)x->round_end - 2u > 3u) {
                r1 = 0u;
            } else if (c->round_type == 1u) {    /* Timeout */
                r3 = 0u;
                r1 = 1u;
            } else {
                r1 = 0u;
            }
        }
    }
    return c->negate ? r3 : r1;
}

/* 0x4a459248: signed count against Min/Max. */
static uint32_t bullets_eval(const Sf2MoveCondition *c, const Sf2MoveConditionContext *x)
{
    int32_t count = x->bullets[c->type];   /* +0xfc / +0x100 */
    uint32_t inside = count < c->range_min || count > c->range_max ? 0u : 1u;
    return c->negate ? inside ^ 1u : inside;
}

/* 0x4a45b0a4: vdiv, then vcmpe LT (unordered too) against Min and HI
 * (unordered too) against Max select the outside result; Not. */
static uint32_t health_eval(const Sf2MoveCondition *c, const Sf2MoveConditionContext *x)
{
    float ratio = x->health / x->max_health;
    uint32_t inside = (ratio >= c->value_min && ratio <= c->value_max) ? 1u : 0u;
    return c->negate ? inside ^ 1u : inside;
}

/* 0x4a462f30: a bound equal to -1.0f is skipped (vcmp; NaN is not -1);
 * Min HI (unordered too) or Max LT (unordered too) is outside; Not. */
static uint32_t physics_frame_eval(const Sf2MoveCondition *c, const Sf2MoveConditionContext *x)
{
    float frame = (float)x->physics_frame;   /* vcvt.f32.s32 */
    uint32_t inside = 1u;
    if (c->value_min != -1.0f && !(c->value_min <= frame)) inside = 0u;
    else if (c->value_max != -1.0f && !(c->value_max >= frame)) inside = 0u;
    return c->negate ? inside ^ 1u : inside;
}

/* 0x4a45c438 on validated input. */
static uint32_t keys_eval(const Sf2MoveCondition *c, const Sf2MoveConditionContext *x)
{
    /* 4a45c440: KeyInfo +0x40 set, or direction > 0 -> direct (+0x14);
     * otherwise mirrored (+0x58). */
    const Sf2KeyInfo *required = (x->keys_orientation || x->direction >= 1)
        ? &c->keys->direct : &c->keys->mirrored;
    uint32_t value = 1u;
    if (x->keys_check) {   /* +0xa8; 0x4a44c658(required, current KeyInfo) */
        uint8_t scratch[SF2_MOVE_CONDITION_KEYS_CAPACITY];
        if (sf2_keys_match(required, x->keys, scratch, sizeof scratch, &value) != SF2_ANIM_OK) value = 0u;
    }
    return c->negate ? (value ^ 1u) & 0xffu : value;
}

static uint32_t operator_eval(const Sf2MoveCondition *c, const Sf2MoveConditionContext *x, Counters *n)
{
    uint32_t value;
    uint32_t i = 0;
    for (; i < c->child_count; ++i) {
        uint32_t r = evaluate(c->children[i], x, n);
        if (r == 0u ? c->type == 0u : c->type == 1u) break;
    }
    if (i < c->child_count) {
        value = c->type;               /* 4a45cfe0: And met a 0, Or met a 1 */
    } else {
        value = c->type > 1u ? 0u : 1u - c->type;
    }
    if (c->negate) value = (value ^ 1u) & 0xffu;
    return value;
}

/* 0x4a45aeb8 -> 0x4a466060 (other codes: 0) -> 0x4a467aa4 of a Hit; of an AnimationEnd 0x4a467070 -> 0x4a466d10: its name among those of my
 * Animation, *(event +4) +0x20, which is still the one that has ended. */
static uint32_t event_eval(const Sf2MoveCondition *c, const Sf2MoveConditionContext *x, const Sf2MoveCurrentEvent *now)
{
    const Sf2MoveConditionEvent *e = c->event;
    uint32_t value = e->type == now->type;
    if (value && e->type == 10u) {
        const Sf2MoveTextList *mine = &x->animations[0];
        value = 0u;
        for (uint32_t i = 0u; i < mine->count && !value; ++i) value = (uint32_t)text_equal(&e->name, &mine->items[i]);
    } else {
        if (value && e->name.length) value = now->hit_name && text_equal(&e->name, now->hit_name);
        if (value && e->type_name.length) value = (uint32_t)text_equal(&e->type_name, &now->type_name);
    }
    return e->negate ? (value ^ 1u) & 0xffu : value;
}

static uint32_t evaluate(const Sf2MoveCondition *c, const Sf2MoveConditionContext *x, Counters *n)
{
    ++n->predicates;
    switch (c->kind) {
    case SF2_MOVE_CONDITION_CURRENT_ANIMATION: return current_animation(c, x, n);
    case SF2_MOVE_CONDITION_CURRENT_INTERVAL: return current_interval(c, x);
    case SF2_MOVE_CONDITION_ROUND_STAGE: return round_stage(c, x);
    case SF2_MOVE_CONDITION_MOD_EXISTS: return mod_exists(c, x);
    case SF2_MOVE_CONDITION_KEYS: return keys_eval(c, x);
    case SF2_MOVE_CONDITION_NAME: return name_eval(c, x);
    case SF2_MOVE_CONDITION_ROUND_RESULT: return round_result(c, x);
    case SF2_MOVE_CONDITION_BULLETS: return bullets_eval(c, x);
    case SF2_MOVE_CONDITION_HEALTH: return health_eval(c, x);
    case SF2_MOVE_CONDITION_PHYSICS_FRAME: return physics_frame_eval(c, x);
    case SF2_MOVE_CONDITION_PLAYER: return player_eval(c, x);
    case SF2_MOVE_CONDITION_EVENT: return event_eval(c, x, n->event);
    case SF2_MOVE_CONDITION_DISTANCE: case SF2_MOVE_CONDITION_DIRECTION: {
        uint32_t value = 0u;
        Sf2AnimResult rc = c->kind == SF2_MOVE_CONDITION_DISTANCE
            ? sf2_move_distance_eval(n->points, c, &value, &n->diagnostics)
            : sf2_move_direction_eval(n->points, c, &value, &n->diagnostics);
        if (rc != SF2_ANIM_OK && n->error == SF2_ANIM_OK) n->error = rc;
        return value;
    }
    default: return operator_eval(c, x, n);   /* validated: OPERATOR */
    }
}

/* 0x4a47ffe0 on validated input. */
static uint32_t evaluate_list(const Sf2MoveCondition *const *conditions, uint32_t count,
                              const Sf2MoveConditionContext *x, Counters *n)
{
    for (uint32_t i = 0; i < count; ++i) {
        if (!evaluate(conditions[i], x, n)) return 0u;
    }
    return 1u;
}

Sf2AnimResult sf2_move_condition_eval(
    const Sf2MoveCondition *condition,
    const Sf2MoveConditionContext *context,
    Sf2MoveConditionResult *result)
{
    if (!result) return SF2_ANIM_ARGUMENT;
    uint32_t flags = 0u;
    Sf2AnimResult rc = validate_condition(condition, 0u, &flags);
    if (rc != SF2_ANIM_OK) return rc;
    rc = validate_context(context, flags);
    if (rc != SF2_ANIM_OK) return rc;
    Counters n = NO_POINTS;
    uint32_t value = evaluate(condition, context, &n);
    *result = (Sf2MoveConditionResult){value, n.predicates, n.diagnostics};
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_conditions_eval(
    const Sf2MoveCondition *const *conditions,
    uint32_t count,
    const Sf2MoveConditionContext *context,
    Sf2MoveConditionResult *result)
{
    if (!result) return SF2_ANIM_ARGUMENT;
    uint32_t flags = 0u;
    Sf2AnimResult rc = validate_list(conditions, count, &flags);
    if (rc != SF2_ANIM_OK) return rc;
    if (count) {
        rc = validate_context(context, flags);
        if (rc != SF2_ANIM_OK) return rc;
    }
    Counters n = NO_POINTS;
    uint32_t value = evaluate_list(conditions, count, context, &n);
    *result = (Sf2MoveConditionResult){value, n.predicates, n.diagnostics};
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_conditions_eval_points(
    const Sf2MoveCondition *const *conditions,
    uint32_t count,
    const Sf2MovePointContext *context,
    Sf2MoveConditionResult *result)
{
    return sf2_move_conditions_eval_event(conditions, count, context, 0, result);
}

Sf2AnimResult sf2_move_conditions_eval_event(
    const Sf2MoveCondition *const *conditions,
    uint32_t count,
    const Sf2MovePointContext *context,
    const Sf2MoveCurrentEvent *current,
    Sf2MoveConditionResult *result)
{
    if (!result) return SF2_ANIM_ARGUMENT;
    uint32_t flags = ALLOW_POINTS | (current ? ALLOW_EVENT : 0u);
    Sf2AnimResult rc = validate_list(conditions, count, &flags);
    if (rc != SF2_ANIM_OK) return rc;
    Counters n = NO_POINTS;
    uint32_t value = 1u;
    if (count) {
        if (!context || !context->prepared) return SF2_ANIM_ARGUMENT;
        rc = validate_context(&context->prepared->condition, flags);
        if (rc != SF2_ANIM_OK) return rc;
        n.points = context;
        n.event = current;
        /* Predicates are pure: a refused point is found here, before the
         * caller writes anything. */
        for (uint32_t i = 0; i < count && value; ++i) {
            value = evaluate(conditions[i], &context->prepared->condition, &n);
            if (n.error != SF2_ANIM_OK) return n.error;
        }
    }
    *result = (Sf2MoveConditionResult){value, n.predicates, n.diagnostics};
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_condition_eval_points(
    const Sf2MoveCondition *condition,
    const Sf2MovePointContext *context,
    Sf2MoveConditionResult *result)
{
    return sf2_move_conditions_eval_points(&condition, 1u, context, result);
}

Sf2AnimResult sf2_move_transition_select(
    Sf2ModelPendingMove *pending,
    const Sf2ModelPlayTarget *target,
    const Sf2ModelPlayMove *move,
    const Sf2MoveTransition *transitions,
    uint32_t transition_count,
    const Sf2MoveConditionContext *context,
    uint32_t sign,
    Sf2MoveTransitionResult *result)
{
    if (!pending || !result || !move || !move->fields || !move->fields->id) return SF2_ANIM_ARGUMENT;
    if (!transitions && transition_count) return SF2_ANIM_ARGUMENT;
    int need_context = 0;
    uint32_t flags = 0u;
    for (uint32_t i = 0; i < transition_count; ++i) {
        Sf2AnimResult rc = validate_list(transitions[i].conditions, transitions[i].condition_count, &flags);
        if (rc != SF2_ANIM_OK) return rc;
        need_context |= transitions[i].condition_count != 0u;
    }
    if (need_context) {
        Sf2AnimResult rc = validate_context(context, flags);
        if (rc != SF2_ANIM_OK) return rc;
    }

    /* 4a483b1c..4a483b68: first record whose Conditions hold. */
    Counters n = NO_POINTS;
    uint32_t index = SF2_MOVE_TRANSITION_NONE;
    uint32_t tested = 0u;
    uint8_t resume = 0u;      /* 4a483b70 */
    int32_t frame = -1;       /* 4a483b6c: mvn r2, #0 */
    for (uint32_t i = 0; i < transition_count; ++i) {
        ++tested;
        if (evaluate_list(transitions[i].conditions, transitions[i].condition_count, context, &n)) {
            index = i;
            resume = transitions[i].frame_shift;   /* ldrb [r5] */
            frame = transitions[i].frame;          /* ldr [r5, #4] */
            break;
        }
    }

    /* 4a483b84: 0x4a494ab8(model, move, sign, resume, frame). Its refusals
     * come before its writes; nothing above wrote. */
    Sf2ModelSetPendingResult shift;
    Sf2AnimResult rc = sf2_model_object_set_pending(pending, target, move, sign, resume, frame, &shift);
    if (rc != SF2_ANIM_OK) return rc;
    *result = (Sf2MoveTransitionResult){0};
    result->pending = shift;
    result->conditions = (Sf2MoveConditionResult){index != SF2_MOVE_TRANSITION_NONE, n.predicates,
                                                  n.diagnostics};
    result->transition_index = index;
    result->records_tested = tested;
    result->frame = frame;
    result->resume = resume;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_transition_check(
    const Sf2ModelPlayTarget *target,
    const Sf2ModelPlayMove *move,
    const Sf2MoveTransition *transitions,
    uint32_t transition_count,
    const Sf2MoveConditionContext *context)
{
    if (!move || !move->fields || !move->fields->id) return SF2_ANIM_ARGUMENT;
    if (!transitions && transition_count) return SF2_ANIM_ARGUMENT;
    int need_context = 0;
    uint32_t flags = 0u;
    for (uint32_t i = 0; i < transition_count; ++i) {
        Sf2AnimResult rc = validate_list(transitions[i].conditions, transitions[i].condition_count, &flags);
        if (rc != SF2_ANIM_OK) return rc;
        need_context |= transitions[i].condition_count != 0u;
    }
    if (need_context) {
        Sf2AnimResult rc = validate_context(context, flags);
        if (rc != SF2_ANIM_OK) return rc;
    }
    return sf2_model_object_set_pending_check(target, move);
}

_Static_assert(sizeof(Sf2MoveConditionResult) == 12, "Sf2MoveConditionResult layout");
_Static_assert(sizeof(Sf2MoveTransitionResult) == 48, "Sf2MoveTransitionResult layout");
_Static_assert(offsetof(Sf2MoveTransitionResult, conditions) == 20, "Sf2MoveTransitionResult layout");
_Static_assert(offsetof(Sf2MoveTransitionResult, resume) == 44, "Sf2MoveTransitionResult layout");
#if UINTPTR_MAX == 0xffffffffu
_Static_assert(sizeof(Sf2MoveText) == 8, "Sf2MoveText ARM32 layout");
_Static_assert(sizeof(Sf2MoveCondition) == 64, "Sf2MoveCondition ARM32 layout");
_Static_assert(offsetof(Sf2MoveCondition, value_max) == 60, "Sf2MoveCondition ARM32 layout");
_Static_assert(offsetof(Sf2MoveCondition, range_max) == 52, "Sf2MoveCondition ARM32 layout");
_Static_assert(offsetof(Sf2MoveCondition, keys) == 40, "Sf2MoveCondition ARM32 layout");
_Static_assert(sizeof(Sf2MoveMod) == 16, "Sf2MoveMod ARM32 layout");
_Static_assert(sizeof(Sf2MoveModList) == 8, "Sf2MoveModList ARM32 layout");
_Static_assert(sizeof(Sf2MoveLiveInterval) == 12, "Sf2MoveLiveInterval ARM32 layout");
_Static_assert(sizeof(Sf2MoveTextList) == 8, "Sf2MoveTextList ARM32 layout");
_Static_assert(sizeof(Sf2MoveConditionContext) == 124, "Sf2MoveConditionContext ARM32 layout");
_Static_assert(offsetof(Sf2MoveConditionContext, physics_frame) == 120, "Sf2MoveConditionContext ARM32 layout");
_Static_assert(offsetof(Sf2MoveConditionContext, round_won) == 109, "Sf2MoveConditionContext ARM32 layout");
_Static_assert(offsetof(Sf2MoveConditionContext, model_name) == 84, "Sf2MoveConditionContext ARM32 layout");
_Static_assert(offsetof(Sf2MoveConditionContext, player_one) == 92, "Sf2MoveConditionContext ARM32 layout");
_Static_assert(offsetof(Sf2MoveConditionContext, keys) == 72, "Sf2MoveConditionContext ARM32 layout");
_Static_assert(offsetof(Sf2MoveConditionContext, keys_check) == 81, "Sf2MoveConditionContext ARM32 layout");
_Static_assert(offsetof(Sf2MoveConditionContext, round_stage) == 52, "Sf2MoveConditionContext ARM32 layout");
_Static_assert(sizeof(Sf2MoveTransition) == 16, "Sf2MoveTransition ARM32 layout");
#endif
