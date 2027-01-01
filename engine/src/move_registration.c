#include "sf2/move_registration.h"

/* SF2 1.9.38 Locks, Move/Trigger sets and buckets of a model (0x4a49ac08,
 * 0x4a44b4d4, 0x4a44acec, 0x4a495be8, 0x4a49a8c4, 0x4a49a5e8, 0x4a4948f8)
 * and MoveManager registration 0x4a485848. Freestanding, deterministic,
 * zero heap allocation. */

#define BASE_BUCKET 0u
#define KEPT_BUCKET 12u
#define OBJECT_NODES 1u
#define PLAYER_ENEMY 2u
#define PLAYER_PARENT 3u
#define PLAYER_BOTH 5u

static uint32_t same_text(Sf2MoveText a, Sf2MoveText b)
{
    if (a.length != b.length) return 0u;
    for (uint32_t i = 0u; i < a.length; ++i)
        if (a.data[i] != b.data[i]) return 0u;
    return 1u;
}

static uint32_t bad_text(Sf2MoveText t) { return !t.data && t.length; }

static uint32_t bad_list(const Sf2MoveTextList *l)
{
    if (!l->items && l->count) return 1u;
    for (uint32_t i = 0u; i < l->count; ++i)
        if (bad_text(l->items[i])) return 1u;
    return 0u;
}

uint32_t sf2_move_lock_screen(Sf2MoveText name)
{
    static const Sf2MoveText screens[10] = {
        {"ShopArmor", 9u}, {"ShopWeapon", 10u}, {"ShopHelm", 8u}, {"ShopMissile", 11u}, {"ShopMagic", 9u},
        {"ShopRuby", 8u}, {"ShopFree", 8u}, {"ShopRaidItemPack", 16u}, {"Profile", 7u}, {"Fight", 5u}};
    if (bad_text(name)) return 0u;
    for (uint32_t i = 0u; i < 10u; ++i)
        if (same_text(name, screens[i])) return i + 1u;
    return 0u;
}

/* ---------------------------------------------------------------- Locks */

static Sf2AnimResult check_lock(const Sf2MoveLock *l, uint32_t depth)
{
    if (!l) return SF2_ANIM_ARGUMENT;
    if (depth >= SF2_MOVE_CONDITION_MAX_DEPTH || l->kind > SF2_MOVE_LOCK_OPERATOR) return SF2_ANIM_UNSUPPORTED;
    if (bad_text(l->type) || bad_text(l->sub_type) || bad_text(l->name)) return SF2_ANIM_ARGUMENT;
    if (l->kind != SF2_MOVE_LOCK_OPERATOR) return SF2_ANIM_OK;
    if (!l->children && l->child_count) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0u; i < l->child_count; ++i) {
        Sf2AnimResult rc = check_lock(l->children[i], depth + 1u);
        if (rc != SF2_ANIM_OK) return rc;
    }
    return SF2_ANIM_OK;
}

static Sf2AnimResult check_locks(const Sf2MoveLock *const *locks, uint32_t count)
{
    if (!locks && count) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0u; i < count; ++i) {
        Sf2AnimResult rc = check_lock(locks[i], 0u);
        if (rc != SF2_ANIM_OK) return rc;
    }
    return SF2_ANIM_OK;
}

static Sf2AnimResult check_context(const Sf2MoveLockContext *x)
{
    if (!x || (!x->items && x->item_count) || bad_list(&x->perks) || bad_list(&x->enemy_perks))
        return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0u; i < x->item_count; ++i)
        if (bad_text(x->items[i].type) || bad_text(x->items[i].sub_type) || bad_text(x->items[i].name))
            return SF2_ANIM_ARGUMENT;
    return SF2_ANIM_OK;
}

static uint32_t has_text(const Sf2MoveTextList *l, Sf2MoveText t)
{
    for (uint32_t i = 0u; i < l->count; ++i)
        if (same_text(l->items[i], t)) return 1u;
    return 0u;
}

/* 0x4a45b974: one item must satisfy every nonempty field. */
static uint32_t item_lock(const Sf2MoveLock *l, const Sf2MoveLockContext *x)
{
    for (uint32_t i = 0u; i < x->item_count; ++i) {
        const Sf2MoveLockItem *item = &x->items[i];
        if (l->type.length && !same_text(l->type, item->type)) continue;
        if (l->sub_type.length && !same_text(l->sub_type, item->sub_type)) continue;
        if (l->name.length && !same_text(l->name, item->name)) continue;
        return l->negate ^ 1u;      /* 4a45ba40 */
    }
    return l->negate;               /* 4a45ba48: the raw byte */
}

/* 0x4a462968: Player Both requires the Perk on both sides. */
static uint32_t perk_lock(const Sf2MoveLock *l, const Sf2MoveLockContext *x)
{
    uint32_t mine = has_text(&x->perks, l->name);
    uint32_t theirs = has_text(&x->enemy_perks, l->name);
    uint32_t value = l->player == PLAYER_ENEMY ? theirs : l->player == PLAYER_BOTH ? (mine & theirs) : mine;
    return l->negate ? value ^ 1u : value;
}

static uint32_t eval_lock(const Sf2MoveLock *l, const Sf2MoveLockContext *x, uint32_t *calls)
{
    ++*calls;
    switch (l->kind) {
    case SF2_MOVE_LOCK_ITEM: return item_lock(l, x);
    case SF2_MOVE_LOCK_PERK: return perk_lock(l, x);
    case SF2_MOVE_LOCK_SCREEN: {
        uint32_t equal = l->value == x->screen;             /* 4a463fb8 */
        return l->negate ? equal ^ 1u : equal;
    }
    default: break;
    }
    /* 0x4a45cfb4: Or stops at a true child, And at a false one. */
    uint32_t i = 0u;
    for (; i < l->child_count; ++i) {
        uint32_t r = eval_lock(l->children[i], x, calls);
        if (r == 0u ? l->value == 0u : l->value == 1u) break;
    }
    uint32_t value = i < l->child_count ? l->value : l->value > 1u ? 0u : 1u - l->value;
    return l->negate ? (value ^ 1u) & 0xffu : value;
}

static uint32_t eval_locks(const Sf2MoveLock *const *locks, uint32_t count,
                           const Sf2MoveLockContext *x, uint32_t *calls)
{
    for (uint32_t i = 0u; i < count; ++i)
        if (!eval_lock(locks[i], x, calls)) return 0u;
    return 1u;
}

Sf2AnimResult sf2_move_locks_eval(const Sf2MoveLock *const *locks, uint32_t count,
    const Sf2MoveLockContext *context, uint32_t *value, uint32_t *predicates)
{
    if (!value) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = check_locks(locks, count);
    if (rc == SF2_ANIM_OK) rc = check_context(context);
    if (rc != SF2_ANIM_OK) return rc;
    uint32_t calls = 0u;
    *value = eval_locks(locks, count, context, &calls);
    if (predicates) *predicates = calls;
    return SF2_ANIM_OK;
}

/* ------------------------------------------------------------ selection */

static Sf2AnimResult check_move(const Sf2MoveRegistryMove *m)
{
    if (!m || !m->move || !m->move->select || bad_list(&m->move->names) ||
        (!m->move->events && m->move->event_count)) return SF2_ANIM_ARGUMENT;
    return check_locks(m->locks, m->lock_count);
}

/* 0x4a44b4d4 body. A NULL set only counts. */
static uint32_t pick_moves(Sf2MoveSet *set, const Sf2MoveRegistryMove *const *all, uint32_t all_count,
                           const Sf2MoveLockContext *x, const Sf2MoveTextList *excluded, Sf2MoveSetStats *st)
{
    uint32_t added = 0u;
    for (uint32_t i = 0u; i < all_count; ++i) {
        ++st->tested;
        if (!eval_locks(all[i]->locks, all[i]->lock_count, x, &st->predicates)) { ++st->locked; continue; }
        uint32_t named = 0u;
        for (uint32_t n = 0u; excluded && n < all[i]->move->names.count && !named; ++n)
            named = has_text(excluded, all[i]->move->names.items[n]);     /* 0x4a46bda8 */
        if (named) { ++st->excluded; continue; }
        if (set) set->moves.items[set->moves.count++] = all[i];
        ++added;
    }
    st->added += added;
    return added;
}

static Sf2AnimResult check_selection(const Sf2MoveSet *set, uint32_t kept,
    const Sf2MoveRegistryMove *const *all, uint32_t all_count, const Sf2MoveLockContext *context,
    const Sf2MoveTextList *excluded, uint32_t *added)
{
    if (!set || (!all && all_count) || (!set->moves.items && set->moves.capacity) ||
        set->moves.count > set->moves.capacity || (excluded && bad_list(excluded))) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = check_context(context);
    for (uint32_t i = 0u; i < all_count && rc == SF2_ANIM_OK; ++i) rc = check_move(all[i]);
    if (rc != SF2_ANIM_OK) return rc;
    Sf2MoveSetStats scratch = {0u, 0u, 0u, 0u, 0u, 0u};
    *added = pick_moves(0, all, all_count, context, excluded, &scratch);
    return *added > set->moves.capacity - kept ? SF2_ANIM_RANGE : SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_set_select_moves(Sf2MoveSet *set, const Sf2MoveRegistryMove *const *all,
    uint32_t all_count, const Sf2MoveLockContext *context, const Sf2MoveTextList *excluded,
    Sf2MoveSetStats *stats)
{
    uint32_t added = 0u;
    Sf2AnimResult rc = check_selection(set, set ? set->moves.count : 0u, all, all_count, context, excluded, &added);
    if (rc != SF2_ANIM_OK) return rc;
    Sf2MoveSetStats st = {0u, 0u, 0u, 0u, 0u, 0u};
    (void)pick_moves(set, all, all_count, context, excluded, &st);
    if (stats) *stats = st;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_set_select_triggers(Sf2MoveSet *set, const Sf2MoveRegistryTrigger *const *all,
    uint32_t all_count, const Sf2MoveLockContext *context, Sf2MoveSetStats *stats)
{
    if (!set || (!all && all_count) || (!set->triggers.items && set->triggers.capacity)) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = check_context(context);
    uint32_t calls = 0u, added = 0u;
    for (uint32_t i = 0u; i < all_count && rc == SF2_ANIM_OK; ++i) {
        const Sf2MoveRegistryTrigger *t = all[i];
        if (!t || !t->trigger || (!t->trigger->events && t->trigger->event_count)) return SF2_ANIM_ARGUMENT;
        rc = check_locks(t->locks, t->lock_count);
        if (rc == SF2_ANIM_OK) added += eval_locks(t->locks, t->lock_count, context, &calls) != 0u;
    }
    if (rc != SF2_ANIM_OK) return rc;
    if (added > set->triggers.capacity) return SF2_ANIM_RANGE;
    Sf2MoveSetStats st = {0u, 0u, 0u, 0u, 0u, 0u};
    set->triggers.count = 0u;                               /* 4a44ad0c */
    for (uint32_t i = 0u; i < all_count; ++i) {
        ++st.tested;
        if (!eval_locks(all[i]->locks, all[i]->lock_count, context, &st.predicates)) { ++st.locked; continue; }
        set->triggers.items[set->triggers.count++] = all[i];
        ++st.added;
    }
    if (stats) *stats = st;
    return SF2_ANIM_OK;
}

/* -------------------------------------------------------------- buckets */

void sf2_move_set_clear_move_buckets(Sf2MoveSet *set)
{
    if (!set) return;
    for (uint32_t b = 0u; b < SF2_MOVE_SET_BUCKETS; ++b)
        if (b != KEPT_BUCKET) set->move_buckets[b].count = 0u;
}

/* Running end of each bucket and the Move stored there. */
typedef struct {
    uint32_t count[SF2_MOVE_SET_BUCKETS];
    const Sf2MoveSelectMove *last[SF2_MOVE_SET_BUCKETS];
} MoveEnds;

static void read_ends(MoveEnds *ends, const Sf2MoveSet *set, uint32_t only_kept)
{
    for (uint32_t b = 0u; b < SF2_MOVE_SET_BUCKETS; ++b) {
        ends->count[b] = only_kept && b != KEPT_BUCKET ? 0u : set->move_buckets[b].count;
        ends->last[b] = ends->count[b] ? set->move_buckets[b].items[ends->count[b] - 1u].select : 0;
    }
}

static void push_move(Sf2MoveSet *set, MoveEnds *ends, uint32_t b, const Sf2MoveProducerMove *move)
{
    if (set) set->move_buckets[b].items[ends->count[b]] = *move;
    ++ends->count[b];
    ends->last[b] = move->select;
}

/* 0x4a49a8c4 for one Move. A NULL set only moves the ends. */
static void bucket_move(Sf2MoveSet *set, MoveEnds *ends, const Sf2MoveRegistryMove *entry)
{
    const Sf2MoveProducerMove *move = entry->move;
    if (entry->flag_58) push_move(set, ends, SF2_MOVE_SET_FLAGGED, move);
    for (uint32_t e = 0u; e < move->event_count; ++e) {
        uint32_t b = sf2_move_event_bucket_index(move->events[e].spec.type);
        if (ends->last[b] != move->select) push_move(set, ends, b, move);   /* 4a49a980 */
    }
    push_move(set, ends, BASE_BUCKET, move);
}

static Sf2AnimResult check_ends(const MoveEnds *ends, const Sf2MoveSet *set)
{
    for (uint32_t b = 0u; b < SF2_MOVE_SET_BUCKETS; ++b)
        if (ends->count[b] > set->move_buckets[b].capacity) return SF2_ANIM_RANGE;
    return SF2_ANIM_OK;
}

static Sf2AnimResult check_move_buckets(const Sf2MoveSet *set)
{
    for (uint32_t b = 0u; b < SF2_MOVE_SET_BUCKETS; ++b) {
        const Sf2MoveSetMoveBucket *k = &set->move_buckets[b];
        if ((!k->items && k->capacity) || k->count > k->capacity) return SF2_ANIM_ARGUMENT;
    }
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_set_build_move_buckets(Sf2MoveSet *set)
{
    if (!set || (!set->moves.items && set->moves.count)) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = check_move_buckets(set);
    if (rc != SF2_ANIM_OK) return rc;
    MoveEnds ends;
    read_ends(&ends, set, 0u);
    for (uint32_t i = 0u; i < set->moves.count; ++i) bucket_move(0, &ends, set->moves.items[i]);
    rc = check_ends(&ends, set);
    if (rc != SF2_ANIM_OK) return rc;
    read_ends(&ends, set, 0u);
    for (uint32_t i = 0u; i < set->moves.count; ++i) bucket_move(set, &ends, set->moves.items[i]);
    for (uint32_t b = 0u; b < SF2_MOVE_SET_BUCKETS; ++b) set->move_buckets[b].count = ends.count[b];
    return SF2_ANIM_OK;
}

/* 0x4a49a5e8 */
static void fill_triggers(Sf2MoveSet *set, uint32_t counts[SF2_MOVE_EVENT_BUCKET_COUNT], uint32_t write)
{
    const Sf2MoveActionTrigger *last[SF2_MOVE_EVENT_BUCKET_COUNT];
    for (uint32_t b = 0u; b < SF2_MOVE_EVENT_BUCKET_COUNT; ++b)
        last[b] = counts[b] ? set->trigger_buckets[b].items[counts[b] - 1u] : 0;
    for (uint32_t i = 0u; i < set->triggers.count; ++i) {
        const Sf2MoveActionTrigger *t = set->triggers.items[i]->trigger;
        for (uint32_t e = 0u; e <= t->event_count; ++e) {
            uint32_t b = BASE_BUCKET;
            if (e < t->event_count) {
                b = sf2_move_event_bucket_index(t->events[e].spec.type);
                if (last[b] == t) continue;
            }
            if (write) set->trigger_buckets[b].items[counts[b]] = t;
            ++counts[b];
            last[b] = t;
        }
    }
}

Sf2AnimResult sf2_move_set_build_trigger_buckets(Sf2MoveSet *set)
{
    if (!set || (!set->triggers.items && set->triggers.count)) return SF2_ANIM_ARGUMENT;
    uint32_t counts[SF2_MOVE_EVENT_BUCKET_COUNT];
    for (uint32_t b = 0u; b < SF2_MOVE_EVENT_BUCKET_COUNT; ++b) {
        const Sf2MoveSetTriggerBucket *k = &set->trigger_buckets[b];
        if ((!k->items && k->capacity) || k->count > k->capacity) return SF2_ANIM_ARGUMENT;
        counts[b] = k->count;
    }
    fill_triggers(set, counts, 0u);
    for (uint32_t b = 0u; b < SF2_MOVE_EVENT_BUCKET_COUNT; ++b)
        if (counts[b] > set->trigger_buckets[b].capacity) return SF2_ANIM_RANGE;
    for (uint32_t b = 0u; b < SF2_MOVE_EVENT_BUCKET_COUNT; ++b) counts[b] = set->trigger_buckets[b].count;
    fill_triggers(set, counts, 1u);
    for (uint32_t b = 0u; b < SF2_MOVE_EVENT_BUCKET_COUNT; ++b) set->trigger_buckets[b].count = counts[b];
    return SF2_ANIM_OK;
}

/* ---------------------------------------------------------- Align nodes */

static const Sf2MoveNodeScene *scene_of(const Sf2MoveNodeScenes *s, uint32_t player)
{
    switch (player) {
    case 0u: case 1u: return s->self;
    case PLAYER_ENEMY: return s->enemy;
    case PLAYER_PARENT: return s->parent;
    default: return 0;
    }
}

/* 0x4a49c5b4 */
static int32_t node_index(const Sf2MoveNodeScene *s, Sf2MoveText name)
{
    for (uint32_t i = 0u; i < s->node_count; ++i)
        if (same_text(name, s->names[i])) return (int32_t)i;
    return -1;
}

/* 0x4a49d868 */
static int32_t node_mirror(const Sf2MoveNodeScene *s, int32_t index)
{
    for (uint32_t i = 0u; i < s->pair_count; ++i) {
        if ((int32_t)s->pairs[i].first == index) return (int32_t)s->pairs[i].second;
        if ((int32_t)s->pairs[i].second == index) return (int32_t)s->pairs[i].first;
    }
    return -1;
}

static uint32_t bad_scene(const Sf2MoveNodeScene *s)
{
    if (!s) return 0u;
    if ((!s->names && s->node_count) || (!s->pairs && s->pair_count)) return 1u;
    for (uint32_t i = 0u; i < s->node_count; ++i)
        if (bad_text(s->names[i])) return 1u;
    return 0u;
}

static uint32_t wants_pivot(const Sf2MoveAlignNodes *n)
{
    return n->pivot == -1 && n->pivot_object == OBJECT_NODES;
}

static Sf2AnimResult check_nodes(const Sf2MoveAlignNodes *n, const Sf2MoveNodeScenes *scenes)
{
    if (!n) return SF2_ANIM_OK;
    if (bad_text(n->pivot_name) || bad_text(n->position_name)) return SF2_ANIM_ARGUMENT;
    return wants_pivot(n) && !scene_of(scenes, n->pivot_player) ? SF2_ANIM_UNSUPPORTED : SF2_ANIM_OK;
}

static Sf2AnimResult check_scenes(const Sf2MoveNodeScenes *s)
{
    return !s || !s->self || bad_scene(s->self) || bad_scene(s->enemy) || bad_scene(s->parent) ?
        SF2_ANIM_ARGUMENT : SF2_ANIM_OK;
}

static void resolve_nodes(Sf2MoveAlignNodes *n, const Sf2MoveNodeScenes *scenes, uint32_t *diagnostics)
{
    if (wants_pivot(n)) {
        const Sf2MoveNodeScene *s = scene_of(scenes, n->pivot_player);
        n->pivot = node_index(s, n->pivot_name);
        if (n->pivot == -1) ++*diagnostics;                 /* 4a494a84 */
        n->pivot_mirror = node_mirror(s, n->pivot);
    }
    /* An index taken from the enemy is resolved again every time. */
    if (n->position != -1 && n->position_player != PLAYER_ENEMY) return;
    if (n->position_object != OBJECT_NODES) return;
    const Sf2MoveNodeScene *s = scene_of(scenes, n->position_player);
    if (!s) {                                               /* 4a494a58 */
        *diagnostics += n->position_player == PLAYER_ENEMY ? 2u : 1u;
        n->position = 0;
        return;
    }
    n->position = node_index(s, n->position_name);
    n->position_mirror = node_mirror(s, n->position);
}

Sf2AnimResult sf2_move_set_resolve_nodes(const Sf2MoveSet *set, const Sf2MoveNodeScenes *scenes,
    Sf2MoveSetStats *stats)
{
    if (!set || (!set->moves.items && set->moves.count)) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = check_scenes(scenes);
    for (uint32_t i = 0u; i < set->moves.count && rc == SF2_ANIM_OK; ++i)
        rc = check_nodes(set->moves.items[i]->nodes, scenes);
    if (rc != SF2_ANIM_OK) return rc;
    uint32_t diagnostics = 0u;
    for (uint32_t i = 0u; i < set->moves.count; ++i)
        if (set->moves.items[i]->nodes) resolve_nodes(set->moves.items[i]->nodes, scenes, &diagnostics);
    if (stats) stats->diagnostics = diagnostics;
    return SF2_ANIM_OK;
}

/* --------------------------------------------------------------- reload */

/* Bucket space needed by the Moves that the selection will keep. */
static Sf2AnimResult check_reload(const Sf2MoveSet *set, const Sf2MoveRegistryMove *const *all,
    uint32_t all_count, const Sf2MoveLockContext *x, const Sf2MoveTextList *excluded,
    const Sf2MoveNodeScenes *scenes)
{
    MoveEnds ends;
    read_ends(&ends, set, 1u);
    for (uint32_t i = 0u; i < all_count; ++i) {
        Sf2MoveSetStats scratch = {0u, 0u, 0u, 0u, 0u, 0u};
        if (!pick_moves(0, &all[i], 1u, x, excluded, &scratch)) continue;
        Sf2AnimResult rc = check_nodes(all[i]->nodes, scenes);
        if (rc != SF2_ANIM_OK) return rc;
        bucket_move(0, &ends, all[i]);
    }
    return check_ends(&ends, set);
}

Sf2AnimResult sf2_move_set_reload(Sf2MoveSet *set, const Sf2MoveRegistryMove *const *all,
    uint32_t all_count, const Sf2MoveLockContext *context, const Sf2MoveTextList *excluded,
    const Sf2MoveNodeScenes *scenes, Sf2MoveSetStats *stats)
{
    uint32_t added = 0u;
    Sf2AnimResult rc = check_selection(set, 0u, all, all_count, context, excluded, &added);
    if (rc == SF2_ANIM_OK) rc = check_move_buckets(set);
    if (rc == SF2_ANIM_OK) rc = check_scenes(scenes);
    if (rc == SF2_ANIM_OK) rc = check_reload(set, all, all_count, context, excluded, scenes);
    if (rc != SF2_ANIM_OK) return rc;

    Sf2MoveSetStats st = {0u, 0u, 0u, 0u, 0u, 0u};
    set->moves.count = 0u;                                  /* 4a49ac28 */
    (void)pick_moves(set, all, all_count, context, excluded, &st);
    sf2_move_set_clear_move_buckets(set);                   /* 4a49ac50 */
    rc = sf2_move_set_build_move_buckets(set);              /* 4a49ac5c */
    if (rc == SF2_ANIM_OK) rc = sf2_move_set_resolve_nodes(set, scenes, &st); /* 4a49ac64 */
    if (rc != SF2_ANIM_OK) return rc;
    set->moves_changed = 1u;
    set->info_changed = 1u;
    set->points_unbound = 1u;
    if (stats) *stats = st;
    return SF2_ANIM_OK;
}

void sf2_move_set_publish(const Sf2MoveSet *set, Sf2MoveDispatchModel *dispatch)
{
    if (!set || !dispatch) return;
    for (uint32_t b = 0u; b < SF2_MOVE_EVENT_BUCKET_COUNT; ++b) {
        dispatch->move_buckets[b] = (Sf2MoveEventMoveBucket){set->move_buckets[b].items, set->move_buckets[b].count};
        dispatch->trigger_buckets[b] =
            (Sf2MoveEventTriggerBucket){set->trigger_buckets[b].items, set->trigger_buckets[b].count};
    }
}

/* --------------------------------------------------------- registration */

Sf2AnimResult sf2_move_manager_register(Sf2MoveManagerModels *models, Sf2MoveUpdateModel *model, uint32_t *added)
{
    if (!models || !models->manager || !models->manager->contexts || !model || !model->producer.owner ||
        !models->models || !models->owners) return SF2_ANIM_ARGUMENT;
    Sf2MoveManager *m = models->manager;
    if (m->models != models->models || m->contexts->models != models->owners ||
        m->model_count != m->contexts->model_count || m->model_count > models->capacity) return SF2_ANIM_ARGUMENT;
    if (added) *added = 0u;
    for (uint32_t i = 0u; i < m->model_count; ++i)
        if (models->models[i] == model) return SF2_ANIM_OK;             /* 4a485880 */
    if (m->model_count == models->capacity) return SF2_ANIM_RANGE;
    models->models[m->model_count] = model;
    models->owners[m->model_count] = model->producer.owner;
    ++m->model_count;
    ++m->contexts->model_count;
    if (added) *added = 1u;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_manager_observe(Sf2MoveManager *manager, const Sf2MoveUpdateModel *model,
    uint32_t channel, const Sf2MoveEventPayload *payload, uint32_t *posted)
{
    if (!manager || !model || !payload || (!manager->models && manager->model_count)) return SF2_ANIM_ARGUMENT;
    if (posted) *posted = 0u;
    uint32_t i = 0u;
    while (i < manager->model_count && manager->models[i] != model) ++i;
    if (i == manager->model_count) return SF2_ANIM_OK;
    uint32_t code;
    switch (channel) {
    case 0u: code = 11u; break;     /* 0x4a486740 */
    case 1u: code = 12u; break;     /* 0x4a4862d0, vector +0x14 */
    case 2u: code = 9u; break;      /* 0x4a486910 */
    case 3u: code = 10u; break;     /* 0x4a486658 */
    case 4u: code = 13u; break;     /* 0x4a486828 */
    case 10u: code = 2u; break;     /* 0x4a4860cc */
    case 11u: code = 3u; break;     /* 0x4a486570 */
    case 6u: return SF2_ANIM_UNSUPPORTED;   /* 0x4a4869f8, newborn model */
    default: return SF2_ANIM_OK;
    }
    Sf2AnimResult rc = sf2_move_manager_post(manager, code, payload, 0u);
    if (rc == SF2_ANIM_OK && posted) *posted = 1u;
    return rc;
}

_Static_assert(sizeof(Sf2MoveSetStats) == 24, "Sf2MoveSetStats layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveLock) == 40, "MoveLock ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveLockItem) == 24, "MoveLockItem ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveLockContext) == 28, "MoveLockContext ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveAlignNodes) == 48, "MoveAlignNodes ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveNodeScene) == 16, "MoveNodeScene ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveNodeScenes) == 12, "MoveNodeScenes ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveRegistryMove) == 20, "MoveRegistryMove ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveRegistryTrigger) == 12, "MoveRegistryTrigger ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveSet) == 352, "MoveSet ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveManagerModels) == 16, "MoveManagerModels ARM32");
