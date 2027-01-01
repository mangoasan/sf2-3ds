#ifndef SF2_VECTOR_H
#define SF2_VECTOR_H

typedef struct { float x, y, z; } Sf2Vec3;

#ifdef __cplusplus
extern "C" {
#endif

/* FUN_4a21cc0c; used by original edge update FUN_4a48aa64. Not a complete
 * animation interpolator. out may alias either input. t is not clamped.
 * Compile with -ffp-contract=off: VMLA.F32 rounds multiply then add. */
#if defined(__arm__)
#define SF2_BASE_AAPCS __attribute__((pcs("aapcs")))
#else
#define SF2_BASE_AAPCS
#endif
Sf2Vec3 *sf2_vec3_lerp(Sf2Vec3 *out, const Sf2Vec3 *a, const Sf2Vec3 *b, float t) SF2_BASE_AAPCS;
#undef SF2_BASE_AAPCS

#ifdef __cplusplus
}
#endif

#endif
