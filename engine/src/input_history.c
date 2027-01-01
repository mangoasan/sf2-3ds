#include "sf2/input_history.h"
#include <stddef.h>
#include <string.h>

_Static_assert(sizeof(Sf2InputButton) == 12, "InputButton size");
_Static_assert(sizeof(Sf2InputFrame) == 1844, "InputFrame size");
_Static_assert(offsetof(Sf2InputFrame, tap_count) == 1800, "InputFrame counts");
_Static_assert(offsetof(Sf2InputFrame, orientation) == 1840, "InputFrame orientation");
_Static_assert(sizeof(Sf2InputHistory) == 5512, "InputHistory size");
_Static_assert(offsetof(Sf2InputHistory, current) == 1804, "InputHistory current");
_Static_assert(offsetof(Sf2InputHistory, published) == 3648, "InputHistory published");
_Static_assert(offsetof(Sf2InputHistory, frame_ticks) == 5504, "InputHistory clocks");
_Static_assert(sizeof(Sf2InputNotification) == 8, "InputNotification size");

static int frame_valid(const Sf2InputFrame *f) {
    return f && f->tap_count <= SF2_INPUT_BUTTONS && f->hold_count <= SF2_INPUT_BUTTONS &&
        f->release_count <= SF2_INPUT_BUTTONS;
}
static int valid(const Sf2InputHistory *s) {
    return s && s->button_count <= SF2_INPUT_BUTTONS && s->recent_count <= 2u &&
        frame_valid(&s->current) && frame_valid(&s->published);
}
static void clear_frame(Sf2InputFrame *f) {
    f->tap_count = f->hold_count = f->release_count = f->disjoint = 0u;
}
static void held_keys(Sf2InputHistory *s) {
    s->current.hold_count = 0u;
    for (uint32_t i = 0; i < s->button_count; ++i)
        if (s->buttons[i].held)
            s->current.hold[s->current.hold_count++] = s->buttons[i].logical;
}
Sf2AnimResult sf2_input_frame_view(Sf2InputFrame *f, Sf2KeyInfo *view) {
    if (!frame_valid(f) || !view) return SF2_ANIM_ARGUMENT;
    Sf2KeyInfo result = {{f->tap, f->tap_count}, {f->hold, f->hold_count},
        {f->release, f->release_count}, f->disjoint};
    *view = result;
    return SF2_ANIM_OK;
}
void sf2_input_history_init(Sf2InputHistory *s) {
    if (!s) return;
    memset(s, 0, sizeof(*s));
    s->button_count = SF2_INPUT_BUTTONS;
    for (uint32_t i = 0; i < SF2_INPUT_BUTTONS; ++i)
        s->buttons[i].physical = s->buttons[i].logical = i + 1u;
}
Sf2AnimResult sf2_input_history_reset(Sf2InputHistory *s) {
    if (!valid(s)) return SF2_ANIM_ARGUMENT;
    clear_frame(&s->published);
    clear_frame(&s->current);
    s->recent_count = 0u;
    for (uint32_t i = 0; i < s->button_count; ++i) s->buttons[i].held = 0u;
    return SF2_ANIM_OK;
}
static Sf2InputButton *find_button(Sf2InputHistory *s, uint32_t physical) {
    Sf2InputButton *found = NULL;
    for (uint32_t i = 0; i < s->button_count; ++i)
        if (s->buttons[i].physical == physical) found = &s->buttons[i];
    return found;
}
Sf2AnimResult sf2_input_history_press(Sf2InputHistory *s, uint32_t physical,
    Sf2InputNotification *notification) {
    if (!valid(s) || !notification) return SF2_ANIM_ARGUMENT;
    Sf2InputButton *b = find_button(s, physical);
    Sf2InputNotification event = {0u, 0u};
    if (b && !b->held) {
        b->held = 1u;
        s->recent_ticks = 0u;
        if (s->recent_count == 2u) {
            s->recent[0] = s->recent[1];
            s->recent_count = 1u;
        }
        s->recent[s->recent_count++] = b->logical;
        clear_frame(&s->current);
        s->current.tap_count = s->recent_count;
        for (uint32_t i = 0; i < s->recent_count; ++i) s->current.tap[i] = s->recent[i];
        held_keys(s);
        Sf2KeyInfo view;
        (void)sf2_input_frame_view(&s->current, &view);
        (void)sf2_keys_finalize(&view);
        s->current.disjoint = view.disjoint;
        event.emitted = 1u;
    }
    *notification = event;
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_input_history_release(Sf2InputHistory *s, uint32_t physical,
    Sf2InputNotification *notification) {
    if (!valid(s) || !notification) return SF2_ANIM_ARGUMENT;
    Sf2InputButton *b = find_button(s, physical);
    Sf2InputNotification event = {0u, 0u};
    if (b) {
        uint32_t index = 0u;
        while (index < s->current.tap_count && s->current.tap[index] != b->logical) ++index;
        if (index == s->current.tap_count) {
            index = 0u;
            while (index < s->current.hold_count && s->current.hold[index] != b->logical) ++index;
            if (index < s->current.hold_count) {
                if (s->current.release_count == SF2_INPUT_BUTTONS) return SF2_ANIM_RANGE;
                s->current.release[s->current.release_count++] = b->logical;
                for (uint32_t i = index + 1u; i < s->current.hold_count; ++i)
                    s->current.hold[i - 1u] = s->current.hold[i];
                --s->current.hold_count;
                event.emitted = 1u;
                event.channel = 1u;
            }
        }
        b->held = 0u;
    }
    *notification = event;
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_input_history_tick(Sf2InputHistory *s) {
    if (!valid(s)) return SF2_ANIM_ARGUMENT;
    if (s->frame_ticks == 30u) {
        clear_frame(&s->current);
        s->frame_ticks = 0u;
    }
    if (s->recent_ticks >= 15u && s->recent_ticks < 0x80000000u) {
        s->recent_ticks = 0u;
        s->recent_count = 0u;
    }
    held_keys(s);
    ++s->recent_ticks;
    ++s->frame_ticks;
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_input_history_publish(Sf2InputHistory *s) {
    if (!valid(s)) return SF2_ANIM_ARGUMENT;
    Sf2InputFrame *a = &s->current, *b = &s->published;
    for (uint32_t i = 0; i < a->tap_count; ++i) b->tap[i] = a->tap[i];
    for (uint32_t i = 0; i < a->hold_count; ++i) b->hold[i] = a->hold[i];
    for (uint32_t i = 0; i < a->release_count; ++i) b->release[i] = a->release[i];
    b->tap_count = a->tap_count;
    b->hold_count = a->hold_count;
    b->release_count = a->release_count;
    b->disjoint = a->disjoint;
    return SF2_ANIM_OK;
}
