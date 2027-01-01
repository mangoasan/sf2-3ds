#include <assert.h>
#include <string.h>
#include "sf2/move_context.h"
#include "sf2/move_event.h"

int main(void)
{
    const Sf2MoveText old[] = {{"UpperCut", 8u}};
    const Sf2MoveText physics[] = {{"FrontKick", 9u}, {"UpperCut", 8u}};
    const Sf2MoveText bad[] = {{0, 1u}};
    Sf2MoveTextList empty = {0, 0u};
    Sf2MoveConditionContext ctx = {0};
    ctx.animations[0] = (Sf2MoveTextList){old, 1u};
    ctx.moves = (Sf2MoveTextList){old, 1u};
    Sf2MoveContextAnimationData data;
    memset(&data, 0xa5, sizeof data);
    Sf2MoveContextAnimationModel model = {{0, 0u}, 0, old, 7u, 9u, 255u, {0}};
    Sf2MoveEventSpec spec = {{"$Move", 5u}, {0, 0u}, 10u, 1u, 0, 0, {0}};
    Sf2MoveEvent event = {0, 10u, 0, 0, {0}};
    uint32_t matched = 99u;

    assert(sf2_move_context_animation_names(0, 0, 0) == SF2_ANIM_OK);
    assert(sf2_move_context_animation_names(&ctx.animations[0], &data, &model) == SF2_ANIM_OK);
    assert(ctx.animations[0].items == old); /* empty physics retains previous */
    assert(data.word_260 == 7u && data.word_264 == 9u && data.field_3f8 == old);
    assert(data.reserved_4 == 0xa5a5a5a5u && data.reserved_c == 0xa5a5a5a5u);
    assert(sf2_move_event_match_context(&spec, &event, &ctx, 0u, &matched) == SF2_ANIM_OK && matched == 1u);
    model.physics_names = (Sf2MoveTextList){physics, 2u};
    assert(sf2_move_context_animation_names(&ctx.animations[0], &data, &model) == SF2_ANIM_OK);
    assert(sf2_move_event_match_context(&spec, &event, &ctx, 0u, &matched) == SF2_ANIM_OK && matched == 0u);
    model.physics_active = 0u;
    assert(sf2_move_context_animation_names(&ctx.animations[0], &data, &model) == SF2_ANIM_OK);
    assert(ctx.animations[0].items == physics); /* no Move retains physics names */
    model.move_names = &empty;
    assert(sf2_move_context_animation_names(&ctx.animations[0], &data, &model) == SF2_ANIM_OK);
    assert(ctx.animations[0].count == 0u); /* empty Move clears */
    Sf2MoveContextAnimationData before = data;
    Sf2MoveTextList before_names = ctx.animations[0];
    model.physics_active = 1u;
    model.physics_names = (Sf2MoveTextList){bad, 1u};
    assert(sf2_move_context_animation_names(&ctx.animations[0], &data, &model) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&data, &before, sizeof data) == 0);
    assert(memcmp(&ctx.animations[0], &before_names, sizeof before_names) == 0);
    assert(sf2_move_context_animation_names(0, &data, &model) == SF2_ANIM_ARGUMENT);
    return 0;
}
