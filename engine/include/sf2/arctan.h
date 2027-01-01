#ifndef SF2_ARCTAN_H
#define SF2_ARCTAN_H
#ifdef __cplusplus
extern "C" {
#endif
/* atan 4a79ccb8 and atan2f 4a7a0d0c of the original library (fdlibm): the libraries of the
 * builds differ from it in the last bits, these give its bits. */
double sf2_arctan(double x);
float sf2_arctan2f(float y, float x);
#ifdef __cplusplus
}
#endif
#endif
