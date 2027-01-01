#include "sf2/input_dispatch.h"
#include <stddef.h>
#include <string.h>

_Static_assert(sizeof(Sf2InputObject) == 5564, "InputObject size");
_Static_assert(offsetof(Sf2InputObject, gate_pair) == 5512, "InputObject gates");
_Static_assert(offsetof(Sf2InputObject, magic_word) == 5544, "InputObject magic");
_Static_assert(offsetof(Sf2InputObject, pending_key) == 5552, "InputObject pending");
_Static_assert(offsetof(Sf2InputObject, gate_flag) == 5556, "InputObject flags");
_Static_assert(offsetof(Sf2InputObject, enabled) == 5560, "InputObject enabled");
_Static_assert(sizeof(Sf2InputFight) == 20, "InputFight size");
_Static_assert(offsetof(Sf2InputFight, player) == 12, "InputFight players");
_Static_assert(offsetof(Sf2InputFight, active) == 14, "InputFight active");
_Static_assert(sizeof(Sf2InputDispatch) == 24, "InputDispatch size");
_Static_assert(sizeof(Sf2InputRoundStart) == 52, "InputRoundStart size");
_Static_assert(offsetof(Sf2InputRoundStart, notification) == 16, "InputRoundStart notification");
_Static_assert(offsetof(Sf2InputRoundStart, produced) == 48, "InputRoundStart produced");

static int frame_valid(const Sf2InputFrame *f) {
    return f->tap_count <= SF2_INPUT_BUTTONS && f->hold_count <= SF2_INPUT_BUTTONS &&
        f->release_count <= SF2_INPUT_BUTTONS;
}
static int object_valid(const Sf2InputObject *o) {
    const Sf2InputHistory *s = o ? &o->controller : NULL;
    return o && s->button_count <= SF2_INPUT_BUTTONS && s->recent_count <= 2u &&
        frame_valid(&s->current) && frame_valid(&s->published);
}
/* VFP vcmp.f32 + beq: equal operands open the gate, unordered/unequal block.
 * Integer IEEE-754 equality (NaN never equal, -0 == +0, denormals exact) so
 * the result does not depend on the 3DS FPSCR flush-to-zero/default-NaN mode. */
static int f32_equal(uint32_t a, uint32_t b) {
    if ((a & 0x7fffffffu) > 0x7f800000u || (b & 0x7fffffffu) > 0x7f800000u) return 0;
    return a == b || ((a | b) & 0x7fffffffu) == 0u;
}
static int gate_open(const Sf2InputObject *o, unsigned slot) {
    return !o->gate_flag[slot] || f32_equal(o->gate_pair[slot][0], o->gate_pair[slot][1]);
}

void sf2_input_object_init(Sf2InputObject *o) {
    if (!o) return;
    memset(o, 0, sizeof(*o));
    sf2_input_history_init(&o->controller);
}

Sf2AnimResult sf2_input_object_set_enabled(Sf2InputObject *o, uint32_t value) {
    if (!object_valid(o)) return SF2_ANIM_ARGUMENT;
    o->enabled = (uint8_t)value;
    if (value) {
        (void)sf2_input_history_reset(&o->controller);
        o->opaque_664 = 0u;
    }
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_input_object_press(Sf2InputObject *o, uint8_t magic_global, uint32_t key,
    Sf2InputNotification *notification, uint32_t *produced) {
    if (!object_valid(o) || !notification || !produced) return SF2_ANIM_ARGUMENT;
    int open = 1;
    switch (key) {
    case 16u: open = o->magic_word != 0u || magic_global; break;
    case 15u: open = gate_open(o, SF2_INPUT_GATE_RANGED); break;
    case 14u: open = gate_open(o, SF2_INPUT_GATE_KICK); break;
    case 13u: open = gate_open(o, SF2_INPUT_GATE_PUNCH); break;
    case 17u: open = gate_open(o, SF2_INPUT_GATE_RAID); break;
    default: break;
    }
    if (!open || !o->enabled) {
        Sf2InputNotification none = {0u, 0u};
        *notification = none;
        *produced = 0u;
        return SF2_ANIM_OK;
    }
    Sf2AnimResult rc = sf2_input_history_press(&o->controller, key, notification);
    if (rc == SF2_ANIM_OK) *produced = 1u;
    return rc;
}

Sf2AnimResult sf2_input_object_release(Sf2InputObject *o, uint32_t key,
    Sf2InputNotification *notification, uint32_t *produced) {
    if (!object_valid(o) || !notification || !produced) return SF2_ANIM_ARGUMENT;
    if (!o->enabled) {
        Sf2InputNotification none = {0u, 0u};
        *notification = none;
        *produced = 0u;
        return SF2_ANIM_OK;
    }
    Sf2AnimResult rc = sf2_input_history_release(&o->controller, key, notification);
    if (rc == SF2_ANIM_OK) *produced = 1u;
    return rc;
}

static int32_t swap_key(int32_t key) {
    switch (key) {
    case 1: return 5;  case 2: return 6;  case 3: return 7;  case 4: return 8;
    case 5: return 1;  case 6: return 2;  case 7: return 3;  case 8: return 4;
    case 9: return 10; case 10: return 9; case 11: return 12; case 12: return 11;
    default: return key;
    }
}

typedef struct {
    Sf2InputObject *object;
    uint32_t index;
    int32_t key;
    int proceed;
} Selection;

/* An existing, structurally valid object: required exactly where the original
 * dereferences the selected model (+0x1f4 accept read, +0x25c pending field,
 * 4a495860/4a495994 entry). */
static int usable(const Sf2InputObject *o) { return o && object_valid(o); }

/* Shared head of 4a408088 / 4a416d8c. A slot whose object index is not below
 * count is the original null pointer: it is only rejected (ARGUMENT, where
 * the original faults) once the original would dereference it. */
static Sf2AnimResult select_key(const Sf2InputFight *f, Sf2InputObject *objects,
    size_t count, int32_t key, uint32_t index, Selection *out) {
    uint32_t chosen = SF2_INPUT_NO_OBJECT;
    if (index == 0u || index == 1u) chosen = f->player[index];
    else if (index < f->roster_count) chosen = f->roster[index];
    Sf2InputObject *object = chosen != SF2_INPUT_NO_OBJECT && chosen < count ? &objects[chosen] : NULL;
    int32_t size = (int32_t)f->roster_count;
    int32_t result = -1;
    if (size > 0 && (int32_t)index < size) {
        if (!usable(object)) return SF2_ANIM_ARGUMENT; /* 4a495ab0 reads +0x1f4 */
        if (object->accepts_input) result = f->swap_keys ? swap_key(key) : key;
    }
    out->object = object;
    out->index = chosen;
    out->key = result;
    out->proceed = f->big_buttons || (uint32_t)result - 9u > 3u;
    return SF2_ANIM_OK;
}

static int fight_valid(const Sf2InputFight *f, const Sf2InputObject *objects, size_t count,
    const Sf2InputDispatch *dispatch) {
    return f && dispatch && (objects || !count) && f->roster_count <= SF2_INPUT_FIGHT_ROSTER;
}

static void finish(Sf2InputDispatch *d, const Selection *s, uint32_t forwarded,
    uint32_t produced, Sf2InputNotification n) {
    Sf2InputDispatch result = {s->key, s->object ? s->index : SF2_INPUT_NO_OBJECT,
        forwarded, produced, n};
    *d = result;
}

Sf2AnimResult sf2_input_fight_press(const Sf2InputFight *f, Sf2InputObject *objects,
    size_t count, int32_t key, uint32_t index, Sf2InputDispatch *dispatch) {
    if (!fight_valid(f, objects, count, dispatch)) return SF2_ANIM_ARGUMENT;
    Selection s = {NULL, SF2_INPUT_NO_OBJECT, -1, 0};
    Sf2InputNotification n = {0u, 0u};
    uint32_t forwarded = 0u, produced = 0u;
    if (f->active) {
        Sf2AnimResult rc = select_key(f, objects, count, key, index, &s);
        if (rc) return rc;
        if (s.proceed) {
            if (f->mode == 1) {
                if (!usable(s.object)) return SF2_ANIM_ARGUMENT; /* original reads +0x25c */
                if (s.object->pending_key == -1) s.object->pending_key = s.key;
            } else if (f->mode == 2 && s.key != -1) {
                /* 4a495860 dereferences the model; object_press validates it. */
                rc = sf2_input_object_press(s.object, f->magic_global, (uint32_t)s.key, &n, &produced);
                if (rc) return rc;
                forwarded = 1u;
            }
        }
    }
    finish(dispatch, &s, forwarded, produced, n);
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_input_fight_release(const Sf2InputFight *f, Sf2InputObject *objects,
    size_t count, int32_t key, uint32_t index, Sf2InputDispatch *dispatch) {
    if (!fight_valid(f, objects, count, dispatch)) return SF2_ANIM_ARGUMENT;
    Selection s = {NULL, SF2_INPUT_NO_OBJECT, -1, 0};
    Sf2InputNotification n = {0u, 0u};
    uint32_t forwarded = 0u, produced = 0u;
    if (f->active) {
        Sf2AnimResult rc = select_key(f, objects, count, key, index, &s);
        if (rc) return rc;
        if (s.proceed) {
            if (!usable(s.object)) return SF2_ANIM_ARGUMENT; /* original reads +0x25c */
            /* Pending clear and producer release touch disjoint fields and no
             * C listener runs in between; releasing first keeps errors atomic. */
            if (s.key != -1) {
                rc = sf2_input_object_release(s.object, (uint32_t)s.key, &n, &produced);
                if (rc) return rc;
                forwarded = 1u;
            }
            if (s.object->pending_key == s.key) s.object->pending_key = -1;
            /* 4a416ba0 follows; with developer flag 4a8fa441 == 0 it returns. */
        }
    }
    finish(dispatch, &s, forwarded, produced, n);
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_input_fight_round_start(const Sf2InputFight *f, Sf2InputObject *objects,
    size_t count, uint8_t *controls_byte, Sf2InputRoundStart *result) {
    if (!f || !controls_byte || !result || (!objects && count) ||
        f->roster_count > SF2_INPUT_FIGHT_ROSTER) return SF2_ANIM_ARGUMENT;
    Sf2InputObject *slot[SF2_INPUT_FIGHT_ROSTER];
    for (uint32_t i = 0; i < f->roster_count; ++i) {
        slot[i] = f->roster[i] < count ? &objects[f->roster[i]] : NULL;
        if (!usable(slot[i])) return SF2_ANIM_ARGUMENT; /* original faults in 4a495138 */
    }
    Sf2InputRoundStart out;
    memset(&out, 0, sizeof(out));
    for (uint32_t i = 0; i < SF2_INPUT_FIGHT_ROSTER; ++i) out.key[i] = -1;
    for (uint32_t i = 0; i < f->roster_count; ++i)
        (void)sf2_input_object_set_enabled(slot[i], 1u);       /* 4a495138(model, 1) */
    *controls_byte = 1u;                                        /* 4a4bfec8(+0x1bc, 1) */
    for (uint32_t i = 0; i < f->roster_count; ++i) {
        Sf2InputObject *o = slot[i];
        if (o->pending_key == -1) continue;
        uint32_t produced = 0u;
        out.key[i] = o->pending_key;
        /* Cannot fail: the model was validated and the producer press never
         * overflows. 4a495860 reads the key through &+0x25c. */
        (void)sf2_input_object_press(o, f->magic_global, (uint32_t)o->pending_key,
            &out.notification[i], &produced);
        out.produced[i] = (uint8_t)produced;
        o->pending_key = -1;
    }
    *result = out;
    return SF2_ANIM_OK;
}

int32_t sf2_input_3ds_action_key(uint32_t button) {
    static const int32_t keys[4] = {13, 14, 16, 15};
    return button < 4u ? keys[button] : -1;
}
