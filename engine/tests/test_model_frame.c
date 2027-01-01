#include "sf2/model_frame.h"
#include <assert.h>
#include <string.h>

typedef struct {
    Sf2ModelFrameGates *gates;
    uint32_t channel4, flip_accept, flip_physics;
} FlipLog;

static void flip_on_actions(void *ctx, Sf2PoseLoop *loop, uint32_t ch, uint32_t payload,
                            const uint32_t *acts, uint32_t count)
{
    (void)loop; (void)payload; (void)acts; (void)count;
    FlipLog *log = (FlipLog *)ctx;
    if (ch != SF2_POSE_EVENT_ACTIONS) return;
    if (log->channel4++ == 0u) {
        log->gates->controls_accept ^= (uint8_t)log->flip_accept;
        log->gates->physics_active ^= (uint8_t)log->flip_physics;
    }
}

int main(void)
{
    Sf2ModelFrameGates gates = {0, 1, 1, 0};
    Sf2ModelFramePose result;
    memset(&result, 0x5a, sizeof(result));
    const Sf2ModelFramePose untouched = result;

    assert(sf2_model_frame_pose(NULL, NULL, 1u, NULL, &result) == SF2_ANIM_ARGUMENT);
    assert(sf2_model_frame_pose(&gates, NULL, 1u, NULL, NULL) == SF2_ANIM_ARGUMENT);
    assert(!memcmp(&result, &untouched, sizeof(result)));

    /* Closed pose gate: nothing else is read, NULL animation/controller allowed. */
    assert(sf2_model_frame_pose(&gates, NULL, 1u, NULL, &result) == SF2_ANIM_OK);
    assert(!result.pose_updated && !result.controller_ticked && !result.playing_checked);

    /* Synthetic 6-frame, 2-node working animation as in test_pose_loop.c. */
    Sf2Vec3 pts[6 * 2];
    for (uint32_t f = 0; f < 6u; ++f) {
        pts[f * 2u + 0u] = (Sf2Vec3){(float)f * 10.0f, -100.0f, 0.0f};
        pts[f * 2u + 1u] = (Sf2Vec3){(float)f * 10.0f + 5.0f, -50.0f, 0.0f};
    }
    Sf2AnimWorking w = {pts, 6u, 2u, 2u, 5u};
    Sf2SceneNode nodes[2];
    memset(nodes, 0, sizeof(nodes));
    nodes[0].position = nodes[0].previous = pts[4];
    nodes[1].position = nodes[1].previous = pts[5];
    Sf2Vec3 curves[16];
    Sf2PoseBeginConfig cfg;
    memset(&cfg, 0, sizeof(cfg));
    cfg.mid_frames = 1u;
    cfg.wall.facing = 1;
    cfg.wall.no_wall_repulsion = 1u;
    Sf2PoseLoop loop;
    assert(sf2_pose_loop_begin(&loop, &w, &cfg) == SF2_ANIM_OK);
    Sf2ActionBase acts[2];
    sf2_action_base_init(&acts[0], 1u, 1u, 3u, 0u);
    sf2_action_base_init(&acts[1], 1u, 0u, 0u, 10u);
    Sf2PoseMove move;
    memset(&move, 0, sizeof(move));
    move.first_frame = 2u;
    move.last_frame = 5u;
    move.actions = acts;
    move.action_count = 2u;
    uint32_t a[8], e[8], k[8], s[8];
    Sf2PoseBuffers buffers = {a, 8u, e, 8u, k, 8u, s, 8u};
    FlipLog log = {&gates, 0u, 1u, 0u};
    Sf2PoseObserver observer = {&log, flip_on_actions};
    Sf2ModelFrameAnimation anim = {&loop, &w, nodes, 2u, curves, 16u, 0u, &move, NULL, &buffers, &observer};
    Sf2InputHistory controller;
    sf2_input_history_init(&controller);

    /* Open gate: NULL controller or NULL loop rejected before any mutation. */
    gates.pose_enabled = 1u;
    Sf2PoseLoop loop_before = loop;
    memset(&result, 0x5a, sizeof(result));
    assert(sf2_model_frame_pose(&gates, &anim, 1u, NULL, &result) == SF2_ANIM_ARGUMENT);
    anim.loop = NULL;
    assert(sf2_model_frame_pose(&gates, &anim, 1u, &controller, &result) == SF2_ANIM_ARGUMENT);
    anim.loop = &loop;
    assert(!memcmp(&loop, &loop_before, sizeof(loop)) && !memcmp(&result, &untouched, sizeof(result)));

    /* A pose_loop error passes through after the cleared result, before the tick. */
    assert(sf2_model_frame_pose(&gates, &anim, 0u, &controller, &result) == SF2_ANIM_RANGE);
    assert(!result.pose_updated && controller.frame_ticks == 0u);

    /* Run until the Move ends; the channel-4 observer flips the accept byte
     * once, which the block must see after the pose loop. */
    uint32_t ticks = 0u, physics = 0u;
    for (uint32_t i = 0; i < 64u; ++i) {
        assert(sf2_model_frame_pose(&gates, &anim, 1u, &controller, &result) == SF2_ANIM_OK);
        assert(result.pose_updated && result.playing_checked);
        ticks += result.controller_ticked;
        assert(result.controller_ticked == gates.controls_accept);
        assert(result.physics_checked == (loop.player.playing == 0u));
        assert(result.physics_frame == (result.physics_checked && gates.physics_active));
        physics += result.physics_frame;
    }
    assert(log.channel4 > 0u && gates.controls_accept == 0u);
    assert(controller.frame_ticks == ticks && physics > 0u);
    return 0;
}
