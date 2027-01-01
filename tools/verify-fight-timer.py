#!/usr/bin/env python3
"""Text of the round timer vs original ARM, host and ARM11.

The whole HUD is built by the original 0x4a406ad4; then every frame of a round runs the
original 0x4a406854 from entry to return (counter, number formatting through the C++
library, 0x4a1845fc, glyph layout 0x4a17e18c). Centre of every visible glyph in its text
node, its atlas rectangle, the content size and the place of the label match bit for bit;
the places on the screen match the original node transforms within a reported bound.
"""
import ctypes as C
import hashlib
import struct

from sf2_recovery import ROOT, sha256
from sf2_fight_hud_oracle import (ASSETS, GET_INT, LAST_FLOAT, POSITION, SCALE, SCRATCH, SET_INT, SIZE, OriginalFightHud, bits, f32)
from sf2_hud_check import Check

FONT = ASSETS / 'fonts/sakkalShadowNumbers.fnt'
GLYPH, LINE, MAX = struct.Struct('<i8h'), 12 + 12 * 12, 12
RECT, COLOUR = 0x138, 0xf6          # atlas rectangle, displayed colour of a sprite


def read_font(path=FONT):
    """(line height, [(id, x, y, width, height, xoffset, yoffset, xadvance)]) of a .fnt."""
    glyphs, line = [], 0
    for row in path.read_text().splitlines():
        words = row.split()
        if not words:
            continue
        pairs = dict(w.split('=', 1) for w in words[1:] if '=' in w)
        if words[0] == 'common':
            line = int(pairs['lineHeight'])
        elif words[0] == 'char':
            glyphs.append(tuple(int(pairs[k]) for k in ('id', 'x', 'y', 'width', 'height', 'xoffset', 'yoffset', 'xadvance')))
        elif words[0] == 'kerning':
            raise RuntimeError(f'{path.name} has kerning pairs')
    return line, glyphs


class Sprite(C.Structure):
    _fields_ = [('x', C.c_float), ('y', C.c_float), ('glyph', C.c_void_p)]


class Line(C.Structure):
    _fields_ = [('width', C.c_float), ('height', C.c_float), ('count', C.c_uint32), ('sprites', Sprite * MAX)]


def main():
    check = Check('fight-timer', __doc__)
    line_height, glyphs = read_font()
    raw = b''.join(GLYPH.pack(*g, 0) for g in glyphs)
    table = C.create_string_buffer(raw, len(raw))
    lib, arm = check.lib, check.arm
    lib.sf2_font_line.argtypes = [C.c_void_p, C.c_uint32, C.c_int32, C.c_char_p, C.POINTER(Line)]
    lib.sf2_fight_timer_text.argtypes = [C.c_int32, C.c_char_p]
    font_at, text_at, out_at = arm.BASE, arm.BASE + 0x800, arm.BASE + 0x1000
    arm.write(font_at, raw)

    def portable(text):
        """[width, height, [(x, y, glyph index)]] as words, host and ARM11 equal."""
        out = Line()
        code = lib.sf2_font_line(table, len(glyphs), line_height, text, C.byref(out))
        arm.write(text_at, text + b'\0')
        arm.fill(out_at, LINE)
        if arm.call('sf2_font_line', font_at, len(glyphs), line_height, text_at, out_at) != code:
            raise RuntimeError('ARM11 return differs')
        got = arm.read(out_at, LINE)
        if code:
            return None
        base = C.addressof(table)
        host = [bits(out.width), bits(out.height), [(bits(s.x), bits(s.y), (s.glyph - base) // GLYPH.size) for s in out.sprites[:out.count]]]
        words = struct.unpack(f'<{LINE // 4}I', got)
        target = [words[0], words[1], [(words[3 + 3 * i], words[4 + 3 * i], (words[5 + 3 * i] - font_at) // GLYPH.size) for i in range(words[2])]]
        check.same(host, target, f'line of {text}')
        return host

    def number(seconds):
        host = C.create_string_buffer(12)
        n = lib.sf2_fight_timer_text(seconds, host)
        arm.fill(text_at, 12)
        if arm.call('sf2_fight_timer_text', seconds & 0xffffffff, text_at) != n or n != len(host.value) or \
                arm.read(text_at, 12)[:n + 1] != host.value + b'\0':
            raise RuntimeError('ARM11 number differs')
        return host.value

    place = C.create_string_buffer(16)
    lib.sf2_fight_timer_place(line_height, place)
    arm.fill(out_at, 16)
    arm.call('sf2_fight_timer_place', line_height, out_at)
    if arm.read(out_at, 16) != place.raw:
        raise RuntimeError('ARM11 place differs')
    px, py, scale = struct.unpack('<3f', place.raw[:12])

    o = OriginalFightHud()
    digest, worst = hashlib.sha256(place.raw), 0.0
    counted = dict(rounds=0, frames=0, texts=0, glyphs=0, transforms=0)
    labels = {}

    def compare(label, text, hud, places):
        nonlocal worst
        font = o.read32(label + 0x128)
        expect = portable(text)
        shown = [c for c in o.children(font) if o.visible(c)]
        rows = []
        for c in shown:
            rect = [int(f32(w)) for w in o.words(c + RECT, 4)]
            rows.append((*o.words(c + POSITION, 2), rect))
            if o.words(c + SCALE, 2) != [bits(1.0)] * 2 or bytes(o.uc.mem_read(c + COLOUR, 3)) != place.raw[12:15]:
                raise RuntimeError('glyph scale or colour differs')
        got = [*o.words(font + SIZE, 2), rows]
        want = [expect[0], expect[1], [(x, y, list(glyphs[g][1:5])) for x, y, g in expect[2]]]
        if got != want:
            raise RuntimeError(f'glyph layout of {text} differs from the original: {got} {want}')
        check.settle()
        if o.words(font + SCALE, 2) != [bits(scale)] * 2 or o.words(label + POSITION, 2) != [bits(px), bits(py)]:
            raise RuntimeError('label place differs')
        if places:
            for c, (x, y, g) in zip(shown, expect[2]):
                cx, cy, sx, sy = o.place(c, hud)
                mine = (px + scale * (f32(x) - f32(expect[0]) / 2), py + scale * (f32(y) - f32(expect[1]) / 2))
                worst = max(worst, abs(cx - mine[0]), abs(cy - mine[1]), abs(sx - scale), abs(sy - scale))
                counted['transforms'] += 1
        digest.update(text + struct.pack('<2I', *expect[:2]) + b''.join(struct.pack('<3I', *r) for r in expect[2]))
        counted['texts'] += 1
        counted['glyphs'] += len(shown)

    # Whole rounds: 99 seconds (the application), then limits of other battles.
    for seconds, frames in ((99, 99 * 60 + 130), (120, 1300), (1000, 120)):
        o.begin()
        hud = o.screen(seconds)
        label, last = o.read32(hud + 0x138), None
        home, left = o.heap, seconds * 60                       # 4a406ad4 has run one 4a406854
        for frame in range(frames + 1):
            if frame:
                o.run(0x4a406854, hud)
                left -= 1
                counted['frames'] += 1
            value = C.c_int32(o.run(GET_INT, hud + 0x130)).value
            if value != int(left / 60):
                raise RuntimeError(f'seconds differ: {value}, {left} frames left, frame {frame}')
            text = number(value)
            if o.text(o.read32(o.read32(label + 0x128) + 0x120)).encode() != text:
                raise RuntimeError('the number on the label differs')
            if text != last or frame % 60 == 30:
                compare(label, text, hud, text != last)
            last = text
            if frame % 400 == 399:                              # the arena never frees: rebuild at this time
                counter = o.words(hud + 0x128, 4)
                o.begin()
                hud = o.screen(seconds)
                o.put(hud + 0x128, *counter)
                o.run(SET_INT, hud + 0x128, left + 1)
                o.run(0x4a406854, hud)
                label = o.read32(hud + 0x138)
        counted['rounds'] += 1

    # Every number the label can hold, and texts with the other characters of the font.
    o.begin()
    hud = o.screen(99)
    label = o.read32(hud + 0x138)
    texts = [str(n).encode() for n in (*range(0, 200), 999, 1000, 1111, 9999, 12345, 1111111)]
    texts += [b' ', b'1:30', b'0:01', b'-5', b'1,5', b'1 1', b'x1', b'1x', b'a7b', b'11:11:11', b'1 ', b' 1', b'1234:5678', b'12345678 1', b'100000,10000', b'a1234', b'1234a5', b'999999999999']
    for k, text in enumerate(texts):
        if k % 60 == 59:
            o.begin()
            hud = o.screen(99)
            label = o.read32(hud + 0x138)
        o.uc.mem_write(SCRATCH, text + b'\0')
        o.run(0x4a1845fc, label, SCRATCH, LAST_FLOAT, 0xffffffff, 0, LAST_FLOAT)
        compare(label, text, hud, True)
    for text in (b'', b'a|<b', b'<', b'1\n2', b'1234567890123'):
        if portable(text) is not None:
            raise RuntimeError('a text outside the port was accepted')
    for value in (-1, 0, -2147483648):
        if number(value) != b'0':
            raise RuntimeError('a negative time is not 0')
    bound = 1.0 / 4096.0
    if worst > bound:
        raise RuntimeError(f'places differ from the original transforms by {worst}')
    check.report(digest, ['0x4a4060f4', '0x4a406ad4', '0x4a406854', '0x4a4061dc', '0x4a1520d0', '0x4a152864', '0x4a2547c0', '0x4a254224',
                          '0x4a6968f8', '0x4a184c30', '0x4a184820', '0x4a184700', '0x4a1845fc', '0x4a1843fc', '0x4a183c24', '0x4a17db38',
                          '0x4a17e18c', '0x4a17d38c', '0x4a0408cc', '0x4a02855c'],
                 {'Sf2FontGlyph': GLYPH.size, 'Sf2FontSprite': 12, 'Sf2FontLine': LINE, 'Sf2FightTimerPlace': 16},
                 ['One plain line: markup, line breaks and fonts with kerning pairs are refused',
                  'Screen places are within place_bound of the product of the original transforms, not bit-exact',
                  'The HUD scale height / 768 (0x4a1c7150) and its position (0x4a3fe328) are read from the disassembly',
                  'Pixels are drawn by citro2d, not by the original renderer'],
                 **counted, place_bound=bound, place_max_difference=worst, font=FONT.relative_to(ROOT).as_posix(),
                 font_sha256=sha256(FONT.read_bytes()), line_height=line_height)


if __name__ == '__main__':
    main()
