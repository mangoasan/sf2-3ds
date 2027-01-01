#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "sf2/move_event.h"

static Sf2MoveText text(const char *s) { return (Sf2MoveText){s, (uint32_t)strlen(s)}; }

static uint32_t match(const Sf2MoveEventSpec *s, const Sf2MoveEvent *e, const Sf2MoveConditionContext *x,
                      uint32_t parent)
{
    uint32_t v = 0xeeu;
    assert(sf2_move_event_match_context(s, e, x, parent, &v) == SF2_ANIM_OK);
    assert(v <= 1u);
    return v;
}

int main(void)
{
    Sf2MoveConditionContext x;
    memset(&x, 0, sizeof x);
    Sf2MoveText me[2] = {text("Idle"), text("Run")};
    Sf2MoveText enemy[1] = {text("Walk")};
    Sf2MoveText moves[2] = {text("Run"), text("Idle")};
    x.animations[0] = (Sf2MoveTextList){me, 2u};
    x.animations[1] = (Sf2MoveTextList){enemy, 1u};
    Sf2MoveEventSpec s;
    memset(&s, 0, sizeof s);
    Sf2MoveEvent e;
    memset(&e, 0, sizeof e);
    s.type = e.type = 10u;
    s.player = 1u;

    /* the checkpointed matcher still refuses this type */
    uint32_t v = 0xeeeeeeeeu;
    assert(sf2_move_event_match(&s, &e, &v) == SF2_ANIM_UNSUPPORTED && v == 0xeeeeeeeeu);

    assert(match(&s, &e, &x, 0u) == 1u);          /* empty Name: 1 */
    s.negate = 1u;
    assert(match(&s, &e, &x, 0u) == 1u);          /* ... without Not */
    s.negate = 0u;
    s.name = text("Run");
    assert(match(&s, &e, &x, 0u) == 1u);
    s.name = text("Ru");
    assert(match(&s, &e, &x, 0u) == 0u);
    s.negate = 1u;
    assert(match(&s, &e, &x, 0u) == 1u);
    s.negate = 0u;

    /* Enemy: blocked by a parent of the event model (no Not), else +0x2c */
    s.type = e.type = 9u;
    s.player = 2u;
    s.name = text("Walk");
    assert(match(&s, &e, &x, 0u) == 1u);
    assert(match(&s, &e, &x, 1u) == 0u);
    s.negate = 1u;
    assert(match(&s, &e, &x, 1u) == 0u);
    s.negate = 0u;
    s.player = 0u;                                /* no names */
    assert(match(&s, &e, &x, 0u) == 0u);
    s.player = 5u;
    s.name = text("Idle");
    assert(match(&s, &e, &x, 0u) == 1u);

    /* $Move: the first animation name against all Move names */
    s.type = e.type = 3u;
    s.player = 1u;
    s.name = text("$Move");
    assert(match(&s, &e, &x, 0u) == 0u);          /* no Move names */
    x.moves = (Sf2MoveTextList){moves, 2u};
    assert(match(&s, &e, &x, 0u) == 1u);          /* "Idle" is the second Move name */
    x.moves.count = 1u;                           /* only "Run": not the first animation */
    assert(match(&s, &e, &x, 0u) == 0u);
    s.player = 3u;                                /* empty list -> "" */
    Sf2MoveText empty[1] = {text("")};
    x.moves = (Sf2MoveTextList){empty, 1u};
    assert(match(&s, &e, &x, 0u) == 1u);

    /* other types behave as sf2_move_event_match */
    s.type = e.type = 2u;
    assert(match(&s, &e, &x, 0u) == 1u);
    s.type = e.type = 6u;
    assert(sf2_move_event_match_context(&s, &e, &x, 0u, &v) == SF2_ANIM_UNSUPPORTED);

    /* refusals before any write */
    s.type = e.type = 10u;
    x.moves = (Sf2MoveTextList){NULL, 1u};
    assert(sf2_move_event_match_context(&s, &e, &x, 0u, &v) == SF2_ANIM_ARGUMENT);
    assert(sf2_move_event_match_context(&s, &e, 0, 0u, &v) == SF2_ANIM_ARGUMENT);
    assert(v == 0xeeeeeeeeu);
    puts("test_move_event_animation: PASS");
    return 0;
}
