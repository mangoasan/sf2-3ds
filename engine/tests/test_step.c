#include "sf2/animation_step.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void)
{
    Sf2SceneNode nodes[3] = {0};
    Sf2Vec3 curves[9] = {0};
    Sf2AnimStep state = {0}, saved;
    state.inverse_factor = 1;
    state.timing_factor = 1;
    assert(sf2_anim_apply_step(nodes, 3, curves, 0, &state, 1, 0) == SF2_ANIM_RANGE);
    assert(sf2_anim_apply_step(nodes, 3, curves, 3, &state, 0, 0) == SF2_ANIM_RANGE);
    nodes[2].source_kind = SF2_MACRO_NODE;
    saved = state;
    assert(sf2_anim_apply_step(nodes, 3, curves, 3, &state, 1, 1) == SF2_ANIM_UNSUPPORTED);
    assert(memcmp(&state, &saved, sizeof(state)) == 0);
    curves[0] = (Sf2Vec3){1, 2, 3};
    curves[3] = (Sf2Vec3){4, 5, 6};
    curves[6] = (Sf2Vec3){7, 8, 9};
    assert(sf2_anim_apply_step(nodes, 3, curves, 3, &state, 1, 0) == SF2_ANIM_OK);
    assert(state.sample_index == 1 && state.phase_boundary);
    assert(nodes[2].position.x == 7 && nodes[2].flags[11]);
    state.sample_index = 3;
    assert(sf2_anim_apply_step(nodes, 3, curves, 3, &state, 1, 0) == SF2_ANIM_RANGE);
    Sf2AnimWorking working = {0};
    assert(sf2_anim_seed_history(&working, NULL, NULL, 0, 2) == SF2_ANIM_RANGE);
    Sf2Vec3 current[3] = {{2, 2, 2}}, previous[3] = {{1, 1, 1}}, service[6];
    working.points = service; working.node_count = 3; working.frame_count = 2;
    assert(sf2_anim_seed_history(&working, current, previous, 2, 2) == SF2_ANIM_RANGE);
    assert(sf2_anim_seed_history(&working, current, previous, 3, 2) == SF2_ANIM_OK);
    assert(service[0].x == 1 && service[3].x == 3); /* integer half is 1 */
    Sf2Vec3 mirrored[6] = {{1, 0, 0}, {2, 0, 0}, {3, 0, 0}, {4, 0, 0}, {10, 0, 0}, {-10, 0, 0}};
    Sf2AnimWorking mirror_work = {mirrored, 3, 2, 0, 0};
    Sf2SceneNode model[2] = {0};
    model[0].position.x = 1; model[1].position.x = -1;
    Sf2ScenePair pairs[2] = {{0, 1}, {99, 100}};
    Sf2AnimMirror mirror_state = {0, 0};
    assert(sf2_anim_mirror_working(&mirror_work, model, 2, pairs, 2, 0, -1, &mirror_state) == SF2_ANIM_OK);
    assert(mirror_state.mirrored && mirror_state.pivot_node == 1);
    assert(mirrored[0].x == -1 && mirrored[1].x == -2 && mirrored[4].x == 10);
    assert(sf2_anim_mirror_working(&mirror_work, model, 2, pairs, 2, 0, 0, &mirror_state) == SF2_ANIM_RANGE);
    Sf2AnimAlignSpec align = {0};
    align.source_type = SF2_ALIGN_NODES; align.target_type = SF2_ALIGN_NODES;
    align.source_mirror_node = align.target_mirror_node = UINT32_MAX;
    align.axis_mask = 5; align.shift_model_node = UINT32_MAX;
    Sf2AnimAlignContext context = {0};
    context.actors[0].nodes = model; context.actors[0].node_count = 2;
    context.actors[0].present = 1; context.facing = 1;
    assert(sf2_anim_align(&mirror_work, &align, &context) == SF2_ANIM_OK);
    assert(mirrored[4].x == model[0].position.x);
    align.source_player = 4;
    assert(sf2_anim_align(&mirror_work, &align, &context) == SF2_ANIM_UNSUPPORTED);
    Sf2AnimWall wall = {0};
    wall.facing = 1; wall.wall_at_e0 = -100; wall.wall_at_e4 = 100;
    assert(sf2_anim_correct_walls(&mirror_work, 0, 2, &wall) == SF2_ANIM_RANGE);
    assert(sf2_anim_correct_walls(&mirror_work, UINT32_MAX, 0, &wall) == SF2_ANIM_OK);
    assert(wall.shift == 0);
    puts("animation step: invalid states, unknown flags and history bounds passed");
    return 0;
}
