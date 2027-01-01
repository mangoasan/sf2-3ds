#include "sf2/arctan.h"
#include <stdint.h>
#include <string.h>

static uint32_t word(float f) { uint32_t b; memcpy(&b, &f, 4); return b; }
static uint32_t high(double d) { uint64_t b; memcpy(&b, &d, 8); return (uint32_t)(b >> 32); }

double sf2_arctan(double x) {                                       /* s_atan.c */
    static const double hi[4] = {4.63647609000806093515e-01, 7.85398163397448278999e-01, 9.82793723247329054082e-01, 1.57079632679489655800e+00};
    static const double lo[4] = {2.26987774529616870924e-17, 3.06161699786838301793e-17, 1.39033110312309984516e-17, 6.12323399573676603587e-17};
    const uint32_t size = high(x) & 0x7fffffffu;
    const int negative = (high(x) >> 31) != 0u;
    int id = -1;
    if (size >= 0x44100000u) {                                      /* 2^66 and more, infinity, NaN */
        if (x != x) return x + x;
        return negative ? -hi[3] - lo[3] : hi[3] + lo[3];
    }
    if (size < 0x3fdc0000u) {
        if (size < 0x3e200000u) return x;
    } else {
        if (negative) x = -x;
        if (size < 0x3ff30000u) {
            if (size < 0x3fe60000u) {
                id = 0;
                x = (2.0 * x - 1.0) / (2.0 + x);
            } else {
                id = 1;
                x = (x - 1.0) / (x + 1.0);
            }
        } else if (size < 0x40038000u) {
            id = 2;
            x = (x - 1.5) / (1.0 + 1.5 * x);
        } else {
            id = 3;
            x = -1.0 / x;
        }
    }
    const double z = x * x, w = z * z;
    const double s1 = z * (3.33333333333329318027e-01 + w * (1.42857142725034663711e-01 + w * (9.09088713343650656196e-02 +
                      w * (6.66107313738753120669e-02 + w * (4.97687799461593236017e-02 + w * 1.62858201153657823623e-02)))));
    const double s2 = w * (-1.99999999998764832476e-01 + w * (-1.11111104054623557880e-01 + w * (-7.69187620504482999495e-02 +
                      w * (-5.83357013379057348645e-02 + w * -3.65315727442169155270e-02))));
    if (id < 0) return x - x * (s1 + s2);
    const double r = hi[id] - ((x * (s1 + s2) - lo[id]) - x);
    return negative ? -r : r;
}

static float arctanf(float x) {                                     /* s_atanf.c */
    static const float hi[4] = {4.6364760399e-01f, 7.8539812565e-01f, 9.8279368877e-01f, 1.5707962513e+00f};
    static const float lo[4] = {5.0121582440e-09f, 3.7748947079e-08f, 3.4473217170e-08f, 7.5497894159e-08f};
    const uint32_t size = word(x) & 0x7fffffffu;
    const int negative = (word(x) >> 31) != 0u;
    int id = -1;
    if (size >= 0x50800000u) {                                      /* 2^34 and more */
        if (x != x) return x + x;
        return negative ? -hi[3] - lo[3] : hi[3] + lo[3];
    }
    if (size < 0x3ee00000u) {
        if (size < 0x31000000u) return x;
    } else {
        if (negative) x = -x;
        if (size < 0x3f980000u) {
            if (size < 0x3f300000u) {
                id = 0;
                x = (2.0f * x - 1.0f) / (2.0f + x);
            } else {
                id = 1;
                x = (x - 1.0f) / (x + 1.0f);
            }
        } else if (size < 0x401c0000u) {
            id = 2;
            x = (x - 1.5f) / (1.0f + 1.5f * x);
        } else {
            id = 3;
            x = -1.0f / x;
        }
    }
    const float z = x * x, w = z * z;
    const float s1 = z * (3.3333334327e-01f + w * (1.4285714924e-01f + w * (9.0908870101e-02f + w * (6.6610731184e-02f +
                     w * (4.9768779427e-02f + w * 1.6285819933e-02f)))));
    const float s2 = w * (-2.0000000298e-01f + w * (-1.1111110449e-01f + w * (-7.6918758452e-02f + w * (-5.8335702866e-02f +
                     w * -3.6531571299e-02f))));
    if (id < 0) return x - x * (s1 + s2);
    const float r = hi[id] - ((x * (s1 + s2) - lo[id]) - x);
    return negative ? -r : r;
}

float sf2_arctan2f(float y, float x) {                              /* e_atan2f.c */
    static const float tiny = 1.0e-30f, pi = 3.1415927410e+00f, pi_lo = -8.7422776573e-08f, half = 1.5707963705e+00f;
    const uint32_t hx = word(x), hy = word(y), ix = hx & 0x7fffffffu, iy = hy & 0x7fffffffu;
    if (ix > 0x7f800000u || iy > 0x7f800000u) return x + y;
    if (hx == 0x3f800000u) return arctanf(y);
    const uint32_t quarter = (hy >> 31) | ((hx >> 30) & 2u);
    if (!iy) return quarter < 2u ? y : quarter == 2u ? pi + tiny : -pi - tiny;
    if (!ix) return hy >> 31 ? -half - tiny : half + tiny;
    if (ix == 0x7f800000u) {
        static const float quarters[4] = {7.8539818525e-01f, -7.8539818525e-01f, 2.3561944962e+00f, -2.3561944962e+00f};
        static const float flat[4] = {0.0f, -0.0f, 3.1415927410e+00f, -3.1415927410e+00f};
        return iy == 0x7f800000u ? quarters[quarter] : flat[quarter];
    }
    if (iy == 0x7f800000u) return hy >> 31 ? -half - tiny : half + tiny;
    const int32_t k = ((int32_t)iy - (int32_t)ix) >> 23;
    float z;
    if (k > 60) z = half + 0.5f * pi_lo;
    else if (hx >> 31 && k < -60) z = 0.0f;
    else {
        const float q = y / x;
        z = arctanf(q < 0.0f ? -q : q);
    }
    switch (quarter) {
    case 0u: return z;
    case 1u: return -z;
    case 2u: return pi - (z - pi_lo);
    default: return (z - pi_lo) - pi;
    }
}
