#include "sf2/model_play.h"
#include <assert.h>
#include <string.h>

#define FRAMES 6u
#define POINTS 4u
#define NODES 6u

static uint8_t file_bytes[4 + FRAMES * (5 + POINTS * 12)];
static Sf2Vec3 storage[(FRAMES + 3) * POINTS];
static Sf2Vec3 curves[4096];
static uint32_t events[16][2];
static uint32_t event_count;

static void put32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); p[2] = (uint8_t)(v >> 16); p[3] = (uint8_t)(v >> 24);
}

static void putf(uint8_t *p, float f)
{
    uint32_t v;
    memcpy(&v, &f, 4);
    put32(p, v);
}

static void on_event(void *context, Sf2PoseLoop *loop, uint32_t channel, uint32_t payload,
                     const uint32_t *actions, uint32_t count)
{
    (void)context; (void)loop; (void)actions; (void)count;
    if (event_count < 16) {
        events[event_count][0] = channel;
        events[event_count][1] = payload;
    }
    ++event_count;
}

static void build_file(void)
{
    uint8_t *p = file_bytes;
    put32(p, FRAMES);
    p += 4;
    for (uint32_t f = 0; f < FRAMES; ++f) {
        p[0] = 0;
        put32(p + 1, POINTS);
        p += 5;
        for (uint32_t i = 0; i < POINTS; ++i, p += 12) {
            putf(p, (float)(f * 10 + i));
            putf(p + 4, (float)(i + 1));
            putf(p + 8, 0.5f * (float)f);
        }
    }
}

int main(void)
{
    build_file();
    Sf2Animation anim;
    assert(sf2_anim_open(&anim, file_bytes, sizeof(file_bytes)) == SF2_ANIM_OK);
    Sf2SceneNode nodes[NODES];
    memset(nodes, 0, sizeof(nodes));
    for (uint32_t i = 0; i < NODES; ++i) {
        nodes[i].position = (Sf2Vec3){(float)i, 2.0f, 0.0f};
        nodes[i].previous = (Sf2Vec3){(float)i - 0.5f, 1.0f, 0.0f};
    }
    Sf2AnimAlignSpec spec;
    memset(&spec, 0, sizeof(spec));
    spec.source_node = 1u;
    spec.source_mirror_node = 2u;
    spec.target_node = spec.target_mirror_node = SF2_MODEL_ANIM_NONE;
    spec.shift_model_node = SF2_MODEL_ANIM_NONE;
    Sf2ModelAnimationMove fields;
    memset(&fields, 0, sizeof(fields));
    fields.animation = &anim;
    fields.align = &spec;
    fields.id = 7u;
    fields.first_frame = 1u;
    fields.end_frame = 4u;
    fields.mid_frames = 2u;
    fields.node_count = POINTS;
    fields.anchor = SF2_MODEL_ANIM_NONE;
    Sf2ModelAnimationScene scene = {nodes, NODES, NULL, 0u, storage, sizeof(storage) / sizeof(storage[0]),
                                    NULL, NULL};
    Sf2ModelAnimation animation;
    memset(&animation, 0, sizeof(animation));
    animation.loop.wall.facing = -1;          /* byte +0x54 = 0xff */
    Sf2AnimWorking working = {storage, 0u, 0u, 0u, 0u};
    Sf2PoseObserver observer = {NULL, on_event};
    uint32_t lists[4][8];
    Sf2PoseBuffers buffers = {lists[0], 8u, lists[1], 8u, lists[2], 8u, lists[3], 8u};
    Sf2ModelPlayTarget target = {&animation, &working, &scene, &buffers, &observer};
    Sf2ModelPlayMove move = {&fields, 0u};
    Sf2ModelPlayMembers members = {0x1111u, 0x2222u};
    Sf2ModelPlayResult result;

    /* Direct virtual: physics byte or closed gate returns 0 with no write. */
    Sf2ModelFrameGates gates = {1u, 0u, 1u, 0u};
    assert(sf2_model_object_play(&gates, &members, &target, &move, 0u, 0u, -1, &result) == SF2_ANIM_OK);
    assert(!result.returned && !result.play_called && members.member_word_24 == 0x2222u && gates.physics_active);
    gates = (Sf2ModelFrameGates){0u, 0u, 0u, 0u};
    assert(sf2_model_object_play(&gates, NULL, NULL, NULL, 0u, 0u, -1, &result) == SF2_ANIM_OK && !result.returned);

    /* Refusals before the member write. */
    gates.pose_enabled = 1u;
    assert(sf2_model_object_play(&gates, &members, &target, NULL, 0u, 0u, -1, &result) == SF2_ANIM_ARGUMENT);
    Sf2ModelPlayMove bad_move = {&fields, 0x100u};
    assert(sf2_model_object_play(&gates, &members, &target, &bad_move, 0u, 0u, -1, &result) == SF2_ANIM_RANGE);
    assert(sf2_model_object_play(&gates, &members, &target, &move, 0u, 0u, 5, &result) == SF2_ANIM_RANGE);
    assert(members.member_word_24 == 0x2222u && event_count == 0);

    /* Direct play: default sign 0xffffffff, seed = byte ^ 1. */
    assert(sf2_model_object_play(&gates, &members, &target, &move, 0u, 0x100u, -1, &result) == SF2_ANIM_OK);
    assert(result.returned == 1u && result.default_sign && result.sign == 0xffffffffu && result.seed == 1u);
    assert(result.member_cleared && members.member_word_24 == 0u && members.visual_word_34 == 0x1111u);
    assert(animation.move == 7u && animation.loop.wall.facing == -1 && animation.loop.player.first_frame == 1u);
    assert(event_count == 1 && events[0][0] == SF2_MODEL_ANIM_EVENT_PLAYED && events[0][1] == 7u);

    /* Deferred Move: none returns 0. */
    Sf2ModelPendingMove pending = {0u, 0u, 0u, -1, 0u, {0}};
    assert(sf2_model_object_pending_play(&pending, &gates, &members, &target, NULL, &result) == SF2_ANIM_OK);
    assert(result.returned == 0u && !result.physics_cleared);

    /* Closed gate: physics cleared, pending kept, returns 1. */
    pending = (Sf2ModelPendingMove){7u, 0x101u, 0x55u, 2, 0u, {0}};
    gates = (Sf2ModelFrameGates){0u, 0u, 1u, 0u};
    members.visual_word_34 = 0x3333u;
    event_count = 0;
    assert(sf2_model_object_pending_play(&pending, &gates, &members, &target, &move, &result) == SF2_ANIM_OK);
    assert(result.returned == 1u && result.physics_cleared && !result.play_called && !result.pending_cleared);
    assert(!gates.physics_active && members.visual_word_34 == 0u && pending.move == 7u && event_count == 0);

    /* Id mismatch refused before any write. */
    gates.pose_enabled = 1u;
    gates.physics_active = 1u;
    pending.move = 9u;
    assert(sf2_model_object_pending_play(&pending, &gates, &members, &target, &move, &result) == SF2_ANIM_ARGUMENT);
    assert(gates.physics_active && pending.move == 9u);
    pending.move = 7u;

    /* Played: pending cleared, explicit sign word passed through. */
    assert(sf2_model_object_pending_play(&pending, &gates, &members, &target, &move, &result) == SF2_ANIM_OK);
    assert(result.returned == 1u && result.play_called && result.pending_cleared && !result.default_sign);
    assert(result.sign == 0x101u && result.play.played && animation.loop.wall.facing == 1);
    assert(pending.move == 0u && pending.sign == 0u && pending.word_710 == 0u && pending.frame == -1);
    assert(animation.loop.player.first_frame == 2u && event_count == 1);

    /* Update head: refusals before any write. */
    Sf2InputHistory controller;
    sf2_input_history_init(&controller);
    Sf2PoseMove pose_move;
    memset(&pose_move, 0, sizeof(pose_move));
    pose_move.first_frame = 1u;
    pose_move.last_frame = 4u;
    Sf2PoseModelView view = {NULL, SF2_MODEL_NODE_NONE};
    Sf2ModelFrameAnimation frame = {&animation.loop, &working, nodes, NODES, curves, 4096u, 0u, &pose_move, &view,
                                    &buffers, &observer};
    Sf2ModelUpdateState state;
    memset(&state, 0, sizeof(state));
    state.pending.frame = -1;
    state.prelude.idle_countdown = 5;
    state.gates.pose_enabled = 0u;
    Sf2ModelUpdateInputs inputs = {&target, &frame, &move, &pose_move, nodes, NODES, 0u, 1u, &controller};
    Sf2ModelUpdateResult update;
    Sf2ModelUpdateState saved = state;
    state.transition_move = 3u;
    assert(sf2_model_update_frame(&state, &inputs, &update) == SF2_ANIM_UNSUPPORTED);
    state = saved;
    state.prelude.key_latch = 1u;
    animation.loop.player.physics = 1u;
    assert(sf2_model_update_frame(&state, &inputs, &update) == SF2_ANIM_UNSUPPORTED);
    animation.loop.player.physics = 0u;
    state.pending = (Sf2ModelPendingMove){7u, 0u, 0u, -1, 0u, {0}};
    state.prelude.idle_countdown = 0;     /* 0x4a49aff0 after the play in the original */
    saved = state;
    event_count = 0;
    assert(sf2_model_update_frame(&state, &inputs, &update) == SF2_ANIM_UNSUPPORTED);
    assert(!memcmp(&state, &saved, sizeof(state)) && event_count == 0);

    /* Pose gate closed: deferred Move kept, prelude still runs and clears +0x6f8. */
    state.prelude.idle_countdown = 5;
    state.gates.physics_active = 1u;
    assert(sf2_model_update_frame(&state, &inputs, &update) == SF2_ANIM_OK);
    assert(update.play.returned == 1u && update.play.physics_cleared && !update.play.play_called);
    assert(state.pending.move == 7u && state.prelude.key_latch == 0u && state.prelude.idle_countdown == 4);
    assert(update.prelude.bounds_written && !update.pose.pose_updated && !update.latch_checked);

    /* Setter 0x4a494ab8: refusals before any write. */
    Sf2ModelSetPendingResult set;
    Sf2ModelPendingMove before = {0u, 0u, 0x77u, -1, 0u, {0xa5u, 0xa5u, 0xa5u}};
    pending = before;
    assert(sf2_model_object_set_pending(&pending, &target, NULL, 1u, 0u, -1, &set) == SF2_ANIM_ARGUMENT);
    fields.velocity = (Sf2Vec3){0.5f, -0.25f, 2.0f};
    assert(sf2_model_object_set_pending(&pending, NULL, &move, 1u, 0u, -1, &set) == SF2_ANIM_ARGUMENT);
    assert(!memcmp(&pending, &before, sizeof(pending)));

    /* Below 1e-6 (and z ignored): fields only, nodes untouched, target unread. */
    fields.velocity = (Sf2Vec3){4e-7f, -5e-7f, 100.0f};
    assert(sf2_model_object_set_pending(&pending, NULL, &move, 0x1ffu, 0x1234u, 9, &set) == SF2_ANIM_OK);
    assert(pending.move == 7u && pending.sign == 0x1ffu && pending.resume == 0x34u && pending.frame == 9);
    assert(pending.word_710 == 0x77u && pending.reserved[0] == 0xa5u && !set.shifted && !set.nodes_shifted);

    /* Shift: x scaled by (float)(int32_t)sign, previous = old position. */
    Sf2SceneNode saved_nodes[NODES];
    memcpy(saved_nodes, nodes, sizeof(nodes));
    fields.velocity = (Sf2Vec3){0.5f, -0.25f, 2.0f};
    assert(sf2_model_object_set_pending(&pending, &target, &move, 0xfffffffeu, 1u, -1, &set) == SF2_ANIM_OK);
    assert(set.shifted && set.nodes_shifted == NODES && set.offset.x == -1.0f && set.offset.y == -0.25f);
    for (uint32_t i = 0; i < NODES; ++i) {
        assert(!memcmp(&nodes[i].previous, &saved_nodes[i].position, sizeof(Sf2Vec3)));
        assert(nodes[i].position.x == saved_nodes[i].position.x - 1.0f);
        assert(nodes[i].position.z == saved_nodes[i].position.z + 2.0f);
    }
    /* NaN velocity shifts (unordered compare); sign 0 scales x to zero. */
    fields.velocity = (Sf2Vec3){0.0f, __builtin_nanf(""), 0.0f};
    assert(sf2_model_object_set_pending(&pending, &target, &move, 0u, 0u, -1, &set) == SF2_ANIM_OK);
    assert(set.shifted && set.offset.x == 0.0f && set.offset.y != set.offset.y);
    return 0;
}
