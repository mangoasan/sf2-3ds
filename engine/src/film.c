#include "sf2/film.h"

#include <string.h>

/* Both halves RGB555 with no difference, modifier table 0, every pixel +2: as near to the colour as ETC1 goes. */
uint64_t sf2_film_flat(uint32_t c) {
    const uint32_t r = c >> 10 & 31u, g = c >> 5 & 31u, b = c & 31u;
    return (uint64_t)(r << 27 | g << 19 | b << 11 | 2u) << 32;
}

int sf2_film_frame(const Sf2FilmInfo *info, const uint8_t *data, size_t size, uint64_t *blocks) {
    const uint32_t across = info->width / 8u * 4u, rows = info->height / 8u, stride = info->texture_width / 8u * 4u;
    const uint8_t *end = data + size;
    uint32_t row = 0, column = 0;
    uint64_t *line = blocks;
    while (row < rows) {
        if (data == end) return 1;
        const uint32_t kind = *data >> 6;
        uint32_t left = (*data & 63u) + 1u;
        ++data;
        uint64_t same = 0;
        if (kind == 3u) {
            if (end - data < 2) return 1;
            same = sf2_film_flat((uint32_t)data[0] | (uint32_t)data[1] << 8);
            data += 2;
        } else if (kind && (size_t)(end - data) < (size_t)left * (kind == 1u ? 2u : 8u)) {
            return 1;
        }
        while (left) {
            if (row == rows) return 1;
            uint32_t n = across - column;
            if (n > left) n = left;
            uint64_t *out = line + column;
            if (kind == 1u) {
                for (uint32_t i = 0; i < n; ++i, data += 2) out[i] = sf2_film_flat((uint32_t)data[0] | (uint32_t)data[1] << 8);
            } else if (kind == 2u) {
                memcpy(out, data, (size_t)n * 8u);
                data += (size_t)n * 8u;
            } else if (kind == 3u) {
                for (uint32_t i = 0; i < n; ++i) out[i] = same;
            }
            column += n;
            left -= n;
            if (column == across) {
                column = 0;
                ++row;
                line += stride;
            }
        }
    }
    return data == end ? 0 : 1;
}
