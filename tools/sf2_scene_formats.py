#!/usr/bin/env python3
"""The pictures of the locations for the PICA200, so that a whole location stands in the video memory (docs/FIGHT_PACE.md).

The GPU reads linear memory several times slower than VRAM, and with RGBA8 as the original keeps them the pictures of a location need 3 to 9 MB.
Nothing visible is lost while a location is within BUDGET:
  - clear edges are cut off; a picture with large clear parts may become several (the table of the pictures says where they stand);
  - without clear pixels RGB8, black (or up to NEAR of 255) A8, grey LA8, else RGBA8;
  - only the smaller levels that the camera can reach: the far layers never change their size;
  - lines the screen cannot show: 240 rows, 800 columns, the camera at its nearest.
Then all is laid on new sheets. Only what is still above BUDGET becomes ETC1 (4 bits a pixel) or ETC1A4 (8 bits), chosen so that the error is the least.

A file location/<name>_<n>.rgba8 begins with "SF2T", then format (FORMATS), first level that is there, levels, more halvings of the height (u8), then the
levels (fighter/source/hud_texture.h). location/<name>.sf2 is written anew. Files are taken packed or plain and left plain: tools/sf2_packed_files.py
comes after this.

usage: sf2_scene_formats.py FOLDER (with romfs) [location...]
"""
import ctypes
import hashlib
import json
import math
import os
import struct
import subprocess
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from PIL import Image, ImageChops, ImageFilter

import sf2_data_files as D
import sf2_packed_files as P
import sf2_struct_files as T
from sf2_recovery import ROOT

BUDGET = 3000 * 1024                    # bytes in VRAM: about 4.4 MB are free, the panels, portraits, marks and effects of a fight take up to 1.2 MB
TIGHT = {'burning_town': 2800 * 1024}   # the largest portraits (512 KB) and the magic of the Shogun
FINER = {'skyport'}                       # above BUDGET: every way to cut it is tried, not the smallest one only
LEVELS, RGB8, ETC1, ETC1A4, RGBA8, A8, LA8 = 4, 0, 1, 2, 3, 4, 5
FORMATS, BYTES = ('RGB8', 'ETC1', 'ETC1A4', 'RGBA8', 'A8', 'LA8'), {RGB8: 3, RGBA8: 4, A8: 1, LA8: 2}
NEAR = 2                                # of 255: darker than this is black
LOSS = 1e-4                             # what it costs that a pixel is not the original one, as an error (40 dB)
CELL = 8                                # pictures are cut along these lines
SOURCE, TILES, KEPT = ROOT / 'tools/sf2_etc1.c', ROOT / 'tools/sf2_scene_tiles.c', ROOT / 'build/scene-formats'
MORTON = [sum((x >> k & 1) << 2 * k | (y >> k & 1) << 2 * k + 1 for k in range(3)) for y in range(8) for x in range(8)]


def raw(romfs, path):
    data = path.read_bytes()
    if data[:4] == b'SF2L':
        data = (romfs / data[4:].decode()).read_bytes()
    return P.unpack(data) if data[:4] == b'SF2Z' else data


class Table:
    """A file of tools/sf2_struct_files.py, read and patched."""
    def __init__(self, data, kind):
        self.head, self.payload = data[:32], bytearray(data[32:])
        _, pointers, root, _ = struct.unpack_from('<4I', self.payload)
        self.start = 16 + 4 * pointers + -(16 + 4 * pointers) % 8
        self.root = self.get(root, kind)

    def get(self, at, kind):
        here = self.start + at
        if kind == 'str':
            p, = struct.unpack_from('<I', self.payload, here)
            return self.payload[self.start + p:self.payload.index(b'\0', self.start + p)].decode() if p else None
        if kind.endswith('*'):
            return struct.unpack_from('<I', self.payload, here)[0]
        if kind in T.BASIC:
            return struct.unpack_from('<' + T.BASIC[kind], self.payload, here)[0]
        out, here = {}, at
        for field, k, count in T.fields(kind):
            size, align = T.layout(k)
            here += -(here - at) % align
            out[field] = [self.get(here + size * i, k) for i in range(count)] if count else self.get(here, k)
            here += size * max(count, 1)
        return out

    def rows(self, field, kind, count):
        return [self.get(self.root[field] + T.layout(kind)[0] * i, kind) for i in range(self.root[count])]

    def bytes(self):
        magic, kind, version, _, _ = struct.unpack_from('<4s4s3I', self.head)
        return struct.pack('<4s4s3I12x', magic, kind, version, len(self.payload), zlib.crc32(self.payload)) + bytes(self.payload)


def _find_compiler_cmd():
    import importlib.util, shutil
    for name in ('cc', 'clang', 'gcc'):
        p = shutil.which(name)
        if p:
            return [p]
    if importlib.util.find_spec('ziglang') is not None:
        return [sys.executable, '-m', 'ziglang', 'cc']
    raise RuntimeError('No C compiler (cc/clang/gcc or pip ziglang) found to compile helper DLL/SO.')


def _prebuilt_helper(stem, ext):
    import platform
    sys_name = platform.system().lower()
    mach = platform.machine().lower()
    plat = ('macos-arm64' if mach in ('arm64', 'aarch64') else 'macos-x64') if sys_name == 'darwin' else ('windows-x64' if sys_name == 'windows' else 'linux-x64')
    for base in (ROOT / '3ds-tools' / plat, ROOT / 'build/3ds-tools' / plat):
        cand = base / f'{stem}{ext}'
        if cand.is_file():
            return cand
    return None


def library(source=SOURCE):
    import platform
    sys_name = platform.system()
    ext = '.dll' if sys_name == 'Windows' else '.dylib' if sys_name == 'Darwin' else '.so'
    prebuilt = _prebuilt_helper(source.stem, ext)
    if prebuilt is not None:
        path = prebuilt
    else:
        path = KEPT / f'{source.stem}-{hashlib.sha256(source.read_bytes()).hexdigest()[:16]}{ext}'
        if not path.is_file():
            KEPT.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix(f'.{os.getpid()}{ext}')
            cc_cmd = _find_compiler_cmd()
            flags = ['-O3', '-shared'] if sys_name == 'Windows' else ['-O3', '-shared', '-fPIC']
            subprocess.run([*cc_cmd, *flags, str(source), '-o', str(part)], check=True)
            part.replace(path)
    lib = ctypes.CDLL(str(path))
    if source == SOURCE:
        lib.sf2_etc1.restype = ctypes.c_double
    return lib


def smaller(image):
    """The next level: the mean of four pixels, colours by their opacity."""
    size = (image.width // 2, image.height // 2)
    return image.convert('RGBa').resize(size, Image.BOX).convert('RGBA')


def picture(data, width, height):
    out = bytearray(len(data))
    for y in range(height):
        for x in range(width):
            at = ((y >> 3) * (width >> 3) * 64 + (x >> 3) * 64 + MORTON[(y & 7) * 8 + (x & 7)]) * 4
            to = (y * width + x) * 4
            out[to:to + 4] = data[at:at + 4][::-1]
    return Image.frombytes('RGBA', (width, height), bytes(out))


def tiled_rgb(image):
    w, h = image.size
    rgb, out = image.convert('RGB').tobytes(), bytearray(w * h * 3)
    for y in range(h):
        for x in range(w):
            at, to = (y * w + x) * 3, ((y >> 3) * (w >> 3) * 64 + (x >> 3) * 64 + MORTON[(y & 7) * 8 + (x & 7)]) * 3
            out[to:to + 3] = rgb[at:at + 3][::-1]
    return bytes(out)


def etc(image, alpha):
    w, h = image.size
    out = ctypes.create_string_buffer(w * h // (1 if alpha else 2))
    library().sf2_etc1(image.tobytes(), w, h, int(alpha), out)
    return out.raw


def back(data, size, alpha):
    out = ctypes.create_string_buffer(size[0] * size[1] * 4)
    library().sf2_etc1_back(data, *size, int(alpha), out)
    return Image.frombytes('RGBA', size, out.raw)


def decibels(a, b):
    """Of what is seen: colours times opacity, and the opacity."""
    x, y = a.convert('RGBa').tobytes(), b.convert('RGBa').tobytes()
    error = sum((p - q) ** 2 for p, q in zip(x, y) if p != q) / len(x)
    return 10.0 * math.log10(65025.0 / error) if error else 99.0


def convert(data, width, height, small):
    """(clear pixels, first level, decibels of ETC, file with ETC, file with RGB8 or None), kept under the digest of what it comes from."""
    key = hashlib.sha256(struct.pack('<3I', width, height, small) + SOURCE.read_bytes() + Path(__file__).read_bytes() + data).hexdigest()
    path = KEPT / key[:2] / key
    if path.is_file():
        saved = path.read_bytes()
        n, m, whole, first, quality = struct.unpack_from('<IIBBf', saved)
        at = struct.calcsize('<IIBBf')
        return not whole, first, quality, saved[at:at + n], saved[at + n:at + n + m] or None
    levels = [picture(data, width, height)]
    whole = levels[0].getchannel('A').getextrema()[0] == 255
    while len(levels) < LEVELS + small and min(levels[-1].size) >= 16:
        levels.append(smaller(levels[-1]))
    levels = levels[small:]
    blocks = [etc(i, not whole) for i in levels]
    quality = decibels(levels[0], back(blocks[0], levels[0].size, not whole))
    head = lambda kind: b'SF2T' + bytes((kind, small, len(levels), 0))
    packed = head(ETC1 if whole else ETC1A4) + b''.join(blocks)
    plain = head(RGB8) + b''.join(tiled_rgb(i) for i in levels) if whole else b''
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(f'.{os.getpid()}')
    part.write_bytes(struct.pack('<IIBBf', len(packed), len(plain), whole, small, quality) + packed + plain)
    part.replace(path)
    return not whole, small, quality, packed, plain or None


def tiles(image, kind):
    out = ctypes.create_string_buffer(image.width * image.height * BYTES[kind])
    library(TILES).sf2_scene_tiles(image.tobytes(), *image.size, BYTES[kind], out)
    return out.raw


class Cells:
    """What is in every CELL of a picture: 0 nothing (nor beside it), 1 black, 2 grey, 3 with clear pixels, 4 without."""
    def __init__(self, image, seams):
        self.size = image.size
        alpha = image.getchannel('A')
        red, green, blue, _ = image.split()
        top = ImageChops.lighter(ImageChops.lighter(red, green), blue)
        low = ImageChops.darker(ImageChops.darker(red, green), blue)
        seen = alpha.point(lambda v: 255 * (v > 0))
        wide = Image.new('L', (image.width + 2, image.height + 2))              # its own edges once more around it
        wide.paste(alpha.resize(wide.size, Image.NEAREST))
        wide.paste(alpha, (1, 1))
        near = lambda f: wide.filter(f(3)).crop((1, 1, image.width + 1, image.height + 1))
        most = lambda i: self.reduce(i, max)
        around, closed = most(near(ImageFilter.MaxFilter)), self.reduce(near(ImageFilter.MinFilter), min)
        bright, colour = most(ImageChops.multiply(top, seen)), most(ImageChops.multiply(ImageChops.subtract(top, low), seen))
        self.wide, self.high = -(-image.width // CELL), -(-image.height // CELL)
        self.kinds = [0 if not a else 1 if b <= NEAR else 4 if c == 255 else 2 if not d else 3 for a, b, c, d in zip(around, bright, closed, colour)]
        if not seams:                                                           # drawn without blending: all of it is seen
            self.kinds = [4 if alpha.getextrema()[0] == 255 else 3] * len(self.kinds)

    def reduce(self, image, how):
        w, h = image.size
        data, rows = image.tobytes(), []
        for y in range(0, h, CELL):
            lines = [data[k * w:(k + 1) * w] for k in range(y, min(y + CELL, h))]
            rows += [how(how(line[x:x + CELL]) for line in lines) for x in range(0, w, CELL)]
        return rows

    def box(self, x0, y0, x1, y1):
        """The cells that hold something, the format they need and its bytes; None when they are empty."""
        rows = [self.kinds[y * self.wide + x0:y * self.wide + x1] for y in range(y0, y1)]
        full = [k for k, r in enumerate(rows) if any(r)]
        if not full:
            return None
        left = min(next(i for i, v in enumerate(r) if v) for r in rows if any(r))
        right = max(len(r) - next(i for i, v in enumerate(reversed(r)) if v) for r in rows if any(r))
        found = {v for r in rows[full[0]:full[-1] + 1] for v in r[left:right]}
        kind = A8 if found <= {0, 1} else RGB8 if found == {4} else LA8 if found <= {0, 1, 2} else RGBA8
        box = x0 + left, y0 + full[0], x0 + right, y0 + full[-1] + 1
        return box, kind, (box[2] - box[0]) * (box[3] - box[1]) * CELL * CELL * BYTES[kind]

    def cut(self, worth, box=None):
        """[(box, format)] in cells: cut in two where that saves at least worth bytes, and so on."""
        whole = self.box(*(box or (0, 0, self.wide, self.high)))
        if not whole:
            return []
        (x0, y0, x1, y1), kind, size = whole
        best = None
        if size > worth:
            for parts in [((x0, y0, x, y1), (x, y0, x1, y1)) for x in range(x0 + 1, x1)] + [((x0, y0, x1, y), (x0, y, x1, y1)) for y in range(y0 + 1, y1)]:
                total = sum(b[2] for b in map(lambda p: self.box(*p), parts) if b)
                if best is None or total < best[0]:
                    best = total, parts
        if best and size - best[0] >= worth:
            return [r for p in best[1] for r in self.cut(worth, p)]
        return [(whole[0], kind)]


class Shelf:
    """Rectangles on a sheet, always at the lowest place there is (its edges by what lies under it)."""
    def __init__(self, width, height):
        self.width, self.height, self.line = width, height, [(0, 0, width)]     # x, y, width

    def put(self, w, h, beside, align):
        best = None
        for x in sorted({a for a, _, _ in self.line} | {align}):
            if x + w > self.width or beside[0] and x < align or beside[2] and x + w > self.width - align:
                continue
            y = max(b for a, b, c in self.line if a < x + w and a + c > x)
            y = max(y, align) if beside[1] else y
            if y + h <= self.height - align * beside[3] and (best is None or (y + h, x) < best[:2]):
                best = y + h, x, y
        if best is None:
            return None
        end, x, y = best
        line = []
        for a, b, c in self.line:
            if a < x:
                line.append((a, b, min(c, x - a)))
            if a + c > x + w:
                line.append((max(a, x + w), b, a + c - max(a, x + w)))
        line.append((x, end, w))
        self.line = sorted(line)
        return x, y


def sheets(groups, align, halves):
    """groups: [[piece...]...], a group stays together. Returns [(width, height, [(piece, x, y)])]; sizes are powers of two.
    Around every piece lie align pixels of what is beside it in its picture; where that is nothing they may hang over the edge of the sheet,
    where the GPU repeats the last one."""
    out, left = [], list(groups)
    area = lambda g: sum(p['w'] * p['h'] for p in g)
    left.sort(key=lambda g: (-max(p['h'] for p in g), -area(g)))
    sizes = [(1 << a, 1 << b) for a in range(3, 11) for b in range(3, 11) if a + b <= 20 and 1 << a >= 8 << halves[0] and 1 << b >= 8 << halves[1]]
    while left:
        best = None
        for w, h in sizes:
            if w * h > 4 * sum(map(area, left)) and best:
                continue
            free = Shelf(w + 2 * align, h + 2 * align)
            inner = None
            placed, took = [], []
            for g in left:
                kept, spots = list(free.line), {}
                for p in sorted(g, key=lambda p: (-p['h'], -p['w'])):
                    if p['key'] in spots:
                        continue
                    spot = free.put(*(v + -v % align + 2 * align for v in (p['w'], p['h'])), p['beside'], align)      # the levels fall on whole pixels
                    if spot is None:
                        spots = None
                        break
                    spots[p['key']] = spot
                if spots is None:
                    free.line = kept
                    continue
                placed += [(p, *spots[p['key']]) for p in g]                    # the same pixels more than once at one place
                took.append(g)
            if took:
                good = sum(map(area, took)) / (w * h)
                if best is None or good > best[0] + 1e-9 or (good > best[0] - 0.02 and len(took) > len(best[4])):
                    best = good, w, h, placed, took
        if best is None:
            raise ValueError('a picture larger than a sheet')
        out.append(best[1:4])
        left = [g for g in left if not any(g is t for t in best[4])]
    return out


def table_of(t):
    """A SceneSpec as rows that tools/sf2_struct_files.py writes."""
    r = dict(t.root)
    several = lambda field, kind, count: [t.get(r[field] + T.layout(kind)[0] * i, kind) for i in range(count)] if r[field] else None
    out = dict(r, textures=several('textures', 'HudTextureSpec', r['texture_count']), layers=several('layers', 'SceneLayer', r['layer_count']),
               pictures=several('pictures', 'ScenePicture', r['picture_count']), movers=several('movers', 'SceneMover', r['mover_count']),
               emitters=several('emitters', 'SceneEmitter', r['emitter_count']), emitter_texture=several('emitter_texture', 'HudTextureSpec', 1),
               sequences=several('sequences', 'SceneSequence', r['sequence_count']), looks=several('looks', 'SceneEmitterLook', r['emitter_count']))
    movers = out['movers'] or []
    out['points'] = several('points', 'Sf2ScenePoint', max((k['first'] + k['count'] for m in movers for k in m['tracks']), default=0))
    out['strips'] = several('strips', 'SceneStrip', max((m['strip'] + m['strips'] for m in movers), default=0))
    frames = {q['mover']: q['count'] for q in out['sequences'] or []}
    out['parts'] = []
    for i in range(r['texture_count']):
        n = max((p['part'] + frames.get(p['mover'], 1) for p in out['pictures'] if p['texture'] == i), default=0)
        at = t.get(r['parts'] + 4 * i, 'u32')
        out['parts'].append([t.get(at + T.layout('HudPart')[0] * k, 'HudPart') for k in range(n)])
    return out


def beside(image, box):
    """Is there anything beside its left, upper, right, lower side?"""
    x0, y0, x1, y1 = box
    lines = (x0 - 1, y0, x0, y1), (x0, y0 - 1, x1, y0), (x1, y0, x1 + 1, y1), (x0, y1, x1, y1 + 1)
    return [a[0] >= 0 and a[1] >= 0 and a[2] <= image.width and a[3] <= image.height and image.getchannel('A').crop(a).getextrema()[1] > 0 for a in lines]


def pieces_of(s, images, worth):
    """What must lie on the sheets. Of every picture of the table: its pieces (their format, size, place in their picture)."""
    unit = 240.0 / s['height']
    far = 400.0 / unit / s['width']                                             # the camera at its farthest (0x4a3f0938)
    frames, layer_of = {q['mover']: q['count'] for q in s['sequences'] or []}, {}
    for number, l in enumerate(s['layers']):
        for k in range(l['first'], l['first'] + l['count']):
            layer_of[k] = number
    uses = {}
    for k, p in enumerate(s['pictures']):
        if p['texture'] < 0:
            continue
        l = s['layers'][layer_of[k]]
        plain = layer_of[k] == 0 and k - l['first'] < s['opaque']
        how = 'frames' if p['mover'] in frames else 'strips' if p['mover'] >= 0 else 'plain' if plain else 'still'
        one = uses.setdefault((p['texture'], p['part'], how), dict(of=[], x=0.0, y=0.0, least=9.0, count=frames.get(p['mover'], 1)))
        one['of'].append(k)
        one['x'], one['y'] = max(one['x'], abs(p['scale_x']) * unit), max(one['y'], abs(p['scale_y']) * unit)
        one['least'] = min(one['least'], abs(p['scale_y']) * unit * (far if l['scales'] else 1.0))
    groups = []
    for (texture, part, how), one in uses.items():
        halves = int(one['x'] <= 0.25), int(one['y'] <= 0.5)                    # 800 columns and 240 rows
        levels = 1 + max(0, round(math.log2(1.0 / one['least']) + 0.2) - min(halves))
        group = []
        for n in range(one['count']):
            box = s['parts'][texture][part + n]
            x, y, w, h = (box[k] for k in ('x', 'y', 'width', 'height'))
            image = images[texture].crop((x, y, x + w, y + h))
            cells = Cells(image, how != 'plain')
            if how == 'still':
                found = cells.cut(worth)
            elif how == 'strips':                                               # only their rectangles are drawn
                rows = [r for k in one['of'] for m in [s['movers'][s['pictures'][k]['mover']]] for r in s['strips'][m['strip']:m['strip'] + m['strips']] if r['right'] > r['left']]
                b = (min(r['left'] for r in rows) // CELL, min(r['y'] for r in rows) // CELL, -(-max(r['right'] for r in rows) // CELL), -(-max(r['y'] + r['height'] for r in rows) // CELL)) if rows else (0, 0, 1, 1)
                inside = cells.box(*b)
                found = [(b, inside[1] if inside else A8)]
            else:
                whole = cells.box(0, 0, cells.wide, cells.high)
                found = [whole[:2]] if whole else [((0, 0, 1, 1), A8)]
            for b, kind in found:
                b = tuple(min(v * CELL, most) for v, most in zip(b, (w, h, w, h)))
                group.append(dict(key=(texture, x + b[0], y + b[1], b[2] - b[0], b[3] - b[1]), box=b, w=b[2] - b[0], h=b[3] - b[1], kind=kind, beside=beside(image, b), part=box, use=(texture, part, how), frame=n))
        if how == 'frames':                                                     # on one sheet, so in one format
            kinds = {p['kind'] for p in group}
            kind = kinds.pop() if len(kinds) == 1 else LA8 if kinds <= {A8, LA8} else RGBA8
            for p in group:
                p['kind'] = kind
        together = [group] if how == 'frames' else [[p] for p in group]
        groups += [((g[0]['kind'], levels, halves), g) for g in together]
        one['pieces'] = group
    return uses, groups


def laid(s, images, worth, together):
    """The sheets for cuts that save worth bytes each: [dict(kind, levels, halves, width, height, places)]."""
    uses, groups = pieces_of(s, images, worth)
    out, classes, most = [], {}, {}
    if together:                                                                # one level more costs less than one sheet more
        for (kind, levels, halves), _ in groups:
            most[kind, halves] = max(most.get((kind, halves), 0), levels)
    for (kind, levels, halves), g in groups:
        classes.setdefault((kind, most.get((kind, halves), levels), halves), []).append(g)
    for (kind, levels, halves), rows in classes.items():
        seen, unique = {}, []                                                   # the same pixels once
        for g in rows:
            name = tuple(p['key'] for p in g)
            if name not in seen:
                seen[name] = g
                unique.append(g)
        align = 1 << levels - 1 + max(halves)
        spots = {}
        for width, height, places in sheets(unique, align, halves):
            spots.update({id(p): (len(out), x, y) for p, x, y in places})
            pixels = sum((width >> halves[0] + k) * (height >> halves[1] + k) for k in range(levels) if min(width >> halves[0] + k, height >> halves[1] + k) >= 8)
            out.append(dict(kind=kind, levels=levels, halves=halves, width=width, height=height, places=places, size=pixels * BYTES[kind] + 8))
        for g in rows:
            for p, same in zip(g, seen[tuple(p['key'] for p in g)]):
                p['at'] = spots[id(same)]
    return uses, out


def drawn(sheet, images):
    """The levels of a sheet."""
    align = 1 << sheet['levels'] - 1 + max(sheet['halves'])
    canvas = Image.new('RGBA', (sheet['width'], sheet['height']))
    for p, x, y in sheet['places']:
        part = p['part']
        source = images[p['use'][0]]
        around = Image.new('RGBA', (p['w'] + 2 * align, p['h'] + 2 * align))
        inner = source.crop((part['x'], part['y'], part['x'] + part['width'], part['y'] + part['height']))
        a = p['box'][0] - align, p['box'][1] - align, p['box'][2] + align, p['box'][3] + align
        have = max(a[0], 0), max(a[1], 0), min(a[2], part['width']), min(a[3], part['height'])
        body = inner.crop(have)
        # Beyond the picture itself its last pixels go on.
        bw, bh = body.size
        dx, dy = have[0] - a[0], have[1] - a[1]
        rx, ry = around.width - dx - bw, around.height - dy - bh
        if dx: around.paste(body.crop((0, 0, 1, bh)).resize((dx, bh)), (0, dy))
        if rx: around.paste(body.crop((bw - 1, 0, bw, bh)).resize((rx, bh)), (dx + bw, dy))
        around.paste(body, (dx, dy))
        if dy: around.paste(around.crop((0, dy, around.width, dy + 1)).resize((around.width, dy)), (0, 0))
        if ry: around.paste(around.crop((0, dy + bh - 1, around.width, dy + bh)).resize((around.width, ry)), (0, dy + bh))
        canvas.paste(around, (x - align, y - align))
    levels = [canvas]
    hx, hy = sheet['halves']
    if hx or hy:
        levels = [canvas.convert('RGBa').resize((canvas.width >> hx, canvas.height >> hy), Image.BOX).convert('RGBA')]
    while len(levels) < sheet['levels'] and min(levels[-1].size) >= 16:
        levels.append(smaller(levels[-1]))
    return levels


def lose(result, images, limit):
    """Marks the sheets that must lose something: the least error on the screen for the bytes that are missing. Returns that error."""
    for r in result:
        if 'images' not in r:
            r['images'] = drawn(r, images)
    need = sum(r['size'] for r in result) - limit
    if need <= 0:
        return 0.0
    best = {0: (0.0, ())}
    for i, r in enumerate(result):
        if r['kind'] not in (RGB8, RGBA8):
            continue
        alpha = r['kind'] == RGBA8
        if 'small' not in r:
            r['small'] = [etc(k, alpha) for k in r['images']]
            r['quality'] = decibels(r['images'][0], back(r['small'][0], r['images'][0].size, alpha))
        error = (10.0 ** (-r['quality'] / 10.0) + LOSS) * r['images'][0].width * r['images'][0].height
        saved = (r['size'] - sum(map(len, r['small'])) - 8) // 1024
        for have, (sum_, chosen) in sorted(best.items(), reverse=True):
            to = min(have + saved, -(-need // 1024))
            if to not in best or best[to][0] > sum_ + error:
                best[to] = sum_ + error, chosen + (i,)
    error, chosen = best.get(-(-need // 1024), (math.inf, tuple(i for i, r in enumerate(result) if 'small' in r)))
    for i, r in enumerate(result):
        r['lossy'] = i in chosen
    return error


def location(romfs, name):
    romfs = Path(romfs)
    file = romfs / f'location/{name}.sf2'
    t = Table(raw(romfs, file), 'SceneSpec')
    s = table_of(t)
    images, unit, before = [], 240.0 / s['height'], 0
    for i, one in enumerate(s['textures']):
        data = raw(romfs, romfs / one['file'].removeprefix('romfs:/'))
        if data[:4] == b'SF2T':
            return dict(name=name, state='done before')
        if len(data) != one['bytes'] or zlib.crc32(data) != one['crc'] or len(data) != one['width'] * one['height'] * 4:
            raise ValueError(f'{one["file"]}: not the picture of {file.name}')
        images.append(picture(data, one['width'], one['height']))
        before += len(data) * 4 // 3
    limit, cuts = TIGHT.get(name, BUDGET), (1 << 30, 32768, 16384, 8192, 4096)
    for worth in cuts:                                          # more pieces are more work for the CPU: only as many as needed
        uses, result = min((laid(s, images, worth, k) for k in (False, True)), key=lambda r: sum(k['size'] for k in r[1]))
        if sum(r['size'] for r in result) <= limit:
            break
    ways = [(worth, uses, result)]
    if name in FINER and sum(r['size'] for r in result) > limit:
        ways = [(w, *laid(s, images, w, k)) for w in cuts for k in (False, True)]
    worth, uses, result = min(ways, key=lambda way: lose(way[2], images, limit)) if len(ways) > 1 else ways[0]
    lose(result, images, limit)
    for r in (r for r in result if r.get('lossy')):
        r['kind'], r['size'] = ETC1A4 if r['kind'] == RGBA8 else ETC1, sum(map(len, r['small'])) + 8
    # The tables.
    parts, where = [[] for _ in result], {}
    for use, one in uses.items():
        rows = []
        for p in one['pieces']:
            i, x, y = p['at']
            b, old = p['box'], p['part']
            if use[2] == 'strips':                                              # its strips count from the corner of the whole one: 65536 + a - b in 16 bits
                new = dict(old, x=(x - b[0]) & 65535, y=(y - b[1]) & 65535)
            elif use[2] == 'frames':
                new = dict(old, x=x, y=y, width=p['w'], height=p['h'], left=old['left'] + b[0], top=old['top'] + b[1])
            else:
                new = dict(x=x, y=y, width=p['w'], height=p['h'], left=0, top=0, source_width=p['w'], source_height=p['h'])
            rows.append((i, len(parts[i]), b))
            parts[i].append(new)
        if use[2] == 'frames' and len({i for i, _, _ in rows}) != 1:
            raise RuntimeError('a sprite animation on two sheets')
        where[use] = rows
    frames, pictures, layers, opaque = {q['mover'] for q in s['sequences'] or []}, [], [], 0
    for number, l in enumerate(s['layers']):
        first = len(pictures)
        for k in range(l['first'], l['first'] + l['count']):
            p = s['pictures'][k]
            plain = number == 0 and k - l['first'] < s['opaque']
            if p['texture'] < 0:
                pictures.append(p)
            else:
                how = 'frames' if p['mover'] in frames else 'strips' if p['mover'] >= 0 else 'plain' if plain else 'still'
                old, rows = s['parts'][p['texture']][p['part']], where[p['texture'], p['part'], how]
                if how == 'still':
                    for i, part, b in rows:
                        pictures.append(dict(p, texture=i, part=part, x=p['x'] + ((b[0] + b[2]) / 2 - old['width'] / 2) * p['scale_x'], y=p['y'] - ((b[1] + b[3]) / 2 - old['height'] / 2) * p['scale_y']))
                else:
                    pictures.append(dict(p, texture=rows[0][0], part=rows[0][1]))
            opaque += (len(pictures) - first - opaque) if plain else 0
        layers.append(dict(l, first=first, count=len(pictures) - first))
    textures = []
    for i, r in enumerate(result):
        hx, hy = r['halves']
        body = b''.join(r['small'] if r['kind'] in (ETC1, ETC1A4) else [tiles(k, r['kind']) for k in r['images']])
        data = b'SF2T' + bytes((r['kind'], min(hx, hy), len(r['images']), (hy - min(hx, hy)) | (hx - min(hx, hy)) << 4)) + body
        path = f'location/{name}_{i}.rgba8'
        (romfs / path).write_bytes(data)
        textures.append(dict(file='romfs:/' + path, width=r['width'], height=r['height'], bytes=len(data), crc=zlib.crc32(data)))
        if len(data) != r['size']:
            raise RuntimeError(f'{path}: {len(data)} bytes, {r["size"]} counted')
    for i in range(len(result), len(s['textures'])):
        (romfs / f'location/{name}_{i}.rgba8').unlink()
    new = dict(s, textures=textures, texture_count=len(textures), parts=parts, layers=layers, pictures=pictures, picture_count=len(pictures), opaque=opaque)
    magic, kind, version, _, _ = struct.unpack_from('<4s4s3I', t.head)
    D.write(file, kind.decode(), version, T.picture('SceneSpec', new))
    return dict(name=name, before=before, after=sum(r['size'] for r in result), drawn=[len(s['pictures']), len(pictures)], cut=worth if worth < 1 << 30 else 0,
                pictures=[(FORMATS[r['kind']], r['images'][0].size, len(r['images']), round(r['quality'], 1) if r['kind'] in (ETC1, ETC1A4) else 0) for r in result])


def prepare(destination, names=()):
    romfs = Path(destination) / 'romfs'
    assert T.layout('HudTextureSpec')[0] == 16
    names = list(names) or sorted(p.stem for p in (romfs / 'location').glob('*.sf2'))
    for path in sorted((romfs / 'location').iterdir()):         # links first: what they name changes below
        if path.read_bytes()[:4] == b'SF2L':
            path.write_bytes(raw(romfs, path))
    library()
    library(TILES)
    jobs = max(1, int(os.environ.get('SF2_JOBS') or 8))
    with ProcessPoolExecutor(min(jobs, max(1, len(names)))) as pool:
        return list(pool.map(location, [str(romfs)] * len(names), names))


if __name__ == '__main__':
    for row in prepare(sys.argv[1], sys.argv[2:]):
        print(json.dumps(row))
