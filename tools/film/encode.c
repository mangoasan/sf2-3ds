/* encode W H FRAMES OUT_W OUT_H TEXTURE_W STEP LIMIT in.yuv out.bin out.index: 4:2:0 full-range frames (Y, CbCr) -> the film of
 * engine/include/sf2/film.h. The picture is scaled by area to OUT_W columns; rows that are missing to OUT_H are black. STEP: every
 * n-th frame is kept. LIMIT: mean squared error per channel below which a block in the middle of the brightness may stay as it is; the
 * eye sees less in the light and more in the dark. One colour for a block is seen as a square: for that the limit is four times less.
 * Deterministic, integers only. */
#include "sf2/film.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const int kTable[8][2] = {{2, 8}, {5, 17}, {9, 29}, {13, 42}, {18, 60}, {24, 80}, {33, 106}, {47, 183}};
static int clamp(int v) { return v < 0 ? 0 : v > 255 ? 255 : v; }

typedef struct { int p[16][3]; } Block;         /* pixels, rows of four */

/* bits of pixel x, y: x * 4 + y; the modifier index: msb << 1 | lsb -> +a, +b, -a, -b */
static int modifier(int table, int index) { const int v = kTable[table][index & 1]; return index & 2 ? -v : v; }

static void decode(uint64_t block, Block *out) {
    const uint32_t high = (uint32_t)(block >> 32), low = (uint32_t)block;
    int base[2][3];
    for (int c = 0; c < 3; ++c) {
        const int shift = 24 - 8 * c, byte = (int)(high >> shift & 255u);
        if (high & 2u) {
            const int five = byte >> 3, delta = (byte & 7) - ((byte & 4) << 1), second = five + delta;
            base[0][c] = five << 3 | five >> 2;
            base[1][c] = (second & 31) << 3 | (second & 31) >> 2;
        } else {
            base[0][c] = (byte >> 4) * 17;
            base[1][c] = (byte & 15) * 17;
        }
    }
    for (int y = 0; y < 4; ++y) for (int x = 0; x < 4; ++x) {
        const int half = high & 1u ? y >= 2 : x >= 2, bit = x * 4 + y, table = (int)(high >> (half ? 2 : 5) & 7u);
        const int m = modifier(table, (int)((low >> (bit + 16) & 1u) << 1 | (low >> bit & 1u)));
        for (int c = 0; c < 3; ++c) out->p[y * 4 + x][c] = clamp(base[half][c] + m);
    }
}

static long error(const Block *a, const Block *b) {
    long e = 0;
    for (int i = 0; i < 16; ++i) for (int c = 0; c < 3; ++c) { const long d = a->p[i][c] - b->p[i][c]; e += d * d; }
    return e;
}

/* The best table and indices of one half with a given base colour. */
static long half_fit(const Block *b, int flip, int half, const int base[3], int *table, uint32_t *bits) {
    long best = -1;
    for (int t = 0; t < 8; ++t) {
        long sum = 0;
        uint32_t w = 0;
        for (int y = 0; y < 4; ++y) for (int x = 0; x < 4; ++x) {
            if ((flip ? y >= 2 : x >= 2) != half) continue;
            long low = -1;
            int pick = 0;
            for (int k = 0; k < 4; ++k) {
                const int m = modifier(t, k);
                long e = 0;
                for (int c = 0; c < 3; ++c) { const long d = clamp(base[c] + m) - b->p[y * 4 + x][c]; e += d * d; }
                if (low < 0 || e < low) { low = e; pick = k; }
            }
            sum += low;
            w |= (uint32_t)(pick >> 1) << (x * 4 + y + 16) | (uint32_t)(pick & 1) << (x * 4 + y);
        }
        if (best < 0 || sum < best) { best = sum; *table = t; *bits = w; }
    }
    return best;
}

static uint64_t whole(const Block *b, long *least) {
    uint64_t result = 0;
    *least = -1;
    for (int flip = 0; flip < 2; ++flip) {
        int mean[2][3] = {{0}};
        for (int i = 0; i < 16; ++i) for (int c = 0; c < 3; ++c) mean[flip ? i / 4 >= 2 : i % 4 >= 2][c] += b->p[i][c];
        int five[2][3], close = 1;
        for (int h = 0; h < 2; ++h) for (int c = 0; c < 3; ++c) five[h][c] = (mean[h][c] * 31 + 1020) / 2040;
        for (int c = 0; c < 3; ++c) { const int d = five[1][c] - five[0][c]; close &= d >= -4 && d <= 3; }
        uint32_t high = (uint32_t)flip, low = 0;
        long e = 0;
        for (int h = 0; h < 2; ++h) {
            int base[3], table = 0;
            uint32_t bits = 0;
            for (int c = 0; c < 3; ++c) {
                if (close) {
                    base[c] = five[h][c] << 3 | five[h][c] >> 2;
                    high |= (uint32_t)(h ? (five[1][c] - five[0][c]) & 7 : five[0][c] << 3) << (24 - 8 * c);
                } else {
                    const int four = (mean[h][c] * 15 + 1020) / 2040;
                    base[c] = four * 17;
                    high |= (uint32_t)(h ? four : four << 4) << (24 - 8 * c);
                }
            }
            e += half_fit(b, flip, h, base, &table, &bits);
            high |= (uint32_t)table << (h ? 2 : 5);
            low |= bits;
        }
        if (close) high |= 2u;
        if (*least < 0 || e < *least) { *least = e; result = (uint64_t)high << 32 | low; }
    }
    return result;
}

int main(int argc, char **argv) {
    if (argc != 12) return 2;
    const int w = atoi(argv[1]), h = atoi(argv[2]), frames = atoi(argv[3]), W = atoi(argv[4]), H = atoi(argv[5]), T = atoi(argv[6]), step = atoi(argv[7]);
    const long limit = atol(argv[8]) * 48;
    FILE *in = fopen(argv[9], "rb"), *out = fopen(argv[10], "wb"), *index = fopen(argv[11], "wb");
    const size_t size = (size_t)(w * h * 3 / 2);
    uint8_t *yuv = malloc(size), *list = malloc(8u * (size_t)(W * H / 16) * 2u);
    int *rgb = malloc(sizeof(int) * 3u * (size_t)(W * H));
    const int blocks = W * H / 16, shown = (h * W + w / 2) / w, top = (H - shown) / 2;
    uint64_t *now = calloc((size_t)(T / 2 * H / 8), 8), *want = malloc(8u * (size_t)blocks);
    uint8_t *kinds = malloc((size_t)blocks);
    if (!in || !out || !index || !yuv || !list || !rgb || !now || !want || !kinds) return 2;
    uint32_t offset = 0, largest = 0, kept = 0;
    long long total_error = 0, counts[4] = {0};
    const Sf2FilmInfo info = {(uint32_t)W, (uint32_t)H, (uint32_t)T, 256, 25, (uint32_t)step, 0, 0, 0, 0, 0, 0};
    for (int f = 0; f < frames; ++f) {
        if (fread(yuv, 1, size, in) != size) return 3;
        if (f % step) continue;
        memset(rgb, 0, sizeof(int) * 3u * (size_t)(W * H));
        for (int y = 0; y < shown && y + top < H; ++y) for (int x = 0; x < W; ++x) {
            /* area of the source under this pixel, in 1 / W and 1 / shown of a source pixel */
            long long sum[3] = {0}, area = 0;
            for (long long sy = (long long)y * h; sy < (long long)(y + 1) * h;) {
                const long long ny = sy / shown, ey = (ny + 1) * shown < (long long)(y + 1) * h ? (ny + 1) * shown : (long long)(y + 1) * h;
                for (long long sx = (long long)x * w; sx < (long long)(x + 1) * w;) {
                    const long long nx = sx / W, ex = (nx + 1) * W < (long long)(x + 1) * w ? (nx + 1) * W : (long long)(x + 1) * w;
                    const long long a = (ey - sy) * (ex - sx);
                    const uint8_t *chroma = yuv + w * h + ny / 2 * w + nx / 2 * 2;
                    sum[0] += a * yuv[ny * w + nx];
                    sum[1] += a * (chroma[0] - 128);
                    sum[2] += a * (chroma[1] - 128);
                    area += a;
                    sx = ex;
                }
                sy = ey;
            }
            /* BT.601 full range in 1 / 65536 */
            const long long Y = sum[0] * 65536 / area, U = sum[1] * 256 / area, V = sum[2] * 256 / area;
            int *p = rgb + 3 * ((y + top) * W + x);
            p[0] = clamp((int)((Y + 359 * V + 32768) >> 16));
            p[1] = clamp((int)((Y - 88 * U - 183 * V + 32768) >> 16));
            p[2] = clamp((int)((Y + 454 * U + 32768) >> 16));
        }
        for (int i = 0; i < blocks; ++i) {
            const int across = W / 8 * 4, tile = i % across / 4, part = i % 4, row = i / across;
            const int bx = tile * 8 + (part & 1) * 4, by = row * 8 + (part >> 1) * 4;
            Block b, d;
            for (int k = 0; k < 16; ++k) memcpy(b.p[k], rgb + 3 * ((by + k / 4) * W + bx + k % 4), sizeof(int) * 3);
            uint64_t *slot = now + row * (T / 8 * 4) + i % across;
            decode(*slot, &d);
            long e = error(&b, &d);
            kinds[i] = 0;
            long mean[3] = {0}, full;
            for (int k = 0; k < 16; ++k) for (int c = 0; c < 3; ++c) mean[c] += b.p[k][c];
            const long bright = (mean[0] + 2 * mean[1] + mean[2]) / 64, allowed = limit * (16 + bright) / 144;
            if (e > allowed) {
                uint32_t colour = 0;
                for (int c = 0; c < 3; ++c) { long v = ((mean[c] - 32) * 31 + 2040) / 4080; colour = colour << 5 | (uint32_t)(v < 0 ? 0 : v > 31 ? 31 : v); }
                decode(sf2_film_flat(colour), &d);
                const long flat = error(&b, &d);
                want[i] = colour;
                kinds[i] = 1;
                if (flat > allowed / 4) {
                    const uint64_t best = whole(&b, &full);
                    if (full < flat) { want[i] = best; kinds[i] = 2; }
                    e = full < flat ? full : flat;
                } else e = flat;
                *slot = kinds[i] == 2 ? want[i] : sf2_film_flat(colour);
            }
            total_error += e;
            ++counts[kinds[i]];
        }
        uint8_t *p = list;
        for (int i = 0; i < blocks;) {
            int n = 1, same = 1;
            while (i + n < blocks && n < 64 && kinds[i + n] == kinds[i]) { if (want[i + n] != want[i]) break; ++n; }
            if (kinds[i] == 1 && n > 1) same = 1;
            else {
                same = 0;
                n = 1;
                while (i + n < blocks && n < 64 && kinds[i + n] == kinds[i] &&
                       !(kinds[i] == 1 && i + n + 2 < blocks && kinds[i + n + 1] == 1 && kinds[i + n + 2] == 1 && want[i + n] == want[i + n + 1] && want[i + n] == want[i + n + 2])) ++n;
            }
            *p++ = (uint8_t)((same ? 3 : kinds[i]) << 6 | (n - 1));
            if (kinds[i] == 1) for (int k = 0; k < (same ? 1 : n); ++k) { *p++ = (uint8_t)want[i + k]; *p++ = (uint8_t)(want[i + k] >> 8); }
            if (kinds[i] == 2) for (int k = 0; k < n; ++k) for (int s = 0; s < 64; s += 8) *p++ = (uint8_t)(want[i + k] >> s);
            i += n;
        }
        const uint32_t bytes = (uint32_t)(p - list);
        (void)info;
        fwrite(&offset, 4, 1, index);
        fwrite(list, 1, bytes, out);
        offset += bytes;
        if (bytes > largest) largest = bytes;
        ++kept;
    }
    fwrite(&offset, 4, 1, index);
    if (fclose(out) || fclose(index)) return 3;
    printf("%u %u %u %.3f %lld %lld %lld\n", kept, offset, largest, (double)total_error / 48.0 / blocks / kept, counts[0], counts[1], counts[2]);
    return 0;
}
