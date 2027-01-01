#include "sf2/move_points.h"

#include <math.h>

/* SF2 1.9.38 DistancePoint caches 0x4a48281c / 0x4a49505c, resolver
 * 0x4a482df8 and the Distance 0x4a45a83c / Direction 0x4a459cdc predicates.
 * Freestanding, deterministic, zero heap allocation. Products and sums are
 * rounded separately (VMLA.F32, -ffp-contract=off). */

#define ME 0u
#define ENEMY 1u
#define PARENT 2u

static uint32_t same_text(Sf2MoveText a, Sf2MoveText b)
{
    if (a.length != b.length) return 0u;
    for (uint32_t i = 0u; i < a.length; ++i)
        if (a.data[i] != b.data[i]) return 0u;
    return 1u;
}

static uint32_t bad_text(Sf2MoveText t) { return !t.data && t.length; }

Sf2AnimResult sf2_move_point_scene_view(Sf2MovePointScene *view, Sf2MoveNodeScene *names_view,
    const Sf2ModelRuntime *runtime, Sf2MoveText *names, uint32_t capacity)
{
    if (!view || !names_view || !runtime || !runtime->asset || (runtime->node_count && (!runtime->nodes || !names)))
        return SF2_ANIM_ARGUMENT;
    if (runtime->node_count > capacity) return SF2_ANIM_RANGE;
    for (uint32_t i = 0u; i < runtime->node_count; ++i) {
        const char *text;
        size_t length;
        if (sf2_model_scene_text(runtime->asset, runtime->nodes[i].name, &text, &length) != SF2_SCENE_OK)
            return SF2_ANIM_ARGUMENT;
        names[i] = (Sf2MoveText){text, (uint32_t)length};
    }
    *names_view = (Sf2MoveNodeScene){names, runtime->node_count, runtime->mirror_pairs, runtime->mirror_pair_count};
    *view = (Sf2MovePointScene){names_view, runtime->nodes, &runtime->com_position, &runtime->com_previous};
    return SF2_ANIM_OK;
}

static Sf2AnimResult check_scene(const Sf2MovePointScene *s)
{
    if (!s || !s->names) return SF2_ANIM_ARGUMENT;
    const Sf2MoveNodeScene *n = s->names;
    if ((n->node_count && (!n->names || !s->nodes)) || (!n->pairs && n->pair_count)) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0u; i < n->node_count; ++i)
        if (bad_text(n->names[i])) return SF2_ANIM_ARGUMENT;
    return SF2_ANIM_OK;
}

/* ------------------------------------------------------------ resolver */

/* Player -> data/frames slot for the switches of 0x4a482df8 that fall back
 * to the model itself; *logged on the unknown-model log. */
static uint32_t slot_of(uint32_t player, uint32_t *logged)
{
    switch (player) {
    case 0u: case 1u: return ME;
    case 2u: return ENEMY;
    case 3u: return PARENT;
    default: ++*logged; return ME;
    }
}

/* 0x4a482ca4 and the first half of 0x4a482a80. NULL is dereferenced by the
 * original on every path that returns it. */
static const Sf2MovePointLink *link_of(const Sf2MoveContextPrepared *x, const Sf2MovePoint *p)
{
    uint32_t side = x->condition.player_one != 0u;          /* +0xa9 */
    if (p->player == 2u) return &p->base[side ^ 1u];
    if (!x->model_kind)                                     /* +0xab */
        return p->player < 2u ? &p->base[side] : 0;         /* Parent: 4a482d24 */
    if (p->player == 3u) return &p->base[side];
    if (p->player > 1u) return 0;
    const Sf2MovePointLinks *list = &p->children[side];
    for (uint32_t i = 0u; i < list->count; ++i)
        if (list->items[i].scene == x->data[ME].field_3f8) return &list->items[i];   /* +0x128 */
    return 0;
}

static Sf2AnimResult node_at(const Sf2MovePointScene *scene, uint32_t reference, const Sf2SceneNode **out)
{
    if (!scene || !scene->names || !scene->nodes || reference > scene->names->node_count) return SF2_ANIM_ARGUMENT;
    *out = &scene->nodes[reference - 1u];
    return SF2_ANIM_OK;
}

/* Node +0x8, filled by 0x4a49d344 from the same pairs. index + 1 or 0. */
static uint32_t mirror_of(const Sf2MoveNodeScene *s, uint32_t reference)
{
    for (uint32_t i = 0u; s->pairs && i < s->pair_count; ++i) {
        if (s->pairs[i].first + 1u == reference) return s->pairs[i].second + 1u;
        if (s->pairs[i].second + 1u == reference) return s->pairs[i].first + 1u;
    }
    return 0u;
}

/* 0x4a482a80: the bound pivot or its mirror, else the live pivot. *out is
 * NULL when the original returns NULL. */
static Sf2AnimResult pivot_node(const Sf2MovePointContext *context, const Sf2MovePoint *p,
                                const Sf2MovePointLink *link, const Sf2SceneNode **out)
{
    const Sf2MoveContextPrepared *x = context->prepared;
    *out = 0;
    if (!link->pivot) {                                     /* 4a482b80 */
        uint32_t logged = 0u, slot = slot_of(p->player, &logged);
        if (!x->frames[slot]) return SF2_ANIM_OK;
        return node_at(x->data[slot].field_3f8, x->frames[slot], out);
    }
    Sf2AnimResult rc = node_at(link->scene, link->pivot, out);
    if (rc != SF2_ANIM_OK) return rc;
    uint32_t mirror = mirror_of(link->scene->names, link->pivot);
    if (!mirror) return SF2_ANIM_OK;
    const Sf2SceneNode *other;
    rc = node_at(link->scene, mirror, &other);
    if (rc != SF2_ANIM_OK) return rc;
    float direction = (float)x->condition.direction;
    float own_x = direction * (*out)->position.x, other_x = direction * other->position.x;
    uint32_t ahead = own_x > other_x;                       /* 4a482b04: unordered is not */
    if ((context->pivot_side == 1u && !ahead) || (context->pivot_side == 2u && ahead)) *out = other;
    return SF2_ANIM_OK;
}

static float from_word(uint32_t word)
{
    union { uint32_t u; float f; } bits = {word};
    return bits.f;
}

Sf2AnimResult sf2_move_point_resolve(const Sf2MovePointContext *context, const Sf2MovePoint *p,
    Sf2Vec3 *out, uint32_t *diagnostics)
{
    if (!context || !context->prepared || !p || !out) return SF2_ANIM_ARGUMENT;
    const Sf2MoveContextPrepared *x = context->prepared;
    for (uint32_t i = 0u; i < 2u; ++i)
        if (!p->children[i].items && p->children[i].count) return SF2_ANIM_ARGUMENT;
    uint32_t logs = 0u;
    uint32_t slot = slot_of(p->player, &logs);              /* 4a482e10 */
    const Sf2MoveContextAnimationData *data = &x->data[slot];
    Sf2Vec3 at = {0.0f, 0.0f, 0.0f};
    int32_t toward = x->condition.direction;                /* +0x84 */
    switch (p->object) {
    case SF2_MOVE_POINT_NODES: case SF2_MOVE_POINT_PIVOT: {
        const Sf2MovePointLink *link = link_of(x, p);
        if (!link) return SF2_ANIM_UNSUPPORTED;
        const Sf2SceneNode *node = 0;
        Sf2AnimResult rc = SF2_ANIM_OK;
        if (p->object == SF2_MOVE_POINT_PIVOT) rc = pivot_node(context, p, link, &node);
        else if (link->node) rc = node_at(link->scene, link->node, &node);
        if (rc != SF2_ANIM_OK) return rc;
        if (node) {
            if (p->frame != SF2_MOVE_POINT_FRAME_CURRENT && p->frame != SF2_MOVE_POINT_FRAME_PREVIOUS) ++logs;
            at = p->frame == SF2_MOVE_POINT_FRAME_PREVIOUS ? node->previous : node->position;
        }
        break;
    }
    case SF2_MOVE_POINT_WALL: {
        int32_t facing = 0;                                 /* 4a482f6c */
        if (p->player < 2u) facing = x->condition.direction;
        else if (p->player == 2u) facing = x->signs[ENEMY];
        else if (p->player == 3u) facing = x->signs[PARENT];
        else ++logs;
        uint32_t second = p->back != (uint8_t)(facing > 0);
        at.x = from_word(second ? data->word_264 : data->word_260);
        at.y = from_word(second ? data->reserved_c : data->reserved_4);
        toward = x->signs[ME];                              /* +0x8c for every Player */
        break;
    }
    case SF2_MOVE_POINT_ABSOLUTE:
        *out = (Sf2Vec3){p->shift_x, -p->shift_y, 0.0f};
        if (diagnostics) *diagnostics += logs;
        return SF2_ANIM_OK;
    case SF2_MOVE_POINT_MASS_CENTER: {
        const Sf2MovePointScene *scene = data->field_3f8;
        if (!scene) return SF2_ANIM_UNSUPPORTED;            /* 4a482e8c: node of NULL */
        if (!scene->com_position || !scene->com_previous) return SF2_ANIM_ARGUMENT;
        if (p->frame != SF2_MOVE_POINT_FRAME_CURRENT && p->frame != SF2_MOVE_POINT_FRAME_PREVIOUS) ++logs;
        at = p->frame == SF2_MOVE_POINT_FRAME_PREVIOUS ? *scene->com_previous : *scene->com_position;
        toward = x->signs[ME];
        break;
    }
    default:                                                /* 4a483008: zero vector 0x4a905030 */
        *out = at;
        if (diagnostics) *diagnostics += logs + 2u;
        return SF2_ANIM_OK;
    }
    at.x = at.x + (float)toward * p->shift_x;
    at.y = at.y - p->shift_y;
    *out = at;
    if (diagnostics) *diagnostics += logs;
    return SF2_ANIM_OK;
}

/* ---------------------------------------------------------- predicates */

/* The original resolves b first. */
static Sf2AnimResult resolve_pair(const Sf2MovePointContext *context, const Sf2MoveCondition *c,
                                  Sf2Vec3 *a, Sf2Vec3 *b, uint32_t *logs)
{
    Sf2AnimResult rc = sf2_move_point_resolve(context, &c->points->b, b, logs);
    return rc == SF2_ANIM_OK ? sf2_move_point_resolve(context, &c->points->a, a, logs) : rc;
}

Sf2AnimResult sf2_move_distance_eval(const Sf2MovePointContext *context, const Sf2MoveCondition *c,
    uint32_t *value, uint32_t *diagnostics)
{
    if (!context || !context->prepared || !c || c->kind != SF2_MOVE_CONDITION_DISTANCE || !c->points || !value)
        return SF2_ANIM_ARGUMENT;
    float distance = 0.0f;
    uint32_t logs = 0u;
    if (c->points->mode <= SF2_MOVE_DISTANCE_PLANE) {
        Sf2Vec3 a, b;
        Sf2AnimResult rc = resolve_pair(context, c, &a, &b, &logs);
        if (rc != SF2_ANIM_OK) return rc;
        if (c->points->mode == SF2_MOVE_DISTANCE_X) {       /* 4a45a8c0 */
            distance = (float)context->prepared->condition.direction * (b.x - a.x);
        } else if (c->points->mode == SF2_MOVE_DISTANCE_Y) { /* 4a45a970: 0x4a481fe8 negates y */
            distance = -b.y - -a.y;
        } else {                                            /* 4a45a92c */
            float dx = b.x - a.x;
            float sum = (b.y - a.y) * (b.y * a.y);
            sum = sum + dx * dx;
            distance = sqrtf(sum);
        }
    }
    uint32_t inside = distance >= c->value_min && distance <= c->value_max;
    *value = c->negate ? inside ^ 1u : inside;
    if (diagnostics) *diagnostics += logs;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_direction_eval(const Sf2MovePointContext *context, const Sf2MoveCondition *c,
    uint32_t *value, uint32_t *diagnostics)
{
    if (!context || !context->prepared || !c || c->kind != SF2_MOVE_CONDITION_DIRECTION || !c->points || !value)
        return SF2_ANIM_ARGUMENT;
    const Sf2MoveContextPrepared *x = context->prepared;
    uint32_t logs = 0u;
    float along;                                            /* 0x4a46b7bc */
    if (c->points->mode == SF2_MOVE_DIRECTION_POINTS) {
        Sf2Vec3 a, b;
        Sf2AnimResult rc = resolve_pair(context, c, &a, &b, &logs);
        if (rc != SF2_ANIM_OK) return rc;
        along = b.x - a.x;
    } else if (c->points->mode == SF2_MOVE_DIRECTION_IMPULSE) {
        along = (float)x->remaining;
    } else {
        along = x->remaining == INT32_MIN ? (float)INT32_MIN : (float)-x->remaining;   /* rsb wraps */
    }
    int32_t wanted = along >= 0.0f ? 1 : -1;
    int32_t facing = 1;
    switch (c->player) {
    case 1u: facing = x->signs[ME]; break;
    case 2u: facing = x->signs[ENEMY]; break;
    case 3u: facing = x->signs[PARENT]; break;
    default: ++logs; break;                                 /* 4a459d14 */
    }
    uint32_t equal = facing == wanted;
    *value = c->negate ? equal ^ 1u : equal;
    if (diagnostics) *diagnostics += logs;
    return SF2_ANIM_OK;
}

/* ------------------------------------------------------------- binding */

static Sf2MovePointLink *child_link(Sf2MovePointLinks *list, const Sf2MovePointScene *scene)
{
    for (uint32_t i = 0u; i < list->count; ++i)
        if (list->items[i].scene == scene) return &list->items[i];
    return 0;
}

/* 0x4a48281c on checked input with room for one child link. */
static uint32_t bind_point(Sf2MovePoint *p, const Sf2MovePointScene *scene, uint32_t side, uint32_t pivot,
                           uint32_t child)
{
    uint32_t appended = 0u;
    Sf2MovePointLink *link = &p->base[side];
    if (child) {
        Sf2MovePointLinks *list = &p->children[side];
        link = child_link(list, scene);
        if (!link) {
            link = &list->items[list->count++];             /* 4a4828b8 */
            *link = (Sf2MovePointLink){0, 0u, 0u};
            appended = 1u;
        }
    }
    link->scene = scene;
    if (p->object == SF2_MOVE_POINT_NODES) {                /* 0x4a49c3f0 */
        link->node = 0u;
        for (uint32_t i = 0u; i < scene->names->node_count && !link->node; ++i)
            if (same_text(p->part, scene->names->names[i])) link->node = i + 1u;
    }
    link->pivot = pivot;
    return appended;
}

static Sf2AnimResult check_point(const Sf2MovePoint *p)
{
    if (!p || bad_text(p->part)) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0u; i < 2u; ++i)
        if ((!p->children[i].items && p->children[i].capacity) || p->children[i].count > p->children[i].capacity)
            return SF2_ANIM_ARGUMENT;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_point_bind(Sf2MovePoint *p, const Sf2MovePointScene *scene, uint32_t side,
    uint32_t pivot, uint32_t child)
{
    Sf2AnimResult rc = check_point(p);
    if (rc == SF2_ANIM_OK) rc = check_scene(scene);
    if (rc != SF2_ANIM_OK) return rc;
    if (pivot > scene->names->node_count) return SF2_ANIM_ARGUMENT;
    Sf2MovePointLinks *list = &p->children[side != 0u];
    if (child && !child_link(list, scene) && list->count == list->capacity) return SF2_ANIM_RANGE;
    (void)bind_point(p, scene, side != 0u, pivot, child);
    return SF2_ANIM_OK;
}

void sf2_move_point_unbind(Sf2MovePoint *p)
{
    if (!p) return;
    p->children[0].count = p->children[1].count = 0u;
}

/* One walk over everything a Move or Trigger owns: a check (scene NULL) or
 * the bind itself. */
typedef struct {
    const Sf2MovePointModel *model;             /* check: the whole call */
    const Sf2MovePointModel *const *models;
    uint32_t count;
    const Sf2MovePointScene *scene;             /* bind */
    uint32_t side, child;
    Sf2MovePointStats *stats;
    uint32_t forget;                            /* drops the links of children that are none of the models */
} Walk;

/* Child scenes of side that the call may add to a list. */
static uint32_t room_needed(const Walk *w, const Sf2MovePointLinks *list, uint32_t side)
{
    uint32_t need = 0u;
    for (uint32_t i = 0u; i <= w->count; ++i) {
        const Sf2MovePointModel *m = i ? w->models[i - 1u] : w->model;
        if (!m->child || (m->side != 0u) != side) continue;
        uint32_t known = 0u;
        for (uint32_t k = 0u; k < list->count && !known; ++k) known = list->items[k].scene == m->scene;
        for (uint32_t k = 0u; k < i && !known; ++k)
            known = (k ? w->models[k - 1u] : w->model)->scene == m->scene;
        need += !known;
    }
    return need;
}

static void forget_dead(const Walk *w, Sf2MovePointLinks *list)
{
    uint32_t kept = 0u;
    for (uint32_t k = 0u; k < list->count; ++k) {
        uint32_t lives = list->items[k].scene == w->model->scene;
        for (uint32_t i = 0u; i < w->count && !lives; ++i) lives = list->items[k].scene == w->models[i]->scene;
        if (lives) list->items[kept++] = list->items[k];
    }
    list->count = kept;
}

static Sf2AnimResult visit_point(const Walk *w, Sf2MovePoint *p, uint32_t pivot)
{
    if (w->forget) {
        const Sf2AnimResult ok = check_point(p);
        for (uint32_t i = 0u; i < 2u && ok == SF2_ANIM_OK; ++i) forget_dead(w, &p->children[i]);
        return ok;
    }
    if (w->scene) {
        w->stats->appended += bind_point(p, w->scene, w->side, pivot, w->child);
        ++w->stats->bound;
        return SF2_ANIM_OK;
    }
    Sf2AnimResult rc = check_point(p);
    for (uint32_t i = 0u; i < 2u && rc == SF2_ANIM_OK; ++i)
        if (room_needed(w, &p->children[i], i) > p->children[i].capacity - p->children[i].count)
            rc = SF2_ANIM_RANGE;
    return rc;
}

/* 0x4a46adf8 */
static Sf2AnimResult visit_conditions(const Walk *w, const Sf2MoveCondition *const *conditions, uint32_t count,
                                      uint32_t pivot, uint32_t depth)
{
    if (!conditions && count) return SF2_ANIM_ARGUMENT;
    if (depth >= SF2_MOVE_CONDITION_MAX_DEPTH) return SF2_ANIM_UNSUPPORTED;
    for (uint32_t i = 0u; i < count; ++i) {
        const Sf2MoveCondition *c = conditions[i];
        if (!c) return SF2_ANIM_ARGUMENT;
        Sf2AnimResult rc = SF2_ANIM_OK;
        if (c->kind == SF2_MOVE_CONDITION_DISTANCE || c->kind == SF2_MOVE_CONDITION_DIRECTION) {
            if (!c->points) return SF2_ANIM_ARGUMENT;
            rc = visit_point(w, &c->points->a, pivot);
            if (rc == SF2_ANIM_OK) rc = visit_point(w, &c->points->b, pivot);
        } else if (c->kind == SF2_MOVE_CONDITION_OPERATOR) {
            rc = visit_conditions(w, c->children, c->child_count, pivot, depth + 1u);
        }
        if (rc != SF2_ANIM_OK) return rc;
    }
    return SF2_ANIM_OK;
}

static Sf2AnimResult visit_points(const Walk *w, Sf2MovePoint *const *points, uint32_t count)
{
    if (!points && count) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0u; i < count; ++i) {
        Sf2AnimResult rc = visit_point(w, points[i], 0u);
        if (rc != SF2_ANIM_OK) return rc;
    }
    return SF2_ANIM_OK;
}

/* MoveInfo +0x70 indexes the scene list +0x4, which has no MacroNodes. */
static uint32_t pivot_reference(const Sf2MovePointScene *scene, const Sf2MoveAlignNodes *nodes)
{
    if (!scene || !nodes || nodes->pivot < 0) return 0u;
    uint32_t left = (uint32_t)nodes->pivot;
    for (uint32_t i = 0u; i < scene->names->node_count; ++i) {
        if (scene->nodes[i].source_kind == (uint32_t)SF2_MACRO_NODE) continue;
        if (!left--) return i + 1u;
    }
    return 0u;
}

/* 0x4a46afb0 and Trigger 0x4a4802d4 over one model's sets. */
static Sf2AnimResult visit_set(const Walk *w, const Sf2MoveSet *set)
{
    for (uint32_t i = 0u; i < set->moves.count; ++i) {
        const Sf2MovePointMove *m = (const Sf2MovePointMove *)(const void *)set->moves.items[i];
        if (!m || !m->registry.move) return SF2_ANIM_ARGUMENT;
        uint32_t pivot = pivot_reference(w->scene, m->registry.nodes);
        Sf2AnimResult rc = visit_conditions(w, m->registry.move->conditions, m->registry.move->condition_count,
                                            pivot, 0u);
        if (rc == SF2_ANIM_OK) rc = visit_conditions(w, m->tactics, m->tactic_count, pivot, 0u);
        if (rc == SF2_ANIM_OK) rc = visit_points(w, m->points, m->point_count);
        if (rc != SF2_ANIM_OK) return rc;
    }
    for (uint32_t i = 0u; i < set->triggers.count; ++i) {
        const Sf2MovePointTrigger *t = (const Sf2MovePointTrigger *)(const void *)set->triggers.items[i];
        if (!t || !t->registry.trigger) return SF2_ANIM_ARGUMENT;
        Sf2AnimResult rc = visit_conditions(w, t->registry.trigger->conditions, t->registry.trigger->condition_count,
                                            0u, 0u);
        if (rc == SF2_ANIM_OK) rc = visit_points(w, t->points, t->point_count);
        if (rc != SF2_ANIM_OK) return rc;
    }
    return SF2_ANIM_OK;
}

static Sf2AnimResult check_model(const Sf2MovePointModel *m)
{
    if (!m || !m->set || (!m->set->moves.items && m->set->moves.count) ||
        (!m->set->triggers.items && m->set->triggers.count)) return SF2_ANIM_ARGUMENT;
    return check_scene(m->scene);
}

Sf2AnimResult sf2_move_points_bind_models(const Sf2MovePointModel *model, const Sf2MovePointModel *const *models,
    uint32_t count, Sf2MovePointStats *stats)
{
    if (!models && count) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = check_model(model);
    for (uint32_t i = 0u; i < count && rc == SF2_ANIM_OK; ++i) rc = check_model(models[i]);
    if (rc != SF2_ANIM_OK) return rc;
    Walk check = {model, models, count, 0, 0u, 0u, 0, 0u};
    if (count) rc = visit_set(&check, model->set);
    for (uint32_t i = 0u; i < count && rc == SF2_ANIM_OK; ++i) rc = visit_set(&check, models[i]->set);
    if (rc != SF2_ANIM_OK) return rc;

    Sf2MovePointStats local = {0u, 0u};
    Walk own = {0, 0, 0u, model->scene, model->side != 0u, model->child != 0u, &local, 0u};
    for (uint32_t i = 0u; i < count; ++i) {                 /* 4a4950a0 */
        const Sf2MovePointModel *m = models[i];
        Walk theirs = {0, 0, 0u, m->scene, m->side != 0u, m->child != 0u, &local, 0u};
        rc = visit_set(&own, m->set);                       /* 4a494f70 */
        if (rc == SF2_ANIM_OK) rc = visit_set(&theirs, model->set);     /* 4a494fb8 */
        if (rc != SF2_ANIM_OK) return rc;                   /* unreachable: checked */
    }
    model->set->points_unbound = 0u;
    if (stats) *stats = local;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_points_forget(const Sf2MovePointModel *model, const Sf2MovePointModel *const *models, uint32_t count)
{
    if (!models && count) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = check_model(model);
    for (uint32_t i = 0u; i < count && rc == SF2_ANIM_OK; ++i) rc = check_model(models[i]);
    if (rc != SF2_ANIM_OK) return rc;
    const Walk walk = {model, models, count, 0, 0u, 0u, 0, 1u};
    rc = visit_set(&walk, model->set);
    for (uint32_t i = 0u; i < count && rc == SF2_ANIM_OK; ++i) rc = visit_set(&walk, models[i]->set);
    return rc;
}

_Static_assert(sizeof(Sf2MovePointStats) == 8, "MovePointStats layout");
_Static_assert(offsetof(Sf2MovePointMove, registry) == 0, "registry first");
_Static_assert(offsetof(Sf2MovePointTrigger, registry) == 0, "registry first");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MovePointScene) == 16, "MovePointScene ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MovePointLink) == 12, "MovePointLink ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MovePointLinks) == 12, "MovePointLinks ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MovePoint) == 80, "MovePoint ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MovePointPair) == 164, "MovePointPair ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MovePointContext) == 8, "MovePointContext ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MovePointMove) == 36, "MovePointMove ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MovePointTrigger) == 20, "MovePointTrigger ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MovePointModel) == 12, "MovePointModel ARM32");
