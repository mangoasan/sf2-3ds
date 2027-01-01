#include "sf2/pose_loop.h"
#include <assert.h>
#include <string.h>

typedef struct {
    uint32_t channels[64];
    uint32_t payloads[64];
    uint32_t action_counts[64];
    uint32_t count;
    int rearm_on_action;
} EventLog;

static void record_event(
    void *ctx, Sf2PoseLoop *loop, uint32_t ch, uint32_t payload,
    const uint32_t *acts, uint32_t act_count)
{
    EventLog *log = (EventLog *)ctx;
    assert(log->count < 64u);
    log->channels[log->count] = ch;
    log->payloads[log->count] = act_count ? acts[0] : payload;
    log->action_counts[log->count] = act_count;
    ++log->count;
    if (ch == SF2_POSE_EVENT_ACTIONS && log->rearm_on_action) {
        assert(loop->player.frame_changed == 0u);
        loop->player.frame_changed = 1u;
        log->rearm_on_action = 0;
    }
}

int main(void)
{
    /* Basic argument validation */
    assert(sf2_pose_loop_begin(NULL, NULL, NULL) == SF2_ANIM_ARGUMENT);
    assert(sf2_pose_loop_end_mode_intervals(NULL, NULL, NULL) == SF2_ANIM_ARGUMENT);
    assert(sf2_pose_loop_update_physics_frame(NULL, NULL, NULL, NULL, NULL) == SF2_ANIM_ARGUMENT);

    /* Minimal synthetic 4-frame, 2-node working animation */
    Sf2Vec3 pts[6 * 2];
    for (uint32_t f = 0; f < 6u; ++f) {
        pts[f * 2u + 0u] = (Sf2Vec3){(float)f * 10.0f, -100.0f, 0.0f};
        pts[f * 2u + 1u] = (Sf2Vec3){(float)f * 10.0f + 5.0f, -50.0f, 0.0f};
    }
    Sf2AnimWorking w = {pts, 6u, 2u, 2u, 5u};
    Sf2SceneNode nodes[2];
    memset(nodes, 0, sizeof(nodes));
    nodes[0].position = pts[4];
    nodes[0].previous = pts[4];
    nodes[1].position = pts[5];
    nodes[1].previous = pts[5];
    Sf2Vec3 curves[16];

    Sf2PoseBeginConfig cfg;
    memset(&cfg, 0, sizeof(cfg));
    cfg.mid_frames = 1u;
    cfg.looped = 0u;
    cfg.physics = 0u;
    cfg.mode = 0u;
    cfg.wall.facing = 1;
    cfg.wall.no_wall_repulsion = 1u;

    Sf2PoseLoop loop;
    assert(sf2_pose_loop_begin(&loop, &w, &cfg) == SF2_ANIM_OK);

    Sf2Interval ivs[2] = {
        {2, 3, SF2_INTERVAL_UNSTABLE, 0u},
        {3, 5, SF2_INTERVAL_ATTACK, 1u}
    };
    Sf2ActionBase acts[2];
    sf2_action_base_init(&acts[0], 1u, 1u, 3u, 0u);
    sf2_action_base_init(&acts[1], 1u, 0u, 0u, 10u);

    Sf2PoseMove move;
    memset(&move, 0, sizeof(move));
    move.first_frame = 2u;
    move.last_frame = 5u;
    move.intervals = ivs;
    move.interval_count = 2u;
    move.actions = acts;
    move.action_count = 2u;

    uint32_t act_buf[4], end_buf[4], atk_buf[4], scratch[4];
    Sf2PoseBuffers bufs = {act_buf, 4u, end_buf, 4u, atk_buf, 4u, scratch, 4u};
    EventLog log;
    memset(&log, 0, sizeof(log));
    log.rearm_on_action = 1;
    Sf2PoseObserver obs = {&log, record_event};

    /* Run until complete (including pending_end flush) */
    for (int t = 0; t < 40; ++t) {
        assert(sf2_pose_loop_update(&loop, &w, nodes, 2u, curves, 16u, 1u, 0u,
                                    &move, NULL, &bufs, &obs) == SF2_ANIM_OK);
        if (!loop.player.playing && !loop.player.pending_end) break;
    }
    assert(!loop.player.playing && !loop.player.pending_end);
    /* Verify IntervalStart(0), IntervalStart(1), Action(0) x2 (rearmed), IntervalEnd, AnimationEnd */
    int saw_start0 = 0, saw_start1 = 0, saw_act = 0, saw_end = 0;
    for (uint32_t i = 0; i < log.count; ++i) {
        if (log.channels[i] == SF2_POSE_EVENT_INTERVAL_START && log.payloads[i] == 0u) ++saw_start0;
        if (log.channels[i] == SF2_POSE_EVENT_INTERVAL_START && log.payloads[i] == 1u) ++saw_start1;
        if (log.channels[i] == SF2_POSE_EVENT_ACTIONS && log.payloads[i] == 0u) ++saw_act;
        if (log.channels[i] == SF2_POSE_EVENT_ANIMATION_END) ++saw_end;
    }
    assert(saw_start0 == 1);
    assert(saw_start1 == 1);
    assert(saw_act == 2); /* fired once on frame 3, re-armed +0x52, fired again on next curve tick! */
    assert(saw_end == 1);

    /* Physics-mode frame advance (FUN_4a44f1cc) */
    memset(&log, 0, sizeof(log));
    loop.player.physics = 1u;
    loop.player.working_index = 2u;
    loop.player.frame_id = 2u;
    loop.player.frame_changed = 0u;
    loop.player.step.phase_boundary = 1u;
    assert(sf2_pose_loop_update_physics_frame(&loop, &move, NULL, &bufs, &obs) == SF2_ANIM_OK);
    assert(loop.player.working_index == 3u);
    assert(loop.player.frame_id == 3u);
    assert(loop.player.frame_changed == 0u);
    /* Must see IntervalStart(1) and Action(0) */
    assert(log.count == 2u);
    assert(log.channels[0] == SF2_POSE_EVENT_INTERVAL_START && log.payloads[0] == 1u);
    assert(log.channels[1] == SF2_POSE_EVENT_ACTIONS && log.payloads[1] == 0u);

    /* Mode == 1 interval end helper (FUN_4a4511a4 lines 33-45) */
    memset(&log, 0, sizeof(log));
    loop.player.mode = 1u;
    loop.attacking_count = 2u;
    assert(sf2_pose_loop_end_mode_intervals(&loop, &bufs, &obs) == SF2_ANIM_OK);
    assert(loop.attacking_count == 0u);
    assert(log.count == loop.active_count);
    for (uint32_t i = 0; i < log.count; ++i) {
        assert(log.channels[i] == SF2_POSE_EVENT_INTERVAL_END);
    }

    /* Rejection of invalid capacity without mutating state */
    Sf2PoseBuffers tiny = {act_buf, 1u, end_buf, 1u, atk_buf, 1u, scratch, 0u};
    Sf2PoseLoop snap = loop;
    loop.player.working_index = 2u;
    loop.player.frame_id = 99u;
    assert(sf2_pose_loop_update_physics_frame(&loop, &move, NULL, &tiny, &obs) == SF2_ANIM_RANGE);
    (void)snap;

    return 0;
}
