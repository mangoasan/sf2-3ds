#include "sf2/move_manager_update.h"

#include <stdio.h>
#include <string.h>

static uint32_t encode_checksum(uint32_t word0)
{
    float f;
    memcpy(&f, &word0, 4u);
    int32_t v;
    if (f != f) v = 0;
    else if (f >= 2147483648.0f) v = 0x7fffffff;
    else if (f <= -2147483648.0f) v = -0x7fffffff - 1;
    else v = (int32_t)f;
    float back = (float)(v >> 4);
    uint32_t bits;
    memcpy(&bits, &back, 4u);
    return ((bits & 0xffu) << 24) | ((bits & 0xff00u) << 8) |
           ((bits & 0xff0000u) >> 8) | ((bits & 0xff000000u) >> 24);
}

static void init_owned(Sf2MoveContextOwnedModel *o, Sf2InputHistory *in, uint32_t actor,
                       const Sf2MoveTextList *anim_list)
{
    memset(o, 0, sizeof(*o));
    sf2_input_history_init(in);
    o->model.input = in;
    o->model.class_kind = 1u;
    o->model.health_key = 0x12345678u;
    o->model.health_key_initialized = 1u;
    uint32_t hp = 0x42c80000u; /* 100.0f */
    o->model.health_words[0] = hp ^ o->model.health_key;
    o->model.health_words[1] = encode_checksum(o->model.health_words[0]);
    o->model.max_health = 100.0f;
    o->model.round_stage = 2;
    o->model.sign = 1;
    o->model.names.move_names = anim_list;
    o->actor = actor;
}

#define CHECK(cond) do { if (!(cond)) { fprintf(stderr, "line %d: %s\n", __LINE__, #cond); return 1; } } while (0)

typedef struct { uint32_t channel; uint32_t id; const void *model; const void *target; } Seen;
typedef struct {
    Seen seen[32];
    uint32_t count;
    Sf2MoveManager *manager;
    uint32_t post_on_channel, post_code;
    uint32_t release_child;
} Log;

static void notify(void *context, Sf2MoveUpdateModel *model, uint32_t channel,
                   Sf2MoveUpdateAction *action, Sf2MoveUpdateModel *target)
{
    Log *log = context;
    if (log->count < 32u) log->seen[log->count] = (Seen){channel, action ? action->id : 0u, model, target};
    ++log->count;
    if (log->release_child && channel == 5u) model->producer.last_child = 0;
    if (log->post_on_channel == channel) {
        Sf2MoveEventPayload p;
        memset(&p, 0, sizeof p);
        p.first = model;
        (void)sf2_move_manager_post(log->manager, log->post_code, &p, 0u);
    }
}

static void event_spec(Sf2MoveProducerEventSpec *s, uint32_t type, uint32_t id)
{
    memset(s, 0, sizeof *s);
    s->spec.type = type;
    s->spec.player = 1u; /* Me */
    s->id = id;
}

int main(void)
{
    Sf2MoveText kick = {"FrontKick", 9u};
    Sf2MoveTextList names = {&kick, 1u};
    Sf2MoveContextOwnedModel owned[2];
    Sf2InputHistory inputs[2];
    init_owned(&owned[0], &inputs[0], 1u, &names);
    init_owned(&owned[1], &inputs[1], 2u, &names);
    const Sf2MoveContextModel *kids[] = {&owned[1].model};
    owned[0].model.children = kids;
    owned[0].model.child_count = 1u;
    owned[1].model.parent = &owned[0].model;

    /* Two event Actions on AnimationEnd, one on Hit, one Sound on Birth. */
    Sf2MoveUpdateAction del = {{4u, 1u, 10u}, SF2_MOVE_ACTION_DELETE, 11u, 0};
    Sf2MoveUpdateAction end = {{1u, 1u, 10u}, SF2_MOVE_ACTION_TRY_ON_END, 12u, 0};
    Sf2MoveUpdateAction frame = {{1u, 0u, 10u}, SF2_MOVE_ACTION_SHAKE_SCREEN, 13u, 0};
    Sf2MoveUpdateAction sound = {{1u, 1u, 14u}, SF2_MOVE_ACTION_SOUND, 14u, 0};
    Sf2MoveUpdateAction *current_actions[] = {&del, &frame, &end, &sound};
    Sf2ModelAnimationMove fields;
    memset(&fields, 0, sizeof fields);
    fields.id = 0x77u;
    Sf2ModelPlayMove play = {&fields, 0u};
    Sf2MoveUpdateMove current;
    memset(&current, 0, sizeof current);
    current.select.play = &play;
    current.actions = current_actions;
    current.action_count = 4u;

    /* Candidate: physical Move on AnimationEnd / KeyPressed. */
    Sf2MoveUpdateMove wanted;
    memset(&wanted, 0, sizeof wanted);
    wanted.select.play = &play;
    wanted.select.physical = 1u;
    wanted.select.ref_a8 = 0x99u;
    wanted.select.word_5c = 0x5cu;
    Sf2MoveProducerEventSpec specs[2];
    event_spec(&specs[0], 10u, 101u);
    event_spec(&specs[1], 2u, 102u);
    Sf2MoveProducerMove move;
    memset(&move, 0, sizeof move);
    move.select = &wanted.select;
    move.names = names;
    move.events = specs;
    move.event_count = 2u;

    /* Trigger on EveryFrame: StopEffect then ZoomEffect. */
    Sf2MoveUpdateAction stop = {{1u, 1u, 0u}, SF2_MOVE_ACTION_STOP_EFFECT, 21u, 0};
    Sf2MoveUpdateAction zoom = {{1u, 1u, 0u}, SF2_MOVE_ACTION_ZOOM_EFFECT, 22u, 0};
    Sf2MoveUpdateAction *trigger_actions[] = {&stop, &zoom};
    Sf2MoveProducerEventSpec tspec;
    event_spec(&tspec, 13u, 201u);
    Sf2MoveUpdateTrigger trigger = {{&tspec, 1u, 0, 0u, 1u}, trigger_actions, 2u};
    const Sf2MoveActionTrigger *triggers[] = {&trigger.trigger};

    Sf2MoveUpdateModel models[2];
    memset(models, 0, sizeof models);
    Sf2MoveSelectState states[2];
    memset(states, 0, sizeof states);
    Sf2MoveTrackerRecord records[2][2];
    memset(records, 0, sizeof records);
    for (uint32_t i = 0u; i < 2u; ++i) {
        models[i].producer.owner = &owned[i];
        models[i].dispatch.model = &models[i].producer;
        models[i].select.state = &states[i];
        models[i].dispatch.move_buckets[5] = (Sf2MoveEventMoveBucket){&move, 1u};
        models[i].dispatch.move_buckets[2] = (Sf2MoveEventMoveBucket){&move, 1u};
        models[i].dispatch.trigger_buckets[10] = (Sf2MoveEventTriggerBucket){triggers, 1u};
        models[i].current_move = &current;
        models[i].tracker_own = (Sf2MoveTrackerList){records[i], 0u, 0u, 2u};
    }
    models[0].producer.last_child = &models[1].producer;
    models[1].producer.parent = &models[0].producer;
    models[0].event_other = &models[1].producer;
    models[1].event_other = &models[0].producer;

    Sf2MoveContextOwnedModel *owned_list[] = {&owned[0], &owned[1]};
    Sf2MoveUpdateModel *model_list[] = {&models[0], &models[1]};
    Sf2MoveContextFightPrepared *contexts[2];
    Sf2MoveContextManager cm = {owned_list, 2u, contexts, 0u, 2u};
    Sf2MoveEventSlot pool[4];
    memset(pool, 0, sizeof pool);
    const Sf2MoveProducerEvent *events[4], *pending[4];
    Sf2MoveCandidate items[2][4];
    Sf2MoveCandidateBuffer buffers[2] = {{items[0], 0u, 4u}, {items[1], 0u, 4u}};
    Sf2MoveActionQueueItem queue[4];
    Sf2MoveDispatchModel *dispatch[2];
    const Sf2MoveConditionContext *conditions[2];
    Sf2MoveCandidate inner_candidates[4];
    Sf2MoveInnerInfo inner_info[4];
    uint32_t inner_work[4];
    Log log;
    memset(&log, 0, sizeof log);
    Sf2MoveManager m;
    memset(&m, 0, sizeof m);
    m.contexts = &cm;
    m.models = model_list;
    m.model_count = 2u;
    m.pool = pool;
    m.pool_capacity = 4u;
    m.events = events;
    m.event_capacity = 4u;
    m.pending = pending;
    m.pending_capacity = 4u;
    m.candidates = (Sf2MoveCandidateTable){buffers, 0u, 2u};
    m.queue = (Sf2MoveActionQueue){queue, 0u, 4u};
    m.counter = 0xffffffffu;
    m.random_state = 12345u;
    m.notify = notify;
    m.notify_context = &log;
    m.scratch = (Sf2MoveUpdateScratch){dispatch, conditions, inner_candidates, inner_info, inner_work, 2u, 4u};
    log.manager = &m;
    Sf2MoveUpdateResult results[2];
    Sf2MoveUpdateStats st;

    /* Posts: source rule, +0x150 target, Strike source, one-late 12. */
    Sf2MoveEventPayload p;
    memset(&p, 0, sizeof p);
    CHECK(sf2_move_manager_post(&m, 10u, &p, 0u) == SF2_ANIM_ARGUMENT);
    p.first = &models[0];
    CHECK(sf2_move_manager_post(&m, 7u, &p, 0u) == SF2_ANIM_ARGUMENT && m.pool_count == 0u);
    p.second = &models[1];
    CHECK(sf2_move_manager_post(&m, 10u, &p, 0x100u) == SF2_ANIM_OK);
    CHECK(sf2_move_manager_post(&m, 13u, &p, 0u) == SF2_ANIM_OK);
    CHECK(sf2_move_manager_post(&m, 12u, &p, 0u) == SF2_ANIM_OK);
    CHECK(m.event_count == 2u && m.pending_count == 1u && m.pool_count == 3u);
    CHECK(events[0]->source == &models[0].producer && events[0]->target == &models[1].producer);
    CHECK(events[0]->base.chained == 0u);

    /* Event Actions before Trigger Actions, then selection; a post made by
     * the event Action is lost, the pending 12 rotates in. */
    log.post_on_channel = 14u;
    log.post_code = 1u;
    CHECK(sf2_move_manager_update(&m, 0, results, &st) == SF2_ANIM_OK);
    CHECK(log.count == 4u);
    CHECK(log.seen[0].channel == 5u && log.seen[0].model == &models[0] && log.seen[0].target == &models[1]);
    CHECK(log.seen[1].channel == 14u && log.seen[1].id == 0u);
    CHECK(log.seen[2].channel == 8u && log.seen[2].id == 21u && stop.linked_model == &models[0]);
    CHECK(log.seen[3].channel == 17u && log.seen[3].id == 22u && zoom.linked_model == 0);
    CHECK(st.events_lost == 1u && st.events_released == 3u && st.events_rotated == 1u && !st.events_overwritten);
    CHECK(m.event_count == 1u && events[0]->base.type == 12u && m.pending_count == 0u && m.queue.count == 0u);
    CHECK(m.pool_count == 4u && !pool[0].used && !pool[1].used && pool[2].used && !pool[3].used);
    CHECK(m.counter == 0u && models[0].word_224 == 0u);
    CHECK(models[0].tracker_own.count == 1u && records[0][0].move == &current && models[0].tracker_own.capacity == 1u);
    CHECK(results[0].outcome == SF2_MOVE_UPDATE_SELECTED && states[0].physical_move == 0x77u);
    CHECK(states[0].word_228 == 10u && states[0].word_22c == 0x5cu && models[0].dispatch.word_22c == 0x5cu);
    CHECK(results[1].outcome == SF2_MOVE_UPDATE_SKIPPED && m.random_state != 12345u);

    /* Post during Trigger delivery survives unless 12 is pending. */
    log.count = 0u;
    log.post_on_channel = 17u;
    CHECK(sf2_move_manager_post(&m, 13u, &p, 0u) == SF2_ANIM_OK && pool[0].used);
    CHECK(sf2_move_manager_update(&m, 0, results, &st) == SF2_ANIM_OK);
    CHECK(st.events_released == 2u && m.event_count == 1u && events[0]->base.type == 1u && m.counter == 1u);
    CHECK(sf2_move_manager_post(&m, 13u, &p, 0u) == SF2_ANIM_OK);
    CHECK(sf2_move_manager_post(&m, 12u, &p, 0u) == SF2_ANIM_OK);
    CHECK(sf2_move_manager_update(&m, 0, results, &st) == SF2_ANIM_OK);
    CHECK(st.events_overwritten == 1u && m.event_count == 1u && events[0]->base.type == 12u);
    uint32_t used = 0u;
    for (uint32_t i = 0u; i < m.pool_count; ++i) used += pool[i].used;
    CHECK(used == 2u); /* the overwritten event leaks its slot */

    /* Chained KeyPressed: one draw, inner selector applies nothing. */
    memset(pool, 0, sizeof pool);
    m.pool_count = m.event_count = 0u;
    log.post_on_channel = 0xffffffffu;
    uint32_t rng = m.random_state;
    memset(states, 0, sizeof states);
    CHECK(sf2_move_manager_post(&m, 2u, &p, 1u) == SF2_ANIM_OK);
    CHECK(sf2_move_manager_update(&m, 0, results, &st) == SF2_ANIM_OK);
    CHECK(results[0].outcome == SF2_MOVE_UPDATE_INNER_IDLE && results[0].inner.kept == 2u);
    CHECK(m.random_state != rng && states[0].physical_move == 0u && states[0].word_22c == 0u);

    /* Unsupported event Action: refused before payloads and the draw. */
    log.count = 0u;
    rng = m.random_state;
    uint32_t counter = m.counter;
    CHECK(sf2_move_manager_post(&m, 10u, &p, 0u) == SF2_ANIM_OK);
    CHECK(sf2_move_manager_post(&m, 14u, &p, 0u) == SF2_ANIM_OK);
    CHECK(sf2_move_manager_update(&m, 0, results, &st) == SF2_ANIM_UNSUPPORTED);
    CHECK(log.count == 0u && m.random_state == rng && m.counter == counter && m.event_count == 2u);

    /* Enemy refusal before writes; capacities. */
    m.event_count = 0u;
    owned[0].model.enemy = &owned[1].model;
    states[0].word_228 = 0x1234u;
    CHECK(sf2_move_manager_update(&m, 0, results, &st) == SF2_ANIM_UNSUPPORTED && states[0].word_228 == 0x1234u);
    owned[0].model.enemy = 0;
    m.scratch.model_capacity = 1u;
    CHECK(sf2_move_manager_update(&m, 0, results, &st) == SF2_ANIM_RANGE);
    m.scratch.model_capacity = 2u;
    memset(pool, 0, sizeof pool);
    m.pool_count = 0u;
    for (uint32_t i = 0u; i < 4u; ++i) CHECK(sf2_move_manager_post(&m, 13u, &p, 0u) == SF2_ANIM_OK);
    CHECK(sf2_move_manager_post(&m, 13u, &p, 0u) == SF2_ANIM_RANGE);
    CHECK(sf2_move_manager_post(&m, 12u, &p, 0u) == SF2_ANIM_RANGE && m.pending_count == 0u);

    /* Tracker: fold, capacity doubling clears +0x18 of the copied records. */
    Sf2MoveTrackerRecord r[3];
    memset(r, 0, sizeof r);
    Sf2MoveTrackerList list = {r, 0u, 0u, 3u};
    CHECK(sf2_move_tracker_fold(&list, &current) == SF2_ANIM_OK && list.capacity == 1u);
    r[0].f04 = 1.5f; r[0].f08 = 2.0f; r[0].f0c = 7.0f; r[0].f10 = -1.0f; r[0].f14 = 4.0f; r[0].word_18 = 9u;
    CHECK(sf2_move_tracker_fold(&list, &current) == SF2_ANIM_OK && r[0].f08 == 3.5f && r[0].f14 == 3.0f);
    CHECK(r[0].f04 == 0.0f && r[0].f10 == 0.0f && r[0].f0c == 7.0f && r[0].word_18 == 9u);
    CHECK(sf2_move_tracker_fold(&list, &wanted) == SF2_ANIM_OK && list.capacity == 2u && r[0].word_18 == 0u);
    r[0].word_18 = 5u;
    CHECK(sf2_move_tracker_fold(&list, 0) == SF2_ANIM_OK && list.capacity == 4u && r[0].word_18 == 0u);
    Sf2MoveUpdateMove other = wanted;
    CHECK(sf2_move_tracker_fold(&list, &other) == SF2_ANIM_RANGE && list.count == 3u);

    puts("test_move_manager_update: PASS");
    return 0;
}
