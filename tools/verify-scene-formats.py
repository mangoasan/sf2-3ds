#!/usr/bin/env python3
"""Do the pictures of the locations show what the original ones show? verify-scene-formats.py BEFORE AFTER: two folders with romfs/location, before and after
tools/sf2_scene_formats.py. Every picture of every table is put together again from its pieces and compared: pixel for pixel where nothing was compressed with
a loss (black up to NEAR), in decibels where it was. Also the places of the pieces, the frames of the animations, the strips and the bytes that a sheet takes.
A sheet without half of its lines is compared with the mean of the original lines. What the GPU makes of it is not checked here (tools/check-locations.py)."""
import ctypes
import json
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image, ImageChops

import sf2_scene_formats as S

BEYOND = 0.02                               # of a pixel of the picture: the tables keep 32-bit floats


def sheet(romfs, spec):
    data = S.raw(romfs, romfs / spec['file'].removeprefix('romfs:/'))
    assert len(data) == spec['bytes'] and zlib.crc32(data) == spec['crc'] and data[:4] == b'SF2T'
    kind, both, levels, more = data[4:8]
    halves = both + (more >> 4), both + (more & 15)
    w, h = spec['width'] >> halves[0], spec['height'] >> halves[1]
    bits = {S.ETC1: 4, S.ETC1A4: 8}.get(kind) or 8 * S.BYTES[kind]
    assert len(data) - 8 == sum((w >> k) * (h >> k) * bits // 8 for k in range(levels)) and min(w, h) >> levels - 1 >= 8
    body = data[8:8 + w * h * bits // 8]
    if kind in (S.ETC1, S.ETC1A4):
        image = S.back(body, (w, h), kind == S.ETC1A4)
    else:
        n, out = S.BYTES[kind], bytearray(w * h * 4)
        for y in range(h):
            for x in range(w):
                at = ((y >> 3) * (w >> 3) * 64 + (x >> 3) * 64 + S.MORTON[(y & 7) * 8 + (x & 7)]) * n
                p = body[at:at + n]
                out[(y * w + x) * 4:(y * w + x) * 4 + 4] = bytes((0, 0, 0, p[0]) if n == 1 else (p[1],) * 3 + (p[0],) if n == 2 else (p[2], p[1], p[0], 255) if n == 3 else p[::-1])
        image = Image.frombytes('RGBA', (w, h), bytes(out))
    return kind, halves, image


def differ(a, b):
    return max(v[1] for v in ImageChops.difference(a.convert('RGBa'), b.convert('RGBa')).getextrema())


def location(before, after, name):
    before, after = Path(before) / 'romfs', Path(after) / 'romfs'
    old, new = (S.table_of(S.Table(S.raw(r, r / f'location/{name}.sf2'), 'SceneSpec')) for r in (before, after))
    images = [S.picture(S.raw(before, before / t['file'].removeprefix('romfs:/')), t['width'], t['height']) for t in old['textures']]
    sheets = [sheet(after, t) for t in new['textures']]
    same = set(old) - {'textures', 'texture_count', 'parts', 'layers', 'pictures', 'picture_count', 'opaque', 'emitter_texture'}
    assert all(old[k] == new[k] for k in same if k not in ('points', 'movers', 'strips', 'emitters', 'sequences', 'looks') or old[k] is not None), 'the rest of the table'
    frames = {q['mover']: q['count'] for q in old['sequences'] or []}
    seen, worst, least = {}, 0, 99.0

    def piece(p, n, crop=None):
        """The pixels of a part of a sheet, in the size of the original picture."""
        kind, (hx, hy), image = sheets[p['texture']]
        q = new['parts'][p['texture']][p['part'] + n]
        x, y, w, h = crop or (q['x'], q['y'], q['width'], q['height'])
        assert not (x % (1 << hx) or y % (1 << hy)) and x + w <= image.width << hx and y + h <= image.height << hy
        return kind, (hx, hy), image.crop((x >> hx, y >> hy, x + w + (1 << hx) - 1 >> hx, y + h + (1 << hy) - 1 >> hy)), q

    def compare(kind, halves, mine, want):
        nonlocal worst, least
        if halves != (0, 0):
            size = want.width >> halves[0], want.height >> halves[1]                 # an odd last line is mixed with what lies beside it
            if not min(size):
                return
            mine = mine.crop((0, 0, *size))
            want = want.crop((0, 0, size[0] << halves[0], size[1] << halves[1])).convert('RGBa').resize(size, Image.BOX).convert('RGBA')
        if kind in (S.ETC1, S.ETC1A4):
            least = min(least, S.decibels(want, mine))
        else:
            worst = max(worst, differ(want, mine))

    for number, (a, b) in enumerate(zip(old['layers'], new['layers'])):
        assert {k: v for k, v in a.items() if k not in ('first', 'count')} == {k: v for k, v in b.items() if k not in ('first', 'count')}
        rest = [new['pictures'][k] for k in range(b['first'], b['first'] + b['count'])]
        opaque = 0
        for k in range(a['first'], a['first'] + a['count']):
            p = old['pictures'][k]
            if p['texture'] < 0:
                assert rest.pop(0) == p
                opaque += number == 0 and k - a['first'] < old['opaque']
                continue
            q = old['parts'][p['texture']][p['part']]
            look = lambda r: {f: v for f, v in r.items() if f not in ('texture', 'part', 'x', 'y')}
            if p['mover'] >= 0:
                m = rest.pop(0)
                assert dict(m, texture=0, part=0) == dict(p, texture=0, part=0)
                if p['mover'] in frames:
                    for n in range(frames[p['mover']]):
                        q = old['parts'][p['texture']][p['part'] + n]
                        kind, halves, mine, r = piece(m, n)
                        assert (r['source_width'], r['source_height']) == (q['source_width'], q['source_height'])
                        dx, dy = r['left'] - q['left'], r['top'] - q['top']
                        want = images[p['texture']].crop((q['x'], q['y'], q['x'] + q['width'], q['y'] + q['height']))
                        assert dx >= 0 and dy >= 0 and dx + r['width'] <= q['width'] and dy + r['height'] <= q['height']
                        inside = want.crop((dx, dy, dx + r['width'], dy + r['height']))
                        compare(kind, halves, mine, inside)
                        want.paste((0, 0, 0, 0), (dx, dy, dx + r['width'], dy + r['height']))
                        assert not want.getchannel('A').getbbox(), 'a part of a frame is missing'
                else:
                    r = new['parts'][m['texture']][m['part']]
                    assert (r['width'], r['height']) == (q['width'], q['height'])
                    v = old['movers'][p['mover']]
                    for s in old['strips'][v['strip']:v['strip'] + v['strips']]:
                        if s['right'] > s['left']:
                            w, h = s['right'] - s['left'], s['height']
                            hx, hy = sheets[m['texture']][1]                        # whole pixels of a sheet with half of the lines
                            l, t = s['left'] & -(1 << hx), s['y'] & -(1 << hy)
                            kind, halves, mine, _ = piece(m, 0, ((r['x'] + l) & 65535, (r['y'] + t) & 65535, w, h))
                            compare(kind, halves, mine, images[p['texture']].crop((q['x'] + l, q['y'] + t, q['x'] + l + w, q['y'] + t + h)))
                continue
            want = images[p['texture']].crop((q['x'], q['y'], q['x'] + q['width'], q['y'] + q['height']))
            plain = number == 0 and k - a['first'] < old['opaque']
            covered, taken = want.copy(), []
            while rest and look(rest[0]) == look(p) and rest[0]['texture'] >= 0:
                m = rest[0]
                kind, halves, mine, r = piece(m, 0)
                left = (m['x'] - p['x']) / p['scale_x'] + q['width'] / 2 - r['width'] / 2
                top = (p['y'] - m['y']) / p['scale_y'] + q['height'] / 2 - r['height'] / 2
                x, y = round(left), round(top)
                if x < 0 or y < 0 or x + r['width'] > q['width'] or y + r['height'] > q['height'] or abs(left - x) > BEYOND or abs(top - y) > BEYOND:
                    break                                                           # of the next picture
                box = (x, y, x + r['width'], y + r['height'])
                if any(box[0] < o[2] and o[0] < box[2] and box[1] < o[3] and o[1] < box[3] for o in taken):
                    break                                                           # that lies there already: the same picture once more
                taken.append(box)
                rest.pop(0)
                opaque += plain
                compare(kind, halves, mine, want.crop(box))
                covered.paste((0, 0, 0, 0), box)
            assert not covered.getchannel('A').getbbox(), f'a part of picture {k} is missing'
        assert not rest, 'pictures that were not there'
        if number == 0:
            assert opaque == new['opaque'], 'pictures without blending'
    assert worst <= S.NEAR, f'pixels differ by {worst}'
    return dict(name=name, differs=worst, least=None if least == 99.0 else round(least, 1), bytes=sum(t['bytes'] for t in new['textures']), before=len(old['pictures']), drawn=len(new['pictures']),
                lossy=sum(k in (S.ETC1, S.ETC1A4) for k, _, _ in sheets), sheets=len(sheets))


def one(before, after, name):
    try:
        return location(before, after, name)
    except AssertionError as e:
        return dict(name=name, failed=str(e) or 'a wrong place or size', lossy=1)


if __name__ == '__main__':
    names = sorted(p.stem for p in (Path(sys.argv[1]) / 'romfs/location').glob('*.sf2'))
    S.library()
    with ProcessPoolExecutor(8) as pool:
        rows = list(pool.map(one, [sys.argv[1]] * len(names), [sys.argv[2]] * len(names), names))
    for r in rows:
        print(json.dumps(r))
    bad = [r['name'] for r in rows if 'failed' in r]
    if bad:
        raise SystemExit('FAIL ' + ' '.join(bad))
    print(f'PASS: {len(rows)} locations, {sum(not r["lossy"] for r in rows)} without any loss')
