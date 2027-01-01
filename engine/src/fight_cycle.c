#include "sf2/fight_cycle.h"
#include "sf2/battle_rules.h"
#include "sf2/fight_ai.h"
#include "sf2/fight_child.h"
#include "sf2/fight_hit.h"
#include "sf2/fight_round.h"
#include "sf2/fight_triggers.h"
#include "sf2/fight_weapon.h"
#include "sf2/random.h"

#include <string.h>

/* SF2 1.9.38 Fight update 0x4a4165f4 up to the return of 0x4a489fa0 and the
 * whole ModelObject update 0x4a49b21c, with and without an enemy.
 * Freestanding, deterministic, zero heap allocation. */

#define FRAME_SENTINEL 2000000000u

/* Context of the pose observer during one model update. */
typedef struct {
    const Sf2Fight *fight;
    const Sf2FightEnemies *enemies;
    const struct Sf2FightHits *hits;
    struct Sf2FightRound *round;
    struct Sf2FightAi *ai;
    Sf2FightModel *model;
    Sf2AnimResult rc;       /* first refusal of a listener */
    uint32_t *factor;       /* 0x4a8f414c as the pose loop of this update reads it, or NULL */
} Listener;

static int same_text(const Sf2MoveText *a, const Sf2MoveText *b)
{
    return a->length == b->length && (!a->length || !memcmp(a->data, b->data, a->length));
}

static int same_name(const Sf2MoveText *a, const char *name, uint32_t length)
{
    return a->length == length && !memcmp(a->data, name, length);
}

static float from_bits(uint32_t bits)
{
    float value;
    memcpy(&value, &bits, sizeof(value));
    return value;
}

static uint32_t to_bits(float value)
{
    uint32_t bits;
    memcpy(&bits, &value, sizeof(bits));
    return bits;
}

static const Sf2FightHitModel *hit_model(const Sf2Fight *fight, const struct Sf2FightHits *hits, const void *model)
{
    for (uint32_t i = 0u; i < fight->model_count; ++i)
        if ((const void *)fight->models[i] == model) return sf2_fight_hit_model_of(fight, hits, i);
    return NULL;
}

/* Number of a model among Sf2Fight.models, where a round has both. */
static uint32_t number_of(const Sf2Fight *fight, const Sf2FightModel *m)
{
    uint32_t i = 0u;
    while (i < fight->model_count && fight->models[i] != m) ++i;
    return i;
}

static const Sf2FightMove *move_of(const Sf2Fight *fight, uint32_t id)
{
    return id && id <= fight->move_count ? &fight->moves[id - 1u] : NULL;
}

/* The words 0x4a4853d0 reads from the live members. */
static void publish(Sf2FightModel *m)
{
    Sf2MoveContextModel *c = &m->move.model.producer.owner->model;
    const Sf2PoseLoop *loop = &m->animation.loop;
    c->names.physics_active = m->state.gates.physics_active;
    c->names.move_names = m->current ? &m->current->names : NULL;
    c->names.word_260 = m->state.prelude.limit_min_bits;
    c->names.word_264 = m->state.prelude.limit_max_bits;
    c->intervals = m->storage.live;
    c->interval_count = m->current ? loop->active_count : 0u;
    for (uint32_t i = 0u; i < c->interval_count; ++i)
        m->storage.live[i] = m->current->intervals[m->storage.active[i]];
    c->sign = (int32_t)(int8_t)(uint8_t)(uint32_t)loop->wall.facing;
    c->animation_latch = loop->player.playing & 0xffu;
    c->animation_frame = m->animation.pivot_node == SF2_MODEL_ANIM_NONE ? 0u : m->animation.pivot_node + 1u;
    c->physics_frame = (int32_t)m->state.members.visual_word_34;
}

static Sf2AnimResult observe(const Sf2Fight *fight, Sf2FightModel *m, uint32_t channel,
                             const Sf2MoveLiveInterval *interval)
{
    Sf2MoveEventPayload payload = {0};
    payload.first = &m->move.model;
    payload.interval = interval;
    return sf2_move_manager_observe(fight->manager, &m->move.model, channel, &payload, NULL);
}

static Sf2MoveTrackerList *root_tracker(Sf2FightModel *m)
{
    const Sf2MoveProducerModel *root = &m->move.model.producer;     /* +0x620 chain */
    while (root->parent) root = root->parent;
    return &((Sf2MoveUpdateModel *)(uintptr_t)root)->tracker_own;
}

/* move is the first member: producer -> Sf2FightModel. */
static Sf2FightModel *enemy_of(const Sf2FightModel *m)
{
    const Sf2MoveUpdateModel *u = &m->move.model;
    return u->producer.owner->model.enemy && u->event_other ? (Sf2FightModel *)(uintptr_t)u->event_other : NULL;
}

/* 0x4a6af3f0, then 0x4a6af47c -> 0x4a20f008: the first Delay whose Animation
 * is one of the Move names; 0 without one. */
static void draw_delay(const Sf2Fight *fight, Sf2FightModel *m, const Sf2MoveText *interval)
{
    const Sf2FightDelays *table = fight->delays;
    uint32_t i = 0u;
    while (i < table->interval_count && !same_text(&table->intervals[i], interval)) ++i;
    if (i == table->interval_count || !m->current) return;
    m->delay = 0;
    for (uint32_t d = 0u; d < table->delay_count; ++d) {
        const Sf2FightDelay *row = &table->delays[d];
        for (uint32_t n = 0u; n < m->current->names.count; ++n) {
            if (!same_text(&row->animation, &m->current->names.items[n])) continue;
            uint32_t value = sf2_random_scaled(&fight->manager->random_state, row->max - row->min);
            m->delay = (int32_t)(value + row->min + 1u);
            return;
        }
    }
}

/* ModelObject listeners of ModelAnimation channels 0..4. */
/* 0x4a4a0598(root+0x638, kind, move): one more use. */
static Sf2AnimResult count_use(const Sf2Fight *fight, const struct Sf2FightHits *hits, Sf2MoveTrackerList *list,
                               const Sf2MoveUpdateMove *move, const Sf2FightModel *root)
{
    if (!hits) return sf2_move_tracker_count(list, move, root->hits);
    const Sf2FightHitModel *h = hit_model(fight, hits, root);
    return h ? sf2_move_tracker_use(list, move, root->hits, h->half_life) : SF2_ANIM_ARGUMENT;
}

static Sf2AnimResult listen(const Sf2Fight *fight, const Sf2FightEnemies *enemies, const struct Sf2FightHits *hits,
                            struct Sf2FightRound *round, struct Sf2FightAi *ai, Sf2FightModel *m, uint32_t channel,
                            uint32_t payload,
                            const uint32_t *actions, uint32_t count)
{
    const Sf2MoveEnemies *relation = enemies ? &enemies->move : NULL;
    const Sf2MoveUpdateModel *their_root = NULL;
    Sf2MoveTrackerList *theirs = NULL;
    Sf2FightTriggers *triggers = sf2_fight_is_child(m) ? NULL : sf2_fight_triggers_of(fight->perks);
    Sf2AnimResult rc = SF2_ANIM_OK;
    if (channel == SF2_MODEL_ANIM_EVENT_PLAYED) {               /* 0x4a494548 */
        m->member_word_20 = 0u;
        m->current = move_of(fight, payload);
        m->move.model.current_move = m->current->update;
        if (round) sf2_fight_round_move_started(round);
        if (triggers) rc = sf2_fight_triggers_animation(triggers, m, 0u);       /* 0x4a40e964, before the manager */
        if (rc == SF2_ANIM_OK) rc = observe(fight, m, 2u, NULL);
        Sf2FightModel *enemy = enemies && !m->move.model.producer.parent ? enemy_of(m) : NULL;
        if (rc == SF2_ANIM_OK && enemy && ai) rc = sf2_fight_ai_started(ai, fight, enemies, hits, number_of(fight, m));
        if (enemy) enemy->delay = 0;                            /* 4a494624 */
        return rc;
    }
    if (!m->current) return SF2_ANIM_ARGUMENT;
    switch (channel) {
    case SF2_POSE_EVENT_ANIMATION_END:                          /* 0x4a4944b0 */
        if (m->current->byte_9b) m->ended_9b = 1u;
        rc = sf2_move_enemy_tracker(fight->manager, relation, &m->move.model, &theirs, NULL);
        if (rc == SF2_ANIM_OK && theirs) rc = sf2_move_tracker_fold(theirs, m->current->update);
        if (rc == SF2_ANIM_OK) rc = sf2_move_tracker_fold(root_tracker(m), m->current->update);
        if (rc == SF2_ANIM_OK && triggers) rc = sf2_fight_triggers_animation(triggers, m, 1u);      /* 0x4a40ebe4: the Perks, then the stage */
        if (rc == SF2_ANIM_OK && round) rc = sf2_fight_round_move_ended_model(round, m);
        return rc == SF2_ANIM_OK ? observe(fight, m, 3u, NULL) : rc;
    case SF2_POSE_EVENT_INTERVAL_START:                         /* 0x4a4940a0 */
        rc = round ? sf2_fight_round_interval_model(round, m, payload, 1u) : SF2_ANIM_OK;
        if (rc != SF2_ANIM_OK) return rc;
        return observe(fight, m, 0u, &m->current->intervals[payload]);
    case SF2_POSE_EVENT_INTERVAL_END: {                         /* 0x4a494194 */
        const Sf2MoveLiveInterval *interval = &m->current->intervals[payload];
        rc = round ? sf2_fight_round_interval_model(round, m, payload, 0u) : SF2_ANIM_OK;
        if (rc == SF2_ANIM_OK) rc = observe(fight, m, 1u, interval);
        if (rc != SF2_ANIM_OK) return rc;
        draw_delay(fight, m, &interval->name);
        if (!same_name(&interval->name, "Uninterrupt", 11u)) return SF2_ANIM_OK;
        rc = sf2_move_enemy_tracker(fight->manager, relation, &m->move.model, &theirs, &their_root);
        if (rc == SF2_ANIM_OK && theirs)
            rc = count_use(fight, hits, theirs, m->current->update, (const Sf2FightModel *)(const void *)their_root);
        if (rc != SF2_ANIM_OK) return rc;
        return count_use(fight, hits, root_tracker(m), m->current->update, fight->models[sf2_fight_is_child(m) ? sf2_fight_root(fight, m) : number_of(fight, m)]);
    }
    default: {                                                  /* 0x4a49446c */
        const Sf2MoveUpdateMove *move = m->current->update;
        uint32_t from = 0u;
        for (uint32_t i = 0u; actions && i < count; ++i) {      /* CreatePlayer and AddBullets in their place among the others */
            if (actions[i] >= move->action_count) continue;
            const Sf2MoveUpdateAction *action = move->actions[actions[i]];
            const Sf2MoveSoundAction *more = (const Sf2MoveSoundAction *)(const void *)action;      /* every Action of a pack is one */
            const uint32_t spends = action->method == SF2_MOVE_ACTION_ADD_BULLETS && more->looped;
            if (!spends && (!fight->children || action->method != SF2_MOVE_ACTION_CREATE_PLAYER)) continue;
            rc = i == from ? SF2_ANIM_OK : sf2_move_manager_run_actions_enemies(fight->manager, &m->move.model, move->actions,
                move->action_count, actions + from, i - from, fight->audio, relation, NULL);
            if (rc == SF2_ANIM_OK && spends) {                  /* 0x4a496dd0: the count of magic charges +0x6f0 */
                int32_t *held = &m->move.model.producer.owner->model.bullets[0];
                *held = (int32_t)((uint32_t)*held + more->name_count);
            } else if (rc == SF2_ANIM_OK) rc = sf2_fight_child_create(fight->children, m, action);
            if (rc != SF2_ANIM_OK) return rc;
            from = i + 1u;
        }
        if (from && from == count) return SF2_ANIM_OK;
        return sf2_move_manager_run_actions_enemies(fight->manager, &m->move.model, move->actions, move->action_count,
                                                    from ? actions + from : actions, count - from, fight->audio, relation, NULL);
    }
    }
}

static void on_event(void *context, Sf2PoseLoop *loop, uint32_t channel, uint32_t payload,
                     const uint32_t *actions, uint32_t count)
{
    Listener *l = context;
    (void)loop;
    if (l->rc == SF2_ANIM_OK) 
        l->rc = listen(l->fight, l->enemies, l->hits, l->round, l->ai, l->model, channel, payload, actions, count);
    /* 4a44dfa4: read when the curve is made. The last strike of a child that
     * flies on ends the slow motion between its started Move and that curve. */
    if (l->factor) *l->factor = l->fight->factor;
}

Sf2AnimResult sf2_fight_model_init(Sf2FightModel *m, const Sf2FightModelStorage *storage,
    Sf2ModelRuntime *runtime, const Sf2MovePointScene *points, Sf2InputHistory *input,
    const Sf2ModelPhysics *physics, uint32_t child)
{
    if (!m || !storage || !runtime || !points || !points->names || !input || !physics ||
        !m->move.model.producer.owner || !storage->working || !storage->curves || !storage->active ||
        !storage->ending || !storage->edges || !storage->actions || !storage->live || !storage->list_capacity ||
        points->names->node_count != runtime->node_count)
        return SF2_ANIM_ARGUMENT;
    Sf2MoveVoicedModel move = m->move;
    memset(m, 0, sizeof(*m));
    m->move = move;
    m->storage = *storage;
    m->runtime = runtime;
    m->points = points;
    m->physics = *physics;

    Sf2PoseLoop *loop = &m->animation.loop;                     /* 0x4a44ce20 */
    loop->wall.facing = 1;
    loop->player.phase_counter = -3;
    loop->player.frame_id = FRAME_SENTINEL;
    loop->player.step.sample_index = FRAME_SENTINEL;
    loop->player.step.inverse_factor = 1.0f;
    loop->player.mode = child ? 1u : 0u;
    m->animation.pivot_node = SF2_MODEL_ANIM_NONE;
    m->working = (Sf2AnimWorking){storage->working, 0u, runtime->node_count, 0u, 0u};
    m->state.pending.frame = -1;                                /* 0x4a49b8d8 */
    m->state.prelude.idle_countdown = -1;
    m->state.gates = (Sf2ModelFrameGates){1u, 1u, 0u, 0u};
    m->delay = -1;

    const uint32_t capacity = storage->list_capacity;
    m->scene = (Sf2ModelAnimationScene){runtime->nodes, runtime->node_count, runtime->mirror_pairs,
        runtime->mirror_pair_count, storage->working, storage->working_capacity, NULL, NULL};
    m->buffers = (Sf2PoseBuffers){storage->active, capacity, storage->ending, capacity,
        storage->edges, capacity, storage->actions, capacity};
    m->view = (Sf2PoseModelView){runtime, SF2_MODEL_NODE_NONE};
    m->observer.on_event = on_event;
    m->target = (Sf2ModelPlayTarget){&m->animation, &m->working, &m->scene, &m->buffers, &m->observer};
    m->play = (Sf2ModelPlayMove){&m->play_fields, 0u};
    m->move.model.select = (Sf2MoveSelectModel){&m->state.pending, &m->target, &m->select};
    m->move.model.current_move = NULL;

    Sf2MoveContextModel *source = &m->move.model.producer.owner->model;
    source->input = input;
    source->names.physics_names = (Sf2MoveTextList){NULL, 0u};
    source->names.field_3f8 = points;
    publish(m);
    return SF2_ANIM_OK;
}

void sf2_fight_model_set_ring(Sf2FightModel *m, const Sf2FightRing *ring)
{
    if (!m || !ring) return;
    Sf2AnimWall *wall = &m->animation.loop.wall;
    m->state.prelude.limit_min_bits = m->state.prelude.bound_min_bits = to_bits(ring->left);
    m->state.prelude.limit_max_bits = m->state.prelude.bound_max_bits = to_bits(ring->right);
    wall->margin_at_d0 = ring->margin_d0;
    wall->margin_at_d4 = ring->margin_d4;
    wall->wall_at_e0 = ring->left;
    wall->wall_at_e4 = ring->right;
    publish(m);
}

Sf2AnimResult sf2_fight_model_set_pending(const Sf2Fight *fight, Sf2FightModel *m, uint32_t move,
    uint32_t sign, uint32_t resume, int32_t frame)
{
    if (!fight || !m) return SF2_ANIM_ARGUMENT;
    const Sf2FightMove *f = move_of(fight, move);
    if (!f || !f->update) return SF2_ANIM_ARGUMENT;
    Sf2ModelSetPendingResult result;
    return sf2_model_object_set_pending(&m->state.pending, &m->target, f->update->select.play, sign, resume, frame,
                                        &result);
}

Sf2AnimResult sf2_fight_model_input(const Sf2Fight *fight, Sf2FightModel *m, uint32_t button, uint32_t pressed)
{
    if (!fight || !fight->manager || !m || !m->move.model.producer.owner) return SF2_ANIM_ARGUMENT;
    Sf2InputHistory *input = m->move.model.producer.owner->model.input;
    Sf2InputNotification note;
    Sf2AnimResult rc = pressed ? sf2_input_history_press(input, button, &note) :
        sf2_input_history_release(input, button, &note);
    if (rc != SF2_ANIM_OK || !note.emitted) return rc;
    return observe(fight, m, 10u + note.channel, NULL);
}

/* Index in the scene vector +0x1c, or the node count. */
static uint32_t node_named(const Sf2FightModel *m, const Sf2MoveText *name)
{
    const Sf2MoveNodeScene *scene = m->points->names;
    uint32_t i = 0u;
    while (i < scene->node_count && !same_text(&scene->names[i], name)) ++i;
    return i;
}

/* The Move as 0x4a4511a4 will read it: node words of the shared MoveInfo as
 * they are now, names looked up in the scene of this model. */
static Sf2AnimResult prepare_play(Sf2FightModel *m, const Sf2FightMove *f)
{
    const Sf2ModelPlayMove *play = f->update ? f->update->select.play : NULL;
    if (!play || !play->fields || !play->fields->align || !f->pose) return SF2_ANIM_ARGUMENT;
    m->play_fields = *play->fields;
    m->play_align = *play->fields->align;
    m->play_fields.align = &m->play_align;
    m->play.byte_9c = play->byte_9c;
    if (f->nodes) {
        m->play_align.source_node = (uint32_t)f->nodes->pivot;
        m->play_align.source_mirror_node = (uint32_t)f->nodes->pivot_mirror;
        m->play_align.target_node = (uint32_t)f->nodes->position;
        m->play_align.target_mirror_node = (uint32_t)f->nodes->position_mirror;
    }
    const uint32_t count = m->points->names->node_count;
    m->play_fields.anchor = SF2_MODEL_ANIM_NONE;
    if (!f->no_mirror_node) {
        uint32_t node = node_named(m, &f->mirror_node);
        m->play_fields.anchor = node < count ? node : SF2_MODEL_ANIM_ANCHOR_MISSING;
    }
    m->play_align.shift_model_node = SF2_MODEL_ANIM_NONE;
    if (f->shift_node.length) {
        m->play_align.shift_model_node = node_named(m, &f->shift_node);
        if (m->play_align.shift_model_node == count) return SF2_ANIM_UNSUPPORTED;
    }
    Sf2AnimStep *step = &m->animation.loop.player.step;
    step->turn = f->rotation;
    step->turn_node = 0u;
    if (f->rotation) {
        const Sf2MoveText pivot = {SF2_FIGHT_ROTATION_NODE, sizeof(SF2_FIGHT_ROTATION_NODE) - 1u};
        const uint32_t node = node_named(m, &pivot);
        if (node == count || node > UINT8_MAX) return SF2_ANIM_UNSUPPORTED;
        step->turn_node = (uint8_t)node;
    }
    return SF2_ANIM_OK;
}

void sf2_fight_model_stop(Sf2FightModel *m)
{
    Sf2PoseLoop *loop = &m->animation.loop;
    loop->wall.facing = 1;
    loop->player.frame_id = FRAME_SENTINEL;
    loop->player.playing = 0u;
    loop->player.pending_end = 0u;
    loop->player.first_frame = 0u;
    loop->player.groups = 0u;
    loop->player.working_index = 0u;
    loop->player.step.sample_index = FRAME_SENTINEL;
    m->animation.pivot_id = 0u;
    m->animation.pivot_node = SF2_MODEL_ANIM_NONE;
    m->working.frame_count = 0u;
}

/* The frame in which a weapon falls: 0x4a49aff0 runs between the started Move
 * (0x4a494c18) and the rest of the update, so the two halves run one by one. */
static Sf2AnimResult play_then_drop(const Sf2Fight *fight, struct Sf2FightHits *hits, struct Sf2FightAi *ai,
                                    struct Sf2FightWeapons *weapons, Sf2FightModel *m, uint32_t starts)
{
    if (starts) {
        if (!m->play_fields.animation->frame_count) return SF2_ANIM_UNSUPPORTED;
        Sf2ModelPlayResult played;
        m->animation.lists_replaced = 1u;                   /* as in sf2_model_update_frame: the pose loop follows */
        Sf2AnimResult rc = sf2_model_object_pending_play(&m->state.pending, &m->state.gates, &m->state.members, &m->target,
                                                         &m->play, &played);
        m->animation.lists_replaced = 0u;
        if (rc != SF2_ANIM_OK) return rc;
        if (m->state.pending.move) return SF2_ANIM_UNSUPPORTED;
        m->state.prelude.key_latch = 0u;                    /* 4a49b3c8: not looked at behind a started Move */
    }
    return sf2_fight_weapon_lose(weapons, fight, hits, ai, number_of(fight, m));
}

/* 0x4a4a1138, the first Move of a child: the pose runs once right behind the
 * start, and once more in the rest of the update. */
static Sf2AnimResult play_first(const Sf2Fight *fight, struct Sf2FightAi *ai, Sf2FightModel *m, const Sf2FightMove *move)
{
    if (!m->play_fields.animation->frame_count) return SF2_ANIM_UNSUPPORTED;
    const uint32_t other = sf2_fight_root(fight, m) ^ 1u;
    if (ai && ai->minds[other].tactic && ai->minds[other].table) ai->minds[other].table->wait = 1;       /* 0x4a495f14 */
    Sf2ModelPlayResult played;
    m->animation.lists_replaced = 1u;
    Sf2AnimResult rc = sf2_model_object_pending_play(&m->state.pending, &m->state.gates, &m->state.members, &m->target, &m->play, &played);
    m->animation.lists_replaced = 0u;
    if (rc != SF2_ANIM_OK) return rc;
    if (m->state.pending.move) return SF2_ANIM_UNSUPPORTED;
    return sf2_pose_loop_update(&m->animation.loop, &m->working, m->runtime->nodes, m->runtime->node_count, m->storage.curves,
                                m->storage.curve_capacity, fight->factor, 0u, move->pose, &m->view, &m->buffers, &m->observer);
}

Sf2FightMeter sf2_fight_meter;

static Sf2AnimResult update_model(const Sf2Fight *fight, const Sf2FightEnemies *enemies, struct Sf2FightHits *hits,
                                  struct Sf2FightRound *round, struct Sf2FightAi *ai, struct Sf2FightWeapons *weapons, Sf2FightHitModel *hit,
                                  Sf2FightModel *m, Sf2ModelUpdateResult *result)
{
    static const Sf2PoseMove no_move = {0};
    if (!fight || !fight->manager || !fight->audio || !fight->delays || (!fight->moves && fight->move_count) ||
        !m || !m->runtime || !m->move.model.producer.owner)
        return SF2_ANIM_ARGUMENT;
    if (m->select.physical_move && !hit) return SF2_ANIM_UNSUPPORTED;   /* 4a49b228: 0x4a4950d4 */
    if (m->select.physical_move) m->state.pending.move = 0u;            /* 4a49b270, dropped unread */
    const Sf2FightMove *pending = NULL;
    if (m->state.pending.move) {
        pending = move_of(fight, m->state.pending.move);
        if (!pending) return SF2_ANIM_RANGE;
        Sf2AnimResult rc = prepare_play(m, pending);
        if (rc != SF2_ANIM_OK) return rc;
    }

    if (hit) {
        Sf2AnimResult rc = sf2_fight_hit_model_enter(fight, m, hit, pending != NULL);
        if (rc != SF2_ANIM_OK) return rc;
    }

    Listener listener = {fight, enemies, hits, round, ai, m, SF2_ANIM_OK, NULL};
    m->observer.context = &listener;
    if (weapons && hits && !m->state.prelude.idle_animation && !m->state.prelude.idle_countdown) {     /* 4a49b2a4 */
        Sf2AnimResult dropped = play_then_drop(fight, hits, ai, weapons, m, pending != NULL);
        pending = NULL;
        m->state.prelude.idle_countdown = -1;               /* 4a49b2b8 */
        if (dropped != SF2_ANIM_OK || listener.rc != SF2_ANIM_OK) {
            m->observer.context = NULL;
            return listener.rc != SF2_ANIM_OK ? listener.rc : dropped;
        }
    }
    if (pending && sf2_fight_is_child(m) && sf2_fight_child_starts(m)) {
        Sf2AnimResult rc = play_first(fight, ai, m, pending);
        pending = NULL;
        m->state.prelude.key_latch = 0u;                    /* 4a49b3c8 */
        if (rc != SF2_ANIM_OK || listener.rc != SF2_ANIM_OK) {
            m->observer.context = NULL;
            return listener.rc != SF2_ANIM_OK ? listener.rc : rc;
        }
    }
    const Sf2ModelFrameAnimation frame = {&m->animation.loop, &m->working, m->runtime->nodes, m->runtime->node_count,
        m->storage.curves, m->storage.curve_capacity, m->runtime->shock_mode ? SF2_ANIM_SKIP_SHOCKED_BODY : 0u,
        m->current ? m->current->pose : &no_move, &m->view, &m->buffers, &m->observer};
    Sf2ModelUpdateInputs inputs = {&m->target, &frame, pending ? &m->play : NULL,
        pending ? pending->pose : NULL, m->runtime->nodes, m->runtime->node_count, fight->frame_time_bits,
        fight->factor, m->move.model.producer.owner->model.input};
    listener.factor = &inputs.current_factor;
    Sf2ModelUpdateResult own;
    Sf2AnimResult rc = sf2_model_update_frame(&m->state, &inputs, result ? result : &own);
    m->observer.context = NULL;
    if (listener.rc != SF2_ANIM_OK) return listener.rc;
    if (rc != SF2_ANIM_OK) return rc;

    /* 4a49b310: the root's +0x690, 4a49b324: 0x4a49f8e8 behind +0x628. */
    if (hit) (void)sf2_hit_combo_tick(sf2_fight_is_child(m) ? &hits->models[sf2_fight_root(fight, m)].combo : &hit->combo, hits->settings);
    Sf2ModelPhysics *physics = &m->physics;
    physics->left_wall = from_bits(m->state.prelude.bound_min_bits);
    physics->right_wall = from_bits(m->state.prelude.bound_max_bits);
    physics->ragdoll_active = m->state.gates.physics_active;
    physics->physics_frames = m->state.members.visual_word_34;
    if (fight->factor) physics->time_scale = fight->factor;     /* 0x4a8f414c, after the listeners */
    const uint32_t begun = sf2_fight_meter.clock ? sf2_fight_meter.clock() : 0u;
    if (sf2_model_scene_physics_step(m->runtime, physics) != SF2_SCENE_OK ||
        sf2_model_scene_update_com(m->runtime) != SF2_SCENE_OK ||           /* 4a49b330 */
        sf2_model_scene_update_macros(m->runtime) != SF2_SCENE_OK)          /* 4a49b338 */
        return SF2_ANIM_ARGUMENT;
    if (sf2_fight_meter.clock) sf2_fight_meter.body += sf2_fight_meter.clock() - begun;
    m->state.members.visual_word_34 = physics->physics_frames;
    Sf2FightTriggers *triggers = sf2_fight_is_child(m) ? NULL : sf2_fight_triggers_of(fight->perks);      /* a child has no Perks */
    if (triggers && (rc = sf2_fight_triggers_every_frame(triggers, m)) != SF2_ANIM_OK) return rc;   /* 0x4a40eff8, before the manager */
    rc = observe(fight, m, 4u, NULL);                           /* 4a49b360 */
    publish(m);
    if (triggers && rc == SF2_ANIM_OK) sf2_fight_triggers_regenerate(triggers, m);      /* 4a49b374 */
    return rc;
}

Sf2AnimResult sf2_fight_model_update(const Sf2Fight *fight, Sf2FightModel *m, Sf2ModelUpdateResult *result)
{
    if (m && m->move.model.producer.owner && m->move.model.producer.owner->model.enemy) return SF2_ANIM_UNSUPPORTED;
    return update_model(fight, NULL, NULL, NULL, NULL, NULL, NULL, m, result);
}

/* ModelAnimation +0x48 as 0x4a44d520 reads it when this model starts a Move. */
static Sf2AnimActorView seen_as(const Sf2FightModel *m)
{
    const Sf2PoseLoop *loop = &m->animation.loop;
    return (Sf2AnimActorView){m->runtime->nodes, m->runtime->node_count, m->animation.pivot_node,
        loop->mirrored, m->animation.alignment, loop->wall.wall_at_e0, loop->wall.wall_at_e4, 1u};
}

static Sf2AnimResult look_at_enemy(Sf2FightModel *m, Sf2AnimActorView *view)
{
    const Sf2MoveContextModel *relation = m->move.model.producer.owner->model.enemy;
    Sf2FightModel *enemy = enemy_of(m);
    m->scene.enemy = NULL;
    if (!relation) return SF2_ANIM_OK;
    if (!enemy || !enemy->runtime || &enemy->move.model.producer.owner->model != relation) return SF2_ANIM_ARGUMENT;
    *view = seen_as(enemy);
    m->scene.enemy = view;
    return SF2_ANIM_OK;
}

/* The same for a child, and +0x44 of its parent. */
static Sf2AnimResult look_around(const Sf2Fight *fight, Sf2FightModel *m)
{
    Sf2AnimActorView *parent, *enemy;
    sf2_fight_child_views(m, &parent, &enemy);
    *parent = seen_as(fight->models[sf2_fight_root(fight, m)]);
    m->scene.parent = parent;
    sf2_fight_child_link(m);
    return look_at_enemy(m, enemy);
}

/* 0x4a44e79c: the first live interval of one type, NONE without one. */
static uint32_t live_interval(const Sf2FightModel *m, uint32_t type)
{
    for (uint32_t i = 0u; m->current && i < m->animation.loop.active_count; ++i)
        if (m->current->intervals[m->storage.active[i]].type == type) return m->storage.active[i];
    return SF2_MODEL_ANIM_NONE;
}

/* 0x4a44e6c0: is any live interval of m called like one of the names. */
static uint32_t live_name(const Sf2FightModel *m, const Sf2Attacks *attacks, Sf2AttackRange names)
{
    for (uint32_t n = 0u; n < names.count; ++n) {
        Sf2SceneText at;
        const char *text;
        size_t length;
        if (sf2_attack_name_at(attacks, names.first + n, &at) != SF2_ANIM_OK ||
            sf2_attack_text(attacks, at, &text, &length) != SF2_ANIM_OK) return 0u;
        for (uint32_t i = 0u; m->current && i < m->animation.loop.active_count; ++i)
            if (same_name(&m->current->intervals[m->storage.active[i]].name, text, (uint32_t)length)) return 1u;
    }
    return 0u;
}

/* 0x4a49a06c / 0x4a499e34 up to 0x4a499d68: 1 for a touch. */
static uint32_t find_contact(Sf2FightModel *m, uint32_t *interval, Sf2HitContact *place)
{
    const Sf2FightModel *enemy = enemy_of(m);
    if (!enemy || m->move.model.producer.owner->model.round_over || !m->current || m->state.gates.physics_active)
        return 0u;
    const uint32_t at = live_interval(m, SF2_INTERVAL_ATTACK);
    if (at == SF2_MODEL_ANIM_NONE) return 0u;
    const Sf2PoseMove *pose = m->current->pose;
    const uint32_t number = pose->interval_attack_index ? pose->interval_attack_index[at] : SF2_ATTACK_NOT_FOUND;
    Sf2Attack attack;
    if (!pose->attacks || number == SF2_ATTACK_NOT_FOUND ||
        sf2_attack_at(pose->attacks, number, &attack) != SF2_ANIM_OK) return 0u;
    if (live_interval(enemy, SF2_INTERVAL_INVULNERABLE) != SF2_MODEL_ANIM_NONE) {
        if (!(attack.flags & SF2_ATTACK_IGNORES_INVULNERABLE)) return 0u;
        if (attack.ignore_invulnerable_names.count &&
            !live_name(enemy, pose->attacks, attack.ignore_invulnerable_names)) return 0u;
    }
    if (m->member_word_20 == at + 1u) return 0u;                /* 4a48a1b0: this Attack has touched */
    if (!(attack.flags & SF2_ATTACK_HAS_PARTS)) memset(place, 0, sizeof(*place));
    else if (!sf2_hit_search(m->runtime, m->storage.edges, m->animation.loop.attacking_count, enemy->runtime, place))
        return 0u;
    m->member_word_20 = at + 1u;
    *interval = at;
    return 1u;
}

/* 0x4a409260. */
static Sf2AnimResult find_hits(const Sf2Fight *fight, const Sf2FightEnemies *enemies, struct Sf2FightHits *hits,
                               struct Sf2FightRound *round)
{
    uint32_t hit = 0u;
    for (uint32_t k = 0u; k < fight->model_count; ++k) {
        const uint32_t i = enemies->frame & 1u ? fight->model_count - 1u - k : k;
        Sf2FightContact contact = {i, 0u, 0u, hit, {0u, 0u, {0.0f, 0.0f, 0.0f}, {0.0f, 0.0f, 0.0f}}};
        uint32_t touch = find_contact(fight->models[i], &contact.interval, &contact.place);
        if (touch) {
            if (!enemies->hit && !hits) return SF2_ANIM_UNSUPPORTED;    /* 0x4a499d68 */
            const Sf2FightModel *enemy = enemy_of(fight->models[i]);
            while (contact.target < fight->model_count && fight->models[contact.target] != enemy) ++contact.target;
            if (hits && !contact.ignored) {
                /* 4a40fe34, in the middle of the hit, which moves no node before. */
                if (round) sf2_fight_round_slow(round, 0u);
                Sf2AnimResult rc = sf2_fight_hit(fight, enemies, hits, &contact);
                if (rc != SF2_ANIM_OK) return rc;
                publish(fight->models[contact.target]);
            }
            if (enemies->hit) enemies->hit(enemies->hit_context, &contact);
        }
        hit = touch;                                            /* 4a4092f4: only the previous answer */
    }
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_frame(const Sf2Fight *fight, Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats)
{
    return sf2_fight_frame_enemies(fight, NULL, results, stats);
}

Sf2AnimResult sf2_fight_frame_enemies(const Sf2Fight *fight, const Sf2FightEnemies *enemies,
    Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats)
{
    return sf2_fight_frame_hits(fight, enemies, NULL, results, stats);
}

typedef struct {
    const Sf2Fight *fight;
    const struct Sf2FightHits *hits;
} Effects;

/* 0x4a45281c(action, model) -> 0x4a49a410: the bomb of the Trigger BombStart. */
static Sf2AnimResult make_player(void *context, Sf2MoveUpdateModel *model, const Sf2MoveUpdateAction *action)
{
    const Effects *e = context;
    return sf2_fight_child_create(e->fight->children, (Sf2FightModel *)(void *)model, action);
}

/* 0x4a496444(model, action). */
static void show_effect(void *context, Sf2MoveUpdateModel *model, const Sf2MoveUpdateAction *action)
{
    const Effects *e = context;
    const Sf2FightHitModel *h = hit_model(e->fight, e->hits, model);
    if (h && h->effect.present && e->hits->effect)
        e->hits->effect(e->hits->context, (uint32_t)(h - e->hits->models), &h->effect, h->effect_scale, action);
}

Sf2AnimResult sf2_fight_frame_hits(const Sf2Fight *fight, const Sf2FightEnemies *enemies, struct Sf2FightHits *hits,
    Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats)
{
    return sf2_fight_frame_rounds(fight, enemies, hits, NULL, results, stats);
}

Sf2AnimResult sf2_fight_frame_rounds(const Sf2Fight *fight, const Sf2FightEnemies *enemies, struct Sf2FightHits *hits,
    struct Sf2FightRound *round, Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats)
{
    return sf2_fight_frame_ai(fight, enemies, hits, round, NULL, results, stats);
}

Sf2AnimResult sf2_fight_frame_ai(const Sf2Fight *fight, const Sf2FightEnemies *enemies, struct Sf2FightHits *hits,
    struct Sf2FightRound *round, struct Sf2FightAi *ai, Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats)
{
    return sf2_fight_frame_armed(fight, enemies, hits, round, ai, NULL, results, stats);
}

Sf2AnimResult sf2_fight_frame_armed(const Sf2Fight *fight, const Sf2FightEnemies *enemies, struct Sf2FightHits *hits,
    struct Sf2FightRound *round, struct Sf2FightAi *ai, struct Sf2FightWeapons *weapons, Sf2MoveUpdateResult *results,
    Sf2MoveUpdateStats *stats)
{
    if (ai && !hits) return SF2_ANIM_ARGUMENT;
    if (round && !hits) return SF2_ANIM_ARGUMENT;
    if (hits && (!enemies || !hits->models || !hits->settings || !hits->move_flags || !hits->clock)) return SF2_ANIM_ARGUMENT;
    if (!fight || (!fight->models && fight->model_count) || (enemies && (!enemies->views || !enemies->move.trackers)))
        return SF2_ANIM_ARGUMENT;
    Sf2FightTriggers *triggers = sf2_fight_triggers_of(fight->perks);
    if (triggers) {                                             /* 4a416640: 0x4a7011a0 */
        Sf2AnimResult rc = sf2_fight_triggers_update(triggers);
        if (rc != SF2_ANIM_OK) return rc;
    }
    uint32_t started = 0u;
    for (uint32_t i = 0u; i < fight->model_count; ++i) {
        Sf2FightModel *m = fight->models[i];
        if (!m) return SF2_ANIM_ARGUMENT;
        uint32_t loading = m->state.pending.move;               /* 0x4a494c08 */
        Sf2AnimResult rc = m->move.model.producer.owner ? SF2_ANIM_OK : SF2_ANIM_ARGUMENT;
        if (rc == SF2_ANIM_OK && enemies) rc = sf2_fight_is_child(m) ? look_around(fight, m) : look_at_enemy(m, &enemies->views[i]);
        if (rc == SF2_ANIM_OK) rc = enemies ? update_model(fight, enemies, hits, round, ai, weapons, hits ? sf2_fight_hit_model_of(fight, hits, i) : NULL, m, NULL) :
             sf2_fight_model_update(fight, m, NULL);
        if (rc != SF2_ANIM_OK) return rc;
        if (loading && m->current && m->current->round_stage == fight->round_stage) ++started;
    }
    if (triggers) sf2_fight_triggers_step(triggers);
    if (started > 1u) {                                         /* 4a416690: 0x4a40b66c */
        if (!round) return SF2_ANIM_UNSUPPORTED;
        Sf2AnimResult rc = sf2_fight_round_recenter(round);
        if (rc != SF2_ANIM_OK) return rc;
        for (uint32_t i = 0u; i < fight->model_count; ++i) publish(fight->models[i]);
    }
    if (fight->children) {                                      /* 4a416894: +0x240 */
        Sf2FightModel *m;
        for (uint32_t k = 0u; (m = sf2_fight_child_newborn(fight->children, k)) != NULL; ++k) {
            Sf2AnimResult rc = look_around(fight, m);
            if (rc == SF2_ANIM_OK) rc = update_model(fight, enemies, hits, round, ai, NULL, sf2_fight_child_hurt(m), m, NULL);
            if (rc != SF2_ANIM_OK) return rc;
        }
        sf2_fight_children_join(fight->children);
    }
    if (round && round->slow_next) sf2_fight_round_slow(round, 1u);
    for (uint32_t i = 2u; fight->children && i < fight->model_count; ++i) sf2_fight_child_link(fight->models[i]);        /* 4a48a188 reads the node itself */
    if (enemies && !(round && fight->models[0]->move.model.producer.owner->model.round_over)) {
        Sf2AnimResult rc = find_hits(fight, enemies, hits, round);
        /* The contexts of 4a4166e0 are prepared again, from the same words, by the update. */
        if (rc == SF2_ANIM_OK && ai && sf2_fight_ai_reads(ai, fight->model_count))
            rc = sf2_move_context_manager_prepare_enemies(fight->manager->contexts, fight->perks);
        if (rc == SF2_ANIM_OK && ai) rc = sf2_fight_ai_think(ai, fight, enemies, hits);
        if (rc != SF2_ANIM_OK) return rc;
    }
    if (weapons && weapons->rules) {                            /* 4a416700: +0x819 */
        const Sf2AnimResult rc = sf2_battle_rules_area(weapons->rules, triggers);
        if (rc != SF2_ANIM_OK) return rc;
    }
    Effects own = {fight, hits};
    const Sf2MoveEffects effects = {show_effect, &own, fight->children ? make_player : NULL};
    Sf2FightAiFrame frame = {ai, fight, enemies, hits};
    const Sf2MoveMinds minds = sf2_fight_ai_minds(&frame);
    const Sf2AnimResult rc = sf2_move_manager_update_minds(fight->manager, fight->perks, fight->audio, enemies ? &enemies->move : NULL,
                                                           hits ? &effects : NULL, ai ? &minds : NULL, results, stats);
    return rc == SF2_ANIM_OK && triggers ? sf2_fight_triggers_end_frame(triggers) : rc;         /* 0x4a6fd048 */
}

_Static_assert(offsetof(Sf2FightModel, move) == 0, "move first");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightDelay) == 16, "FightDelay ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightDelays) == 16, "FightDelays ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightMove) == 48, "FightMove ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightModelStorage) == 40, "FightModelStorage ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2Fight) == 48, "Fight ARM32");
_Static_assert(sizeof(Sf2FightRing) == 16, "FightRing layout");
_Static_assert(sizeof(Sf2FightContact) == 48, "FightContact layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightEnemies) == 28, "FightEnemies ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightModel) == 1004, "FightModel ARM32");
