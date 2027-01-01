#include "sf2/pow2.h"

#include <math.h>
#include <stdint.h>
#include <string.h>

/* SF2 1.9.38 0x4a7a1338, and for x = 2.0f a short way to the same bits: log2(2)
 * is exact, so the two halves of the logarithm are 1 and 0 and only the split
 * of y and the exponential remain. Products and sums are rounded separately. */

static uint32_t bits(float f)
{
    uint32_t w;
    memcpy(&w, &f, 4u);
    return w;
}

static float number(uint32_t w)
{
    float f;
    memcpy(&f, &w, 4u);
    return f;
}

/* 0x4a7a3838 scalbnf for a normal x in [0.5, 2]. */
static float scale(float x, int32_t n)
{
    const uint32_t w = bits(x);
    const int32_t k = (int32_t)(w >> 23) + n;
    if (k > 0xfe) return 1.0e+30f * 1.0e+30f;
    if (k > 0) return number((w & 0x807fffffu) | ((uint32_t)k << 23));
    if (k <= -23) return 1.0e-30f * 1.0e-30f;               /* 4a7a38e0: the last bit is given up */
    return number((w & 0x807fffffu) | ((uint32_t)(k + 25) << 23)) * 2.98023223877e-08f;     /* 2^-25 */
}

/* 4a7a1748..4a7a1838: sign * 2^(p_h + p_l). */
static float exponential(float p_h, float p_l, float sign)
{
    float z = p_l + p_h;
    const int32_t j = (int32_t)bits(z);
    const uint32_t magnitude = (uint32_t)j & 0x7fffffffu;
    if (j > 0) {
        if (magnitude > 0x43000000u) return sign * 1.0e+30f * 1.0e+30f;
        if (magnitude == 0x43000000u && p_l + 4.2995665694e-08f > z - p_h) return sign * 1.0e+30f * 1.0e+30f;
    } else {
        if (magnitude > 0x43160000u) return sign * 1.0e-30f * 1.0e-30f;
        if (magnitude == 0x43160000u && p_l <= z - p_h) return sign * 1.0e-30f * 1.0e-30f;
    }

    int32_t n = 0;
    if (magnitude > 0x3f000000u) {
        n = j + (int32_t)(0x00800000u >> ((magnitude >> 23) - 126u));
        const uint32_t k = (((uint32_t)n & 0x7fffffffu) >> 23) - 127u;
        const float whole = number((uint32_t)n & ~(0x007fffffu >> k));
        n = (int32_t)((((uint32_t)n & 0x007fffffu) | 0x00800000u) >> (23u - k));
        if (j < 0) n = -n;
        p_h = p_h - whole;
        z = p_l + p_h;                                      /* t below */
    }
    const float t = number(bits(z) & 0xfffff000u);
    const float u = t * 6.9314575195e-01f;
    float v = t - p_h;
    v = p_l - v;
    v = v * 6.9314718246e-01f;
    const float low = t * 1.4286065379e-06f;
    v = v + low;
    z = u + v;
    float w = z - u;
    w = v - w;
    const float square = z * z;
    float p = square * 4.1381369442e-08f;
    p = -1.6533901999e-06f + p;
    p = p * square;
    p = 6.6137559770e-05f + p;
    p = p * square;
    p = -2.7777778450e-03f + p;
    p = p * square;
    p = 1.6666667163e-01f + p;
    p = p * square;
    const float t1 = z - p;
    float r = z * t1;
    r = r / (t1 - 2.0f);
    float zw = z * w;
    zw = w + zw;
    r = r - zw;
    r = r - z;
    z = 1.0f - r;
    const uint32_t shifted = bits(z) + ((uint32_t)n << 23);
    if ((int32_t)shifted >> 23 <= 0) return sign * scale(z, n);
    return sign * number(shifted);
}

float sf2_pow2f(float y)
{
    const uint32_t hy = bits(y), iy = hy & 0x7fffffffu;
    const int negative = (int32_t)hy < 0;
    if (!iy) return 1.0f;
    if (iy > 0x7f800000u) return 2.0f + y;
    if (iy == 0x7f800000u) return negative ? 0.0f : y;
    if (iy == 0x3f800000u) return negative ? 0.5f : 2.0f;
    if (hy == 0x40000000u) return 4.0f;
    if (hy == 0x3f000000u) return 1.41421353816986083984f;  /* sqrtf(2) */
    if (iy > 0x4d000000u) return negative ? 1.0e-30f * 1.0e-30f : 1.0e+30f * 1.0e+30f;
    const float y1 = number(hy & 0xfffff000u);
    return exponential(y1, y - y1, 1.0f);
}

float sf2_powf(float x, float y)
{
    const uint32_t hx = bits(x), hy = bits(y), iy = hy & 0x7fffffffu;
    uint32_t ix = hx & 0x7fffffffu;
    if (!iy) return 1.0f;
    if (ix > 0x7f800000u || iy > 0x7f800000u) return ix == 0x3f800000u ? 1.0f : x + y;
    uint32_t whole = 0u;                                    /* of a negative x: y is 0 no integer, 1 odd, 2 even */
    if ((int32_t)hx < 0) {
        if (iy > 0x4b7fffffu) whole = 2u;
        else if (iy >= 0x3f800000u) {
            const uint32_t at = 0x96u - (iy >> 23), k = iy >> at;
            if (k << at == iy) whole = 2u - (k & 1u);
        }
    }
    const int below = (int32_t)hy < 0;
    if (iy == 0x7f800000u) {
        if (ix == 0x3f800000u) return 1.0f;
        if (ix > 0x3f800000u) return below ? 0.0f : y;
        return below ? -y : 0.0f;
    }
    if (iy == 0x3f800000u) return below ? 1.0f / x : x;
    if (hy == 0x40000000u) return x * x;
    if (hy == 0x3f000000u && (int32_t)hx >= 0) return sqrtf(x);
    float ax = number(ix);
    if (!ix || (ix & 0x3fffffffu) == 0x3f800000u) {         /* 0, 1, infinity; 4a7a13d0 */
        float z = below ? 1.0f / ax : ax;
        if ((int32_t)hx < 0) {
            if (ix == 0x3f800000u && !whole) return (z - z) / (z - z);
            if (whole == 1u) z = -z;
        }
        return z;
    }
    if ((int32_t)hx < 0 && !whole) return (x - x) / (x - x);
    const float sign = (int32_t)hx < 0 && whole == 1u ? -1.0f : 1.0f;

    float t1, t2;                                           /* log2(ax) = t1 + t2 */
    if (iy > 0x4d000000u) {
        if (ix < 0x3f7ffff8u) return below ? 1.0e+30f * 1.0e+30f : 0.0f;
        if (ix > 0x3f800007u) return below ? 0.0f : 1.0e+30f * 1.0e+30f;
        const float t = ax - 1.0f;                          /* 4a7a198c */
        float w = t * 0.25f;
        w = 3.3333334327e-01f - w;
        w = w * t;
        w = 0.5f - w;
        w = (t * t) * w;
        const float u = t * 1.4426879883e+00f, minus = w * 1.4426950216e+00f;
        float v = t * 7.0526075433e-06f;
        v = v - minus;
        t1 = number(bits(u + v) & 0xfffff000u);
        t2 = v - (t1 - u);
    } else {
        static const float point[2] = {1.0f, 1.5f}, high[2] = {0.0f, 5.8496093750e-01f}, low[2] = {0.0f, 1.5632208488e-06f};
        int32_t n = 0;
        if (ix < 0x00800000u) {
            ax = ax * 16777216.0f;
            n = -24;
            ix = bits(ax);
        }
        n += (int32_t)(ix >> 23) - 0x7f;
        const uint32_t j = ix & 0x007fffffu;
        uint32_t k = 0u;
        ix = j | 0x3f800000u;
        if (j > 0x1cc471u) {
            if (j <= 0x5db3d6u) k = 1u;
            else {
                ++n;
                ix -= 0x00800000u;
            }
        }
        ax = number(ix);
        const float u = ax - point[k], v = 1.0f / (ax + point[k]);
        const float ss = u * v;
        const float s_h = number(bits(ss) & 0xfffff000u);
        float t_h = number(((ix >> 1) | 0x20000000u) + 0x00040000u + (k << 21));
        float t_l = t_h - point[k];
        t_l = ax - t_l;
        float rest = s_h * t_h;
        rest = u - rest;
        const float more = s_h * t_l;
        rest = rest - more;
        const float s_l = rest * v;
        float s2 = ss * ss;
        float r = s2 * 2.0697501302e-01f;
        r = 2.3066075146e-01f + r;
        r = r * s2;
        r = 2.7272811532e-01f + r;
        r = r * s2;
        r = 3.3333334327e-01f + r;
        r = r * s2;
        r = 4.2857143283e-01f + r;
        r = r * s2;
        r = 6.0000002384e-01f + r;
        s2 = s2 * s2;
        r = s2 * r;
        float tail = ss + s_h;
        tail = tail * s_l;
        r = tail + r;
        s2 = s_h * s_h;
        t_h = s2 + 3.0f;
        t_h = number(bits(t_h + r) & 0xfffff000u);
        t_l = t_h - 3.0f;
        t_l = t_l - s2;
        t_l = r - t_l;
        const float a = s_h * t_h;
        float b = t_l * ss;
        const float c = s_l * t_h;
        b = b + c;
        const float p_h = number(bits(a + b) & 0xfffff000u);
        float p_l = p_h - a;
        p_l = b - p_l;
        const float z_h = p_h * 9.6179199219e-01f;
        float z_l = p_l * 9.6179670095e-01f;
        const float d = p_h * 4.7017383622e-06f;
        z_l = z_l + d;
        z_l = z_l + low[k];
        const float t = (float)n;
        t1 = z_h + z_l;
        t1 = t1 + high[k];
        t1 = number(bits(t1 + t) & 0xfffff000u);
        t2 = t1 - t;
        t2 = t2 - high[k];
        t2 = t2 - z_h;
        t2 = z_l - t2;
    }
    const float y1 = number(hy & 0xfffff000u);              /* 4a7a1724 */
    float p_l = y * t2;
    const float q = (y - y1) * t1;
    p_l = p_l + q;
    return exponential(t1 * y1, p_l, sign);
}

/* SF2 1.9.38 0x4a7a10cc. */
float sf2_logf(float x)
{
    uint32_t ix = bits(x);
    int32_t k = 0;
    if (!(ix & 0x7fffffffu)) return -INFINITY;
    if ((int32_t)ix < 0) return (x - x) / 0.0f;
    if (ix > 0x7f7fffffu) return x + x;
    if (ix < 0x00800000u) {
        k = -25;
        ix = bits(x * 33554432.0f);
    }
    k += (int32_t)(ix >> 23) - 0x7f;
    const uint32_t m = ix & 0x007fffffu, i = (m + 0x4afb20u) & 0x00800000u;
    k += (int32_t)(i >> 23);
    const float f = number(m | (i ^ 0x3f800000u)) - 1.0f, dk = (float)k;
    const float high = dk * 6.9313812256e-01f, low = dk * 9.0580006145e-06f;
    if (((m + 15u) & 0x007fffffu) < 16u) {
        if (f == 0.0f) return k ? low + high : 0.0f;        /* 4a7a12b8 */
        float r = f * 3.3333334327e-01f;
        r = 0.5f - r;
        r = (f * f) * r;
        if (!k) return f - r;
        r = r - low;
        r = r - f;
        return high - r;
    }
    const float s = f / (f + 2.0f);
    const float z = s * s, w = z * z;
    float odd = w * 1.4798198640e-01f;
    odd = 1.8183572590e-01f + odd;
    odd = odd * w;
    odd = 2.8571429849e-01f + odd;
    odd = odd * w;
    odd = 6.6666668653e-01f + odd;
    float even = w * 1.5313838422e-01f;
    even = 2.2222198546e-01f + even;
    even = even * w;
    even = 4.0000000596e-01f + even;
    even = even * w;
    odd = odd * z;
    const float r = even + odd;
    if ((int32_t)((m - 0x30a3d0u) | (0x35c288u - m)) > 0) {
        float h = f * 0.5f;
        h = h * f;
        float t = h + r;
        t = t * s;
        if (!k) return f - (h - t);
        t = low + t;
        t = h - t;
        t = t - f;
        return high - t;
    }
    float t = f - r;
    t = t * s;
    if (!k) return f - t;
    t = t - low;
    t = t - f;
    return high - t;
}
