#include "sf2/camera_caller.h"
#include <stddef.h>
#include <string.h>

_Static_assert(sizeof(Sf2CameraModel) == 32, "camera model view");
_Static_assert(offsetof(Sf2CameraModel, motion) == 0, "embedded model motion");
#if UINTPTR_MAX == UINT32_MAX
_Static_assert(sizeof(Sf2CameraRenderer) == 8, "ARM renderer view");
_Static_assert(offsetof(Sf2CameraRenderer, first) == 0, "first model");
_Static_assert(offsetof(Sf2CameraRenderer, second) == 4, "second model");
_Static_assert(sizeof(Sf2CameraView) == 4, "ARM camera view");
_Static_assert(offsetof(Sf2CameraView, renderer) == 0, "renderer pointer");
_Static_assert(sizeof(Sf2CameraCaller) == 16, "ARM camera caller");
_Static_assert(offsetof(Sf2CameraCaller, target) == 0, "caller target");
_Static_assert(offsetof(Sf2CameraCaller, camera) == 4, "caller camera");
_Static_assert(offsetof(Sf2CameraCaller, view) == 8, "caller view");
_Static_assert(offsetof(Sf2CameraCaller, enabled) == 12, "caller gate");
_Static_assert(offsetof(Sf2CameraCaller, reserved) == 13, "caller reserved");
#endif

static float value(uint32_t b) { float f; memcpy(&f, &b, 4); return f; }
static uint32_t bits(float f) { uint32_t b; memcpy(&b, &f, 4); return b; }
static int is_nan(uint32_t b) { return (b & 0x7fffffffu) > 0x7f800000u; }
enum Operation { ADD, SUB, MUL };
/* VFP DN=0; finite operations remain actual binary32, with no FMA. */
static uint32_t binary(uint32_t a, uint32_t b, enum Operation op) {
    if (is_nan(a) && !(a & 0x00400000u)) return a | 0x00400000u;
    if (is_nan(b) && !(b & 0x00400000u)) return b | 0x00400000u;
    if (is_nan(a)) return a;
    if (is_nan(b)) return b;
    float x = value(a), y = value(b), r;
    if (op == ADD) r = x + y;
    else if (op == SUB) r = x - y;
    else r = x * y;
    uint32_t out = bits(r);
    return is_nan(out) ? 0x7fc00000u : out;
}

Sf2AnimResult sf2_camera_caller_step(const Sf2CameraCaller *caller) {
    if (!caller) return SF2_ANIM_ARGUMENT;
    if (!caller->enabled) return SF2_ANIM_OK;
    if (!caller->target || !caller->camera || caller->target == caller->camera ||
        !caller->view || !caller->view->renderer) return SF2_ANIM_ARGUMENT;
    volatile Sf2CameraMotion *out = caller->target;
    for (unsigned i = 0; i < 3; ++i) out->previous[i] = caller->target->current[i];
    const Sf2CameraModel *first = caller->view->renderer->first;
    const Sf2CameraModel *second = caller->view->renderer->second;
    if (first && second) {
        uint32_t midpoint[3];
        for (unsigned i = 0; i < 3; ++i) {
            uint32_t a = first->motion.current[i], b = second->motion.current[i];
            midpoint[i] = binary(a, binary(binary(b, a, SUB), 0x3f000000u, MUL), ADD);
        }
        for (unsigned i = 0; i < 3; ++i) out->current[i] = midpoint[i];
    }
    const Sf2CameraFollow follow = {caller->target, caller->camera, caller->enabled, {0, 0, 0}};
    return sf2_camera_follow_step(&follow);
}
