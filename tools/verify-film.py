#!/usr/bin/env python3
"""The film of the port: every frame goes through the C unpacker (ASan, UBSan), and some of the pictures through another ETC1
decoder (texture2ddecoder), to be compared with the frames of the original file. Damaged lists must not write outside."""
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import texture2ddecoder
from PIL import Image, ImageChops, ImageStat

import sf2_film_assets as F
from sf2_recovery import ROOT

TEST = r'''
#include "sf2/film.h"
#include "sf2/data_tree.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static uint8_t *all(const char *p, size_t *n) { FILE *f = fopen(p, "rb"); fseek(f, 0, SEEK_END); *n = (size_t)ftell(f); rewind(f); uint8_t *d = malloc(*n); if (fread(d, 1, *n, f) != *n) exit(9); fclose(f); return d; }
int main(int argc, char **argv) {
    size_t a, b; uint8_t *index = all(argv[1], &a), *bin = all(argv[2], &b); const uint8_t *p; uint32_t n; Sf2FilmInfo info;
    (void)argc;
    if (sf2_data_check(index, a, "FILM", SF2_FILM_VERSION, &p, &n)) return 1;
    memcpy(&info, p, sizeof info);
    const uint32_t *at = (const uint32_t *)(const void *)(p + sizeof info);
    if (n != sizeof info + 4u * (info.frames + 1u) || at[info.frames] != b) return 2;
    const size_t size = info.texture_width * info.texture_height / 2u, used = info.texture_width * info.height / 2u;
    uint64_t *blocks = calloc(1, used);
    FILE *out = fopen(argv[3], "wb");
    for (uint32_t i = 0; i < info.frames; ++i) {
        if (at[i + 1] - at[i] > info.largest) return 3;
        uint8_t *exact = malloc(at[i + 1] - at[i]);
        memcpy(exact, bin + at[i], at[i + 1] - at[i]);
        if (sf2_film_frame(&info, exact, at[i + 1] - at[i], blocks)) return 4;
        if (i % 25 == 12) { fwrite(blocks, 1, used, out);
            uint64_t *copy = malloc(used); memcpy(copy, blocks, used);
            if (!sf2_film_frame(&info, exact, at[i + 1] - at[i] - 1u, copy)) return 5;
            for (uint32_t k = 0; k < 40; ++k) { exact[(k * 7919u) % (at[i + 1] - at[i])] ^= (uint8_t)(1u + k * 37u); (void)sf2_film_frame(&info, exact, at[i + 1] - at[i], copy); }
            free(copy); }
        free(exact);
    }
    (void)size; fclose(out); return 0;
}'''


def main():
    with tempfile.TemporaryDirectory(prefix='sf2-film-') as d:
        d = Path(d)
        record = F.prepare(d)
        (d / 't.c').write_text(TEST)
        subprocess.run(['clang', '-std=c11', '-g', '-O1', '-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-Wall', '-Wextra', '-I', ROOT / 'engine/include', d / 't.c',
                        ROOT / 'engine/src/film.c', ROOT / 'engine/src/data_tree.c', '-o', d / 't'], check=True)
        subprocess.run([d / 't', d / 'romfs/film/intro.sf2', d / 'romfs/film/intro.bin', d / 'out'], check=True)
        subprocess.run(['swiftc', '-O', F.TOOLS / 'frames.swift', '-o', d / 'frames'], check=True)
        subprocess.run([d / 'frames', F.FILM, d / 'film.yuv'], check=True, capture_output=True)
        pages, size = (d / 'out').read_bytes(), F.TEXTURE[0] * F.HEIGHT // 2
        worst, total, sheet = 0.0, 0.0, Image.new('RGB', (800, 448 * 3))
        with (d / 'film.yuv').open('rb') as film:
            for k in range(len(pages) // size):
                words = struct.unpack(f'<{size // 8}Q', pages[k * size:(k + 1) * size])
                wide, high = F.TEXTURE[0] // 4, F.HEIGHT // 4
                plain = bytearray(size)
                for i, w in enumerate(words):
                    tile, part, row = i % (2 * wide) // 4, i % 4, i // (2 * wide)
                    struct.pack_into('>Q', plain, 8 * ((row * 2 + (part >> 1)) * wide + tile * 2 + (part & 1)), w)
                got = Image.frombytes('RGBA', (F.TEXTURE[0], F.HEIGHT), texture2ddecoder.decode_etc1(bytes(plain), F.TEXTURE[0], F.HEIGHT), 'raw', 'BGRA')
                got = got.convert('RGB').crop((0, 1, F.WIDTH, 223))
                film.seek(720 * 600 * (k * 25 + 12))
                y, c = film.read(720 * 400), film.read(720 * 200)
                u, v = (Image.frombytes('L', (360, 200), c[i::2]).resize((720, 400), Image.NEAREST) for i in (0, 1))
                want = Image.merge('YCbCr', (Image.frombytes('L', (720, 400), y), u, v)).convert('RGB').resize((400, 222), Image.BOX)
                mean = sum(m * m for m in ImageStat.Stat(ImageChops.difference(got, want)).rms) / 3
                worst, total = max(worst, mean), total + mean
                if k in (12, 30, 60):
                    j = (12, 30, 60).index(k)
                    sheet.paste(want, (0, j * 448))
                    sheet.paste(got, (400, j * 448))
        n = len(pages) // size
        if len(sys.argv) > 1:
            sheet.save(sys.argv[1])
        print(record, f'{n} pictures against the original: mean squared error {total / n:.1f}, worst {worst:.1f}')
        if total / n > 40 or worst > 120:
            raise SystemExit('the pictures are too far from the original')


if __name__ == '__main__':
    main()
