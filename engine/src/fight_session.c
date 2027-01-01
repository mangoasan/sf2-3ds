#include "sf2/fight_triggers.h"
#include "sf2/fight_child.h"

#include <string.h>

/* Two fighters on one SFMV pack. Freestanding, deterministic, no allocation. */

#define FIGHTERS SF2_FIGHT_SESSION_FIGHTERS
#define MODS 4u

/* Everything that depends on the size of the pack and the models. */
typedef struct {
    Sf2SceneNode *nodes;
    Sf2SceneEdge *edges;
    Sf2ModelCapsule *capsules;
    Sf2ModelTriangle *triangles;
    Sf2ScenePair *pairs;
    Sf2MoveText *names;
    Sf2Vec3 *working, *curves;
    uint32_t *lists[4];
    Sf2MoveLiveInterval *intervals;
    Sf2MoveTrackerRecord *tracker, *theirs;
    const Sf2MoveRegistryMove **moves;
    const Sf2MoveRegistryTrigger **triggers;
    Sf2MoveProducerMove *move_buckets[SF2_MOVE_SET_BUCKETS];
    const Sf2MoveActionTrigger **trigger_buckets[SF2_MOVE_EVENT_BUCKET_COUNT];
    Sf2PerkModDescription *active, *retired;
    Sf2MoveMod *mods;
    Sf2MoveCandidate *candidates;
} FighterBlock;

typedef struct {
    FighterBlock fighters[FIGHTERS];
    Sf2MoveEventSlot *pool;
    const Sf2MoveProducerEvent **events, **pending;
    Sf2MoveActionQueueItem *queue;
    Sf2MoveCandidate *inner;
    Sf2MoveInnerInfo *info;
    uint32_t *work;
    Sf2MoveSetDirection *directions;
    void *hits;                 /* workspace of the SFHT file */
    uint8_t *rows[FIGHTERS];    /* weights of the Moves, for brains */
    uint8_t *owned[FIGHTERS];   /* with tables */
    uint16_t *seen[FIGHTERS];
} Block;

/* Brains: without tables foreign and lists are 0. */
typedef struct {
    uint32_t on, foreign, lists;
} Thinking;

/* base NULL only measures. */
typedef struct {
    uint8_t *base;
    size_t used;
} Arena;

static void *take(Arena *a, size_t count, size_t size)
{
    size_t at = (a->used + 7u) & ~(size_t)7u;
    a->used = at + (count ? count : 1u) * size;
    return a->base ? a->base + at : NULL;
}

#define TAKE(count, type) take(a, (count), sizeof(type))

/* ------------------------------------------------------------ weapons (fight_weapon.h)
 * Here and not in a module of their own: the fight calls them through this one. */

/* 0x4a49ac08 with the items of context, then what the port keeps of the set. */
static Sf2AnimResult choose(Sf2FightWeapons *w, const Sf2Fight *fight, struct Sf2FightAi *ai, uint32_t i,
                            const Sf2MoveLockContext *context)
{
    Sf2FightWeapon *me = &w->fighters[i];
    const Sf2MoveNodeScenes scenes = {w->scenes[i], w->scenes[i ^ 1u], NULL};
    Sf2AnimResult rc = sf2_move_set_reload(me->set, w->pack->registry, w->pack->move_count, context, &me->forbidden, &scenes, NULL);
    if (rc != SF2_ANIM_OK) return rc;
    sf2_move_set_publish(me->set, &fight->models[i]->move.model.dispatch);
    rc = sf2_move_points_bind_models(w->points[i], w->points, FIGHTERS, NULL);
    if (rc != SF2_ANIM_OK || !ai || !ai->minds[i].table) return rc;
    Sf2TableMind *table = ai->minds[i].table;
    for (uint32_t k = 0u; k < w->pack->move_count; ++k) table->owned[k] = 0u;
    for (uint32_t k = 0u; k < me->set->moves.count; ++k)
        table->owned[me->set->moves.items[k]->move->select->play->fields->id - 1u] = 1u;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_weapon_forbid(Sf2FightWeapons *w, const Sf2Fight *fight, struct Sf2FightAi *ai, uint32_t i, const Sf2MoveText *names, uint32_t count)
{
    if (!w || !fight || i >= FIGHTERS || i >= fight->model_count || (!names && count)) return SF2_ANIM_ARGUMENT;
    Sf2FightWeapon *me = &w->fighters[i];
    if (!me->set || !me->armed) return SF2_ANIM_UNSUPPORTED;
    me->forbidden = (Sf2MoveTextList){names, count};
    return choose(w, fight, ai, i, me->lost ? me->bare : me->armed);
}

Sf2AnimResult sf2_fight_weapon_lose(Sf2FightWeapons *w, const Sf2Fight *fight, Sf2FightHits *hits, struct Sf2FightAi *ai, uint32_t i)
{
    if (!w || !fight || !hits || i >= FIGHTERS || i >= fight->model_count) return SF2_ANIM_ARGUMENT;
    Sf2FightWeapon *me = &w->fighters[i];
    Sf2ModelRuntime *r = fight->models[i]->runtime;
    if (!w->shock || !me->bare || !me->attribute || me->lost) return SF2_ANIM_UNSUPPORTED;
    me->attribute->value = w->shock->value;                 /* 4a49aea8 */
    Sf2AnimResult rc = choose(w, fight, ai, i, me->bare);
    if (rc != SF2_ANIM_OK) return rc;
    me->lost = 1u;
    r->shock_mode = 1u;
    fight->models[i]->state.prelude.idle_animation = 1u;    /* the same byte +0x4dc */
    hits->models[i].wears_shock_weapon = 1u;
    for (uint32_t k = 0u; k < r->node_count; ++k) {         /* 4a49b090 */
        Sf2SceneNode *n = &r->nodes[k];
        if (!n->flags[8]) continue;
        const Sf2Vec3 by = {w->shock->impulse.x / n->mass, w->shock->impulse.y / n->mass, w->shock->impulse.z / n->mass};
        n->position.x = n->position.x + by.x;
        n->position.y = n->position.y + by.y;
        n->position.z = n->position.z + by.z;
    }
    if (ai && ai->minds[i].table) ai->minds[i].table->weapon = (uint8_t)me->bare_table;     /* 0x4a442df0 */
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_weapon_return(Sf2FightWeapons *w, const Sf2Fight *fight, Sf2FightHits *hits, struct Sf2FightAi *ai, uint32_t i)
{
    if (!w || !fight || !hits || i >= FIGHTERS || i >= fight->model_count) return SF2_ANIM_ARGUMENT;
    Sf2FightWeapon *me = &w->fighters[i];
    if (!me->lost) return SF2_ANIM_OK;
    /* 0x4a49adcc writes the number of the item; 0x4a414e54 computes the totals of the round again. */
    me->attribute->value = me->full;
    me->lost = 0u;
    fight->models[i]->state.prelude.idle_animation = 0u;
    hits->models[i].wears_shock_weapon = 0u;
    return choose(w, fight, ai, i, me->armed);
}

static uint32_t base_count(uint32_t moves, uint32_t bucket) { return bucket ? moves : 2u * moves; }

static void arrange(Arena *a, Block *b, const Sf2FightPack *pack, const Sf2ModelScene *const *assets, uint32_t linked,
                    size_t hits, uint32_t slow, Thinking minds)
{
    const uint32_t moves = pack->move_count, triggers = pack->trigger_count;
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        const Sf2ModelScene *s = assets[i];
        FighterBlock *f = &b->fighters[i];
        const size_t nodes = s->node_count > pack->max_nodes ? s->node_count : pack->max_nodes;
        f->nodes = TAKE(s->node_count, Sf2SceneNode);
        f->edges = TAKE(s->edge_count, Sf2SceneEdge);
        f->capsules = TAKE(s->capsule_count, Sf2ModelCapsule);
        f->triangles = TAKE(s->triangle_count, Sf2ModelTriangle);
        f->pairs = TAKE(s->node_count, Sf2ScenePair);
        f->names = TAKE(s->node_count, Sf2MoveText);
        f->working = TAKE(pack->working_frames * nodes, Sf2Vec3);
        f->curves = TAKE((size_t)pack->curve_samples * slow * nodes, Sf2Vec3);
        for (uint32_t k = 0u; k < 4u; ++k) f->lists[k] = TAKE(pack->list_capacity, uint32_t);
        f->intervals = TAKE(pack->list_capacity, Sf2MoveLiveInterval);
        f->tracker = TAKE(moves, Sf2MoveTrackerRecord);
        f->moves = TAKE(moves, const Sf2MoveRegistryMove *);
        f->triggers = TAKE(triggers, const Sf2MoveRegistryTrigger *);
        for (uint32_t k = 0u; k < SF2_MOVE_SET_BUCKETS; ++k)
            f->move_buckets[k] = TAKE(base_count(moves, k), Sf2MoveProducerMove);
        for (uint32_t k = 0u; k < SF2_MOVE_EVENT_BUCKET_COUNT; ++k)
            f->trigger_buckets[k] = TAKE(base_count(triggers, k), const Sf2MoveActionTrigger *);
        f->active = TAKE(MODS, Sf2PerkModDescription);
        f->retired = TAKE(MODS, Sf2PerkModDescription);
        f->mods = TAKE(MODS, Sf2MoveMod);
        f->candidates = TAKE(moves, Sf2MoveCandidate);
    }
    b->pool = TAKE(2u * SF2_FIGHT_SESSION_EVENTS, Sf2MoveEventSlot);
    b->events = TAKE(SF2_FIGHT_SESSION_EVENTS, const Sf2MoveProducerEvent *);
    b->pending = TAKE(SF2_FIGHT_SESSION_EVENTS, const Sf2MoveProducerEvent *);
    b->queue = TAKE(SF2_FIGHT_SESSION_QUEUE, Sf2MoveActionQueueItem);
    b->inner = TAKE(moves + 1u, Sf2MoveCandidate);
    b->info = TAKE(moves + 1u, Sf2MoveInnerInfo);
    b->work = TAKE(moves + 1u, uint32_t);
    b->directions = NULL;
    b->hits = NULL;
    if (!linked) return;
    b->directions = TAKE(moves, Sf2MoveSetDirection);
    for (uint32_t i = 0u; i < FIGHTERS; ++i) b->fighters[i].theirs = TAKE(moves + minds.foreign, Sf2MoveTrackerRecord);
    if (hits) b->hits = take(a, hits, 1u);
    for (uint32_t i = 0u; i < FIGHTERS; ++i) b->rows[i] = minds.on ? TAKE(moves, uint8_t) : NULL;
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        b->owned[i] = minds.lists ? TAKE(moves, uint8_t) : NULL;
        b->seen[i] = minds.lists ? TAKE(minds.lists, uint16_t) : NULL;
    }
}

static Sf2AnimResult check(const Sf2FightPack *pack, const Sf2FightSessionConfig *config)
{
    if (!pack || !config || !config->audio || !pack->move_count || !pack->list_capacity) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0u; i < FIGHTERS; ++i)
        if (!config->fighters[i].model || (config->fighters[i].facing != 1 && config->fighters[i].facing != -1))
            return SF2_ANIM_ARGUMENT;
    return SF2_ANIM_OK;
}

static Sf2AnimResult measure(const Sf2FightPack *pack, const Sf2FightSessionConfig *config, uint32_t linked,
                             size_t hits, uint32_t slow, Thinking minds, size_t *size)
{
    if (!size) return SF2_ANIM_ARGUMENT;
    *size = 0u;
    Sf2AnimResult rc = check(pack, config);
    if (rc != SF2_ANIM_OK) return rc;
    Sf2ModelScene scenes[FIGHTERS];
    const Sf2ModelScene *assets[FIGHTERS];
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        if (sf2_model_scene_open(&scenes[i], config->fighters[i].model, config->fighters[i].model_size) != SF2_SCENE_OK)
            return SF2_ANIM_FORMAT;
        assets[i] = &scenes[i];
    }
    Arena arena = {NULL, 0u};
    Block block;
    arrange(&arena, &block, pack, assets, linked, hits, slow, minds);
    *size = arena.used;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_session_size(const Sf2FightPack *pack, const Sf2FightSessionConfig *config, size_t *size)
{
    return measure(pack, config, 0u, 0u, 1u, (Thinking){0u, 0u, 0u}, size);
}

Sf2AnimResult sf2_fight_session_size_enemies(const Sf2FightPack *pack, const Sf2FightSessionConfig *config, size_t *size)
{
    return measure(pack, config, 1u, 0u, 1u, (Thinking){0u, 0u, 0u}, size);
}

static Sf2AnimResult measure_hits(const Sf2FightPack *pack, const Sf2FightSessionConfig *config,
                                  const Sf2FightSessionHits *hits, uint32_t slow, Thinking minds, size_t *size)
{
    if (!hits || !size) return SF2_ANIM_ARGUMENT;
    size_t workspace;
    *size = 0u;
    Sf2AnimResult rc = sf2_fight_hits_size(hits->data, hits->size, &workspace);
    return rc == SF2_ANIM_OK ? measure(pack, config, 1u, workspace, slow, minds, size) : rc;
}

Sf2AnimResult sf2_fight_session_size_hits(const Sf2FightPack *pack, const Sf2FightSessionConfig *config,
    const Sf2FightSessionHits *hits, size_t *size)
{
    return measure_hits(pack, config, hits, 1u, (Thinking){0u, 0u, 0u}, size);
}

/* 64 is far above the SlowMode of the game (7) and keeps the block sane. */
static int rules_valid(const Sf2FightSessionRounds *rounds)
{
    return rounds && rounds->rules && rounds->rules->rounds && rounds->rules->slow_factor &&
        rounds->rules->slow_factor <= 64u && rounds->rules->round_frames && rounds->rules->label_frames &&
        rounds->rules->seconds >= 0 && rounds->rules->seconds <= INT32_MAX / 60 - 1;
}

Sf2AnimResult sf2_fight_session_size_rounds(const Sf2FightPack *pack, const Sf2FightSessionConfig *config,
    const Sf2FightSessionHits *hits, const Sf2FightSessionRounds *rounds, size_t *size)
{
    if (size) *size = 0u;
    return rules_valid(rounds) ? measure_hits(pack, config, hits, rounds->rules->slow_factor, (Thinking){0u, 0u, 0u}, size) :
        SF2_ANIM_ARGUMENT;
}

static int minds_valid(const Sf2FightSessionAi *ai)
{
    return ai && ai->rules && ai->rules->node.length && (ai->rules->equivalents || !ai->rules->equivalent_count);
}

static Sf2AnimResult open_tables(const Sf2FightPack *pack, const Sf2FightSessionAi *ai, Sf2TacticTables *tables, Thinking *minds)
{
    *minds = (Thinking){ai != NULL, 0u, 0u};
    if (!ai || !ai->tables) return SF2_ANIM_OK;
    Sf2AnimResult rc = sf2_tactic_tables_open(tables, ai->tables, ai->tables_size, ai->rules->pack_checksum, pack->move_count);
    if (rc == SF2_ANIM_OK) *minds = (Thinking){1u, tables->header->foreign_count, tables->list_count};
    return rc;
}

Sf2AnimResult sf2_fight_session_size_ai(const Sf2FightPack *pack, const Sf2FightSessionConfig *config,
    const Sf2FightSessionHits *hits, const Sf2FightSessionRounds *rounds, const Sf2FightSessionAi *ai, size_t *size)
{
    if (size) *size = 0u;
    if (!pack || !rules_valid(rounds) || !minds_valid(ai)) return SF2_ANIM_ARGUMENT;
    Sf2TacticTables tables;
    Thinking minds;
    Sf2AnimResult rc = open_tables(pack, ai, &tables, &minds);
    return rc == SF2_ANIM_OK ? measure_hits(pack, config, hits, rounds->rules->slow_factor, minds, size) : rc;
}

static void put_context(Sf2FightFighter *f, const Sf2FightFighterSpec *spec, const FighterBlock *b, uint32_t key,
                        uint32_t actor)
{
    Sf2MoveContextModel *c = &f->owned.model;
    c->class_kind = 1u;
    c->health_key = key;
    c->health_key_initialized = 1u;
    sf2_fight_set_health(c, 100.0f);
    c->max_health = 100.0f;
    c->round_stage = 2;                                     /* the fight itself */
    c->player_one = spec->side;
    c->keys_check = 1u;
    c->model_storage = &f->model;
    c->variables = &f->owned;
    f->owned.context.prepared.condition.model_name = spec->name;
    f->owned.context.prepared.condition.direction = -1;
    f->owned.storage = (Sf2MoveContextModStorage){b->active, MODS, b->retired, MODS, b->mods, MODS};
    f->owned.actor = actor;
}

/* The rest pose of the model file, turned by facing and moved along X. */
static void stand(Sf2ModelRuntime *r, float x, float turn)
{
    for (uint32_t i = 0u; i < r->node_count; ++i) {
        Sf2SceneNode *n = &r->nodes[i];
        n->position.x = x + turn * n->position.x;
        n->previous = n->position;
    }
    r->com_position.x = x + turn * r->com_position.x;
    r->com_previous = r->com_position;
}

static Sf2AnimResult build_fighter(Sf2FightSession *s, uint32_t i, const Sf2FightSessionConfig *config,
                                   const Sf2MoveLockContext *loadout, const FighterBlock *b, uint32_t slow)
{
    const Sf2FightFighterSpec *spec = &config->fighters[i];
    const Sf2FightPack *pack = s->pack;
    Sf2FightFighter *f = &s->fighters[i];
    const Sf2ModelScene *a = &f->asset;
    const uint32_t moves = pack->move_count, triggers = pack->trigger_count;

    if (sf2_model_scene_build(a, &f->runtime, b->nodes, a->node_count, b->edges, a->edge_count, b->capsules,
            a->capsule_count, b->triangles, a->triangle_count, b->pairs, a->node_count, spec->sprites) != SF2_SCENE_OK)
        return SF2_ANIM_FORMAT;
    for (uint32_t k = 0u; k < a->edge_count; ++k)
        if ((b->edges[k].end1 | b->edges[k].end2) & SF2_SCENE_OUTSIDE) return SF2_ANIM_FORMAT;      /* a fighter has no parent */
    f->sprites = spec->sprites;
    Sf2AnimResult rc = sf2_move_point_scene_view(&f->points, &f->names, &f->runtime, b->names, a->node_count);
    if (rc != SF2_ANIM_OK) return rc;
    stand(&f->runtime, spec->x, (float)spec->facing);
    put_context(f, spec, b, config->health_key, i);

    Sf2MoveSet *set = &f->set;
    set->moves.items = b->moves;
    set->moves.capacity = moves;
    set->triggers.items = b->triggers;
    set->triggers.capacity = triggers;
    for (uint32_t k = 0u; k < SF2_MOVE_SET_BUCKETS; ++k)
        set->move_buckets[k] = (Sf2MoveSetMoveBucket){b->move_buckets[k], 0u, base_count(moves, k)};
    for (uint32_t k = 0u; k < SF2_MOVE_EVENT_BUCKET_COUNT; ++k)
        set->trigger_buckets[k] = (Sf2MoveSetTriggerBucket){b->trigger_buckets[k], 0u, base_count(triggers, k)};
    const Sf2MoveTextList nothing = {NULL, 0u};
    const Sf2MoveNodeScenes scenes = {&f->names, NULL, NULL};
    Sf2MoveSetStats stats;
    rc = sf2_move_set_reload(set, pack->registry, moves, loadout, &nothing, &scenes, &stats);
    if (rc == SF2_ANIM_OK)
        rc = sf2_move_set_select_triggers(set, pack->triggers, triggers, loadout, &stats);
    if (rc == SF2_ANIM_OK) rc = sf2_move_set_build_trigger_buckets(set);
    if (rc != SF2_ANIM_OK) return rc;
    f->point_model = (Sf2MovePointModel){set, &f->points, spec->side, 0u, {0u, 0u}};

    Sf2MoveUpdateModel *u = &f->model.move.model;
    u->producer.owner = &f->owned;
    u->dispatch.model = &u->producer;
    sf2_move_set_publish(set, &u->dispatch);
    u->event_other = &s->fighters[i ^ 1u].model.move.model.producer;        /* +0x150 */
    u->tracker_own = (Sf2MoveTrackerList){b->tracker, 0u, 20u, moves};      /* 0x4a49fb14 */
    f->model.move.voice = spec->voice;

    const Sf2FightModelStorage storage = {b->working, pack->working_frames * (size_t)(a->node_count > pack->max_nodes ?
            a->node_count : pack->max_nodes), b->curves, (size_t)pack->curve_samples * slow * (size_t)(a->node_count > pack->max_nodes ?
            a->node_count : pack->max_nodes), b->lists[0], b->lists[1], b->lists[2], b->lists[3], b->intervals,
        pack->list_capacity};
    /* internalSettings.xml: Gravitation, FrictionForce, IterativeProcess. */
    const Sf2ModelPhysics physics = {0.4f, 0.2f, 2, 0.0f, 0.0f, 1u, 0u, {0u, 0u, 0u}, 0u};
    sf2_input_object_init(&s->input[i]);
    s->input[i].accepts_input = 1u;
    s->input[i].pending_key = -1;
    rc = sf2_fight_model_init(&f->model, &storage, &f->runtime, &f->points, &s->input[i].controller, &physics, 0u);
    if (rc == SF2_ANIM_OK) rc = sf2_input_object_set_enabled(&s->input[i], 1u);
    if (rc != SF2_ANIM_OK) return rc;
    f->model.delay = 0;                                     /* 0x4a495138: +0x664 = 0 */
    sf2_fight_model_set_ring(&f->model, &config->ring);

    uint32_t added = 0u;
    rc = sf2_move_manager_register(&s->growing, u, &added);
    if (rc != SF2_ANIM_OK) return rc;
    const Sf2MovePointModel *bound[FIGHTERS] = {&s->fighters[0].point_model, &s->fighters[1].point_model};
    return sf2_move_points_bind_models(&f->point_model, bound, i + 1u, NULL);
}

/* 0x4a49a1c4 for both: +0x1e4, +0x150 (already set) and ModelAnimation +0x48,
 * which sf2_fight_frame_enemies reads from the live enemy. */
static Sf2AnimResult link_fighters(Sf2FightSession *s, const Sf2FightPack *pack, const Sf2FightSessionEnemies *enemies,
                                   const Block *b)
{
    Sf2AnimResult rc = sf2_fight_pack_directions(pack, enemies->pack_image, enemies->directions, enemies->directions_size,
                                                 b->directions, pack->move_count);
    if (rc != SF2_ANIM_OK) return rc;
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        s->fighters[i].owned.model.enemy = &s->fighters[i ^ 1u].owned.model;
        s->trackers[i] = (Sf2MoveTrackerList){b->fighters[i].theirs, 0u, 20u, pack->move_count};    /* 0x4a49fb14 */
    }
    s->enemies = (Sf2FightEnemies){{{b->directions, pack->move_count}, s->trackers}, s->seen, 0u, enemies->hit,
        enemies->hit_context};
    s->linked = 1u;
    return SF2_ANIM_OK;
}

/* The ModelInfo part of both fighters and the settings of a hit. */
static Sf2AnimResult arm_fighters(Sf2FightSession *s, const Sf2FightPack *pack, const void *image,
                                  const Sf2FightSessionHits *hits, void *workspace, size_t size)
{
    Sf2FightHitData *d = &s->hit_data;
    Sf2AnimResult rc = sf2_fight_hits_open(d, pack, image, hits->data, hits->size, workspace, size);
    if (rc != SF2_ANIM_OK) return rc;
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        d->fighters[i].is_player = s->fighters[i].owned.model.player_one;
        rc = sf2_fight_hit_model_init(&s->hurt[i], &s->fighters[i].model, &d->fighters[i], 1.0f, d->wears_shock_weapon[i]);
        if (rc != SF2_ANIM_OK) return rc;
    }
    s->hits = (Sf2FightHits){&d->settings, &d->rating, d->move_flags, s->hurt, 0u, 0u, 0u, hits->clock, hits->notify,
        hits->effect, hits->context, 0u, 0u};
    memcpy(&s->fight.frame_time_bits, &d->settings.frame_reduction, 4u);
    sf2_fight_hits_bind(d, 1u);
    s->struck = 1u;
    return SF2_ANIM_OK;
}

/* A pack with the Moves of the bare fighters: what 0x4a49aff0 needs. */
static void give_weapons(Sf2FightSession *s, const Sf2FightPack *pack, const uint32_t *numbers)
{
    Sf2FightWeapons *w = &s->weapons;
    if (!pack->unarmed || !s->hit_data.weapon.attribute.length) return;
    w->shock = &s->hit_data.weapon;
    w->pack = pack;
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        const uint32_t bare = numbers[i] + pack->unarmed;
        w->points[i] = &s->fighters[i].point_model;
        w->scenes[i] = &s->fighters[i].names;
        w->fighters[i].set = &s->fighters[i].set;
        w->fighters[i].armed = &pack->loadout[numbers[i]];
        w->fighters[i].bare = bare < pack->loadout_count ? &pack->loadout[bare] : NULL;
        w->fighters[i].attribute = s->hit_data.weapon_attributes[i];
        if (w->fighters[i].attribute) w->fighters[i].full = w->fighters[i].attribute->value;
        w->fighters[i].bare_table = s->tables.header ? sf2_tactic_tables_weapon(&s->tables, bare) : 0u;
    }
    s->armed = 1u;
}

/* 0x4a441894, 0x4a4971f4. */
static Sf2AnimResult give_minds(Sf2FightSession *s, const Sf2FightPack *pack, const void *image,
                                const Sf2FightSessionAi *ai, const Thinking *minds, const Block *b)
{
    if (((const Sf2FightPackHeader *)image)->checksum != ai->rules->pack_checksum) return SF2_ANIM_FORMAT;
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        const Sf2Tactic *t = ai->tactics[i];
        s->minds[i].tactic = t;
        s->minds[i].rows = b->rows[i];
        s->minds[i].ranged = -1;                                /* attributes +0xe4: no ranged weapon */
        s->minds[i].cheat = ai->cheat[i];
        if (!t) continue;
        s->rules.memory[i] = t->memory;
        s->hurt[i].half_life = t->half_life;
    }
    s->ai = (Sf2FightAi){s->minds, pack->registry, ai->rules->equivalents, ai->rules->equivalent_count,
        ai->rules->threshold, 0u};
    s->thinking = 1u;
    Sf2AnimResult rc = sf2_fight_ai_init(&s->ai, &s->fight, ai->rules->node);
    for (uint32_t i = 0u; i < FIGHTERS && ai->tables && rc == SF2_ANIM_OK; ++i) {
        Sf2TableMind *t = &s->table_minds[i];
        const Sf2MoveSetMoves *set = &s->fighters[i].set.moves;
        t->owned = b->owned[i];
        t->seen = b->seen[i];
        t->weapon = (uint8_t)sf2_tactic_tables_weapon(&s->tables, ai->loadout[i]);
        for (uint32_t k = 0u; k < set->count; ++k) t->owned[set->items[k]->move->select->play->fields->id - 1u] = 1u;
        rc = sf2_table_mind_init(t, &s->tables, s->live[i]);
        s->minds[i].table = t;
        s->trackers[i].storage = pack->move_count + minds->foreign;
    }
    return rc;
}

static Sf2AnimResult build(Sf2FightSession *s, Sf2FightPack *pack, const Sf2FightSessionConfig *config,
                           const Sf2FightSessionEnemies *enemies, const Sf2FightSessionHits *hits,
                           const Sf2FightSessionRounds *rounds, const Sf2FightSessionAi *ai, void *memory, size_t size)
{
    size_t workspace = 0u;
    const uint32_t slow = rounds ? rounds->rules->slow_factor : 1u;
    if (hits) {
        Sf2AnimResult rc = sf2_fight_hits_size(hits->data, hits->size, &workspace);
        if (rc != SF2_ANIM_OK) return rc;
    }
    Thinking minds;
    Sf2AnimResult opened = open_tables(pack, ai, &s->tables, &minds);
    if (opened != SF2_ANIM_OK) return opened;
    const Sf2ModelScene *assets[FIGHTERS];
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        if (sf2_model_scene_open(&s->fighters[i].asset, config->fighters[i].model, config->fighters[i].model_size) !=
            SF2_SCENE_OK)
            return SF2_ANIM_FORMAT;
        assets[i] = &s->fighters[i].asset;
    }
    Arena arena = {NULL, 0u};
    Block b;
    arrange(&arena, &b, pack, assets, enemies != NULL, workspace, slow, minds);
    if (arena.used > size) return SF2_ANIM_RANGE;
    memset(memory, 0, arena.used);
    arena = (Arena){memory, 0u};
    arrange(&arena, &b, pack, assets, enemies != NULL, workspace, slow, minds);

    sf2_fight_pack_reset(pack);
    s->pack = pack;
    s->perk_fight.event_namespace = &s->perk_names;
    Sf2AnimResult rc = sf2_perk_manager_init(&s->perks, &s->perk_fight);
    if (rc != SF2_ANIM_OK) return rc;
    s->contexts = (Sf2MoveContextManager){s->owners, 0u, s->prepared, 0u, FIGHTERS};
    Sf2MoveManager *m = &s->manager;
    m->contexts = &s->contexts;
    m->models = s->models;
    m->pool = b.pool;
    m->pool_capacity = 2u * SF2_FIGHT_SESSION_EVENTS;
    m->events = b.events;
    m->event_capacity = SF2_FIGHT_SESSION_EVENTS;
    m->pending = b.pending;
    m->pending_capacity = SF2_FIGHT_SESSION_EVENTS;
    for (uint32_t i = 0u; i < FIGHTERS; ++i)
        s->candidates[i] = (Sf2MoveCandidateBuffer){b.fighters[i].candidates, 0u, pack->move_count};
    m->candidates = (Sf2MoveCandidateTable){s->candidates, 0u, FIGHTERS};
    m->queue = (Sf2MoveActionQueue){b.queue, 0u, SF2_FIGHT_SESSION_QUEUE};
    m->random_state = config->seed;
    m->notify = config->notify;
    m->notify_context = config->notify_context;
    m->scratch = (Sf2MoveUpdateScratch){s->dispatch, s->views, b.inner, b.info, b.work, FIGHTERS, pack->move_count + 1u};
    s->growing = (Sf2MoveManagerModels){m, s->models, s->owners, FIGHTERS};
    for (uint32_t i = 0u; i < FIGHTERS; ++i) s->live[i] = &s->fighters[i].model;
    s->fight = (Sf2Fight){m, &s->perks, config->audio, pack->delays, s->live, FIGHTERS, pack->moves, pack->move_count,
        2u, 0u, 1u, NULL};
    s->keys = (Sf2InputFight){.mode = 2, .roster_count = FIGHTERS, .roster = {0u, 1u, SF2_INPUT_NO_SLOT, SF2_INPUT_NO_SLOT},
        .player = {0u, 1u}, .active = 1u, .big_buttons = 1u};
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        const uint32_t number = ai ? ai->loadout[i] : 0u;
        if (number >= (pack->loadout_count ? pack->loadout_count : 1u)) return SF2_ANIM_RANGE;
        rc = build_fighter(s, i, config, &pack->loadout[number], &b.fighters[i], slow);
        if (rc != SF2_ANIM_OK) return rc;
    }
    if (enemies) {
        rc = link_fighters(s, pack, enemies, &b);
        if (rc == SF2_ANIM_OK && hits) rc = arm_fighters(s, pack, enemies->pack_image, hits, b.hits, workspace);
        if (rc != SF2_ANIM_OK) return rc;
        const uint32_t numbers[FIGHTERS] = {ai ? ai->loadout[0] : 0u, ai ? ai->loadout[1] : 0u};
        if (hits && rounds) give_weapons(s, pack, numbers);
    }
    if (rounds) {
        s->rules = *rounds->rules;
        s->round = (Sf2FightRound){.rules = &s->rules, .fight = &s->fight, .enemies = &s->enemies, .hits = &s->hits,
            .keys = &s->keys, .input = s->input, .input_count = FIGHTERS, .notify = rounds->notify, .context = rounds->context};
        s->staged = 1u;
        if (ai) {
            rc = give_minds(s, pack, enemies->pack_image, ai, &minds, &b);
            if (rc != SF2_ANIM_OK) return rc;
        }
        return sf2_fight_round_begin(&s->round);
    }
    for (uint32_t i = 0u; i < FIGHTERS; ++i) {
        rc = sf2_fight_model_set_pending(&s->fight, s->live[i], pack->stance,
            config->fighters[i].facing > 0 ? 1u : UINT32_MAX, 0u, -1);
        if (rc != SF2_ANIM_OK) return rc;
    }
    return SF2_ANIM_OK;
}

static Sf2AnimResult build_any(Sf2FightSession *session, Sf2FightPack *pack, const Sf2FightSessionConfig *config,
                               const Sf2FightSessionEnemies *enemies, const Sf2FightSessionHits *hits,
                               const Sf2FightSessionRounds *rounds, const Sf2FightSessionAi *ai, void *memory, size_t size)
{
    if (!session) return SF2_ANIM_ARGUMENT;
    memset(session, 0, sizeof(*session));
    Sf2AnimResult rc = check(pack, config);
    if (rc == SF2_ANIM_OK && (!memory || (uintptr_t)memory % 8u)) rc = SF2_ANIM_ARGUMENT;
    if (rc == SF2_ANIM_OK) rc = build(session, pack, config, enemies, hits, rounds, ai, memory, size);
    session->failed = (uint32_t)rc;
    return rc;
}

Sf2AnimResult sf2_fight_session_build(Sf2FightSession *session, Sf2FightPack *pack,
    const Sf2FightSessionConfig *config, void *memory, size_t size)
{
    return build_any(session, pack, config, NULL, NULL, NULL, NULL, memory, size);
}

Sf2AnimResult sf2_fight_session_build_enemies(Sf2FightSession *session, Sf2FightPack *pack,
    const Sf2FightSessionConfig *config, const Sf2FightSessionEnemies *enemies, void *memory, size_t size)
{
    if (session && !enemies) {
        memset(session, 0, sizeof(*session));
        session->failed = SF2_ANIM_ARGUMENT;
    }
    return enemies ? build_any(session, pack, config, enemies, NULL, NULL, NULL, memory, size) : SF2_ANIM_ARGUMENT;
}

Sf2AnimResult sf2_fight_session_build_hits(Sf2FightSession *session, Sf2FightPack *pack,
    const Sf2FightSessionConfig *config, const Sf2FightSessionEnemies *enemies, const Sf2FightSessionHits *hits,
    void *memory, size_t size)
{
    if (enemies && hits && hits->clock) return build_any(session, pack, config, enemies, hits, NULL, NULL, memory, size);
    if (session) {
        memset(session, 0, sizeof(*session));
        session->failed = SF2_ANIM_ARGUMENT;
    }
    return SF2_ANIM_ARGUMENT;
}

Sf2AnimResult sf2_fight_session_build_rounds(Sf2FightSession *session, Sf2FightPack *pack,
    const Sf2FightSessionConfig *config, const Sf2FightSessionEnemies *enemies, const Sf2FightSessionHits *hits,
    const Sf2FightSessionRounds *rounds, void *memory, size_t size)
{
    if (enemies && hits && hits->clock && rules_valid(rounds))
        return build_any(session, pack, config, enemies, hits, rounds, NULL, memory, size);
    if (session) {
        memset(session, 0, sizeof(*session));
        session->failed = SF2_ANIM_ARGUMENT;
    }
    return SF2_ANIM_ARGUMENT;
}

Sf2AnimResult sf2_fight_session_build_ai(Sf2FightSession *session, Sf2FightPack *pack,
    const Sf2FightSessionConfig *config, const Sf2FightSessionEnemies *enemies, const Sf2FightSessionHits *hits,
    const Sf2FightSessionRounds *rounds, const Sf2FightSessionAi *ai, void *memory, size_t size)
{
    if (enemies && enemies->pack_image && hits && hits->clock && rules_valid(rounds) && minds_valid(ai))
        return build_any(session, pack, config, enemies, hits, rounds, ai, memory, size);
    if (session) {
        memset(session, 0, sizeof(*session));
        session->failed = SF2_ANIM_ARGUMENT;
    }
    return SF2_ANIM_ARGUMENT;
}

Sf2AnimResult sf2_fight_session_set_perks(Sf2FightSession *s, uint32_t fighter, uint32_t perks)
{
    if (!s || !s->struck || fighter >= FIGHTERS || perks > 0xffu) return SF2_ANIM_ARGUMENT;
    s->hurt[fighter].perks = (uint8_t)perks;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_session_set_inanimate(Sf2FightSession *s, uint32_t fighter)
{
    if (!s || !s->struck || fighter >= FIGHTERS) return SF2_ANIM_ARGUMENT;
    s->fighters[fighter].model.state.gates.pose_enabled = 0u;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_session_set_mind(Sf2FightSession *s, uint32_t fighter, const Sf2Tactic *tactic, uint32_t cheat)
{
    if (!s || !s->thinking || fighter >= FIGHTERS) return SF2_ANIM_ARGUMENT;
    if (s->failed) return (Sf2AnimResult)s->failed;
    Sf2FightMind next = s->minds[fighter];
    next.tactic = tactic;
    next.cheat = cheat;
    next.enemy_move = next.own_move = 0u;
    if (tactic) {
        Sf2AnimResult rc = sf2_fight_ai_weigh(&s->fight, &next);
        if (rc != SF2_ANIM_OK) return rc;
        if (s->fight.round_stage == SF2_ROUND_STAGE_FIGHT) s->live[fighter]->delay = 0;
    }
    s->minds[fighter] = next;
    if (next.table) {
        Sf2AnimResult rc = sf2_table_mind_init(next.table, next.table->tables, s->live[fighter]);
        if (rc != SF2_ANIM_OK) return rc;
        sf2_fight_ai_recall(&s->ai, &s->fight, fighter, &s->minds[fighter]);   /* it looks the playing Moves up */
    }
    s->rules.memory[fighter] = tactic ? tactic->memory : 0.0f;
    s->hurt[fighter].half_life = tactic ? tactic->half_life : 0.0f;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_session_key(Sf2FightSession *s, uint32_t fighter, int32_t key, uint32_t pressed)
{
    if (!s || fighter >= FIGHTERS) return SF2_ANIM_ARGUMENT;
    if (s->failed) return (Sf2AnimResult)s->failed;
    float part = 1.0f;                                          /* 0x4a495860: a key that cools down is not heard */
    if (pressed && sf2_fight_session_cooldown(s, fighter, (uint32_t)key, &part) && part != 1.0f) return SF2_ANIM_OK;
    /* The Magic key is open while a charge is held: +0x6f0 of each ModelObject. */
    for (uint32_t i = 0u; s->struck && i < FIGHTERS; ++i)
        s->input[i].magic_word = (uint32_t)s->fighters[i].owned.model.bullets[0];
    Sf2InputDispatch out;
    Sf2AnimResult rc = pressed ? sf2_input_fight_press(&s->keys, s->input, FIGHTERS, key, fighter, &out) :
        sf2_input_fight_release(&s->keys, s->input, FIGHTERS, key, fighter, &out);
    if (rc != SF2_ANIM_OK || !out.notification.emitted) return rc;
    Sf2MoveUpdateModel *model = s->models[out.object];
    Sf2MoveEventPayload payload = {0};
    payload.first = model;
    rc = sf2_move_manager_observe(&s->manager, model, 10u + out.notification.channel, &payload, NULL);
    if (rc != SF2_ANIM_OK) s->failed = (uint32_t)rc;            /* the history has already changed */
    return rc;
}

Sf2AnimResult sf2_fight_session_frame(Sf2FightSession *s)
{
    if (!s) return SF2_ANIM_ARGUMENT;
    if (s->failed) return (Sf2AnimResult)s->failed;
    s->enemies.frame = s->frames;
    Sf2MoveUpdateResult *results = s->fight.children ? sf2_fight_children_results(s->fight.children) : s->results;
    Sf2AnimResult rc = s->staged ? sf2_fight_round_frame_armed(&s->round, s->thinking ? &s->ai : NULL, s->armed ? &s->weapons : NULL, results, &s->stats) :
                       sf2_fight_frame_hits(&s->fight, s->linked ? &s->enemies : NULL, s->struck ? &s->hits : NULL,
                                            s->results, &s->stats);
    if (s->fight.children) memcpy(s->results, results, sizeof(s->results));
    s->failed = (uint32_t)rc;
    if (rc == SF2_ANIM_OK) ++s->frames;
    return rc;
}

void sf2_fight_session_destroy(Sf2FightSession *s)
{
    if (!s) return;
    if (s->fight.children) sf2_fight_children_destroy(s->fight.children);
    if (s->struck) sf2_fight_hits_bind(&s->hit_data, 0u);
    for (uint32_t i = 0u; i < FIGHTERS; ++i)
        if (s->fighters[i].runtime.asset) (void)sf2_model_scene_destroy(&s->fighters[i].runtime, s->fighters[i].sprites);
    memset(s, 0, sizeof(*s));
    s->failed = SF2_ANIM_ARGUMENT;
}

int32_t sf2_input_direction_key(int32_t dx, int32_t dy)
{
    static const int8_t keys[3][3] = {{6, 5, 4}, {7, 0, 3}, {8, 1, 2}};
    if (dx < -1 || dx > 1 || dy < -1 || dy > 1) return 0;
    return keys[dy + 1][dx + 1];
}
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightSessionHits) == 24, "FightSessionHits ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightSessionRounds) == 12, "FightSessionRounds ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightAiRules) == 24, "FightAiRules ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightSessionAi) == 24, "FightSessionAi ARM32");
