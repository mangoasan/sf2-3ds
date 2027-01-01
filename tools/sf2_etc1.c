/* ETC1 of a picture for the PICA200 (tools/sf2_scene_formats.py). rgba: w x h x 4, multiples of 8. alpha: 4 bits of opacity before every block
 * (ETC1A4). The colour of a clear pixel does not count. Returns the sum of the squared errors of the colours, weighted by the opacity. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

static const int kSteps[8][2] = {{2, 8}, {5, 17}, {9, 29}, {13, 42}, {18, 60}, {24, 80}, {33, 106}, {47, 183}};
static int clamp(int v) { return v < 0 ? 0 : v > 255 ? 255 : v; }

typedef struct { int n, c[8][3], w[8], at[8]; } Half;
typedef struct { int64_t error; int table; uint8_t pick[8]; } Fit;

static void fit(const Half *h, const int base[3], Fit *best) {
    best->error = INT64_MAX;
    best->table = 0;
    for (int t = 0; t < 8; ++t) {
        int64_t sum = 0;
        uint8_t pick[8];
        for (int i = 0; i < 8 && sum < best->error; ++i) {
            int64_t low = INT64_MAX;
            for (int m = 0; m < 4; ++m) {
                const int step = m & 2 ? -kSteps[t][m & 1] : kSteps[t][m & 1];
                int64_t e = 0;
                for (int k = 0; k < 3; ++k) { const int d = clamp(base[k] + step) - h->c[i][k]; e += (int64_t)d * d; }
                if (e < low) { low = e; pick[i] = (uint8_t)m; }
            }
            sum += low * h->w[i];
        }
        if (sum < best->error) { best->error = sum; best->table = t; memcpy(best->pick, pick, 8); }
    }
}

static int64_t block(const uint8_t p[16][4], uint64_t *out) {      /* p: by row */
    int64_t best = INT64_MAX;
    for (int flip = 0; flip < 2; ++flip) {
        Half half[2];
        memset(half, 0, sizeof(half));
        int mean[2][3];
        for (int y = 0; y < 4; ++y) for (int x = 0; x < 4; ++x) {
            Half *h = &half[flip ? y >> 1 : x >> 1];
            for (int k = 0; k < 3; ++k) h->c[h->n][k] = p[y * 4 + x][k];
            h->w[h->n] = p[y * 4 + x][3];
            h->at[h->n++] = x * 4 + y;
        }
        for (int s = 0; s < 2; ++s) for (int k = 0; k < 3; ++k) {
            int64_t sum = 0, all = 0;
            for (int i = 0; i < 8; ++i) { sum += (int64_t)half[s].c[i][k] * half[s].w[i]; all += half[s].w[i]; }
            mean[s][k] = all ? (int)((sum + all / 2) / all) : 0;
        }
        for (int diff = 0; diff < 2; ++diff) {
            const int top = diff ? 31 : 15;
            Fit fits[2][27];
            int q[2][27][3];
            for (int s = 0; s < 2; ++s) for (int n = 0; n < 27; ++n) {
                const int shift[3] = {n % 3 - 1, n / 3 % 3 - 1, n / 9 - 1};
                int base[3];
                for (int k = 0; k < 3; ++k) {
                    int v = (mean[s][k] * top + 127) / 255 + shift[k];
                    v = v < 0 ? 0 : v > top ? top : v;
                    q[s][n][k] = v;
                    base[k] = diff ? v << 3 | v >> 2 : v * 17;
                }
                fit(&half[s], base, &fits[s][n]);
            }
            for (int a = 0; a < 27; ++a) for (int b = 0; b < 27; ++b) {
                const int64_t e = fits[0][a].error + fits[1][b].error;
                if (e >= best) continue;
                uint64_t w = 0;
                int good = 1;
                for (int k = 0; k < 3; ++k) {
                    const int d = q[1][b][k] - q[0][a][k];
                    if (diff && (d < -4 || d > 3)) { good = 0; break; }
                    w = w << 8 | (uint64_t)(diff ? q[0][a][k] << 3 | (d & 7) : q[0][a][k] << 4 | q[1][b][k]);
                }
                if (!good) continue;
                best = e;
                w = w << 8 | (uint64_t)(fits[0][a].table << 5 | fits[1][b].table << 2 | diff << 1 | flip);
                w <<= 32;
                for (int s = 0; s < 2; ++s) for (int i = 0; i < 8; ++i) {
                    const Fit *f = &fits[s][s ? b : a];
                    w |= (uint64_t)(f->pick[i] >> 1) << (16 + half[s].at[i]) | (uint64_t)(f->pick[i] & 1) << half[s].at[i];
                }
                *out = w;
            }
        }
    }
    return best;
}

/* 16 steps of opacity show as rings in the glow around a fire: what a pixel is wrong by goes to its neighbours (Floyd and Steinberg, every
 * second row backwards). Clear and full pixels stay what they are. */
static void steps(const uint8_t *rgba, int w, int h, uint8_t *out) {
    float *const wrong = calloc((size_t)(w + 2) * 2, sizeof(float));
    if (!wrong) abort();
    for (int y = 0; y < h; ++y) {
        float *const now = wrong + (y & 1) * (w + 2) + 1, *const next = wrong + (~y & 1) * (w + 2) + 1;
        memset(next - 1, 0, (size_t)(w + 2) * sizeof(float));
        for (int i = 0; i < w; ++i) {
            const int back = y & 1, x = back ? w - 1 - i : i, go = back ? -1 : 1, a = rgba[((size_t)y * w + x) * 4 + 3];
            int v = a / 17;
            if (a && a < 255) {
                const float want = (float)a + now[x];
                v = (int)(want / 17.0f + 0.5f);
                v = want < 0.0f || v < 0 ? 0 : v > 15 ? 15 : v;
                const float e = want - (float)(v * 17);
                now[x + go] += e * 7.0f / 16.0f;
                next[x - go] += e * 3.0f / 16.0f;
                next[x] += e * 5.0f / 16.0f;
                next[x + go] += e / 16.0f;
            }
            out[(size_t)y * w + x] = (uint8_t)v;
        }
    }
    free(wrong);
}

#ifdef _WIN32
#define SF2_EXPORT __declspec(dllexport)
#else
#define SF2_EXPORT
#endif

SF2_EXPORT double sf2_etc1(const uint8_t *rgba, int w, int h, int alpha, uint8_t *out) {
    double sum = 0.0;
    uint8_t *const step = malloc((size_t)w * h);
    if (!step) abort();
    if (alpha) steps(rgba, w, h, step);
    for (int ty = 0; ty < h; ty += 8) for (int tx = 0; tx < w; tx += 8) for (int n = 0; n < 4; ++n) {
        uint8_t p[16][4];
        uint64_t a = 0, c = 0;
        for (int y = 0; y < 4; ++y) for (int x = 0; x < 4; ++x) {
            memcpy(p[y * 4 + x], rgba + ((size_t)(ty + (n >> 1) * 4 + y) * w + tx + (n & 1) * 4 + x) * 4, 4);
            if (alpha) a |= (uint64_t)step[(size_t)(ty + (n >> 1) * 4 + y) * w + tx + (n & 1) * 4 + x] << 4 * (x * 4 + y);
        }
        sum += (double)block((const uint8_t (*)[4])p, &c) / 255.0;
        if (alpha) { memcpy(out, &a, 8); out += 8; }
        memcpy(out, &c, 8);
        out += 8;
    }
    free(step);
    return sum;
}

/* What the console shows of it. */
SF2_EXPORT void sf2_etc1_back(const uint8_t *in, int w, int h, int alpha, uint8_t *rgba) {
    for (int ty = 0; ty < h; ty += 8) for (int tx = 0; tx < w; tx += 8) for (int n = 0; n < 4; ++n) {
        uint64_t a = ~0ull, c;
        if (alpha) { memcpy(&a, in, 8); in += 8; }
        memcpy(&c, in, 8);
        in += 8;
        const int diff = c >> 33 & 1, flip = c >> 32 & 1;
        for (int y = 0; y < 4; ++y) for (int x = 0; x < 4; ++x) {
            const int s = flip ? y >> 1 : x >> 1, at = x * 4 + y, t = (int)(c >> (s ? 34 : 37) & 7), m = (int)((c >> (16 + at) & 1) << 1 | (c >> at & 1));
            const int step = m & 2 ? -kSteps[t][m & 1] : kSteps[t][m & 1];
            uint8_t *o = rgba + ((size_t)(ty + (n >> 1) * 4 + y) * w + tx + (n & 1) * 4 + x) * 4;
            for (int k = 0; k < 3; ++k) {
                const int b = (int)(c >> (56 - 8 * k) & 255);
                int v;
                if (diff) { v = b >> 3; if (s) v += (b & 7) - (b & 4) * 2; v = v << 3 | v >> 2; } else v = (s ? b & 15 : b >> 4) * 17;
                o[k] = (uint8_t)clamp(v + step);
            }
            o[3] = (uint8_t)((a >> 4 * at & 15) * 17);
        }
    }
}
