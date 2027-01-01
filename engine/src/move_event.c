#include "sf2/move_event.h"

/* SF2 1.9.38 0x4a488368 (Move event matcher of the candidate producer
 * 0x4a4884f0) with 0x4a469bb4 and 0x4a4843ac. Freestanding, no allocation. */

static int bytes_equal(const char *a, const char *b, uint32_t n)
{
    for (uint32_t i = 0; i < n; ++i)
        if (a[i] != b[i]) return 0;
    return 1;
}

static int text_valid(Sf2MoveText t) { return t.data || !t.length; }

/* 0x4a4843ac. *result is 0 or 1; ARGUMENT when the interval is needed but
 * absent or malformed (the original dereferences event +8 there). */
static Sf2AnimResult interval_match(const Sf2MoveEventSpec *spec, const Sf2MoveLiveInterval *interval,
                                    uint32_t *result)
{
    uint32_t need = 0u;
    Sf2MoveText t = spec->type_name;
    if (t.length == 6u && bytes_equal(t.data, "Attack", 6u)) need = 4u;              /* 4a484424 */
    else if (t.length == 5u && bytes_equal(t.data, "Block", 5u)) need = 5u;          /* 4a484444 */
    else if (t.length == 12u && bytes_equal(t.data, "Invulnerable", 12u)) need = 6u; /* 4a4843dc */
    if (need) {
        if (!interval) return SF2_ANIM_ARGUMENT;
        if (interval->type != need) { *result = 0u; return SF2_ANIM_OK; }            /* 4a48445c */
    }
    if (!spec->name.length) { *result = 1u; return SF2_ANIM_OK; }                    /* 4a484470 */
    if (!interval || !text_valid(interval->name)) return SF2_ANIM_ARGUMENT;
    if (interval->name.length != spec->name.length) { *result = 0u; return SF2_ANIM_OK; }
    *result = (uint32_t)bytes_equal(spec->name.data, interval->name.data, spec->name.length);  /* 4a484478 */
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_event_match(const Sf2MoveEventSpec *spec, const Sf2MoveEvent *event, uint32_t *matched)
{
    if (!spec || !event || !matched || !text_valid(spec->name) || !text_valid(spec->type_name))
        return SF2_ANIM_ARGUMENT;
    uint32_t value = 0u;
    if (spec->type == event->type) {                                                 /* 4a48837c */
        switch (spec->type) {
        case 1u:                                                                     /* 4a48842c */
            value = (uint32_t)(event->stage == spec->stage);
            if (spec->negate) value ^= 1u;
            break;
        case 2u: case 13u: case 14u:                                                 /* 4a4883e0 */
            value = (uint32_t)spec->negate ^ 1u;
            break;
        case 11u: case 12u: {                                                        /* 4a488404 */
            Sf2AnimResult rc = interval_match(spec, event->interval, &value);
            if (rc != SF2_ANIM_OK) return rc;
            if (spec->negate) value = (value ^ 1u) & 0xffu;
            break;
        }
        case 3u: case 9u: case 10u:      /* 0x4a487fcc -> 0x4a484ab0 */
        case 6u: case 7u:                /* 0x4a48449c */
        case 15u:                        /* 0x4a484604 */
            return SF2_ANIM_UNSUPPORTED;
        default:                         /* RoundStart 4, RoundEnd 5, WallHit 8, unknown */
            value = 0u;
            break;
        }
    }
    *matched = value;
    return SF2_ANIM_OK;
}


static int text_same(const Sf2MoveText *a, const Sf2MoveText *b)
{
    return a->length == b->length && (a->length == 0u || bytes_equal(a->data, b->data, a->length));
}

static int list_valid(const Sf2MoveTextList *l)
{
    if (!l->items && l->count) return 0;
    for (uint32_t i = 0; i < l->count; ++i)
        if (!text_valid(l->items[i])) return 0;
    return 1;
}

/* 0x4a484ab0: 1 when some name of a equals (length and bytes) some name of b. */
static uint32_t lists_intersect(const Sf2MoveText *a, uint32_t na, const Sf2MoveText *b, uint32_t nb)
{
    for (uint32_t i = 0; i < na; ++i)
        for (uint32_t j = 0; j < nb; ++j)
            if (text_same(&a[i], &b[j])) return 1u;
    return 0u;
}

/* 0x4a487fcc(manager, spec, ctx, event) for AnimationStart 9 / AnimationEnd 10
 * (KeyReleased 3 shares the branch). */
static Sf2AnimResult animation_match(const Sf2MoveEventSpec *spec, const Sf2MoveConditionContext *x,
                                     uint32_t event_model_has_parent, uint32_t *result)
{
    if (!spec->name.length) { *result = 1u; return SF2_ANIM_OK; }           /* 4a488044: no Not */
    const Sf2MoveTextList *list = 0;
    switch (spec->player) {
    case 1u: case 5u: list = &x->animations[0]; break;                      /* ctx+0x20 */
    case 2u:                                                                /* 4a4881ec */
        if (event_model_has_parent) { *result = 0u; return SF2_ANIM_OK; }  /* no Not */
        list = &x->animations[1]; break;                                    /* ctx+0x2c */
    case 3u: list = &x->animations[2]; break;                               /* ctx+0x38 */
    case 4u: list = &x->animations[3]; break;                               /* ctx+0x44 */
    default: list = 0; break;                                               /* empty */
    }
    if (list && !list_valid(list)) return SF2_ANIM_ARGUMENT;
    static const char move_tag[5] = {'$', 'M', 'o', 'v', 'e'};
    uint32_t value;
    if (spec->name.length == 5u && bytes_equal(spec->name.data, move_tag, 5u)) {   /* 4a48823c */
        /* 4a488250: the animation names resized to one (the first, or "" when
         * there is none, 0x4a1ac7d8) against all the Move names +0x14. */
        if (!list_valid(&x->moves)) return SF2_ANIM_ARGUMENT;
        Sf2MoveText first = (list && list->count) ? list->items[0] : (Sf2MoveText){0, 0u};
        value = lists_intersect(&first, 1u, x->moves.items, x->moves.count);
    } else {
        value = list ? lists_intersect(list->items, list->count, &spec->name, 1u) : 0u;
    }
    if (spec->negate) value = (value ^ 1u) & 0xffu;
    *result = value;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_event_match_context(const Sf2MoveEventSpec *spec, const Sf2MoveEvent *event,
                                           const Sf2MoveConditionContext *context, uint32_t event_model_has_parent,
                                           uint32_t *matched)
{
    if (!spec || !event || !context || !matched || !text_valid(spec->name) || !text_valid(spec->type_name))
        return SF2_ANIM_ARGUMENT;
    if (spec->type == event->type && (spec->type == 3u || spec->type == 9u || spec->type == 10u)) {
        uint32_t value = 0u;                                                     /* 4a4883f4 */
        Sf2AnimResult rc = animation_match(spec, context, event_model_has_parent, &value);
        if (rc != SF2_ANIM_OK) return rc;
        *matched = value;
        return SF2_ANIM_OK;
    }
    return sf2_move_event_match(spec, event, matched);
}

_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveEventSpec) == 32, "Sf2MoveEventSpec ARM32 layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveEvent) == 16, "Sf2MoveEvent ARM32 layout");

/* 0x4a4708b0 at the frame of 0x4a494bc0: the first inclusive window. */
static const Sf2MoveEventHitPart *live_part(const Sf2MoveEventHitContext *h)
{
    /* 0x4a494bc0: raw uint32 addition preserves ARM wrap. */
    uint32_t bits = h->animation_move ? (uint32_t)h->animation_start +
        (h->animation_counter < 3u ? 0u : h->animation_counter - 2u) : UINT32_MAX;
    if (h->physics_active) bits = (uint32_t)h->physics_frame;
    int32_t frame = bits <= INT32_MAX ? (int32_t)bits : -1 - (int32_t)(UINT32_MAX - bits);
    for (uint32_t i = 0; i < h->interval->count; ++i) {
        const Sf2MoveEventHitPart *p = &h->interval->parts[i];
        if (frame >= p->first_frame && frame <= p->last_frame) return p;
    }
    return 0;
}

const Sf2MoveText *sf2_move_event_hit_name(const Sf2MoveEventHitContext *hit)
{
    if (!hit || !hit->interval || hit->interval->class_kind != 2u || (!hit->interval->parts && hit->interval->count))
        return 0;
    const Sf2MoveEventHitPart *p = live_part(hit);
    return p ? &p->name : 0;
}

static Sf2AnimResult hit_match(const Sf2MoveEventSpec *s, const Sf2MoveEventHitContext *h, uint32_t *v)
{
    const Sf2MoveText critical = {"Critical", 8u}, shock = {"Shock", 5u};
    if (s->type_name.length) {
        if (text_same(&s->type_name, &critical)) {
            if (!h->critical) { *v = 0u; return SF2_ANIM_OK; }
        } else if (text_same(&s->type_name, &shock)) {
            if (s->type == 7u || !h->shock) { *v = 0u; return SF2_ANIM_OK; }
        } else { *v = 0u; return SF2_ANIM_OK; }
    }
    if (h->interval) {
        if (h->interval->class_kind != 1u && h->interval->class_kind != 2u)
            return SF2_ANIM_UNSUPPORTED;
        if (s->name.length && h->interval->class_kind == 2u) {
            if (!h->interval->parts && h->interval->count) return SF2_ANIM_ARGUMENT;
            const Sf2MoveEventHitPart *p = live_part(h);
            if (p) {
                if (!text_valid(p->name)) return SF2_ANIM_ARGUMENT;
                *v = (uint32_t)text_same(&s->name, &p->name);
                return SF2_ANIM_OK;
            }
            return SF2_ANIM_UNSUPPORTED; /* 0x4a470930 -> __cxa_guard_acquire */
        }
    }
    *v = 1u;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_event_match_hit(const Sf2MoveEventSpec *spec, const Sf2MoveEvent *event,
                                       const Sf2MoveEventHitContext *hit, uint32_t *matched)
{
    if (!spec || !event || !hit || !matched || !text_valid(spec->name) || !text_valid(spec->type_name))
        return SF2_ANIM_ARGUMENT;
    if (spec->type == event->type && (spec->type == 6u || spec->type == 7u)) {
        uint32_t value;
        Sf2AnimResult rc = hit_match(spec, hit, &value);
        if (rc != SF2_ANIM_OK) return rc;
        if (spec->negate) value = (value ^ 1u) & 0xffu;
        *matched = value;
        return SF2_ANIM_OK;
    }
    return sf2_move_event_match(spec, event, matched);
}

_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveEventHitPart) == 16, "HitPart ARM32 layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveEventHitInterval) == 12, "HitInterval ARM32 layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveEventHitContext) == 24, "HitContext ARM32 layout");

Sf2AnimResult sf2_move_event_match_mod_expires(const Sf2MoveEventSpec *spec, const Sf2MoveEvent *event,
                                               const Sf2MoveText *expired_name, uint32_t *matched)
{
    if (!spec || !event || !expired_name || !matched || !text_valid(spec->name) ||
        !text_valid(spec->type_name) || !text_valid(*expired_name)) return SF2_ANIM_ARGUMENT;
    if (spec->type == event->type && spec->type == 15u) {
        uint32_t value = (uint32_t)text_same(&spec->name, expired_name);
        if (spec->negate) value = (value ^ 1u) & 0xffu;
        *matched = value;
        return SF2_ANIM_OK;
    }
    return sf2_move_event_match(spec, event, matched);
}
