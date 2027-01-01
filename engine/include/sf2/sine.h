#ifndef SF2_SINE_H
#define SF2_SINE_H
#ifdef __cplusplus
extern "C" {
#endif
/* sinf 4a79dc2c (4a7a19f4, 4a7a335c, 4a7a2a58: the float functions of fdlibm), the same
 * bits in every build; the C libraries of the builds differ in the last one. Checked for
 * angles from 0 to 99, all that a shake of the camera can ask for. */
float sf2_sine(float angle);
/* cosf 4a79da08 and the sin of doubles 4a79d5b8, for the leaves of a location. */
float sf2_cosine(float angle);
double sf2_sine_double(double angle);
#ifdef __cplusplus
}
#endif
#endif
