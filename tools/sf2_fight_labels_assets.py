"""Lossless original label frames and Carter One digits -> one PICA200 texture.
Only rotated/trimmed plist extraction, packing and RGBA8 tiling; no resampling.
"""
import json
import plistlib
import re
import struct
import zlib
from pathlib import Path
from PIL import Image
from sf2_recovery import ROOT, INPUT, sha256

ASSETS = INPUT / 'assets/768'
LABELS = ('round.png', 'fight.png', 'perfect.png', 'great.png', 'timesup.png')
SOURCES = ('textures/fight/labels/batchFightLabels.png', 'textures/fight/labels/batchFightLabels.plist',
           'fonts/CarterOne_numbers_220.png', 'fonts/CarterOne_numbers_220.fnt')
WIDTH, HEIGHT = 512, 1024

def numbers(value):
    return list(map(int, re.findall(r'-?\d+', value)))

def source_frames():
    atlas = Image.open(ASSETS / SOURCES[0]).convert('RGBA')
    frames = plistlib.loads((ASSETS / SOURCES[1]).read_bytes())['frames']
    result = []
    for name in LABELS:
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
        result.append((name, original, dict(advance=original.width, xoffset=0, yoffset=0)))
    font = Image.open(ASSETS / SOURCES[2]).convert('RGBA')
    for line in (ASSETS / SOURCES[3]).read_text().splitlines():
        if not line.startswith('char id='):
            continue
        r = {k: int(v) for k, v in re.findall(r'(\w+)=(-?\d+)', line)}
        if not 48 <= r['id'] <= 57:
            continue
        image = font.crop((r['x'], r['y'], r['x'] + r['width'], r['y'] + r['height']))
        result.append((chr(r['id']), image, dict(advance=r['xadvance'], xoffset=r['xoffset'], yoffset=r['yoffset'])))
    return result

def morton(x, y):
    return sum(((x >> b) & 1) << (2*b) | ((y >> b) & 1) << (2*b+1) for b in range(3))

def prepare(destination):
    canvas = Image.new('RGBA', (WIDTH, HEIGHT))
    x = y = row_height = 0
    records = []
    for name, image, metrics in source_frames():
        w, h = image.size
        if x + w + 2 > WIDTH:
            x = 0; y += row_height; row_height = 0
        if y + h + 2 > HEIGHT:
            raise ValueError('HUD atlas overflow')
        canvas.paste(image, (x+1, y+1))
        records.append(dict(name=name, x=x+1, y=y+1, width=w, height=h, **metrics,
                            rgba_sha256=sha256(image.tobytes())))
        x += w+2; row_height = max(row_height, h+2)
    rgba = canvas.tobytes(); raw = bytearray(WIDTH * HEIGHT * 4)
    for py in range(HEIGHT):
        gy = py
        for px in range(WIDTH):
            src = (py*WIDTH+px)*4
            dst = ((gy//8)*(WIDTH//8)*64+(px//8)*64+morton(px&7, gy&7))*4
            raw[dst:dst+4] = rgba[src:src+4][::-1]  # GPU_RGBA8 byte order: A B G R
    target = destination/'romfs/fight/labels.rgba8'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    crc = zlib.crc32(raw)
    lines = ['// Generated losslessly from SF2 1.9.38; PICA200 RGBA8.', '#pragma once', '#include <cstdint>',
             'struct HudFrame { const char *name; uint16_t x, y, width, height; int16_t advance, xoffset, yoffset; };',
             f'constexpr unsigned kHudWidth={WIDTH}, kHudHeight={HEIGHT};',
             f'constexpr uint32_t kHudBytes={len(raw)}u, kHudCrc={crc}u;',
             'constexpr const char *kHudFile="romfs:/fight/labels.rgba8";',
             'constexpr HudFrame kHudFrames[] = {']
    for r in records:
        lines.append('    {'+json.dumps(r['name'])+', '+', '.join(str(r[k]) for k in ('x','y','width','height','advance','xoffset','yoffset'))+'},')
    lines.append('};')
    (destination/'source/generated_hud_assets.h').write_text('\n'.join(lines)+'\n')
    return dict(file='romfs:/fight/labels.rgba8', width=WIDTH, height=HEIGHT, bytes=len(raw), crc32=crc,
                sha256=sha256(raw), frames=records, font_size=110, font_line_height=169,
                sources=[dict(path=(ASSETS/p).relative_to(ROOT).as_posix(),sha256=sha256((ASSETS/p).read_bytes())) for p in SOURCES])
