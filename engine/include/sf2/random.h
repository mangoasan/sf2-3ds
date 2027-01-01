#ifndef SF2_RANDOM_H
#define SF2_RANDOM_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38 random generator (state object 0x4a8faea0, reached through the
 * GOT word 0x4a8efdd8 by the Move selector).
 *
 *   0x4a20f450(state): *state = (*state * 0x41c64e6d + 0x3039) & 0x7fffffff
 *                      (mla, bic #0x80000000); r0 = new state
 *   0x4a20f480():      0x80000000
 *   0x4a20ef80(state, n):                                  VFP binary32
 *       a = (float)lcg(state) / (float)0x80000000u;        vcvt.f32.u32, vdiv
 *       b = ((float)lcg(state) / 2^31) / 2^31;
 *       return (uint32_t)((float)n * (a + b));             vcvt.u32.f32: toward
 *                                                          zero, saturating, NaN 0
 *
 * The result can equal n (a rounds to 1.0f for states >= 0x7fffffc0); the
 * selector then calls std::vector::at's throw. No subnormal value occurs. */

/* 0x4a20f450: advances *state and returns it. */
uint32_t sf2_random_next(uint32_t *state);

/* 0x4a20ef80: two steps of *state, then the scaled value (may be >= n). */
uint32_t sf2_random_scaled(uint32_t *state, uint32_t n);

#ifdef __cplusplus
}
#endif

#endif
