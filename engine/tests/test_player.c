#include "sf2/animation_player.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void)
{
    Sf2Vec3 points[3] = {{0,0,0},{0,0,0},{1,2,3}}, curves[4] = {{0}};
    Sf2AnimWorking working = {points,3,1,0,0};
    Sf2SceneNode node = {0};
    Sf2AnimPlayer player, before;
    assert(sf2_anim_player_begin(NULL, &working, 2, 0, 0, 0) == SF2_ANIM_ARGUMENT);
    assert(sf2_anim_player_begin(&player, &working, 65536, 0, 0, 0) == SF2_ANIM_RANGE);
    assert(sf2_anim_player_begin(&player, &working, 2, 0, 0, 0) == SF2_ANIM_OK);
    before = player;
    assert(sf2_anim_player_update_pose(&player, &working, &node, 1, curves, 2, 1, 0) == SF2_ANIM_RANGE);
    assert(memcmp(&player, &before, sizeof(player)) == 0 && working.frame_count == 3);
    assert(sf2_anim_player_update_pose(&player, &working, &node, 1, curves, 4, 0, 0) == SF2_ANIM_RANGE);
    assert(sf2_anim_player_update_pose(&player, &working, &node, 1, curves, 4, UINT32_MAX, 0) == SF2_ANIM_RANGE);
    node.source_kind = SF2_MACRO_NODE;
    assert(sf2_anim_player_update_pose(&player, &working, &node, 1, curves, 4, 1, 1) == SF2_ANIM_UNSUPPORTED);
    assert(memcmp(&player, &before, sizeof(player)) == 0);
    for (unsigned i = 0; i < 10; ++i)
        assert(sf2_anim_player_update_pose(&player, &working, &node, 1, curves, 4, 1, 0) == SF2_ANIM_OK);
    assert(!player.playing && !player.pending_end && !player.ended && !working.frame_count);
    assert(player.working_index == 4 && player.frame_id == 2 && player.update_count == 10);
    working.frame_count = 3; working.source_first = 1;
    assert(sf2_anim_player_begin(&player, &working, 2, 1, 0, 0) == SF2_ANIM_UNSUPPORTED);
    puts("player: bounded curves, invalid factors/flags and completion passed");
    return 0;
}
