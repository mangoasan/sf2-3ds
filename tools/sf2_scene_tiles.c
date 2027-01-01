/* A picture as the PICA200 reads it (tools/sf2_scene_formats.py). rgba: w x h x 4, multiples of 8. bytes: 1 A8, 2 LA8, 3 RGB8, 4 RGBA8. */
#include <stdint.h>

#ifdef _WIN32
#define SF2_EXPORT __declspec(dllexport)
#else
#define SF2_EXPORT
#endif

SF2_EXPORT void sf2_scene_tiles(const uint8_t *rgba, int w, int h, int bytes, uint8_t *out) {
    for (int y = 0; y < h; ++y) for (int x = 0; x < w; ++x) {
        int at = (y >> 3) * (w >> 3) * 64 + (x >> 3) * 64;
        for (int k = 0; k < 3; ++k) at += (x >> k & 1) << 2 * k | (y >> k & 1) << (2 * k + 1);
        const uint8_t *p = rgba + (y * w + x) * 4;
        uint8_t *q = out + at * bytes;
        if (bytes == 1) q[0] = p[3];
        else if (bytes == 2) { q[0] = p[3]; q[1] = p[0]; }
        else if (bytes == 3) { q[0] = p[2]; q[1] = p[1]; q[2] = p[0]; }
        else { q[0] = p[3]; q[1] = p[2]; q[2] = p[1]; q[3] = p[0]; }
    }
}
