#ifndef SF2_FILM_H
#define SF2_FILM_H
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* The film of the port: frames of ETC1 blocks 4 x 4 in the order of a PICA200 texture (tiles 8 x 8, four blocks each), so the GPU
 * decodes the colours and the CPU only copies the blocks that changed. A frame is a list of bytes: the two high bits say what
 * happens to the next (low six bits + 1) blocks: 0 they stay, 1 each becomes one colour (two bytes, RGB555),
 * 2 each is given whole (eight bytes), 3 all become the one colour that follows. Blocks run over tiles_x * 4 of every row of tiles. */
typedef struct {
    uint32_t width, height;             /* of the picture, multiples of 8 */
    uint32_t texture_width, texture_height;
    uint32_t rate, rate_scale;          /* frames a second: rate / rate_scale */
    uint32_t frames;
    uint32_t largest;                   /* bytes of the largest frame */
    uint32_t sound_rate, sound_channels, sound_frames;
    uint32_t reserved;
} Sf2FilmInfo;                          /* the payload of FILM: this, then frames + 1 offsets in the stream file */
#define SF2_FILM_VERSION 1u
/* blocks: texture memory, rows of texture_width / 8 tiles. 0: done, 1: the list is damaged (some blocks may have changed). */
int sf2_film_frame(const Sf2FilmInfo *info, const uint8_t *data, size_t size, uint64_t *blocks);
uint64_t sf2_film_flat(uint32_t rgb555);
#ifdef __cplusplus
}
#endif
#endif
