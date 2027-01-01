#include "sf2/fight_child.h"
#include "sf2/fight_hit.h"

#include <stddef.h>
#include <string.h>

/* SF2 1.9.38 children of a fighter: 0x4a49a410, 0x4a40dec0, 0x4a4869f8 and
 * their end 0x4a40d458, 0x4a40b43c, 0x4a40b2c4. Freestanding, no allocation. */

#define FIGHTERS SF2_FIGHT_SESSION_FIGHTERS
/* Of the child, of its enemy and those that have ended. Its enemy is a whole fighter: a boss with his ability against enchantments of the forge
 * carries more than eight (the third form of the Hermit), and a throw then found no room for them and stopped the fight. */
#define MODS 64u
#define BIRTH 14u
#define BUCKETS SF2_MOVE_SET_BUCKETS
#define EVENTS SF2_MOVE_EVENT_BUCKET_COUNT

/* Buffers of one slot, all inside the block. */
typedef struct {
    Sf2SceneNode *nodes;
    Sf2SceneEdge *edges;
    Sf2ModelCapsule *capsules;
    Sf2ModelTriangle *triangles;
    Sf2ScenePair *pairs;
    Sf2MoveText *names;
    Sf2FightModelStorage storage;
    const Sf2MoveRegistryMove **moves;
    const Sf2MoveRegistryTrigger **triggers;
    Sf2MoveProducerMove *move_buckets[BUCKETS];
    const Sf2MoveActionTrigger **trigger_buckets[EVENTS];
    Sf2MoveContextModStorage mods;
} Room;

struct Sf2FightChild {
    Sf2FightFighter body;
    Sf2InputObject input;
    Sf2PerkRatingModel info;                    /* no attributes: 0x4a701b1c, the total of this class, does nothing */
    Sf2FightHitModel hurt;
    Sf2AnimActorView parent, enemy;
    Room room;
    uint32_t spec, fighter, serial;
    uint8_t alive, started, doomed, outside;    /* outside: 1 + the node of the parent behind its own nodes, 0 without one */
};

/* What every child of one spec shares. */
typedef struct {
    Sf2ModelScene asset;
    const Sf2ModelSpriteAdapter *sprites;
    Sf2MoveText item;
    const Sf2MoveLockContext *loadout;
    const Sf2MoveRegistryMove **moves;          /* what the loadout opens, chosen once */
    const Sf2MoveRegistryTrigger **triggers;
    uint32_t move_count, trigger_count;
    uint32_t fighter, first, slots;             /* its first slot, how many */
    uint32_t mine;
    uint32_t working, curves, list_capacity;    /* points of the longest Move; curves without slow motion */
} Kind;

struct Sf2FightChildren {
    Sf2FightSession *session;
    Kind *kinds;
    Sf2FightChild *slots;
    uint32_t kind_count, slot_count, capacity;  /* capacity: fighters and slots */
    Sf2FightModel **live;                       /* Fight +0x234 */
    Sf2FightModel **newborn;                    /* +0x240 */
    uint32_t newborn_count, serial;
    const Sf2MoveContextModel **of[FIGHTERS];   /* +0x274 */
    Sf2MoveUpdateResult *results;
    Sf2MoveUpdateNotify notify;                 /* of the application */
    void *notify_context;
};

/* base NULL only measures. */
typedef struct {
    uint8_t *base;
    size_t used;
} Arena;

static void *take(Arena *a, size_t count, size_t size)
{
    const size_t at = (a->used + 7u) & ~(size_t)7u;
    a->used = at + (count ? count : 1u) * size;
    return a->base ? a->base + at : NULL;
}

#define TAKE(count, type) take(a, (count), sizeof(type))

static int same_text(Sf2MoveText a, Sf2MoveText b)
{
    return a.length == b.length && (!a.length || !memcmp(a.data, b.data, a.length));
}

static uint32_t larger(uint32_t a, uint32_t b) { return a > b ? a : b; }

/* body.model is in a slot exactly when the model has a parent. */
static Sf2FightChild *child_of(const Sf2FightModel *m)
{
    return (Sf2FightChild *)((uintptr_t)m - offsetof(Sf2FightFighter, model) - offsetof(Sf2FightChild, body));
}

uint32_t sf2_fight_is_child(const Sf2FightModel *m) { return m->move.model.producer.parent != NULL; }

uint32_t sf2_fight_root(const Sf2Fight *fight, const Sf2FightModel *m)
{
    const Sf2MoveProducerModel *root = &m->move.model.producer;
    while (root->parent) root = root->parent;
    return &fight->models[0]->move.model.producer == root ? 0u : 1u;
}

_Static_assert(sizeof(void *) != 4 || sizeof(struct Sf2FightChild) == 8284, "FightChild ARM32");

Sf2FightHitModel *sf2_fight_child_hurt(Sf2FightModel *m) { return &child_of(m)->hurt; }

Sf2FightHitModel *sf2_fight_hit_model_of(const Sf2Fight *fight, const Sf2FightHits *hits, uint32_t i)
{
    return i < FIGHTERS ? &hits->models[i] : &child_of(fight->models[i])->hurt;
}

/* ------------------------------------------------------------ the block */

/* The items of a missile open some thirty Moves, most of them of other weapons
 * and of the shop, with long animations. They all stay in its set, but the
 * buffers are made for those that can begin: a Move asks in vain for a
 * CurrentAnimation that neither the child nor a fighter of this pack can play.
 * Should one of the others be chosen all the same, its start is refused
 * (SF2_ANIM_RANGE of sf2_model_animation_play). */
typedef struct {
    const Sf2FightPack *pack;
    const Sf2FightSession *session;
    const uint8_t *can;                         /* one byte per Move of the pack: the child can play it */
} Plays;

static uint32_t named(const Sf2MoveTextList *names, Sf2MoveText name)
{
    for (uint32_t n = 0u; n < names->count; ++n)
        if (same_text(names->items[n], name)) return 1u;
    return 0u;
}

static uint32_t opens(const Sf2MoveRegistryMove *move, const Sf2MoveLockContext *loadout)
{
    uint32_t open = 0u;
    return loadout && sf2_move_locks_eval(move->locks, move->lock_count, loadout, &open, NULL) == SF2_ANIM_OK && open;
}

static uint32_t can_play(const Plays *p, uint32_t me, Sf2MoveText name)
{
    for (uint32_t i = 0u; i < p->pack->move_count; ++i) {
        if (!named(&p->pack->moves[i].names, name)) continue;
        if (me) {
            if (p->can[i]) return 1u;
            continue;
        }
        for (uint32_t f = 0u; f < FIGHTERS; ++f) {
            const Sf2MoveSetMoves *set = &p->session->fighters[f].set.moves;
            for (uint32_t k = 0u; k < set->count; ++k)
                if (set->items[k] == p->pack->registry[i]) return 1u;
            if (p->session->armed && opens(p->pack->registry[i], p->session->weapons.fighters[f].bare)) return 1u;
        }
    }
    return 0u;
}

static uint32_t can_hold(const Plays *p, const Sf2MoveCondition *c)
{
    if (c->negate || (c->kind == SF2_MOVE_CONDITION_CURRENT_ANIMATION && !c->name.length)) return 1u;
    if (c->kind == SF2_MOVE_CONDITION_CURRENT_ANIMATION && c->player >= 1u && c->player <= 3u) return can_play(p, c->player == 1u, c->name);
    if (c->kind != SF2_MOVE_CONDITION_OPERATOR) return 1u;
    uint32_t some = 0u, all = 1u;
    for (uint32_t i = 0u; i < c->child_count; ++i) {
        const uint32_t one = can_hold(p, c->children[i]);
        some |= one;
        all &= one;
    }
    return c->type == 1u ? some : all;                          /* Or */
}

static uint32_t can_begin(const Plays *p, const Sf2MoveProducerMove *m)
{
    uint32_t called = 0u;
    for (uint32_t e = 0u; e < m->event_count && !called; ++e) {
        const Sf2MoveEventSpec *spec = &m->events[e].spec;
        called = (spec->type != 9u && spec->type != 10u) || spec->player != 1u || spec->negate || !spec->name.length || can_play(p, 1u, spec->name);
    }
    for (uint32_t i = 0u; i < m->condition_count && called; ++i) called = can_hold(p, m->conditions[i]);
    return called;
}

/* Moves (or their numbers) that the loadout opens. moves NULL only counts. */
static Sf2AnimResult choose(const Sf2FightSession *session, const Sf2MoveLockContext *loadout, Kind *k,
                            const Sf2MoveRegistryMove **moves, const Sf2MoveRegistryTrigger **triggers)
{
    const Sf2FightPack *pack = session->pack;
    uint8_t can[SF2_FIGHT_CHILD_MOVES];
    uint32_t open, changed = 1u;
    if (pack->move_count > SF2_FIGHT_CHILD_MOVES) return SF2_ANIM_RANGE;
    for (uint32_t i = 0u; i < pack->move_count; ++i) can[i] = (uint8_t)opens(pack->registry[i], loadout);
    const Plays plays = {pack, session, can};
    while (changed) {
        changed = 0u;
        for (uint32_t i = 0u; i < pack->move_count; ++i)
            if (can[i] && !can_begin(&plays, pack->registry[i]->move)) {
                can[i] = 0u;
                changed = 1u;
            }
    }
    k->move_count = k->trigger_count = 0u;
    k->working = k->curves = k->list_capacity = 1u;
    for (uint32_t i = 0u; i < pack->move_count; ++i) {
        Sf2AnimResult rc = sf2_move_locks_eval(pack->registry[i]->locks, pack->registry[i]->lock_count, loadout, &open, NULL);
        if (rc != SF2_ANIM_OK) return rc;
        if (!open) continue;
        if (moves) moves[k->move_count] = pack->registry[i];
        ++k->move_count;
        if (!can[i]) continue;
        const Sf2FightMove *m = &pack->moves[i];
        const Sf2ModelAnimationMove *play = m->update->select.play->fields;
        const uint32_t nodes = larger(k->asset.node_count, play->node_count);
        k->working = larger(k->working, (play->end_frame - play->first_frame + 3u) * nodes);
        k->curves = larger(k->curves, ((uint32_t)play->mid_frames + 1u) * nodes);
        k->list_capacity = larger(k->list_capacity, larger(m->pose->interval_count, m->pose->action_count));
        for (uint32_t n = 0u; m->pose->attacks && n < m->pose->attacks->attack_count; ++n) {
            Sf2Attack attack;
            rc = sf2_attack_at(m->pose->attacks, n, &attack);
            if (rc != SF2_ANIM_OK) return rc;
            k->list_capacity = larger(k->list_capacity, attack.parts.count);
        }
    }
    for (uint32_t i = 0u; i < pack->trigger_count; ++i) {
        Sf2AnimResult rc = sf2_move_locks_eval(pack->triggers[i]->locks, pack->triggers[i]->lock_count, loadout, &open, NULL);
        if (rc != SF2_ANIM_OK) return rc;
        if (!open) continue;
        if (triggers) triggers[k->trigger_count] = pack->triggers[i];
        ++k->trigger_count;
    }
    return k->move_count ? SF2_ANIM_OK : SF2_ANIM_UNSUPPORTED;
}

static uint32_t base_count(uint32_t count, uint32_t bucket) { return bucket ? count : 2u * count; }

static void furnish(Arena *a, Room *r, const Kind *k, uint32_t slow)
{
    const Sf2ModelScene *s = &k->asset;
    r->nodes = TAKE(s->node_count + 1u, Sf2SceneNode);          /* one more: sf2_fight_child_link */
    r->edges = TAKE(s->edge_count, Sf2SceneEdge);
    r->capsules = TAKE(s->capsule_count, Sf2ModelCapsule);
    r->triangles = TAKE(s->triangle_count, Sf2ModelTriangle);
    r->pairs = TAKE(s->node_count, Sf2ScenePair);
    r->names = TAKE(s->node_count, Sf2MoveText);
    Sf2FightModelStorage *m = &r->storage;
    m->working_capacity = k->working;
    m->working = TAKE(m->working_capacity, Sf2Vec3);
    m->curve_capacity = (size_t)k->curves * slow;
    m->curves = TAKE(m->curve_capacity, Sf2Vec3);
    m->active = TAKE(k->list_capacity, uint32_t);
    m->ending = TAKE(k->list_capacity, uint32_t);
    m->edges = TAKE(k->list_capacity, uint32_t);
    m->actions = TAKE(k->list_capacity, uint32_t);
    m->live = TAKE(k->list_capacity, Sf2MoveLiveInterval);
    m->list_capacity = k->list_capacity;
    r->moves = TAKE(k->move_count, const Sf2MoveRegistryMove *);
    r->triggers = TAKE(k->trigger_count, const Sf2MoveRegistryTrigger *);
    for (uint32_t b = 0u; b < BUCKETS; ++b) r->move_buckets[b] = TAKE(base_count(k->move_count, b), Sf2MoveProducerMove);
    for (uint32_t b = 0u; b < EVENTS; ++b) r->trigger_buckets[b] = TAKE(base_count(k->trigger_count, b), const Sf2MoveActionTrigger *);
    r->mods.active = TAKE(MODS, Sf2PerkModDescription);
    r->mods.retired = TAKE(MODS, Sf2PerkModDescription);
    r->mods.mods = TAKE(MODS, Sf2MoveMod);
    r->mods.active_capacity = r->mods.retired_capacity = r->mods.mod_capacity = MODS;
}

/* Is this what CreatePlayer asks for? Its item is the slot of the parent (CopyParentType), or a name: MagicFireAuraPlayer alone names its own magic. */
static uint32_t carries(Sf2MoveText item, const Sf2MoveLockContext *worn, Sf2MoveText asked)
{
    const Sf2MoveText weapon = {"Weapon", 6u};
    if (same_text(item, asked)) return 1u;
    for (uint32_t i = 0u; worn && i < worn->item_count; ++i)
        if (same_text(worn->items[i].type, weapon) && same_text(worn->items[i].name, asked)) return 1u;
    return 0u;
}

/* The most children for this item that one Move of the fighter makes. */
static uint32_t at_once(const Sf2FightSession *s, const Sf2FightChildSpec *spec)
{
    const Sf2FightPack *pack = s->pack;
    const Sf2MoveSetMoves *mine = &s->fighters[spec->fighter].set.moves;
    uint32_t most = 1u;
    for (uint32_t i = 0u; i < pack->move_count; ++i) {
        const Sf2MoveUpdateMove *move = pack->moves[i].update;
        uint32_t made = 0u, has = 0u;
        for (uint32_t k = 0u; k < move->action_count; ++k) {
            const Sf2MoveSoundAction *a = (const Sf2MoveSoundAction *)(const void *)move->actions[k];
            made += a->action.method == SF2_MOVE_ACTION_CREATE_PLAYER && a->name_count == 2u &&
                carries(spec->item, pack->loadout ? &pack->loadout[spec->loadout] : NULL, a->names[1]);
        }
        for (uint32_t k = 0u; made > most && k < mine->count && !has; ++k) has = mine->items[k] == pack->registry[i];
        if (has) most = made;
    }
    return most;
}

/* A mine lies where it was put until somebody steps on it, so the throws of a round can lie side by side. */
static uint32_t is_mine(const Sf2FightSession *s, const Sf2FightChildSpec *spec)
{
    const Sf2FightPack *pack = s->pack;
    const Sf2MoveLockContext *worn = pack->loadout ? &pack->loadout[spec->loadout] : NULL;
    const Sf2MoveText weapon = {"Weapon", 6u}, mine = {"Mine", 4u};
    for (uint32_t i = 0u; worn && i < worn->item_count; ++i)
        if (same_text(worn->items[i].type, weapon) && same_text(worn->items[i].sub_type, mine)) return 1u;
    return 0u;
}

static uint32_t slots_for(const Sf2FightSession *s, const Sf2FightChildSpec *spec)
{
    return is_mine(s, spec) ? SF2_FIGHT_MINES : at_once(s, spec) * SF2_FIGHT_CHILD_SLOTS;
}

static Sf2AnimResult check(const Sf2FightSession *s, const Sf2FightChildSpec *specs, uint32_t count)
{
    if (!s || !s->pack || !specs) return SF2_ANIM_ARGUMENT;
    if (s->failed) return (Sf2AnimResult)s->failed;
    if (!s->staged || !s->struck || !s->linked || s->frames || s->fight.children) return SF2_ANIM_ARGUMENT;
    if (count > SF2_FIGHT_CHILDREN / SF2_FIGHT_CHILD_SLOTS) return SF2_ANIM_RANGE;
    uint32_t slots = 0u;
    for (uint32_t i = 0u; i < count; ++i) {
        if (!specs[i].model || !specs[i].item.length || specs[i].fighter >= FIGHTERS ||
            specs[i].loadout >= (s->pack->loadout_count ? s->pack->loadout_count : 1u)) return SF2_ANIM_ARGUMENT;
        slots += slots_for(s, &specs[i]);
    }
    return slots > SF2_FIGHT_CHILDREN ? SF2_ANIM_RANGE : SF2_ANIM_OK;
}

/* Two arrangements on one arena: the first measures, or fills what the second needs. */
static Sf2AnimResult arrange(const Sf2FightSession *s, const Sf2FightChildSpec *specs, uint32_t count, Arena *a, Sf2FightChildren **out)
{
    const Sf2FightPack *pack = s->pack;
    uint32_t slots = 0u, first = 0u;
    for (uint32_t i = 0u; i < count; ++i) slots += slots_for(s, &specs[i]);
    const uint32_t capacity = FIGHTERS + slots;
    Sf2FightChildren *c = TAKE(1u, Sf2FightChildren);
    Kind *kinds = TAKE(count, Kind);
    Sf2FightChild *children = TAKE(slots, Sf2FightChild);
    uint32_t most = 1u;
    for (uint32_t i = 0u; i < count; ++i) {
        Kind one, *k = kinds ? &kinds[i] : &one;
        memset(k, 0, sizeof(*k));
        if (sf2_model_scene_open(&k->asset, specs[i].model, specs[i].model_size) != SF2_SCENE_OK) return SF2_ANIM_FORMAT;
        k->sprites = specs[i].sprites;
        k->item = specs[i].item;
        k->loadout = &pack->loadout[specs[i].loadout];
        k->fighter = specs[i].fighter;
        k->first = first;
        k->slots = slots_for(s, &specs[i]);
        k->mine = is_mine(s, &specs[i]);
        first += k->slots;
        Sf2AnimResult rc = choose(s, k->loadout, k, NULL, NULL);
        if (rc != SF2_ANIM_OK) return rc;
        k->moves = TAKE(k->move_count, const Sf2MoveRegistryMove *);
        k->triggers = TAKE(k->trigger_count, const Sf2MoveRegistryTrigger *);
        if (kinds) (void)choose(s, k->loadout, k, k->moves, k->triggers);
        most = larger(most, k->move_count);
        Room unused;
        for (uint32_t n = 0u; n < k->slots; ++n)
            furnish(a, children ? &children[k->first + n].room : &unused, k, s->rules.slow_factor ? s->rules.slow_factor : 1u);
    }
    Sf2FightModel **live = TAKE(capacity, Sf2FightModel *), **newborn = TAKE(slots, Sf2FightModel *);
    const Sf2MoveContextModel **of[FIGHTERS];
    for (uint32_t i = 0u; i < FIGHTERS; ++i) of[i] = TAKE(slots, const Sf2MoveContextModel *);
    Sf2MoveUpdateResult *results = TAKE(capacity, Sf2MoveUpdateResult);
    Sf2MoveUpdateModel **models = TAKE(capacity, Sf2MoveUpdateModel *);
    Sf2MoveContextOwnedModel **owners = TAKE(capacity, Sf2MoveContextOwnedModel *);
    Sf2MoveContextFightPrepared **prepared = TAKE(capacity, Sf2MoveContextFightPrepared *);
    Sf2MoveCandidateBuffer *buffers = TAKE(capacity, Sf2MoveCandidateBuffer);
    Sf2MoveDispatchModel **dispatch = TAKE(capacity, Sf2MoveDispatchModel *);
    const Sf2MoveConditionContext **views = TAKE(capacity, const Sf2MoveConditionContext *);
    Sf2MoveCandidate *candidates = TAKE((size_t)slots * most, Sf2MoveCandidate);
    if (!c) return SF2_ANIM_OK;

    Sf2FightSession *mine = (Sf2FightSession *)(uintptr_t)s;
    *c = (Sf2FightChildren){.session = mine, .kinds = kinds, .slots = children, .kind_count = count, .slot_count = slots,
        .capacity = capacity, .live = live, .newborn = newborn, .of = {of[0], of[1]}, .results = results};
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        live[i] = s->live[i];
        models[i] = s->models[i];
        owners[i] = s->owners[i];
        buffers[i] = s->candidates[i];
    }
    for (uint32_t i = 0u; i < slots; ++i) buffers[FIGHTERS + i] = (Sf2MoveCandidateBuffer){candidates + (size_t)i * most, 0u, most};
    Sf2MoveManager *m = &mine->manager;
    mine->growing.models = models;
    mine->growing.owners = owners;
    mine->growing.capacity = capacity;
    m->models = models;
    mine->contexts.models = owners;
    mine->contexts.contexts = prepared;
    mine->contexts.context_count = 0u;
    mine->contexts.context_capacity = capacity;
    m->candidates = (Sf2MoveCandidateTable){buffers, 0u, capacity};
    m->scratch.dispatch = dispatch;
    m->scratch.contexts = views;
    m->scratch.model_capacity = capacity;
    mine->fight.models = live;
    *out = c;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_children_size(const Sf2FightSession *s, const Sf2FightChildSpec *specs, uint32_t count, size_t *size)
{
    if (!size) return SF2_ANIM_ARGUMENT;
    *size = 0u;
    if (!count) return SF2_ANIM_OK;
    Sf2AnimResult rc = check(s, specs, count);
    Arena a = {NULL, 0u};
    if (rc == SF2_ANIM_OK) rc = arrange(s, specs, count, &a, NULL);
    if (rc == SF2_ANIM_OK) *size = a.used;
    return rc;
}

/* The Fight listener of channel 5, 0x4a40d458, in front of the application. */
static void hear(void *context, Sf2MoveUpdateModel *model, uint32_t channel, Sf2MoveUpdateAction *action, Sf2MoveUpdateModel *target)
{
    Sf2FightChildren *c = context;
    if (channel == 5u && target && target->producer.parent) {
        Sf2FightChild *child = child_of((const Sf2FightModel *)(const void *)target);
        Sf2FightRound *r = &c->session->round;
        if (!r->slow_left[child->fighter]) sf2_fight_round_slow(r, 0u);         /* 0x4a496830 */
        child->doomed = 1u;
    }
    if (c->notify) c->notify(c->notify_context, model, channel, action, target);
}

Sf2AnimResult sf2_fight_session_give_children(Sf2FightSession *s, const Sf2FightChildSpec *specs, uint32_t count, void *memory, size_t size)
{
    if (!count) return s ? SF2_ANIM_OK : SF2_ANIM_ARGUMENT;
    size_t need;
    Sf2AnimResult rc = sf2_fight_children_size(s, specs, count, &need);
    if (rc != SF2_ANIM_OK) return rc;
    if (!memory || (uintptr_t)memory % 8u) return SF2_ANIM_ARGUMENT;
    if (size < need) return SF2_ANIM_RANGE;
    memset(memory, 0, need);
    Arena a = {memory, 0u};
    Sf2FightChildren *c = NULL;
    rc = arrange(s, specs, count, &a, &c);
    if (rc != SF2_ANIM_OK || a.used > need) return rc != SF2_ANIM_OK ? rc : SF2_ANIM_RANGE;
    c->notify = s->manager.notify;
    c->notify_context = s->manager.notify_context;
    s->manager.notify = hear;
    s->manager.notify_context = c;
    s->fight.children = c;
    return SF2_ANIM_OK;
}

/* ------------------------------------------------------------ birth */

static void hang(Sf2FightChild *child, const Sf2SceneNode *of_parent)
{
    Sf2SceneNode *copy = &child->room.nodes[child->body.runtime.node_count];
    *copy = of_parent[child->outside - 1u];
    copy->flags[7] = 0u;                                        /* the solver of the child does not move it */
}

void sf2_fight_child_link(Sf2FightModel *m)
{
    Sf2FightChild *child = child_of(m);
    if (child->outside) hang(child, child->parent.nodes);
}

/* 0x4a49c47c: an end that is not among the nodes of the child is looked for in the scene of its parent. */
static Sf2AnimResult bind_outside(Sf2FightChild *child, const Sf2FightFighter *father)
{
    Sf2ModelRuntime *r = &child->body.runtime;
    const char *strings = (const char *)r->asset->data + r->asset->strings_offset;
    for (uint32_t i = 0u; i < r->edge_count; ++i) {
        uint32_t *const ends[2] = {&r->edges[i].end1, &r->edges[i].end2};
        for (uint32_t k = 0u; k < 2u; ++k) {
            const uint32_t end = *ends[k];
            if (!(end & SF2_SCENE_OUTSIDE)) continue;
            const Sf2MoveText name = {strings + (end & 0xffffffu), end >> 24 & 0x7fu};
            uint32_t n = 0u;
            while (n < father->names.node_count && !same_text(father->names.names[n], name)) ++n;
            if (n >= father->names.node_count || n >= UINT8_MAX || (child->outside && child->outside != n + 1u)) return SF2_ANIM_UNSUPPORTED;
            child->outside = (uint8_t)(n + 1u);
            *ends[k] = r->node_count;
        }
    }
    if (child->outside) hang(child, father->runtime.nodes);
    return SF2_ANIM_OK;
}

static Sf2AnimResult dress(Sf2FightChildren *c, Sf2FightChild *child, const Kind *k, Sf2FightModel *parent, Sf2MoveText name)
{
    Sf2FightSession *s = c->session;
    Sf2FightFighter *f = &child->body, *father = &s->fighters[k->fighter], *enemy = &s->fighters[k->fighter ^ 1u];
    const Room *r = &child->room;
    const Sf2ModelScene *a = &f->asset;
    f->asset = k->asset;
    f->sprites = k->sprites;
    if (sf2_model_scene_build(a, &f->runtime, r->nodes, a->node_count, r->edges, a->edge_count, r->capsules, a->capsule_count,
            r->triangles, a->triangle_count, r->pairs, a->node_count, k->sprites) != SF2_SCENE_OK) return SF2_ANIM_FORMAT;
    Sf2AnimResult rc = bind_outside(child, father);
    if (rc != SF2_ANIM_OK) return rc;
    rc = sf2_move_point_scene_view(&f->points, &f->names, &f->runtime, r->names, a->node_count);
    if (rc != SF2_ANIM_OK) return rc;

    Sf2MoveContextModel *x = &f->owned.model;
    x->class_kind = SF2_MOVE_CONTEXT_WEAPON;
    x->health_key = father->owned.model.health_key;
    x->health_key_initialized = 1u;
    x->round_stage = father->owned.model.round_stage;           /* 4a49b6fc */
    x->player_one = father->owned.model.player_one;
    x->keys_check = 1u;
    x->model_storage = &f->model;
    x->variables = &f->owned;
    x->parent = &father->owned.model;
    x->enemy = &enemy->owned.model;
    f->owned.context.prepared.condition.model_name = name;
    f->owned.context.prepared.condition.direction = -1;
    f->owned.storage = r->mods;
    f->owned.actor = FIGHTERS + (uint32_t)(child - c->slots);   /* 0x4a6fc1fc: without Perks, nobody gives it a Mod */

    Sf2MoveSet *set = &f->set;                                  /* 0x4a498c58, 0x4a4991c8 */
    set->moves = (Sf2MoveSetMoves){r->moves, 0u, k->move_count};
    set->triggers = (Sf2MoveSetTriggers){r->triggers, 0u, k->trigger_count};
    for (uint32_t b = 0u; b < BUCKETS; ++b) set->move_buckets[b] = (Sf2MoveSetMoveBucket){r->move_buckets[b], 0u, base_count(k->move_count, b)};
    for (uint32_t b = 0u; b < EVENTS; ++b)
        set->trigger_buckets[b] = (Sf2MoveSetTriggerBucket){r->trigger_buckets[b], 0u, base_count(k->trigger_count, b)};
    const Sf2MoveTextList nothing = {NULL, 0u};
    const Sf2MoveNodeScenes scenes = {&f->names, &enemy->names, &father->names};
    rc = sf2_move_set_reload(set, k->moves, k->move_count, k->loadout, &nothing, &scenes, NULL);
    if (rc == SF2_ANIM_OK) rc = sf2_move_set_select_triggers(set, k->triggers, k->trigger_count, k->loadout, NULL);
    if (rc == SF2_ANIM_OK) rc = sf2_move_set_build_trigger_buckets(set);
    if (rc != SF2_ANIM_OK) return rc;
    f->point_model = (Sf2MovePointModel){set, &f->points, x->player_one, 1u, {0u, 0u}};

    Sf2MoveUpdateModel *u = &f->model.move.model;
    u->producer.owner = &f->owned;
    u->producer.parent = &father->model.move.model.producer;
    u->producer.spare = SF2_MOVE_SPARE_NO;
    u->dispatch.model = &u->producer;
    sf2_move_set_publish(set, &u->dispatch);
    u->event_other = &enemy->model.move.model.producer;         /* 0x4a49a1c4 */
    u->word_224 = 0u;
    f->model.move.voice = (Sf2MoveText){"", 0u};
    Sf2ModelPhysics physics = father->model.physics;
    physics.left_wall = physics.right_wall = 0.0f;
    physics.ragdoll_active = 0u;
    physics.physics_frames = 0u;
    physics.time_scale = 1u;
    sf2_input_object_init(&child->input);
    child->input.pending_key = -1;
    rc = sf2_fight_model_init(&f->model, &r->storage, &f->runtime, &f->points, &child->input.controller, &physics, 1u);
    if (rc != SF2_ANIM_OK) return rc;
    x->sign = (int32_t)(int8_t)(uint8_t)(uint32_t)f->model.animation.loop.wall.facing;
    f->model.state.gates.controls_accept = 0u;                  /* 4a498a34: attributes +0x8f */
    /* 4a49b5a4: its place is -100, but only a scene with NPivot is moved. */
    if (sf2_model_scene_shift(&f->runtime, (Sf2Vec3){-100.0f, -100.0f, -100.0f}, SF2_MODEL_NODE_NONE) != SF2_SCENE_OK ||
        sf2_model_scene_solve(&f->runtime, &f->model.physics) != SF2_SCENE_OK || sf2_model_scene_update_com(&f->runtime) != SF2_SCENE_OK ||
        sf2_model_scene_update_macros(&f->runtime) != SF2_SCENE_OK || sf2_model_scene_sync_previous(&f->runtime) != SF2_SCENE_OK)
        return SF2_ANIM_ARGUMENT;

    child->info = (Sf2PerkRatingModel){.is_player = s->hit_data.fighters[k->fighter].is_player};
    rc = sf2_fight_hit_model_init(&child->hurt, &f->model, &child->info, 0.0f, 0u);
    if (rc != SF2_ANIM_OK) return rc;
    const Sf2FightHitModel *his = &s->hurt[k->fighter];
    child->hurt.invulnerable = his->invulnerable;               /* 0x4a496848, +0x764, 0x4a49789c */
    child->hurt.rating_scale = his->rating_scale;
    child->hurt.unhurt = 0u;                                    /* +0x10a: only a round sets it */
    memcpy(child->hurt.impulse_scale, his->impulse_scale, sizeof(child->hurt.impulse_scale));

    /* 0x4a40a448: the edges of the arena, no margins. */
    Sf2FightRing ring = {0.0f, 0.0f, 0, 0};
    memcpy(&ring.left, &parent->state.prelude.limit_min_bits, 4u);
    memcpy(&ring.right, &parent->state.prelude.limit_max_bits, 4u);
    sf2_fight_model_set_ring(&f->model, &ring);
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_child_create(Sf2FightChildren *c, Sf2FightModel *parent, const Sf2MoveUpdateAction *action)
{
    if (!c || !parent || !action) return SF2_ANIM_ARGUMENT;
    Sf2FightSession *s = c->session;
    const Sf2MoveSoundAction *a = (const Sf2MoveSoundAction *)(const void *)action;
    if (sf2_fight_is_child(parent) || a->name_count != 2u) return SF2_ANIM_UNSUPPORTED;
    const uint32_t i = sf2_fight_root(&s->fight, parent);
    uint32_t n = 0u;
    while (n < c->kind_count && (c->kinds[n].fighter != i || !carries(c->kinds[n].item, c->kinds[n].loadout, a->names[1]))) ++n;
    if (n == c->kind_count) return SF2_ANIM_UNSUPPORTED;
    const Kind *k = &c->kinds[n];
    Sf2FightChild *child = NULL;
    for (uint32_t at = k->first; at < k->first + k->slots && !child; ++at)
        if (!c->slots[at].alive) child = &c->slots[at];
    if (!child) return SF2_ANIM_RANGE;
    const Room room = child->room;
    memset(child, 0, sizeof(*child));
    child->room = room;
    child->spec = n;
    child->fighter = i;
    child->serial = ++c->serial;
    Sf2AnimResult rc = dress(c, child, k, parent, a->names[0]);
    if (rc != SF2_ANIM_OK) return rc;
    child->alive = 1u;
    if (k->mine) {                                              /* the last place is taken: the oldest mine goes with this frame, so that the next one has room */
        Sf2FightChild *oldest = child;
        uint32_t lying = 0u;
        for (uint32_t at = k->first; at < k->first + k->slots; ++at) {
            if (!c->slots[at].alive || c->slots[at].doomed) continue;
            ++lying;
            if (c->slots[at].serial < oldest->serial) oldest = &c->slots[at];
        }
        if (lying == k->slots) oldest->doomed = 1u;
    }

    Sf2MoveContextModel *father = &s->fighters[i].owned.model;  /* 4a49a4f8 */
    c->of[i][father->child_count++] = &child->body.owned.model;
    father->children = c->of[i];
    parent->move.model.producer.last_child = &child->body.model.move.model.producer;
    c->newborn[c->newborn_count++] = &child->body.model;        /* 0x4a40dec0 */

    uint32_t added = 0u;                                        /* 0x4a4869f8 */
    rc = sf2_move_manager_register(&s->growing, &child->body.model.move.model, &added);
    if (rc != SF2_ANIM_OK) return rc;
    const Sf2MovePointModel *bound[FIGHTERS + SF2_FIGHT_CHILDREN];      /* 0x4a49505c over +0x24; the points of a pack have room */
    for (uint32_t k = 0u; k < s->manager.model_count; ++k)
        bound[k] = &((const Sf2FightFighter *)((uintptr_t)s->growing.models[k] - offsetof(Sf2FightFighter, model)))->point_model;
    rc = sf2_move_points_bind_models(&child->body.point_model, bound, s->manager.model_count, NULL);
    /* The Shogun has seven kinds of children, a point of his pack has room for six links: those of the dead make place. */
    if (rc == SF2_ANIM_RANGE && (rc = sf2_move_points_forget(&child->body.point_model, bound, s->manager.model_count)) == SF2_ANIM_OK)
        rc = sf2_move_points_bind_models(&child->body.point_model, bound, s->manager.model_count, NULL);
    if (rc != SF2_ANIM_OK) return rc;
    Sf2MoveEventPayload payload = {0};
    payload.first = &child->body.model.move.model;
    return sf2_move_manager_post(&s->manager, BIRTH, &payload, 0u);
}

Sf2FightModel *sf2_fight_child_newborn(Sf2FightChildren *c, uint32_t n) { return n < c->newborn_count ? c->newborn[n] : NULL; }

void sf2_fight_children_join(Sf2FightChildren *c)
{
    for (uint32_t i = 0u; i < c->newborn_count; ++i) c->live[c->session->fight.model_count++] = c->newborn[i];
    c->newborn_count = 0u;
}

void sf2_fight_child_views(Sf2FightModel *m, Sf2AnimActorView **parent, Sf2AnimActorView **enemy)
{
    Sf2FightChild *child = child_of(m);
    *parent = &child->parent;
    *enemy = &child->enemy;
}

uint32_t sf2_fight_child_starts(Sf2FightModel *m)
{
    Sf2FightChild *child = child_of(m);
    const uint32_t first = !child->started;
    child->started = 1u;
    return first;
}

/* ------------------------------------------------------------ end */

/* The events of one model in one list of the MoveManager, 0x4a4848d0. The
 * original frees the record of the event that has moved into the gap, not of
 * the one it took out; only the last of the list frees its own. */
static void forget_events(Sf2MoveManager *m, const Sf2MoveProducerEvent **list, uint32_t *count, const Sf2MoveProducerModel *gone)
{
    for (uint32_t i = 0u; i < *count;) {
        if (list[i]->source != gone) {
            ++i;
            continue;
        }
        for (uint32_t k = i + 1u; k < *count; ++k) list[k - 1u] = list[k];      /* the last place keeps its pointer */
        --*count;
        for (uint32_t p = 0u; p < m->pool_count; ++p)
            if (&m->pool[p].event == list[i]) m->pool[p].used = 0u;
    }
}

static void bury(Sf2FightChildren *c, Sf2FightChild *child)
{
    Sf2FightSession *s = c->session;
    Sf2FightFighter *f = &child->body, *father = &s->fighters[child->fighter];
    const Sf2MoveProducerModel *me = &f->model.move.model.producer;
    Sf2MoveContextModel *his = &father->owned.model;
    uint32_t kept = 0u;                                         /* 0x4a495f88 */
    for (uint32_t i = 0u; i < his->child_count; ++i)
        if (c->of[child->fighter][i] != &f->owned.model) c->of[child->fighter][kept++] = c->of[child->fighter][i];
    his->child_count = kept;
    Sf2MoveProducerModel *last = NULL;
    for (uint32_t i = 0u; kept && i < c->slot_count; ++i)
        if (&c->slots[i].body.owned.model == c->of[child->fighter][kept - 1u]) last = &c->slots[i].body.model.move.model.producer;
    father->model.move.model.producer.last_child = last;

    kept = FIGHTERS;                                            /* 4a40b4c8 */
    for (uint32_t i = FIGHTERS; i < s->fight.model_count; ++i)
        if (c->live[i] != &f->model) c->live[kept++] = c->live[i];
    s->fight.model_count = kept;
    kept = 0u;
    for (uint32_t i = 0u; i < c->newborn_count; ++i)
        if (c->newborn[i] != &f->model) c->newborn[kept++] = c->newborn[i];
    c->newborn_count = kept;

    Sf2MoveManager *m = &s->manager;                            /* 0x4a4848d0 */
    kept = 0u;
    for (uint32_t i = 0u; i < m->model_count; ++i) {
        if (s->growing.models[i] == &f->model.move.model) continue;
        s->growing.models[kept] = s->growing.models[i];
        s->growing.owners[kept++] = s->growing.owners[i];
    }
    m->model_count = s->contexts.model_count = kept;
    s->contexts.context_count = 0u;
    forget_events(m, m->events, &m->event_count, me);
    forget_events(m, m->pending, &m->pending_count, me);

    for (uint32_t i = 0u; i < f->set.moves.count; ++i) {        /* 0x4a4967e0: nobody remembers it */
        const Sf2MoveProducerMove *move = f->set.moves.items[i]->move;
        for (uint32_t e = 0u; e < move->event_count; ++e)
            if (move->events[e].linked_model == &f->owned) move->events[e].linked_model = NULL;
    }
    (void)sf2_model_scene_destroy(&f->runtime, f->sprites);
    child->alive = 0u;
}

void sf2_fight_children_sweep(Sf2FightChildren *c, uint32_t everybody)
{
    for (uint32_t i = 0u; i < c->slot_count; ++i)
        if (c->slots[i].alive && (everybody || c->slots[i].doomed)) bury(c, &c->slots[i]);
}

void sf2_fight_children_destroy(Sf2FightChildren *c)
{
    for (uint32_t i = 0u; i < c->slot_count; ++i)
        if (c->slots[i].body.runtime.asset) (void)sf2_model_scene_destroy(&c->slots[i].body.runtime, c->slots[i].body.sprites);
}

/* ------------------------------------------------------------ answers */

const Sf2FightModel *sf2_fight_child_of(const Sf2FightChildren *c, uint32_t fighter, uint32_t k)
{
    const Sf2MoveContextModel *his = &c->session->fighters[fighter].owned.model;
    for (uint32_t i = 0u; k < his->child_count && i < c->slot_count; ++i)
        if (&c->slots[i].body.owned.model == his->children[k]) return &c->slots[i].body.model;
    return NULL;
}

int32_t sf2_fight_children_frame(const Sf2FightChildren *c, const Sf2FightModel *parent)
{
    const uint32_t i = sf2_fight_root(&c->session->fight, parent);
    const Sf2FightModel *m;
    int32_t most = 0;
    for (uint32_t k = 0u; (m = sf2_fight_child_of(c, i, k)) != NULL; ++k) {
        const int32_t frame = (int32_t)m->animation.loop.player.update_count;   /* 0x4a44ee9c: +0x8c, over all its Moves */
        if (most < frame) most = frame;
    }
    return most;
}

Sf2MoveUpdateResult *sf2_fight_children_results(Sf2FightChildren *c) { return c->results; }

uint32_t sf2_fight_session_children(const Sf2FightSession *s, Sf2FightChildView *out, uint32_t capacity)
{
    const Sf2FightChildren *c = s ? s->fight.children : NULL;
    uint32_t count = 0u;
    for (uint32_t i = FIGHTERS; c && out && i < s->fight.model_count && count < capacity; ++i) {
        const Sf2FightChild *child = child_of(s->fight.models[i]);
        out[count++] = (Sf2FightChildView){&child->body.runtime, &child->body.model, child->fighter, child->spec, child->serial, child->started};
    }
    return count;
}
