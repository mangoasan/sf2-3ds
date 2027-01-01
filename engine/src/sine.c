#include "sf2/sine.h"
#include <stdint.h>
#include <string.h>

static uint32_t word(float f) { uint32_t b; memcpy(&b, &f, 4); return b; }
static float value(uint32_t b) { float f; memcpy(&f, &b, 4); return f; }

static float sine_of(float x, float y, int tail) {                  /* 4a7a335c */
    if ((word(x) & 0x7fffffffu) < 0x32000000u && (int)x == 0) return x;
    const float z = x * x, v = z * x;
    const float r = 8.3333337680e-03f + z * (-1.9841270114e-04f + z * (2.7557314297e-06f + z * (-2.5050759689e-08f + z * 1.5896910177e-10f)));
    if (!tail) return x + v * (-1.6666667163e-01f + z * r);
    return x - ((z * (0.5f * y - v * r) - y) - v * -1.6666667163e-01f);
}

static float cosine_of(float x, float y) {                          /* 4a7a2a58 */
    const uint32_t size = word(x) & 0x7fffffffu;
    if (size < 0x32000000u && (int)x == 0) return 1.0f;
    const float z = x * x;
    const float r = z * (4.1666667908e-02f + z * (-1.3888889225e-03f + z * (2.4801587642e-05f + z * (-2.7557314297e-07f +
                    z * (2.0875723372e-09f + z * -1.1359647598e-11f)))));
    if (size < 0x3e99999au) return 1.0f - (0.5f * z - (z * r - x * y));
    const float q = size > 0x3f480000u ? 0.28125f : value(size - 0x01000000u);
    const float half = 0.5f * z - q, one = 1.0f - q;
    return one - (half - (z * r - x * y));
}

/* 4a7a19f4: angle - n * pi / 2 in two parts. */
static int32_t reduce(float x, float part[2]) {
    static const float first = 1.5707855225e+00f, first_tail = 1.0804334124e-05f, second = 1.0804273188e-05f,
                       second_tail = 6.0770999344e-11f, third = 6.0770943833e-11f, third_tail = 6.1232342629e-17f;
    const uint32_t hx = word(x), size = hx & 0x7fffffffu;
    const int negative = (hx >> 31) != 0u;
    if (size < 0x4016cbe4u) {                                       /* below 3 pi / 4 */
        const float side = negative ? -1.0f : 1.0f;
        float z = x - side * first, tail = first_tail;
        if ((size & 0xfffffff0u) == 0x3fc90fd0u) {
            z -= side * second;
            tail = second_tail;
        }
        part[0] = z - side * tail;
        part[1] = (z - part[0]) - side * tail;
        return negative ? -1 : 1;
    }
    const float t = value(size);
    const int32_t n = (int32_t)(t * 6.3661980629e-01f + 0.5f);
    const float count = (float)n;
    float r = t - count * first, w = count * first_tail;
    const int32_t exponent = (int32_t)(size >> 23);
    part[0] = r - w;
    if (exponent - (int32_t)((word(part[0]) >> 23) & 0xffu) > 8) {
        float before = r;
        w = count * second;
        r = before - w;
        w = count * second_tail - ((before - r) - w);
        part[0] = r - w;
        if (exponent - (int32_t)((word(part[0]) >> 23) & 0xffu) > 25) {
            before = r;
            w = count * third;
            r = before - w;
            w = count * third_tail - ((before - r) - w);
            part[0] = r - w;
        }
    }
    part[1] = (r - part[0]) - w;
    if (!negative) return n;
    part[0] = -part[0];
    part[1] = -part[1];
    return -n;
}

float sf2_sine(float angle) {
    if ((word(angle) & 0x7fffffffu) <= 0x3f490fd8u) return sine_of(angle, 0.0f, 0);
    if ((word(angle) & 0x7fffffffu) >= 0x43000000u) return 0.0f;    /* 128 and more: outside the port */
    float part[2];
    switch ((uint32_t)reduce(angle, part) & 3u) {
    case 0u: return sine_of(part[0], part[1], 1);
    case 1u: return cosine_of(part[0], part[1]);
    case 2u: return -sine_of(part[0], part[1], 1);
    default: return -cosine_of(part[0], part[1]);
    }
}

float sf2_cosine(float angle) {                                     /* 4a79da08 */
    if ((word(angle) & 0x7fffffffu) <= 0x3f490fd8u) return cosine_of(angle, 0.0f);
    if ((word(angle) & 0x7fffffffu) >= 0x43000000u) return 1.0f;    /* as above */
    float part[2];
    switch ((uint32_t)reduce(angle, part) & 3u) {
    case 0u: return cosine_of(part[0], part[1]);
    case 1u: return -sine_of(part[0], part[1], 1);
    case 2u: return -cosine_of(part[0], part[1]);
    default: return sine_of(part[0], part[1], 1);
    }
}

static uint32_t high(double d) { uint64_t b; memcpy(&b, &d, 8); return (uint32_t)(b >> 32); }

static double sine_of_double(double x, double y, int tail) {        /* k_sin.c */
    if ((high(x) & 0x7fffffffu) < 0x3e400000u && (int)x == 0) return x;
    const double z = x * x, v = z * x;
    const double r = 8.33333333332248946124e-03 + z * (-1.98412698298579493134e-04 + z * (2.75573137070700676789e-06 +
                     z * (-2.50507602534068634195e-08 + z * 1.58969099521155010221e-10)));
    if (!tail) return x + v * (-1.66666666666666324348e-01 + z * r);
    return x - ((z * (0.5 * y - v * r) - y) - v * -1.66666666666666324348e-01);
}

static double cosine_of_double(double x, double y) {                /* k_cos.c */
    const uint32_t size = high(x) & 0x7fffffffu;
    if (size < 0x3e400000u && (int)x == 0) return 1.0;
    const double z = x * x;
    const double r = z * (4.16666666666666019037e-02 + z * (-1.38888888888741095749e-03 + z * (2.48015872894767294178e-05 +
                     z * (-2.75573143513906633035e-07 + z * (2.08757232129817482790e-09 + z * -1.13596475577881948265e-11)))));
    if (size < 0x3fd33333u) return 1.0 - (0.5 * z - (z * r - x * y));
    double q = 0.28125;
    if (size <= 0x3fe90000u) {
        const uint64_t b = (uint64_t)(size - 0x00200000u) << 32;
        memcpy(&q, &b, 8);
    }
    const double half = 0.5 * z - q, one = 1.0 - q;
    return one - (half - (z * r - x * y));
}

static int32_t reduce_double(double x, double part[2]) {            /* e_rem_pio2.c below 2^19 pi / 2 */
    static const double first = 1.57079632673412561417e+00, first_tail = 6.07710050650619224932e-11, second = 6.07710050630396597660e-11,
                        second_tail = 2.02226624879595063154e-21, third = 2.02226624871116645580e-21, third_tail = 8.47842766036889956997e-32;
    const uint32_t size = high(x) & 0x7fffffffu;
    const int negative = (high(x) >> 31) != 0u;
    if (size < 0x4002d97cu) {                                       /* below 3 pi / 4 */
        const double side = negative ? -1.0 : 1.0;
        double z = x - side * first, tail = first_tail;
        if (size == 0x3ff921fbu) {
            z -= side * second;
            tail = second_tail;
        }
        part[0] = z - side * tail;
        part[1] = (z - part[0]) - side * tail;
        return negative ? -1 : 1;
    }
    const double t = negative ? -x : x;
    const int32_t n = (int32_t)(t * 6.36619772367581382433e-01 + 0.5);
    const double count = (double)n;
    double r = t - count * first, w = count * first_tail;
    const int32_t exponent = (int32_t)(size >> 20);
    part[0] = r - w;
    if (exponent - (int32_t)((high(part[0]) >> 20) & 0x7ffu) > 16) {
        double before = r;
        w = count * second;
        r = before - w;
        w = count * second_tail - ((before - r) - w);
        part[0] = r - w;
        if (exponent - (int32_t)((high(part[0]) >> 20) & 0x7ffu) > 49) {
            before = r;
            w = count * third;
            r = before - w;
            w = count * third_tail - ((before - r) - w);
            part[0] = r - w;
        }
    }
    part[1] = (r - part[0]) - w;
    if (!negative) return n;
    part[0] = -part[0];
    part[1] = -part[1];
    return -n;
}

double sf2_sine_double(double angle) {
    const uint32_t size = high(angle) & 0x7fffffffu;
    if (size <= 0x3fe921fbu) return sine_of_double(angle, 0.0, 0);
    if (size >= 0x41200000u) return 0.0;                            /* 2^19 and more: outside the port */
    double part[2];
    switch ((uint32_t)reduce_double(angle, part) & 3u) {
    case 0u: return sine_of_double(part[0], part[1], 1);
    case 1u: return cosine_of_double(part[0], part[1]);
    case 2u: return -sine_of_double(part[0], part[1], 1);
    default: return -cosine_of_double(part[0], part[1]);
    }
}
