#ifndef SF2_SCENE_ZOOM_H
#define SF2_SCENE_ZOOM_H

#include "sf2/fight_zoom.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Standalone tail of 4a3f0938, entry 4a3f0b88, ending before its epilogue.
 * Uses the existing borrowed live ZoomState fields: words = signed duration,
 * wrapping signed elapsed, upper scale, current scale, lower scale. Only
 * words[3], then words[1], are written when active != 0. No scene/timer gate,
 * countdown, model/getter access, camera application, allocation or rendering.
 * Caller owns a live, exclusive state until return; model is never read.
 * RNE, DN=0/FZ=0; FPSCR exceptions are outside this projection.
 * NULL state is a C-only ARGUMENT guard, before any writes. */
Sf2AnimResult sf2_scene_zoom_progress(Sf2FightZoomState *state);

#ifdef __cplusplus
}
#endif
#endif
