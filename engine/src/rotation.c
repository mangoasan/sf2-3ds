#include "sf2/rotation.h"
#include <math.h>

Sf2AnimResult sf2_vec3_rotate_xy(Sf2Vec3 *point, float degrees, const Sf2Vec3 *pivot)
{
    if (!point || !pivot) return SF2_ANIM_ARGUMENT;
    if (!isfinite(degrees)) return SF2_ANIM_RANGE;
    const float x = point->x, y = point->y;
    const float dx = x - pivot->x;
    point->x = dx;
    const float dy = y - pivot->y;
    point->y = dy;
    /* Original: VMUL/VDIV.F64, VCVT.F32.F64, VCVT.F64.F32. A float
     * multiply by float pi would change original animation coordinates. */
    const double angle = (double)(float)(((double)degrees * 0x1.921fb54442d18p+1) / 180.0);
    const double cosine = cos(angle), sine = sin(angle);
    /* Reload after writes to match the original when the pointers alias. */
    const double pivot_x = pivot->x, pivot_y = pivot->y;
    point->x = (float)(((double)dx * cosine - (double)dy * sine) + pivot_x);
    point->y = (float)((cosine * (double)dy + (double)dx * sine) + pivot_y);
    return SF2_ANIM_OK;
}
