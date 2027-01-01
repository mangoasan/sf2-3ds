#include "sf2/model_animation.h"
#include <assert.h>
#include <string.h>

#define FRAMES 6u
#define POINTS 4u
#define NODES 6u

static uint8_t file_bytes[4 + FRAMES * (5 + POINTS * 12)];
static Sf2Vec3 storage[(FRAMES + 3) * POINTS];
static uint32_t events[8][2];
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
    if (event_count < 8) {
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
        nodes[i].flags[0] = (uint8_t)(i & 1u);
        nodes[i].flags[3] = 9u;
        nodes[i].flags[4] = 4u;
    }
    const Sf2ScenePair pairs[1] = {{1u, 2u}};
    Sf2AnimAlignSpec spec;
    memset(&spec, 0, sizeof(spec));
    spec.source_type = SF2_ALIGN_NODES;
    spec.target_type = SF2_ALIGN_PIVOT;
    spec.source_node = 1u;
    spec.source_mirror_node = 2u;
    spec.target_node = spec.target_mirror_node = SF2_MODEL_ANIM_NONE;
    spec.axis_mask = 5u;
    spec.shift_model_node = SF2_MODEL_ANIM_NONE;
    Sf2ModelAnimationMove move;
    memset(&move, 0, sizeof(move));
    move.animation = &anim;
    move.align = &spec;
    move.id = 7u;
    move.first_frame = 1u;
    move.end_frame = 4u;
    move.mid_frames = 2u;
    move.node_count = POINTS;
    move.anchor = SF2_MODEL_ANIM_NONE;
    move.velocity = (Sf2Vec3){2.0f, 1.0f, 0.0f};
    move.acceleration = (Sf2Vec3){-1.0f, 0.5f, 0.0f};
    Sf2ModelAnimationScene scene = {nodes, NODES, pairs, 1u, storage, sizeof(storage) / sizeof(storage[0]),
                                    NULL, NULL};
    Sf2ModelAnimation state;
    memset(&state, 0, sizeof(state));
    state.loop.player.frame_changed = 1u;
    state.loop.player.ended = 1u;
    state.loop.player.curve_samples = 9u;
    state.curve_count = 3u;
    state.priority_move = 99u;
    state.loop.wall.facing = 1;
    Sf2AnimWorking working;
    memset(&working, 0x5a, sizeof(working));
    Sf2ModelAnimationArgs args = {0x80u, 0u, 0u, 3};
    Sf2ModelAnimationPlayResult result;
    Sf2PoseObserver observer = {NULL, on_event};

    /* NULL Move: original return 0, nothing written. */
    Sf2ModelAnimation before = state;
    assert(sf2_model_animation_play(&state, &working, &scene, NULL, &args, NULL, &observer, &result) == SF2_ANIM_OK);
    assert(!result.played && !memcmp(&state, &before, sizeof(state)) && event_count == 0);

    /* Refusals before any write. */
    Sf2AnimWorking wbefore = working;
    Sf2SceneNode nbefore[NODES];
    memcpy(nbefore, nodes, sizeof(nodes));
    assert(sf2_model_animation_play(NULL, &working, &scene, &move, &args, NULL, &observer, &result) == SF2_ANIM_ARGUMENT);
    assert(sf2_model_animation_play(&state, &working, &scene, &move, &args, NULL, &observer, NULL) == SF2_ANIM_ARGUMENT);
    Sf2ModelAnimationArgs bad = args;
    bad.frame = 5; /* start > EndFrame */
    assert(sf2_model_animation_play(&state, &working, &scene, &move, &bad, NULL, &observer, &result) == SF2_ANIM_RANGE);
    bad.frame = -1;
    bad.resume = 1u;
    state.loop.player.first_frame = 0x80000000u; /* negative resumed start */
    assert(sf2_model_animation_play(&state, &working, &scene, &move, &bad, NULL, &observer, &result) == SF2_ANIM_UNSUPPORTED);
    state.loop.player.first_frame = 0u;
    Sf2ModelAnimationScene small = scene;
    small.capacity = 4u;
    assert(sf2_model_animation_play(&state, &working, &small, &move, &args, NULL, &observer, &result) == SF2_ANIM_RANGE);
    small = scene;
    small.node_count = 3u; /* fewer model nodes than animation points */
    assert(sf2_model_animation_play(&state, &working, &small, &move, &args, NULL, &observer, &result) == SF2_ANIM_RANGE);
    state.move = 5u;
    state.loop.active_count = 1u;      /* stale intervals of a different Move */
    assert(sf2_model_animation_play(&state, &working, &scene, &move, &args, NULL, &observer, &result) == SF2_ANIM_UNSUPPORTED);
    state.move = 0u;
    state.loop.active_count = 0u;
    Sf2AnimAlignSpec pivot_spec = spec;
    pivot_spec.source_node = SF2_MODEL_ANIM_NONE; /* pivotID -1 with a Pivot source */
    pivot_spec.source_type = SF2_ALIGN_PIVOT;
    move.align = &pivot_spec;
    assert(sf2_model_animation_play(&state, &working, &scene, &move, &args, NULL, &observer, &result) == SF2_ANIM_UNSUPPORTED);
    move.align = &spec;
    move.anchor = 1u;
    state.loop.mirrored = 1u;
    Sf2AnimAlignSpec none_spec = spec;
    none_spec.source_node = SF2_MODEL_ANIM_NONE; /* NULL +0x5c read by 0x4a44d034 when mirrored */
    none_spec.target_type = SF2_ALIGN_NONE;
    move.align = &none_spec;
    assert(sf2_model_animation_play(&state, &working, &scene, &move, &args, NULL, &observer, &result) != SF2_ANIM_OK);
    move.align = &spec;
    move.anchor = SF2_MODEL_ANIM_NONE;
    state.loop.mirrored = 0u;
    assert(!memcmp(&state, &before, sizeof(state)) && !memcmp(&working, &wbefore, sizeof(working)));
    assert(!memcmp(nodes, nbefore, sizeof(nodes)) && event_count == 0);

    /* Success: sign bit set, explicit frame 3 (offset > 0), frame-2 copies. */
    assert(sf2_model_animation_play(&state, &working, &scene, &move, &args, NULL, &observer, &result) == SF2_ANIM_OK);
    assert(result.played && result.priority_conflict && !result.sign_diagnostic && !result.empty_animation);
    assert(state.loop.wall.facing == -1 && state.move == 7u && state.priority_move == 0u);
    assert(state.loop.player.first_frame == 3u && state.loop.player.last_frame == 4u);
    assert(working.frame_count == 4u && working.node_count == POINTS && working.source_first == 3u);
    assert(state.loop.player.playing == 1u && state.loop.player.phase_counter == -3);
    assert(state.loop.player.frame_changed == 1u && state.loop.player.ended == 1u);
    assert(state.loop.player.curve_samples == 9u && state.curve_count == POINTS);
    assert(state.pivot_id == 1u && state.pivot_node == 1u);
    assert(state.loop.player.step.velocity.x == -2.0f && state.loop.player.step.acceleration.x == 1.0f);
    assert(state.frame_offset == 6 && state.origin_latched == 1u && state.origin_move == 7u);
    assert(state.loop.player.update_count == (uint32_t)-4);
    /* Frames 0 and 1 copy frame 2; X negated by facing -1. */
    assert(!memcmp(&storage[0], &storage[2 * POINTS], POINTS * sizeof(Sf2Vec3)));
    assert(!memcmp(&storage[POINTS], &storage[2 * POINTS], POINTS * sizeof(Sf2Vec3)));
    /* Flags: +0x3b reset for the first +0xc4 nodes with +0x38, copied from +0x3c beyond. */
    assert(nodes[1].flags[3] == 0u && nodes[0].flags[3] == 9u && nodes[5].flags[3] == 4u);
    assert(event_count == 1 && events[0][0] == SF2_MODEL_ANIM_EVENT_PLAYED && events[0][1] == 7u);

    /* Same Move with the +0x7f flush, zero sign byte, seeded history, resume. */
    uint32_t active[2] = {3u, 1u};
    Sf2PoseBuffers buffers;
    memset(&buffers, 0, sizeof(buffers));
    buffers.active_intervals = active;
    buffers.active_capacity = 2u;
    state.loop.player.mode = 1u;
    state.loop.active_count = 2u;
    state.loop.attacking_count = 5u;
    state.loop.player.working_index = 1u;
    state.loop.player.physics = 1u;
    event_count = 0;
    Sf2ModelAnimationArgs again = {0u, 1u, 1u, 0};
    assert(sf2_model_animation_play(&state, &working, &scene, &move, &again, &buffers, &observer, &result) == SF2_ANIM_OK);
    assert(result.played && result.sign_diagnostic && result.flushed == 2u && !result.priority_conflict);
    assert(state.loop.attacking_count == 0u && state.loop.active_count == 2u);
    assert(event_count == 3 && events[0][0] == 3u && events[0][1] == 3u && events[1][1] == 1u && events[2][0] == 0u);
    assert(state.loop.wall.facing == 1 && state.loop.player.first_frame == 2u && state.seeded == 1u);
    assert(state.loop.player.physics == 0u);

    /* Empty source animation: partial writes, +0x50 = 0, return 0. */
    uint8_t empty_bytes[4] = {0, 0, 0, 0};
    Sf2Animation empty;
    assert(sf2_anim_open(&empty, empty_bytes, sizeof(empty_bytes)) == SF2_ANIM_OK);
    move.animation = &empty;
    move.id = 8u;
    state.loop.player.mode = 0u;
    state.loop.active_count = 0u;
    event_count = 0;
    assert(sf2_model_animation_play(&state, &working, &scene, &move, &args, NULL, &observer, &result) == SF2_ANIM_OK);
    assert(!result.played && result.empty_animation && state.loop.player.playing == 0u && state.move == 8u);
    assert(working.frame_count == 0u && event_count == 0);
    return 0;
}
