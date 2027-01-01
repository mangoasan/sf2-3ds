#!/usr/bin/env python3
"""Names of the fighters above the health bars vs original ARM, host and ARM11.

For the names of the fight and a quarter of the other English names of the game the original 0x4a406ad4 builds the HUD with its
labels 0x4a401b00 (size 67, at most 250 units, shadow under each glyph). Position and
scale of the text node, centre, atlas rectangle, colour and shadow of every glyph match
bit for bit; places on the screen match the original transforms.
"""
import ctypes as C
import hashlib
import importlib.util
import struct
import xml.etree.ElementTree as ElementTree

from sf2_recovery import INPUT, ROOT
from sf2_fight_hud_oracle import ASSETS, POSITION, SCALE, SIZE, OriginalFightHud, bits, f32
from sf2_hud_check import Check

_spec = importlib.util.spec_from_file_location('verify_fight_timer', ROOT / 'tools/verify-fight-timer.py')
timer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(timer)
WORDS = INPUT / 'unpacked/files/assets/localizations/eng.xml'
FONT = struct.Struct('<i3f')


def names():
    rows = {r.get('Title'): r.text for r in ElementTree.parse(WORDS).getroot().iter('Word')}
    return rows, list(dict.fromkeys(v for k, v in rows.items() if k and k.startswith('NAME_') and v))


def main():
    check = Check('fight-names', __doc__, extra=('fight_timer',))
    lib, arm, o = check.lib, check.arm, OriginalFightHud()
    file, scale, height, shift_y, shift_x = o.fonts['sakkal']
    line_height, glyphs = timer.read_font(ASSETS / file)
    if shift_x:
        raise RuntimeError('ShiftX is not ported')
    raw = b''.join(timer.GLYPH.pack(*g, 0) for g in glyphs)
    table, font_row = C.create_string_buffer(raw, len(raw)), FONT.pack(line_height, scale, height, shift_y)
    lib.sf2_font_line.argtypes = [C.c_void_p, C.c_uint32, C.c_int32, C.c_char_p, C.POINTER(timer.Line)]
    lib.sf2_fight_name_place.argtypes = [C.c_char_p, C.c_uint32, C.c_float, C.c_void_p]
    lib.sf2_fight_name_line_height.argtypes = [C.c_char_p]
    font_at, place_at = arm.BASE, arm.BASE + 0x100
    arm.write(font_at, font_row)
    used = lib.sf2_fight_name_line_height(font_row)
    if arm.call('sf2_fight_name_line_height', font_at) != used:
        raise RuntimeError('ARM11 line height differs')
    digest, worst = hashlib.sha256(struct.pack('<i', used)), 0.0
    counted = dict(screens=0, names=0, glyphs=0, squeezed=0, transforms=0)
    _, every = names()
    # The two names of the application, every fourth other one, limits and other characters; each on both sides.
    every = ['SHADOW', 'KENJI'] + [n for n in every if len(n) <= timer.MAX and n not in ('SHADOW', 'KENJI')][::4] + ['WWWWWWWWWWWW', 'MMMMMMMM', 'I', '1', 'A B', '1234', 'TEST 1000']
    for k, first in enumerate(every):
        pair = (first, every[-1 - k])
        o.begin()
        hud = o.screen(99, fighters=[o.fighter(0, name=pair[0]), o.fighter(1, name=pair[1], avatar='man_kungfu')])
        counted['screens'] += 1
        for side, name in enumerate(pair):
            label = o.read32(o.read32(hud + 0x140 + 4 * side) + 0x13c)
            font = o.read32(label + 0x128)
            line, place = timer.Line(), C.create_string_buffer(12)
            if lib.sf2_font_line(table, len(glyphs), used, name.encode('latin1'), C.byref(line)):
                raise RuntimeError(f'{name} refused')
            lib.sf2_fight_name_place(font_row, side, line.width, place)
            arm.fill(place_at, 12)
            arm.call('sf2_fight_name_place', font_at, side, line.width, place_at)
            check.same(place.raw, arm.read(place_at, 12), 'name place')
            x, y, s = struct.unpack('<3f', place.raw)
            if o.words(font + SIZE, 2) != [bits(line.width), bits(line.height)] or o.words(font + SCALE, 2) != [bits(s)] * 2:
                raise RuntimeError(f'size or scale of {name} differs from the original: {s} {f32(o.read32(font + SCALE))}')
            lx, ly = (f32(w) for w in o.words(label + POSITION, 2))
            fx, fy = (f32(w) for w in o.words(font + POSITION, 2))
            if bits(lx + fx) != bits(x) or bits(ly + fy) != bits(y):
                raise RuntimeError(f'place of {name} differs from the original: {lx + fx} {ly + fy} {x} {y}')
            shown = [c for c in o.children(font) if o.visible(c)]
            if len(shown) != 2 * line.count:
                raise RuntimeError('glyphs and shadows differ from the original')
            base = C.addressof(table)
            for i, sprite in enumerate(line.sprites[:line.count]):
                glyph, shadow = shown[2 * i], shown[2 * i + 1]
                row = glyphs[(sprite.glyph - base) // timer.GLYPH.size]
                rect = [bits(float(v)) for v in row[1:5]]
                if o.words(glyph + POSITION, 2) != [bits(sprite.x), bits(sprite.y)] or o.words(glyph + timer.RECT, 4) != rect:
                    raise RuntimeError(f'glyph of {name} differs from the original')
                if o.words(shadow + POSITION, 2) != [bits(sprite.x + 4.0), bits(sprite.y - 3.0)] or o.words(shadow + timer.RECT, 4) != rect:
                    raise RuntimeError(f'shadow of {name} differs from the original')
                if (bytes(o.uc.mem_read(glyph + 0xf4, 5)) != b'\xff\xff\xff\xd9\xa0' or bytes(o.uc.mem_read(shadow + 0xf4, 5)) != b'\x64\xff\0\0\0'
                        or (o.read32(shadow + 0xa0) + 1) & 0xffffffff != o.read32(glyph + 0xa0)):
                    raise RuntimeError('colour, opacity or order differs from the original')
                for node, dx, dy in ((glyph, 0.0, 0.0), (shadow, 4.0, -3.0)):
                    cx, cy, sx, sy = o.place(node, hud)
                    worst = max(worst, abs(cx - x - s * (sprite.x + dx - line.width / 2)), abs(cy - y - s * (sprite.y + dy - line.height / 2)),
                                abs(sx - s), abs(sy - s))
                    counted['transforms'] += 1
            check.settle()
            counted['names'] += 1
            counted['glyphs'] += line.count
            counted['squeezed'] += s < scale * 67.0 / line_height * 0.999
            digest.update(name.encode('latin1') + place.raw + b''.join(struct.pack('<2f', v.x, v.y) for v in line.sprites[:line.count]))
    bound = 1.0 / 4096.0
    if worst > bound:
        raise RuntimeError(f'places differ from the original transforms by {worst}')
    check.report(digest, ['0x4a406ad4', '0x4a40309c', '0x4a401b00', '0x4a6967e0', '0x4a184c30', '0x4a1843fc', '0x4a184700', '0x4a1842a4',
                          '0x4a1841c8', '0x4a183c24', '0x4a17e18c', '0x4a183444', '0x4a18391c', '0x4a1833f4', '0x4a02855c'],
                 {'Sf2FightNameFont': FONT.size, 'Sf2FightNamePlace': 12},
                 ['Names of at most 12 characters on one line, font sakkal without ShiftX or kerning; the localized word is a fixture',
                  'The record of the font is the row of localization.xml in the order its loader 0x4a21dcd4 writes',
                  'Pixels are drawn by citro2d, not by the original renderer'],
                 **counted, place_bound=bound, place_max_difference=worst, line_height=line_height, used_line_height=used)


if __name__ == '__main__':
    main()
