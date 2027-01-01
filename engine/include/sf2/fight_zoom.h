#ifndef SF2_FIGHT_ZOOM_H
#define SF2_FIGHT_ZOOM_H

#include "sf2/animation.h"

/* Portable views of borrowed live fields, not original C++ object layouts. */
typedef struct { uint32_t x_bits, y_bits; } Sf2FightZoomPoint;
typedef struct { uint32_t scale_bits; } Sf2FightZoomInfo;
typedef struct { uint32_t width_bits; } Sf2FightZoomSettings;
typedef struct {
    uint32_t locked, scale_bits, width_bits;
    const Sf2FightZoomInfo *info;
    const Sf2FightZoomPoint *first, *second;
} Sf2FightZoomModel;
typedef struct { uint32_t words[5]; } Sf2FightZoomPayload;
typedef struct {
    const Sf2FightZoomModel *model;
    uint32_t words[5];
    uint8_t active, reserved[3];
    uint32_t initial_time;
} Sf2FightZoomState;

#ifdef __cplusplus
extern "C" {
#endif

/* Complete notification-17 member 4a40775c -> 4a3f06c0, with genuine
 * scale/distance arithmetic from 4a4a9708/4a4a968c. No allocation or rendering.
 * NULL payload corresponds to the original scene helper's no-op. Invalid
 * required borrowed fields return ARGUMENT before any write (C-only guard).
 * Settings are required only when the model's low-byte locked flag is zero;
 * info only when settings.width > 0. Either missing endpoint means distance 0.
 * Input views must remain live and must not overlap the output state. */
Sf2AnimResult sf2_fight_zoom_notify(Sf2FightZoomState *state,
    const Sf2FightZoomPayload *payload, const Sf2FightZoomSettings *settings);

#ifdef __cplusplus
}
#endif
#endif
