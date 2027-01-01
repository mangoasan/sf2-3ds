#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "sf2/move_event.h"

static Sf2MoveText text(const char *s) { return (Sf2MoveText){s, (uint32_t)strlen(s)}; }

static uint32_t match(const Sf2MoveEventSpec *s, const Sf2MoveEvent *e)
{
    uint32_t v = 0xeeu;
    assert(sf2_move_event_match(s, e, &v) == SF2_ANIM_OK);
    assert(v <= 1u);
    return v;
}

int main(void)
{
    Sf2MoveEventSpec s;
    Sf2MoveEvent e;
    memset(&s, 0, sizeof s);
    memset(&e, 0, sizeof e);

    /* type mismatch is 0 whatever the spec (even an unported one) */
    s.type = 10u;
    e.type = 2u;
    assert(match(&s, &e) == 0u);

    /* KeyPressed / EveryFrame / Birth: Not ^ 1 */
    s.type = e.type = 2u;
    assert(match(&s, &e) == 1u);
    s.negate = 1u;
    assert(match(&s, &e) == 0u);
    s.negate = 0u;
    s.type = e.type = 14u;
    assert(match(&s, &e) == 1u);

    /* RoundStageStart: stage equality under Not */
    s.type = e.type = 1u;
    s.stage = 7;
    e.stage = 7;
    assert(match(&s, &e) == 1u);
    e.stage = 2;
    assert(match(&s, &e) == 0u);
    s.negate = 1u;
    assert(match(&s, &e) == 1u);
    s.negate = 0u;

    /* RoundStart / RoundEnd / WallHit and unknown types: 0, Not ignored */
    s.type = e.type = 8u;
    s.negate = 1u;
    assert(match(&s, &e) == 0u);
    s.type = e.type = 0u;
    assert(match(&s, &e) == 0u);
    s.negate = 0u;

    /* IntervalEnd: Type Attack/Block/Invulnerable then Name */
    Sf2MoveLiveInterval iv = {text("Uninterrupt"), 4u};
    s.type = e.type = 12u;
    e.interval = &iv;
    s.name = text("Uninterrupt");
    assert(match(&s, &e) == 1u);
    iv.name = text("Uninterrupx");
    assert(match(&s, &e) == 0u);
    iv.name = text("Uninterrup");
    assert(match(&s, &e) == 0u);
    s.type_name = text("Attack");
    iv.name = text("Uninterrupt");
    assert(match(&s, &e) == 1u);
    iv.type = 5u;
    assert(match(&s, &e) == 0u);
    s.type_name = text("Block");
    assert(match(&s, &e) == 1u);
    s.type_name = text("attack");          /* not a known Type: no type check */
    iv.type = 0u;
    assert(match(&s, &e) == 1u);
    s.negate = 1u;
    assert(match(&s, &e) == 0u);
    s.negate = 0u;
    s.name = text("");                     /* empty Name accepts any interval */
    s.type_name = text("");
    e.interval = 0;                        /* ... and does not read it */
    assert(match(&s, &e) == 1u);
    s.type = e.type = 11u;
    assert(match(&s, &e) == 1u);

    /* refusals before any write */
    uint32_t v = 0xeeeeeeeeu;
    s.name = text("Uninterrupt");
    assert(sf2_move_event_match(&s, &e, &v) == SF2_ANIM_ARGUMENT);   /* interval needed */
    s.type_name = text("Invulnerable");
    s.name = text("");
    assert(sf2_move_event_match(&s, &e, &v) == SF2_ANIM_ARGUMENT);
    const uint32_t unported[] = {3u, 6u, 7u, 9u, 10u, 15u};
    for (unsigned i = 0; i < sizeof unported / sizeof unported[0]; ++i) {
        s.type = e.type = unported[i];
        assert(sf2_move_event_match(&s, &e, &v) == SF2_ANIM_UNSUPPORTED);
    }
    s.name = (Sf2MoveText){NULL, 2u};
    assert(sf2_move_event_match(&s, &e, &v) == SF2_ANIM_ARGUMENT);
    assert(sf2_move_event_match(0, &e, &v) == SF2_ANIM_ARGUMENT);
    assert(sf2_move_event_match(&s, 0, &v) == SF2_ANIM_ARGUMENT);
    assert(v == 0xeeeeeeeeu);
    puts("test_move_event: PASS");
    return 0;
}
