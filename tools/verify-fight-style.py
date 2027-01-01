#!/usr/bin/env python3
"""Style bars vs original ARM, host and ARM11.

The original HUD takes whole hits 4a405e40, whole frames 4a3fe5e4 and round starts 4a403bcc.
After each of them the style, the best style, the value of every bar and the two visible
columns match bit for bit; the places match the original nodes.
"""
import ctypes as C
import hashlib
import random
import struct
import xml.etree.ElementTree as ElementTree

from sf2_recovery import INPUT
from sf2_fight_hud_oracle import POSITION, SCALE, SIZE, bits, f32, styles
from sf2_fight_style_oracle import LEVELS, OriginalFightStyle
from sf2_hud_check import Check

MOVES = INPUT / 'unpacked/files/assets/animations/moves.xml'
STYLE, RULES, COLUMN, PLACE, RECT, SLOPE = 548, struct.Struct('<9f'), struct.Struct('<2f'), struct.Struct('<5f'), 0x138, 0xbf13cd3b
SLOPE_VALUE = f32(SLOPE)


def main():
    check = Check('fight-style', __doc__)
    lib, arm, o = check.lib, check.arm, OriginalFightStyle()
    P, U, F = C.c_void_p, C.c_uint32, C.c_float
    for name, *types in (('init', P), ('round', P), ('hit', P, C.c_char_p, U, F), ('update', P, C.c_char_p, U), ('column', P, U, P), ('place', U, P)):
        getattr(lib, 'sf2_fight_style_' + name).argtypes = types
    weights = sorted({float(m.get('StyleFactor')) for m in ElementTree.parse(MOVES).getroot().iter('Move') if m.get('StyleFactor')} | {1.0})
    names = [None] + [s['TextImage'] for s in styles()][1:]
    at, rules_at, out_at = arm.BASE, arm.BASE + 0x800, arm.BASE + 0x900
    host, column, place = C.create_string_buffer(STYLE), C.create_string_buffer(8), C.create_string_buffer(PLACE.size)
    rng, digest = random.Random(1000109), hashlib.sha256()
    counted = dict(sequences=0, hits=0, blocked=0, repeated=0, frames=0, rounds=0, columns=0, names=0, level_ups=0, undefined=0, untouched=0)
    reached = set()
    for sequence in range(8):
        side, factor = sequence & 1, (1, 1, 1, 1, 2, 4, 1, 1)[sequence]
        o.begin(factor)
        o.fight()
        rules = RULES.pack(*o.rules, *o.multipliers)
        arm.write(rules_at, rules)
        lib.sf2_fight_style_init(host)
        arm.fill(at, STYLE)
        arm.call('sf2_fight_style_init', at)
        panel = o.panels[side]
        bar = o.read32(panel + 0x154)
        seen, before = set(), counted['hits'] - counted['blocked']

        def compare(what):
            check.same(host.raw, arm.read(at, STYLE), 'style')
            values, (level, best) = [bits(v) for v in struct.unpack_from('<6f', host.raw)], struct.unpack_from('<2i', host.raw, 24)
            got = o.state(side)
            if got[:4] != (level, best, best, values):
                raise RuntimeError(f'style differs from the original after {what}: {got[:3]} {[f32(v) for v in got[3]]} {level} {best} {[f32(v) for v in values]}')
            for below in (0, 1) if level else (0,):
                lib.sf2_fight_style_column(host, below, column)
                arm.fill(out_at, 8)
                arm.call('sf2_fight_style_column', at, below, out_at)
                check.same(column.raw, arm.read(out_at, 8), 'column')
                right, width = struct.unpack('<2I', column.raw)
                if any(f32(v) != f32(v) for v in got[4][level - below]):
                    # Until the first change of the bar the original divides 0 by 0 and draws nothing.
                    if width or counted['hits'] - counted['blocked'] > before:
                        raise RuntimeError(f'a column of the original is not a number after {what}')
                    counted['undefined'] += 1
                elif got[4][level - below] != (right, width):
                    raise RuntimeError(f'column {below} differs from the original after {what}: {[f32(v) for v in got[4][level - below]]} {COLUMN.unpack(column.raw)}')
                else:
                    # the sheared column, as 0x4a02855c builds it
                    node = [c for k, c in enumerate(o.children(bar)) if k != 1][level - below]
                    a, b, c, d, tx, ty = o.transform(node)
                    r, w = COLUMN.unpack(column.raw)
                    if w and (b != 0 or d != 1.0 or bits(a) != width or abs(c - SLOPE_VALUE) > 1e-6 or abs(tx - (r - w - SLOPE_VALUE * 11.0)) > 1 / 4096 or ty != -11.0):
                        raise RuntimeError(f'transform of a column differs from the original: {(a, b, c, d, tx, ty)} {r} {w}')
                counted['columns'] += 1
            # every other column must be empty: it is not drawn
            for k, (place_of, scale) in enumerate(got[4]):
                if k in (level, level - 1):
                    continue
                if (f32(place_of), f32(scale)) == (79.0, 1.0):       # never set yet: one unit wide at the end of the bar
                    counted['untouched'] += 1
                elif abs(f32(scale)) > 0.0:
                    raise RuntimeError(f'another column is visible in the original: {k} {f32(scale)}')
            label = o.read32(panel + 0x16c)
            if bool(label) != bool(level):
                raise RuntimeError('name of the style differs from the original')
            counted['level_ups'] += level not in reached
            reached.add(level)
            digest.update(host.raw[:36] + column.raw)
            return level, label

        lib.sf2_fight_style_place(side, place)
        arm.fill(out_at, PLACE.size)
        arm.call('sf2_fight_style_place', side, out_at)
        check.same(place.raw, arm.read(out_at, PLACE.size), 'place')
        x, y, scale_x, name_x, name_y = PLACE.unpack(place.raw)
        empty = o.children(bar)[1]
        if (o.place(empty, o.hud) != (x, y, scale_x, 1.0) or [f32(w) for w in o.words(empty + SIZE, 2)] != [179.0, 13.0] or
                [f32(w) for w in o.words(bar + 0x160, 2)] != [158.0, -18.0] or o.read32(bar + 0x16c) != SLOPE):
            raise RuntimeError(f'place of the style bar differs from the original: {o.place(empty, o.hud)} {(x, y, scale_x)}')
        digest.update(place.raw)
        compare('the start')
        for step in range(260):
            kind = rng.random()
            if kind < 0.25:
                number, blocked = rng.randrange(3 if sequence % 3 == 0 else 12), int(rng.random() < 0.2)
                weight = weights[number % len(weights)]
                o.hit(side, number, weight, blocked)
                if not blocked:
                    results = lib.sf2_fight_style_hit(host, rules, number, weight), arm.call('sf2_fight_style_hit', at, rules_at, number, weight)
                    if any(results):
                        raise RuntimeError('a hit was refused')
                    counted['repeated'] += number in seen
                    seen.add(number)
                counted['hits'] += 1
                counted['blocked'] += blocked
                level, label = compare(f'hit {number}')
                if label:
                    lib.sf2_fight_style_place(side, place)
                    frame = [f32(w) for w in o.words(label + RECT, 4)]
                    if o.words(label + POSITION, 2) != [bits(name_x), bits(name_y)] or f32(o.read32(label + 0x40)) != float(side):
                        raise RuntimeError('place of the name differs from the original')
                    check.names = getattr(check, 'names', {})
                    if check.names.setdefault(names[level], frame) != frame:
                        raise RuntimeError('picture of the name differs')
                    counted['names'] += 1
            elif kind < 0.005 + 0.25 and step > 20:
                o.round()
                lib.sf2_fight_style_round(host)
                arm.call('sf2_fight_style_round', at)
                seen.clear()
                counted['rounds'] += 1
                compare('a new round')
            else:
                o.frame()
                lib.sf2_fight_style_update(host, rules, factor)
                arm.call('sf2_fight_style_update', at, rules_at, factor)
                counted['frames'] += 1
                compare('a frame')
        o.round()
        lib.sf2_fight_style_round(host)
        arm.call('sf2_fight_style_round', at)
        counted['rounds'] += 1
        compare('a new round')
        check.settle()
        counted['sequences'] += 1
    if reached != set(range(LEVELS)):
        raise RuntimeError(f'styles not reached: {reached}')
    check.report(digest, ['0x4a405e40', '0x4a4025ec', '0x4a4023f4', '0x4a401fe8', '0x4a401c64', '0x4a402ad4', '0x4a3f9bac', '0x4a3fe5e4', '0x4a403ca4',
                          '0x4a403bcc', '0x4a4012f4', '0x4a3fe73c'],
                 {'Sf2FightStyle': STYLE, 'Sf2FightStyleRules': RULES.size, 'Sf2FightStyleColumn': 8, 'Sf2FightStylePlace': PLACE.size},
                 ['Until a style is reached for the first time the original keeps its column one unit wide (0.3 pixels here) at the end of the bar; the port does not draw it',
                  'Penalty 2 of the game: its powers are exact; another Penalty would need pow of the original library',
                  'At most 128 different Moves a round; a Move is known by a number of the caller',
                  'Move objects are fixtures with StyleFactor only; StyleLevels are the rows of internalSettings.xml',
                  'Pixels are drawn by citro2d, not by the original renderer'],
                 **counted, name_frames=check.names)


if __name__ == '__main__':
    main()
