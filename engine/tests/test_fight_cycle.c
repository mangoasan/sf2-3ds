#include "sf2/fight_cycle.h"
#include "sf2/random.h"

#include <stdio.h>
#include <string.h>

/* One model, two nodes, two Moves: Strike (key, frame Action, Uninterrupt)
 * and Stance (chosen when Strike ends). Everything between the key and the
 * next stance goes through the cycle. */

#define CHECK(cond) do { if (!(cond)) { fprintf(stderr, "line %d: %s\n", __LINE__, #cond); return 1; } } while (0)
#define TEXT(s) {s, (uint32_t)sizeof(s) - 1u}
enum { NODES = 2, FRAMES = 6, STRIKE = 1, STANCE = 2, KEY = 14 };

static uint32_t encode_checksum(uint32_t word0)
{
    float f;
    memcpy(&f, &word0, 4u);
    int32_t v = f != f ? 0 : f >= 2147483648.0f ? 0x7fffffff : f <= -2147483648.0f ? -0x7fffffff - 1 : (int32_t)f;
    float back = (float)(v >> 4);
    uint32_t bits;
    memcpy(&bits, &back, 4u);
    return ((bits & 0xffu) << 24) | ((bits & 0xff00u) << 8) | ((bits & 0xff0000u) >> 8) | ((bits & 0xff000000u) >> 24);
}

static uint32_t heard;
static void on_sound(void *context, const Sf2MoveSoundCall *call)
{
    (void)context;
    (void)call;
    ++heard;
}

static uint8_t file[4 + FRAMES * (5 + NODES * 12)];
static void build_animation(void)
{
    uint8_t *p = file;
    *p = FRAMES;
    p += 4;
    for (uint32_t f = 0u; f < FRAMES; ++f) {
        p[1] = NODES;
        p += 5;
        for (uint32_t n = 0u; n < NODES; ++n, p += 12) {
            float xyz[3] = {(float)f + 10.0f * (float)n, -(float)n, 0.5f};
            memcpy(p, xyz, 12u);
        }
    }
}

typedef struct {
    Sf2MoveContextOwnedModel owned;
    Sf2MoveContextOwnedModel *owners[1];
    Sf2MoveContextFightPrepared *prepared[1];
    Sf2MoveContextManager contexts;
    Sf2InputHistory input;
    Sf2FightModel model;
    Sf2MoveUpdateModel *models[1];
    Sf2FightModel *live[1];
    Sf2MoveTrackerRecord records[4];
    Sf2MoveManager manager;
    Sf2MoveEventSlot pool[16];
    const Sf2MoveProducerEvent *events[16], *pending[16];
    Sf2MoveCandidate candidates[4], inner[4];
    Sf2MoveCandidateBuffer buffers[1];
    Sf2MoveInnerInfo info[4];
    Sf2MoveDispatchModel *dispatch[1];
    const Sf2MoveConditionContext *views[1];
    uint32_t work[4], lists[4][8];
    Sf2MoveLiveInterval intervals[8];
    Sf2Vec3 working[(FRAMES + 2) * NODES], curves[2 * NODES];
    Sf2SceneNode nodes[NODES];
    Sf2ModelScene asset;
    Sf2ModelRuntime runtime;
    Sf2MoveNodeScene names;
    Sf2MovePointScene points;
    Sf2Fight fight;
    Sf2MoveUpdateResult results[1];
} World;

/* Shared Moves. */
static Sf2Animation animation;
static Sf2AnimAlignSpec align;
static Sf2ModelAnimationMove fields[2];
static Sf2ModelPlayMove plays[2];
static Sf2MoveSoundAction swish;
static Sf2MoveUpdateAction create;
static Sf2MoveUpdateAction *actions[1];
static Sf2ActionBase bases[1];
static Sf2MoveUpdateMove updates[2];
static Sf2PoseMove poses[2];
static Sf2FightMove moves[2];
static Sf2MoveProducerEventSpec specs[2];
static Sf2MoveProducerMove producers[2];
static const Sf2MoveText swish_name = TEXT("swish5"), strike_names[] = {TEXT("Strike"), TEXT("Controlled")},
    stance_names[] = {TEXT("Stance")}, node_names[NODES] = {TEXT("NPivot"), TEXT("NHeel")};
static const Sf2Interval strike_interval = {0, 1, SF2_INTERVAL_UNINTERRUPT, 0u}, stance_interval = {0, 7, 0u, 0u};
static const Sf2MoveLiveInterval strike_live = {TEXT("Uninterrupt"), SF2_INTERVAL_UNINTERRUPT},
    stance_live = {TEXT("Throwable"), 0u};
static const Sf2MoveText table_intervals[] = {TEXT("SelfUninterrupt"), TEXT("Uninterrupt")};
static const Sf2FightDelay table_delays[] = {{TEXT("Step"), 0u, 0u}, {TEXT("Controlled"), 2u, 10u}};
static const Sf2FightDelays table = {table_intervals, 2u, table_delays, 2u};
static const Sf2MoveAudio audio = {on_sound, 0};

static void build_moves(void)
{
    build_animation();
    (void)sf2_anim_open(&animation, file, sizeof file);
    align = (Sf2AnimAlignSpec){SF2_ALIGN_NODES, SF2_ALIGN_PIVOT, 0u, 0u, 0u, 0u, 1u, 1u, 1u, 0u, 0u, 0.0f, 0.0f, UINT32_MAX};
    memset(&swish, 0, sizeof swish);
    swish.action.base = (Sf2ActionBase){1u, 0u, 2u};
    swish.action.method = SF2_MOVE_ACTION_SOUND;
    swish.names = &swish_name;
    swish.name_count = 1u;
    swish.any_voice = 1u;
    create = (Sf2MoveUpdateAction){{1u, 0u, 2u}, SF2_MOVE_ACTION_CREATE_PLAYER, 9u, 0};
    actions[0] = &swish.action;
    bases[0] = swish.action.base;
    for (uint32_t i = 0u; i < 2u; ++i) {
        memset(&fields[i], 0, sizeof fields[i]);
        fields[i].animation = &animation;
        fields[i].align = &align;
        fields[i].id = i + 1u;
        fields[i].end_frame = FRAMES - 1u;
        fields[i].node_count = NODES;
        fields[i].no_wall_repulsion = 1u;
        fields[i].anchor = SF2_MODEL_ANIM_NONE;
        plays[i] = (Sf2ModelPlayMove){&fields[i], 0u};
        memset(&updates[i], 0, sizeof updates[i]);
        updates[i].select.play = &plays[i];
        memset(&poses[i], 0, sizeof poses[i]);
        poses[i].last_frame = FRAMES - 1u;
        poses[i].intervals = i ? &stance_interval : &strike_interval;
        poses[i].interval_count = 1u;
        memset(&specs[i], 0, sizeof specs[i]);
        specs[i].spec.type = i ? 10u : 2u;                 /* AnimationEnd, KeyPressed */
        specs[i].spec.player = 1u;
        specs[i].id = i + 1u;
        memset(&moves[i], 0, sizeof moves[i]);
        moves[i].update = &updates[i];
        moves[i].pose = &poses[i];
        moves[i].intervals = i ? &stance_live : &strike_live;
        moves[i].names = i ? (Sf2MoveTextList){stance_names, 1u} : (Sf2MoveTextList){strike_names, 2u};
        moves[i].no_mirror_node = 1u;
        memset(&producers[i], 0, sizeof producers[i]);
        producers[i].select = &updates[i].select;
        producers[i].names = moves[i].names;
        producers[i].events = &specs[i];
        producers[i].event_count = 1u;
    }
    updates[0].actions = actions;
    updates[0].action_count = 1u;
    poses[0].actions = bases;
    poses[0].action_count = 1u;
    moves[0].byte_9b = 1u;
}

static Sf2AnimResult build(World *w)
{
    memset(w, 0, sizeof *w);
    heard = 0u;
    static const uint8_t no_links[8];
    w->asset.data = no_links;
    for (uint32_t i = 0u; i < NODES; ++i) w->nodes[i].mass = 1.0f;
    w->runtime.asset = &w->asset;
    w->runtime.nodes = w->nodes;
    w->runtime.node_count = NODES;
    w->runtime.total_mass = (float)NODES;
    w->names = (Sf2MoveNodeScene){node_names, NODES, 0, 0u};
    w->points = (Sf2MovePointScene){&w->names, w->nodes, &w->runtime.com_position, &w->runtime.com_previous};

    sf2_input_history_init(&w->input);
    Sf2MoveContextModel *c = &w->owned.model;
    c->class_kind = 1u;
    c->health_key = 0x12345678u;
    c->health_key_initialized = 1u;
    c->health_words[0] = 0x42c80000u ^ c->health_key;
    c->health_words[1] = encode_checksum(c->health_words[0]);
    c->max_health = 100.0f;
    c->round_stage = 2;
    w->owners[0] = &w->owned;
    w->contexts = (Sf2MoveContextManager){w->owners, 1u, w->prepared, 0u, 1u};

    Sf2MoveUpdateModel *u = &w->model.move.model;
    u->producer.owner = &w->owned;
    u->dispatch.model = &u->producer;
    u->dispatch.move_buckets[2] = (Sf2MoveEventMoveBucket){&producers[0], 1u};
    u->dispatch.move_buckets[5] = (Sf2MoveEventMoveBucket){&producers[1], 1u};
    u->tracker_own = (Sf2MoveTrackerList){w->records, 0u, 20u, 4u};
    w->models[0] = u;
    w->live[0] = &w->model;
    w->buffers[0] = (Sf2MoveCandidateBuffer){w->candidates, 0u, 4u};
    w->manager = (Sf2MoveManager){&w->contexts, w->models, 1u, w->pool, 0u, 16u, w->events, 0u, 16u, w->pending, 0u, 16u,
        {w->buffers, 0u, 1u}, {0, 0u, 0u}, 0u, 1234u, 0, 0,
        {w->dispatch, w->views, w->inner, w->info, w->work, 1u, 4u}};
    const Sf2FightModelStorage storage = {w->working, (FRAMES + 2) * NODES, w->curves, 2 * NODES, w->lists[0], w->lists[1],
        w->lists[2], w->lists[3], w->intervals, 8u};
    const Sf2ModelPhysics physics = {0.4f, 0.2f, 2, 0.0f, 0.0f, 1u, 0u, {0}, 0u};
    w->fight = (Sf2Fight){&w->manager, 0, &audio, &table, w->live, 1u, moves, 2u, 2u, 0u, 1u, 0};
    Sf2AnimResult rc = sf2_fight_model_init(&w->model, &storage, &w->runtime, &w->points, &w->input, &physics, 0u);
    const Sf2FightRing ring = {-100.0f, 100.0f, 100, 30};
    sf2_fight_model_set_ring(&w->model, &ring);
    return rc;
}

static World world, copy;

int main(void)
{
    build_moves();
    World *w = &world;
    CHECK(animation.frame_count == FRAMES);
    CHECK(build(w) == SF2_ANIM_OK);
    CHECK(sf2_fight_frame(0, 0, 0) == SF2_ANIM_ARGUMENT);
    CHECK(sf2_fight_model_init(&copy.model, 0, 0, 0, 0, 0, 0u) == SF2_ANIM_ARGUMENT);

    /* Without a Move: only EveryFrame, the context source is published. */
    CHECK(sf2_fight_frame(&w->fight, w->results, 0) == SF2_ANIM_OK);
    CHECK(!w->model.current && w->manager.counter == 1u && w->owned.model.sign == 1 && !w->owned.model.animation_latch);
    CHECK(w->model.state.prelude.bound_min_bits == 0xc2c80000u && w->owned.model.names.word_264 == 0x42c80000u);
    CHECK(sf2_fight_model_set_pending(&w->fight, &w->model, 3u, 1u, 0u, -1) == SF2_ANIM_ARGUMENT);

    /* The key is dispatched in its frame, the Move starts in the next one. */
    CHECK(sf2_fight_model_input(&w->fight, &w->model, KEY, 1u) == SF2_ANIM_OK);
    CHECK(sf2_fight_model_input(&w->fight, &w->model, KEY, 1u) == SF2_ANIM_OK && w->manager.event_count == 1u);
    CHECK(sf2_fight_frame(&w->fight, w->results, 0) == SF2_ANIM_OK);
    CHECK(w->model.state.pending.move == STRIKE && !w->model.current);
    CHECK(sf2_fight_frame(&w->fight, w->results, 0) == SF2_ANIM_OK);
    CHECK(w->model.current == &moves[0] && !w->model.state.pending.move && w->models[0]->current_move == &updates[0]);
    CHECK(w->owned.model.interval_count == 1u && w->intervals[0].type == SF2_INTERVAL_UNINTERRUPT);
    CHECK(w->owned.model.names.move_names == &moves[0].names && w->owned.model.animation_frame == 1u);

    /* Its Action sounds on source frame 2, the interval ends on the same one
     * and draws the delay from the generator of the selector. */
    uint32_t frames = 0u, rng = w->manager.random_state;
    while (w->model.delay == -1 && frames < 10u) {
        rng = w->manager.random_state;
        CHECK(sf2_fight_frame(&w->fight, w->results, 0) == SF2_ANIM_OK);
        ++frames;
    }
    uint32_t value = sf2_random_scaled(&rng, 8u);
    CHECK(w->model.delay == (int32_t)(value + 3u) && w->manager.random_state == rng);
    CHECK(heard == 1u && w->records[0].f0c == 1.0f && w->records[0].move == &updates[0]);
    CHECK(w->manager.event_count == 1u && w->events[0]->base.type == 12u && w->events[0]->base.interval == &strike_live);

    /* AnimationEnd selects the stance; the frame after it plays it. */
    for (frames = 0u; !w->model.state.pending.move && frames < 12u; ++frames)
        CHECK(sf2_fight_frame(&w->fight, w->results, 0) == SF2_ANIM_OK);
    CHECK(w->model.state.pending.move == STANCE && w->model.ended_9b == 1u);
    CHECK(sf2_fight_frame(&w->fight, w->results, 0) == SF2_ANIM_OK && w->model.current == &moves[1]);

    /* Releasing and pressing again interrupts the stance with live lists. */
    CHECK(w->model.animation.loop.active_count == 1u);
    CHECK(sf2_fight_model_input(&w->fight, &w->model, KEY, 0u) == SF2_ANIM_OK);
    w->input.recent_count = 0u;
    CHECK(sf2_fight_model_input(&w->fight, &w->model, KEY, 1u) == SF2_ANIM_OK);
    CHECK(sf2_fight_frame(&w->fight, w->results, 0) == SF2_ANIM_OK && w->model.state.pending.move == STRIKE);
    copy = *w;                                             /* refusals below restart from here */
    CHECK(sf2_fight_frame(&w->fight, w->results, 0) == SF2_ANIM_OK && w->model.current == &moves[0]);
    CHECK(!w->model.animation.lists_replaced && w->intervals[0].type == SF2_INTERVAL_UNINTERRUPT);

    /* More hits since the last use need the powf decay. */
    w->model.hits = 1u;
    Sf2AnimResult rc = SF2_ANIM_OK;
    for (frames = 0u; rc == SF2_ANIM_OK && frames < 10u; ++frames) rc = sf2_fight_frame(&w->fight, w->results, 0);
    CHECK(rc == SF2_ANIM_UNSUPPORTED && w->records[0].f0c == 1.0f);

    /* An unported frame Action and a full event pool are reported. */
    *w = copy;
    actions[0] = &create;
    for (rc = SF2_ANIM_OK, frames = 0u; rc == SF2_ANIM_OK && frames < 10u; ++frames)
        rc = sf2_fight_frame(&w->fight, w->results, 0);
    CHECK(rc == SF2_ANIM_UNSUPPORTED && w->model.animation.loop.player.frame_id == 2u);
    actions[0] = &swish.action;
    *w = copy;
    w->manager.event_capacity = 1u;
    w->manager.pending_capacity = 1u;
    CHECK(sf2_fight_frame(&w->fight, w->results, 0) == SF2_ANIM_RANGE);

    /* A physics Move and a node that does not exist change nothing. */
    *w = copy;
    w->model.select.physical_move = 1u;
    CHECK(sf2_fight_model_update(&w->fight, &w->model, 0) == SF2_ANIM_UNSUPPORTED);
    w->model.select.physical_move = 0u;
    moves[0].shift_node = (Sf2MoveText)TEXT("Missing");
    const uint32_t updates_before = w->model.animation.loop.player.update_count;
    CHECK(sf2_fight_model_update(&w->fight, &w->model, 0) == SF2_ANIM_UNSUPPORTED);
    CHECK(w->model.animation.loop.player.update_count == updates_before && w->model.state.pending.move == STRIKE);
    moves[0].shift_node = node_names[1];
    CHECK(sf2_fight_model_update(&w->fight, &w->model, 0) == SF2_ANIM_OK && w->model.play_align.shift_model_node == 1u);

    puts("test_fight_cycle: PASS");
    return 0;
}
