"""Lossless original health bar frames -> one small PICA200 texture.
HealthBar_Empty.png, HealthBar_Full.png and HealthBar_Hit.png of the 768 assets:
plist rotation/trim undone, no resampling or recolouring. The label atlas is untouched.
"""
import json
import plistlib
import zlib
from PIL import Image
from sf2_recovery import ROOT, INPUT, sha256
from sf2_fight_labels_assets import morton, numbers

ASSETS = INPUT / 'assets/768'
FRAMES = ('HealthBar_Empty.png', 'HealthBar_Full.png', 'HealthBar_Hit.png')
SOURCES = ('textures/fight/bars/batchFightBars.png', 'textures/fight/bars/batchFightBars.plist')
WIDTH, HEIGHT = 512, 32


def source_frames():
    atlas = Image.open(ASSETS / SOURCES[0]).convert('RGBA')
    frames = plistlib.loads((ASSETS / SOURCES[1]).read_bytes())['frames']
    result = []
    for name in FRAMES:
        row = frames[name]
        x, y, w, h = numbers(row['frame'])
        image = atlas.crop((x, y, x + (h if row['rotated'] else w), y + (w if row['rotated'] else h)))
        if row['rotated']:
            image = image.transpose(Image.Transpose.ROTATE_90)
        sx, sy, sw, sh = numbers(row['sourceColorRect'])
        original = Image.new('RGBA', tuple(numbers(row['sourceSize'])))
        if image.size != (sw, sh):
            raise ValueError('plist dimensions differ')
        original.paste(image, (sx, sy))
        result.append((name, original))
    return result


def tile(canvas):
    rgba, raw = canvas.tobytes(), bytearray(WIDTH * HEIGHT * 4)
    for py in range(HEIGHT):
        for px in range(WIDTH):
            src = (py * WIDTH + px) * 4
            dst = ((py // 8) * (WIDTH // 8) * 64 + (px // 8) * 64 + morton(px & 7, py & 7)) * 4
            raw[dst:dst + 4] = rgba[src:src + 4][::-1]  # GPU_RGBA8 byte order: A B G R
    return bytes(raw)


def prepare(destination):
    canvas = Image.new('RGBA', (WIDTH, HEIGHT))
    x, records = 1, []
    for name, image in source_frames():
        w, h = image.size
        canvas.paste(image, (x, 1))
        records.append(dict(name=name, x=x, y=1, width=w, height=h, rgba_sha256=sha256(image.tobytes())))
        x += w + 2
    raw = tile(canvas)
    target = destination / 'romfs/fight/bars.rgba8'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    crc = zlib.crc32(raw)
    lines = ['// Generated losslessly from SF2 1.9.38; PICA200 RGBA8.', '#pragma once', '#include <cstdint>',
             'struct BarFrame { const char *name; uint16_t x, y, width, height; };',
             f'constexpr unsigned kBarWidth={WIDTH}, kBarHeight={HEIGHT};',
             f'constexpr uint32_t kBarBytes={len(raw)}u, kBarCrc={crc}u;',
             'constexpr const char *kBarFile="romfs:/fight/bars.rgba8";',
             'constexpr BarFrame kBarFrames[] = {']
    for r in records:
        lines.append('    {' + json.dumps(r['name']) + ', ' + ', '.join(str(r[k]) for k in ('x', 'y', 'width', 'height')) + '},')
    lines.append('};')
    (destination / 'source/generated_bar_assets.h').write_text('\n'.join(lines) + '\n')
    return dict(file='romfs:/fight/bars.rgba8', width=WIDTH, height=HEIGHT, bytes=len(raw), crc32=crc,
                sha256=sha256(raw), frames=records,
                sources=[dict(path=(ASSETS / p).relative_to(ROOT).as_posix(), sha256=sha256((ASSETS / p).read_bytes()))
                         for p in SOURCES])
