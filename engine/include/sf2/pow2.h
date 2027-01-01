#ifndef SF2_POW2_H
#define SF2_POW2_H

#ifdef __cplusplus
extern "C" {
#endif

/* 0x4a79ec00(2.0f, y): powf of the original C library (0x4a7a1338, fdlibm
 * e_powf) with the base the damage, block, critical and tracker formulas
 * always pass. Written out so that every ABI and host returns the bits of the
 * original; the powf of newlib and of the Arm routines differ by 1-2 ULP. */
float sf2_pow2f(float y);

/* 0x4a79ec00 for every base (0x4a7a1338) and 0x4a79ea90 (0x4a7a10cc, fdlibm
 * e_logf): the AlignFormulas of 0x4a6b6a5c take both. */
float sf2_powf(float x, float y);
float sf2_logf(float x);

#ifdef __cplusplus
}
#endif

#endif
