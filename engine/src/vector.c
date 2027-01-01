#include "sf2/vector.h"

Sf2Vec3 *sf2_vec3_lerp(Sf2Vec3 *out, const Sf2Vec3 *a, const Sf2Vec3 *b, float t)
{
    const Sf2Vec3 result = {
        a->x + (b->x - a->x) * t,
        a->y + (b->y - a->y) * t,
        a->z + (b->z - a->z) * t
    };
    *out = result;
    return out;
}
