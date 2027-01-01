#include "sf2/camera_follow.h"
#include <math.h>
#include <stddef.h>
#include <string.h>

_Static_assert(sizeof(Sf2CameraMotion) == 32, "camera motion layout");
_Static_assert(offsetof(Sf2CameraMotion, current) == 0, "camera position");
_Static_assert(offsetof(Sf2CameraMotion, previous) == 12, "camera history");
_Static_assert(offsetof(Sf2CameraMotion, damping_bits) == 24, "camera damping");
_Static_assert(offsetof(Sf2CameraMotion, damped) == 28, "camera damping gate");
_Static_assert(offsetof(Sf2CameraMotion, reserved) == 29, "camera reserved bytes");
#if UINTPTR_MAX == UINT32_MAX
_Static_assert(sizeof(Sf2CameraFollow) == 12, "ARM camera follow layout");
_Static_assert(offsetof(Sf2CameraFollow, target) == 0, "ARM target view");
_Static_assert(offsetof(Sf2CameraFollow, camera) == 4, "ARM camera view");
_Static_assert(offsetof(Sf2CameraFollow, enabled) == 8, "ARM scene gate");
_Static_assert(offsetof(Sf2CameraFollow, reserved) == 9, "ARM scene reserved bytes");
#endif

static float value(uint32_t b) { float f; memcpy(&f, &b, 4); return f; }
static uint32_t bits(float f) { uint32_t b; memcpy(&b, &f, 4); return b; }
static int is_nan(uint32_t b) { return (b & 0x7fffffffu) > 0x7f800000u; }
enum Operation { ADD, SUB, MUL, DIV };
/* VFP DN=0 operand priority. C compilers may commute NaN operands, so this
 * ISA rule is explicit; all non-NaN operations use actual binary32 math. */
static uint32_t binary(uint32_t a, uint32_t b, enum Operation op) {
    if (is_nan(a) && !(a & 0x00400000u)) return a | 0x00400000u;
    if (is_nan(b) && !(b & 0x00400000u)) return b | 0x00400000u;
    if (is_nan(a)) return a;
    if (is_nan(b)) return b;
    float x = value(a), y = value(b), r;
    switch (op) {
        case ADD: r = x + y; break;
        case SUB: r = x - y; break;
        case MUL: r = x * y; break;
        default: r = x / y; break;
    }
    uint32_t out = bits(r);
    return is_nan(out) ? 0x7fc00000u : out;
}
static uint32_t length(const uint32_t v[3], int spatial) {
    uint32_t yy = binary(v[1], v[1], MUL), xx = binary(v[0], v[0], MUL);
    uint32_t sum = binary(yy, xx, ADD);
    if (spatial) sum = binary(sum, binary(v[2], v[2], MUL), ADD);
    return is_nan(sum) ? sum | 0x00400000u : bits(sqrtf(value(sum)));
}
static void scale(uint32_t v[3], uint32_t factor) {
    for (unsigned i = 0; i < 3; ++i) v[i] = binary(v[i], factor, MUL);
}

Sf2AnimResult sf2_camera_integrate(Sf2CameraMotion *motion, uint32_t acceleration_bits) {
    if (!motion) return SF2_ANIM_ARGUMENT;
    uint32_t next[3];
    for (unsigned i = 0; i < 3; ++i)
        next[i] = binary(motion->current[i], motion->previous[i], SUB);
    if (motion->damped)
        scale(next, binary(0x3f800000u, motion->damping_bits, SUB));
    for (unsigned i = 0; i < 3; ++i)
        next[i] = binary(next[i], motion->current[i], ADD);
    next[1] = binary(next[1], acceleration_bits, ADD);
    volatile Sf2CameraMotion *out = motion;
    out->previous[1] = motion->current[1];
    out->previous[2] = motion->current[2];
    out->previous[0] = motion->current[0];
    out->current[1] = next[1];
    out->current[2] = next[2];
    out->current[0] = next[0];
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_camera_follow_step(const Sf2CameraFollow *follow) {
    if (!follow) return SF2_ANIM_ARGUMENT;
    if (!follow->enabled) return SF2_ANIM_OK;
    if (!follow->target || !follow->camera || follow->target == follow->camera)
        return SF2_ANIM_ARGUMENT;
    (void)sf2_camera_integrate(follow->camera, 0u);
    uint32_t previous[3], current[3], correction[3], displacement[3];
    for (unsigned i = 0; i < 3; ++i) {
        /* The original explicitly zeroes all four local Z coordinates. */
        uint32_t tp = i == 2 ? 0u : follow->target->previous[i];
        uint32_t tc = i == 2 ? 0u : follow->target->current[i];
        previous[i] = i == 2 ? 0u : follow->camera->previous[i];
        current[i] = i == 2 ? 0u : follow->camera->current[i];
        uint32_t velocity = binary(tc, tp, SUB);
        uint32_t predicted = binary(previous[i], velocity, ADD);
        uint32_t first = binary(predicted, current[i], SUB);
        uint32_t spring = binary(binary(tc, current[i], SUB), 0x3e19999au, MUL);
        correction[i] = binary(first, spring, ADD);
    }
    if (value(length(correction, 0)) > 200.0f) {
        uint32_t norm = length(correction, 1);
        if (value(norm) <= 0.0f) {
            for (unsigned i = 0; i < 3; ++i) correction[i] = 0u;
        } else scale(correction, binary(0x3f800000u, norm, DIV));
        scale(correction, 0x43480000u);
    }
    for (unsigned i = 0; i < 3; ++i) {
        current[i] = binary(current[i], correction[i], ADD);
        displacement[i] = binary(current[i], previous[i], SUB);
    }
    uint32_t norm = length(displacement, 0);
    if (value(norm) > 50.0f) {
        scale(displacement, binary(0x42480000u, norm, DIV));
        for (unsigned i = 0; i < 3; ++i)
            current[i] = binary(previous[i], displacement[i], ADD);
    }
    volatile Sf2CameraMotion *out = follow->camera;
    for (unsigned i = 0; i < 3; ++i) out->current[i] = current[i];
    return SF2_ANIM_OK;
}
