#ifndef SF2_ROTATION_H
#define SF2_ROTATION_H

#include "sf2/animation.h"

#ifdef __cplusplus
extern "C" {
#endif

/* FUN_4a21c898. In-place XY rotation; Z is untouched. degrees occupies r1
 * in the original base AAPCS, including when called from a hardfp program.
 * point==pivot follows the original write/read order (XY becomes zero).
 * Requires libm and -ffp-contract=off; no fast-math or sin/cos builtins.
 * Finite angles only; invalid arguments leave point unchanged. */
#if defined(__arm__)
#define SF2_ROTATE_AAPCS __attribute__((pcs("aapcs")))
#else
#define SF2_ROTATE_AAPCS
#endif
Sf2AnimResult sf2_vec3_rotate_xy(Sf2Vec3 *point, float degrees,
                                const Sf2Vec3 *pivot) SF2_ROTATE_AAPCS;
#undef SF2_ROTATE_AAPCS

#ifdef __cplusplus
}
#endif
#endif
