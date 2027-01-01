#ifndef SF2_INPUT_HISTORY_H
#define SF2_INPUT_HISTORY_H
#include "sf2/input_keys.h"

/* Original ModelController owns 150 identity-mapped buttons. This bounded,
 * pointer-free representation owns its storage; it is NOT a guest C++ layout.
 * Configure records before feeding events, never while a call is running. */
#define SF2_INPUT_BUTTONS 150u
typedef struct {
    uint32_t physical, logical;
    uint8_t held, reserved[3];
} Sf2InputButton;
typedef struct {
    uint32_t tap[SF2_INPUT_BUTTONS], hold[SF2_INPUT_BUTTONS], release[SF2_INPUT_BUTTONS];
    uint32_t tap_count, hold_count, release_count, disjoint;
    uint32_t opaque[6]; /* KeyInfo +0x24..+0x38: preserved, not interpreted */
    uint8_t orientation, reserved[3]; /* KeyInfo +0x40 */
} Sf2InputFrame;
typedef struct {
    Sf2InputButton buttons[SF2_INPUT_BUTTONS];
    uint32_t button_count;
    Sf2InputFrame current, published;
    uint32_t recent[2], recent_count;
    uint32_t frame_ticks, recent_ticks;
} Sf2InputHistory;
typedef struct { uint32_t emitted, channel; } Sf2InputNotification;

#ifdef __cplusplus
extern "C" {
#endif
void sf2_input_history_init(Sf2InputHistory *state);
/* Reset 48c91c clears lists/disjoint/held/recent; preserves clocks/metadata. */
Sf2AnimResult sf2_input_history_reset(Sf2InputHistory *state);
/* 48d354 / 48c9d4: channel 0 press / 1 release. All mutation precedes notify.
 * The typed notification describes the actual producer output. No selector
 * or Subject listener is substituted by this module. Outputs must not alias
 * state. An unknown/already held press emits nothing. Last ID match wins. */
Sf2AnimResult sf2_input_history_press(Sf2InputHistory *state, uint32_t physical,
    Sf2InputNotification *notification);
Sf2AnimResult sf2_input_history_release(Sf2InputHistory *state, uint32_t physical,
    Sf2InputNotification *notification);
/* 48d124 uses exact frame_ticks==30 and signed recent_ticks>=15 BEFORE
 * increment. 48cda0 copies lists and disjoint, preserving published metadata. */
Sf2AnimResult sf2_input_history_tick(Sf2InputHistory *state);
Sf2AnimResult sf2_input_history_publish(Sf2InputHistory *state);
/* Borrowed view for the real ConditionKeys matcher; invalidated by mutation. */
Sf2AnimResult sf2_input_frame_view(Sf2InputFrame *frame, Sf2KeyInfo *view);
#ifdef __cplusplus
}
#endif
#endif
