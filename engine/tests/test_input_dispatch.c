#include "sf2/input_dispatch.h"
#include <assert.h>
#include <string.h>

static Sf2InputFight fight(void) {
    Sf2InputFight f;
    memset(&f, 0, sizeof(f));
    f.mode = 2; f.roster_count = 2; f.roster[1] = 1; f.player[1] = 1;
    f.active = 1; f.big_buttons = 1;
    return f;
}

int main(void) {
    static Sf2InputObject o[2], before[2];
    Sf2InputFight f = fight();
    Sf2InputDispatch d;
    Sf2InputNotification n;
    uint32_t produced = 77u;
    for (int i = 0; i < 2; ++i) { sf2_input_object_init(&o[i]); o[i].enabled = 1; o[i].accepts_input = 1; o[i].pending_key = -1; }
    /* Fight press -> ModelObject -> producer channel 0. */
    assert(sf2_input_fight_press(&f, o, 2, 13, 0, &d) == SF2_ANIM_OK);
    assert(d.forwarded && d.produced && d.notification.emitted && d.key == 13 && d.object == 0);
    assert(o[0].controller.current.tap_count == 1 && o[1].controller.current.tap_count == 0);
    /* Swap table and BigButtons gate on keys 9..12. */
    f.swap_keys = 1;
    assert(sf2_input_fight_press(&f, o, 2, 1, 1, &d) == 0 && d.key == 5);
    f.big_buttons = 0;
    assert(sf2_input_fight_press(&f, o, 2, 10, 1, &d) == 0 && d.key == 9 && !d.forwarded);
    f = fight();
    /* Gates: NaN pair blocks, -0/+0 passes, magic word or global passes. */
    o[0].gate_flag[SF2_INPUT_GATE_KICK] = 1;
    o[0].gate_pair[SF2_INPUT_GATE_KICK][0] = 0x7fc00000u; o[0].gate_pair[SF2_INPUT_GATE_KICK][1] = 0x7fc00000u;
    assert(sf2_input_object_press(&o[0], 0, 14, &n, &produced) == 0 && !produced && !n.emitted);
    o[0].gate_pair[SF2_INPUT_GATE_KICK][0] = 0x80000000u; o[0].gate_pair[SF2_INPUT_GATE_KICK][1] = 0u;
    assert(sf2_input_object_press(&o[0], 0, 14, &n, &produced) == 0 && produced && n.emitted);
    o[0].gate_pair[SF2_INPUT_GATE_KICK][0] = 1u; /* denormal != +0 regardless of FPSCR */
    assert(sf2_input_object_press(&o[0], 0, 14, &n, &produced) == 0 && !produced);
    assert(sf2_input_object_press(&o[0], 0, 16, &n, &produced) == 0 && !produced);
    assert(sf2_input_object_press(&o[0], 1, 16, &n, &produced) == 0 && produced);
    /* Release gate only checks enabled. */
    o[0].enabled = 0;
    assert(sf2_input_object_release(&o[0], 13, &n, &produced) == 0 && !produced);
    /* 4a495138: low byte stored, any nonzero word resets and clears +0x664. */
    o[0].opaque_664 = 9u;
    assert(sf2_input_object_set_enabled(&o[0], 0x100u) == 0 && o[0].enabled == 0 && o[0].opaque_664 == 0);
    assert(o[0].controller.current.tap_count == 0 && o[0].controller.recent_count == 0);
    o[0].opaque_664 = 9u;
    assert(sf2_input_object_set_enabled(&o[0], 0u) == 0 && o[0].opaque_664 == 9u);
    o[0].enabled = 1;
    /* Mode 1 records the first key once; release clears an equal pending key. */
    f.mode = 1;
    assert(sf2_input_fight_press(&f, o, 2, 3, 0, &d) == 0 && o[0].pending_key == 3 && !d.forwarded);
    assert(sf2_input_fight_press(&f, o, 2, 5, 0, &d) == 0 && o[0].pending_key == 3);
    assert(sf2_input_fight_release(&f, o, 2, 3, 0, &d) == 0 && o[0].pending_key == -1 && d.forwarded);
    /* Missing object: original faults (reject, no mutation) or ignores it. */
    memcpy(before, o, sizeof(o));
    d.key = 1234;
    assert(sf2_input_fight_press(&f, o, 2, 13, 5, &d) == SF2_ANIM_ARGUMENT && d.key == 1234);
    assert(sf2_input_fight_release(&f, o, 2, 13, 5, &d) == SF2_ANIM_ARGUMENT);
    f.mode = 2;
    assert(sf2_input_fight_press(&f, o, 2, 13, 5, &d) == 0 && d.object == SF2_INPUT_NO_OBJECT && !d.forwarded);
    assert(sf2_input_fight_press(&f, o, 2, 13, 0x80000000u, &d) == SF2_ANIM_ARGUMENT);
    assert(!memcmp(before, o, sizeof(o)));
    /* No objects, NULL players, empty roster: 4a408088 ignores the model in
     * mode 2/other modes; mode 1 and key-up read +0x25c (original faults). */
    {
        Sf2InputFight e = fight();
        e.roster_count = 0; e.player[0] = e.player[1] = SF2_INPUT_NO_SLOT;
        assert(sf2_input_fight_press(&e, NULL, 0, 13, 0, &d) == 0 && d.key == -1 &&
               d.object == SF2_INPUT_NO_OBJECT && !d.forwarded && !d.produced);
        e.mode = 0;
        assert(sf2_input_fight_press(&e, NULL, 0, 13, 1, &d) == 0 && !d.forwarded);
        e.mode = 1; d.key = 1234;
        assert(sf2_input_fight_press(&e, NULL, 0, 13, 0, &d) == SF2_ANIM_ARGUMENT && d.key == 1234);
        e.mode = 2;
        assert(sf2_input_fight_release(&e, NULL, 0, 13, 0, &d) == SF2_ANIM_ARGUMENT && d.key == 1234);
        /* Index past object_count is the same NULL; the signed roster gate
         * then reads +0x1f4 and must reject without mutation. */
        e.player[0] = 2;
        assert(sf2_input_fight_press(&e, o, 2, 13, 0, &d) == 0 && !d.forwarded);
        e.roster_count = 2;
        assert(sf2_input_fight_press(&e, o, 2, 13, 0, &d) == SF2_ANIM_ARGUMENT);
        assert(!memcmp(before, o, sizeof(o)));
    }
    /* Round-start block 4a40a028..4a40a0b4: enable+reset every roster model,
     * raise the controls byte, replay pending keys once, store -1. */
    {
        Sf2InputFight r = fight();
        Sf2InputRoundStart rs;
        uint8_t controls = 0;
        r.roster[0] = 0; r.roster[1] = 1; r.roster[2] = 0; r.roster_count = 3;
        o[0].pending_key = 13; o[1].pending_key = -1; o[0].enabled = 0; o[1].opaque_664 = 5u;
        assert(sf2_input_object_press(&o[1], 0, 3, &n, &produced) == 0); /* dirty, enabled */
        assert(sf2_input_fight_round_start(&r, o, 2, &controls, &rs) == 0 && controls == 1);
        assert(rs.key[0] == 13 && rs.produced[0] && rs.notification[0].emitted && rs.key[1] == -1 && rs.key[2] == -1);
        assert(o[0].pending_key == -1 && o[0].enabled == 1 && o[0].controller.current.tap_count == 1);
        assert(o[1].controller.current.tap_count == 0 && o[1].opaque_664 == 0);
        /* Missing roster model or controls object: reject before any store. */
        o[1].pending_key = 14; memcpy(before, o, sizeof(o)); controls = 0;
        r.roster[2] = SF2_INPUT_NO_SLOT;
        assert(sf2_input_fight_round_start(&r, o, 2, &controls, &rs) == SF2_ANIM_ARGUMENT && controls == 0);
        r.roster[2] = 0;
        assert(sf2_input_fight_round_start(&r, o, 2, NULL, &rs) == SF2_ANIM_ARGUMENT);
        assert(!memcmp(before, o, sizeof(o)));
        o[1].pending_key = -1;
    }
    /* Inactive fight ignores everything; invalid views reject. */
    f.active = 0;
    assert(sf2_input_fight_release(&f, o, 2, 13, 5, &d) == 0 && d.key == -1);
    f.roster_count = 5;
    assert(sf2_input_fight_press(&f, o, 2, 13, 0, &d) == SF2_ANIM_ARGUMENT);
    f = fight(); f.player[0] = 7;
    assert(sf2_input_fight_press(&f, o, 2, 13, 0, &d) == SF2_ANIM_ARGUMENT);
    o[1].controller.recent_count = 3;
    assert(sf2_input_object_set_enabled(&o[1], 1) == SF2_ANIM_ARGUMENT);
    assert(sf2_input_object_press(NULL, 0, 13, &n, &produced) == SF2_ANIM_ARGUMENT);
    assert(sf2_input_3ds_action_key(0) == 13 && sf2_input_3ds_action_key(3) == 15 && sf2_input_3ds_action_key(4) == -1);
    sf2_input_object_init(NULL);
    return 0;
}
