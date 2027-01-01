#include "sf2/model_frame.h"
#include <assert.h>
#include <math.h>
#include <string.h>

static uint32_t bits(float value)
{
    uint32_t out;
    memcpy(&out, &value, sizeof(out));
    return out;
}

static Sf2ModelFramePrelude prelude_of(int32_t countdown, float fade, float lo, float hi)
{
    Sf2ModelFramePrelude p;
    memset(&p, 0, sizeof(p));
    p.idle_countdown = countdown;
    p.fade_bits = bits(fade);
    p.limit_min_bits = bits(lo);
    p.limit_max_bits = bits(hi);
    p.bound_min_bits = 0xdeadbeefu;
    p.bound_max_bits = 0xcafef00du;
    p.key_latch = 7u;
    p.reserved[0] = p.reserved[1] = 0x5au;
    return p;
}

int main(void)
{
    Sf2SceneNode nodes[4];
    memset(nodes, 0, sizeof(nodes));
    nodes[0].position.x = -30.0f;
    nodes[1].position.x = 5.0f;
    nodes[2].position.x = 42.0f;
    nodes[3].position.x = -12.0f;
    Sf2ModelFramePreludeResult r;
    const float dt = 1.0f / 60.0f;

    /* Refusals leave every byte untouched. */
    Sf2ModelFramePrelude p = prelude_of(3, 1.0f, -10.0f, 10.0f);
    Sf2ModelFramePrelude before = p;
    memset(&r, 0x5a, sizeof(r));
    Sf2ModelFramePreludeResult untouched = r;
    assert(sf2_model_frame_prelude(NULL, 0u, bits(dt), nodes, 4u, &r) == SF2_ANIM_ARGUMENT);
    assert(sf2_model_frame_prelude(&p, 0u, bits(dt), nodes, 4u, NULL) == SF2_ANIM_ARGUMENT);
    assert(sf2_model_frame_prelude(&p, 0u, bits(dt), NULL, 4u, &r) == SF2_ANIM_ARGUMENT);
    p.idle_countdown = 0;
    before = p;
    assert(sf2_model_frame_prelude(&p, 0u, bits(dt), nodes, 4u, &r) == SF2_ANIM_UNSUPPORTED);
    assert(!memcmp(&p, &before, sizeof(p)) && !memcmp(&r, &untouched, sizeof(r)));

    /* +0x4dc set: a zero countdown is not counted and 0x4a49aff0 is not reached. */
    p.idle_animation = 1u;
    assert(sf2_model_frame_prelude(&p, 0u, bits(dt), nodes, 4u, &r) == SF2_ANIM_OK);
    assert(!r.idle_counted && p.idle_countdown == 0 && p.key_latch == 0u);
    assert(p.reserved[0] == 0x5au && p.reserved[1] == 0x5au);

    /* Countdown, fade decay and bound extension on both sides. */
    p = prelude_of(2, 1.0f, -10.0f, 10.0f);
    assert(sf2_model_frame_prelude(&p, 0u, bits(dt), nodes, 4u, &r) == SF2_ANIM_OK);
    assert(r.idle_counted && !r.fade_clamped && r.bounds_checked && r.bounds_written);
    assert(p.idle_countdown == 1 && p.fade_bits == bits(1.0f - dt));
    assert(p.bound_min_bits == bits(-30.0f) && p.bound_max_bits == bits(42.0f));
    assert(p.limit_min_bits == bits(-10.0f) && p.limit_max_bits == bits(10.0f));

    /* Negative countdown is held; fade below the frame time clamps to +0.0. */
    p = prelude_of(-1, 0.01f, -100.0f, 100.0f);
    assert(sf2_model_frame_prelude(&p, 0u, bits(dt), nodes, 4u, &r) == SF2_ANIM_OK);
    assert(!r.idle_counted && r.fade_clamped && p.fade_bits == 0u && p.idle_countdown == -1);
    assert(p.bound_min_bits == bits(-100.0f) && p.bound_max_bits == bits(100.0f));

    /* -0.0 minus +0.0 is not below zero and is stored as computed. */
    p = prelude_of(-1, -0.0f, -1.0f, 1.0f);
    assert(sf2_model_frame_prelude(&p, 0u, 0u, nodes, 0u, &r) == SF2_ANIM_OK);
    assert(!r.fade_clamped && p.fade_bits == 0x80000000u);
    /* Empty node vector: the limits are written unchanged. */
    assert(p.bound_min_bits == bits(-1.0f) && p.bound_max_bits == bits(1.0f));

    /* NaN limits never compare: the NaN patterns are passed through. */
    p = prelude_of(-1, 1.0f, NAN, 10.0f);
    p.limit_min_bits = 0x7fc00123u;
    assert(sf2_model_frame_prelude(&p, 0u, bits(dt), nodes, 4u, &r) == SF2_ANIM_OK);
    assert(p.bound_min_bits == 0x7fc00123u && p.bound_max_bits == bits(42.0f));

    /* Inverted limits: each side compares against its own limit only. */
    p = prelude_of(-1, 1.0f, 20.0f, -20.0f);
    assert(sf2_model_frame_prelude(&p, 0u, bits(dt), nodes, 4u, &r) == SF2_ANIM_OK);
    assert(p.bound_min_bits == bits(-30.0f) && p.bound_max_bits == bits(42.0f));

    /* Physics byte: no scan, no bounds write, NULL nodes accepted. */
    p = prelude_of(-1, 1.0f, -10.0f, 10.0f);
    assert(sf2_model_frame_prelude(&p, 1u, bits(dt), NULL, 4u, &r) == SF2_ANIM_OK);
    assert(r.bounds_checked && !r.bounds_written);
    assert(p.bound_min_bits == 0xdeadbeefu && p.bound_max_bits == 0xcafef00du);

    /* INT32_MAX counts down without overflow. */
    p = prelude_of(INT32_MAX, 1.0f, -10.0f, 10.0f);
    assert(sf2_model_frame_prelude(&p, 0u, bits(dt), nodes, 4u, &r) == SF2_ANIM_OK);
    assert(p.idle_countdown == INT32_MAX - 1);

    /* Core with a closed pose gate: prelude only, animation/controller may be NULL. */
    Sf2ModelFrameGates gates = {0, 1, 0, 0};
    Sf2ModelFramePose pose;
    p = prelude_of(1, 2.0f, -10.0f, 10.0f);
    assert(sf2_model_frame_core(&p, &gates, bits(dt), nodes, 4u, NULL, 1u, NULL, &r, &pose) == SF2_ANIM_OK);
    assert(r.idle_counted && p.idle_countdown == 0 && !pose.pose_updated && r.bounds_written);
    /* The next core call would reach 0x4a49aff0: refused before any write. */
    before = p;
    memset(&r, 0x5a, sizeof(r));
    memset(&pose, 0x5a, sizeof(pose));
    Sf2ModelFramePose pose_untouched = pose;
    assert(sf2_model_frame_core(&p, &gates, bits(dt), nodes, 4u, NULL, 1u, NULL, &r, &pose) ==
           SF2_ANIM_UNSUPPORTED);
    assert(!memcmp(&p, &before, sizeof(p)) && !memcmp(&r, &untouched, sizeof(r)) &&
           !memcmp(&pose, &pose_untouched, sizeof(pose)));
    /* Open pose gate with a NULL animation is refused before the prelude runs. */
    p.idle_countdown = 4;
    before = p;
    gates.pose_enabled = 1u;
    assert(sf2_model_frame_core(&p, &gates, bits(dt), nodes, 4u, NULL, 1u, NULL, &r, &pose) == SF2_ANIM_ARGUMENT);
    assert(!memcmp(&p, &before, sizeof(p)) && !memcmp(&r, &untouched, sizeof(r)));
    assert(sf2_model_frame_core(&p, NULL, bits(dt), nodes, 4u, NULL, 1u, NULL, &r, &pose) == SF2_ANIM_ARGUMENT);
    assert(sf2_model_frame_core(&p, &gates, bits(dt), nodes, 4u, NULL, 1u, NULL, &r, NULL) == SF2_ANIM_ARGUMENT);
    return 0;
}
