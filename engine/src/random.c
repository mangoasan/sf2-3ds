#include "sf2/random.h"

uint32_t sf2_random_next(uint32_t *state)
{
    /* 4a20f454..4a20f46c: mla r0, 0x41c64e6d, *state, 0x3039; bic bit 31. */
    uint32_t value = (*state * 0x41c64e6du + 0x3039u) & 0x7fffffffu;
    *state = value;
    return value;
}

/* vcvt.u32.f32 (round toward zero): NaN and values below 1 give 0, values
 * at or above 2^32 saturate. */
static uint32_t to_u32(float f)
{
    if (!(f >= 1.0f)) return 0u;
    if (f >= 4294967296.0f) return 0xffffffffu;
    return (uint32_t)f;
}

uint32_t sf2_random_scaled(uint32_t *state, uint32_t n)
{
    const float scale = (float)0x80000000u;          /* 0x4a20f480 */
    float a = (float)sf2_random_next(state);         /* 4a20ef94..4a20efa0 */
    a = a / scale;                                   /* 4a20efb0 */
    float b = (float)sf2_random_next(state);         /* 4a20efb4..4a20efc0 */
    b = b / scale;                                   /* 4a20efcc */
    b = b / scale;                                   /* 4a20efe0 */
    float sum = a + b;                               /* 4a20efe8 */
    float product = (float)n * sum;                  /* 4a20efec..4a20eff0 */
    return to_u32(product);                          /* 4a20eff4 */
}
