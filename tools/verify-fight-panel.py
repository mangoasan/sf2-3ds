#!/usr/bin/env python3
"""Places of the health bars and portraits in the HUD vs original ARM, host and ARM11.

The original 0x4a406ad4 builds the whole HUD with its panels 0x4a40309c (bars
0x4a4011a8, portraits 0x4a400e04, the real bar constructor 0x4a3fd8bc). Fields of the
bar node and of the portrait match bit for bit; the centres of the pictures match the
original node transforms, as do the corners of sf2_fight_bar_corners put there.
"""
import ctypes as C
import hashlib
import random
import struct

from sf2_fight_hud_oracle import POSITION, SCALE, SIZE, OriginalFightHud, f32
from sf2_hud_check import Check

PLACE = 16
BARS = ('HealthBar_Empty.png', 'HealthBar_Hit.png', 'HealthBar_Full.png')


def main():
    check = Check('fight-panel', __doc__)
    lib, arm, o = check.lib, check.arm, OriginalFightHud()
    lib.sf2_fight_panel_bar.argtypes = [C.c_uint32, C.c_float, C.c_float, C.c_void_p, C.c_void_p]
    lib.sf2_fight_panel_portrait.argtypes = [C.c_uint32, C.c_void_p]
    node, picture = C.create_string_buffer(PLACE), C.create_string_buffer(PLACE)
    at = (arm.BASE, arm.BASE + 0x100)
    counted = dict(screens=0, host_arm_places=0, transforms=0)
    digest, worst = hashlib.sha256(), 0.0

    def bar(side, width, height):
        lib.sf2_fight_panel_bar(side, width, height, node, picture)
        for a in at:
            arm.fill(a, PLACE)
        arm.call('sf2_fight_panel_bar', side, width, height, *at)
        check.same([node.raw, picture.raw], [arm.read(a, PLACE) for a in at], 'bar place')
        counted['host_arm_places'] += 1
        return node.raw, picture.raw

    def portrait(side):
        lib.sf2_fight_panel_portrait(side, picture)
        arm.fill(at[0], PLACE)
        arm.call('sf2_fight_panel_portrait', side, at[0])
        check.same(picture.raw, arm.read(at[0], PLACE), 'portrait place')
        counted['host_arm_places'] += 1
        return picture.raw

    def near(node_at, hud, raw):
        nonlocal worst
        worst = max([worst] + [abs(a - b) for a, b in zip(o.place(node_at, hud), struct.unpack('<4f', raw))])
        counted['transforms'] += 1

    for seconds, rounds, marks in ((99, 2, 1), (60, 3, 1), (99, 1, 0)):
        o.begin()
        hud = o.screen(seconds, rounds, marks=marks)
        counted['screens'] += 1
        for side in (0, 1):
            panel = o.read32(hud + 0x140 + 4 * side)
            bar_node = o.read32(panel + 0x144)
            children = o.children(bar_node)
            if len(children) != 3 or o.children(panel)[3] != bar_node:
                raise RuntimeError('unexpected children of the panel')
            width, height = (f32(w) for w in o.words(children[0] + SIZE, 2))
            raw_node, raw_picture = bar(side, width, height)
            if o.words(bar_node + POSITION, 2) + o.words(bar_node + SCALE, 2) != list(struct.unpack('<4I', raw_node)):
                raise RuntimeError('bar node differs from the original')
            near(children[0], hud, raw_picture)
            # The origin of the bar space (sf2_fight_bar_corners) is the centre of the empty picture.
            if o.words(children[0] + POSITION, 2) != [0, 0]:
                raise RuntimeError('the empty bar is not at the origin of the bar')
            face = o.read32(panel + 0x138)
            raw = portrait(side)
            if o.words(face + POSITION, 2) + o.words(face + SCALE, 2) != list(struct.unpack('<4I', raw)):
                raise RuntimeError('portrait differs from the original')
            near(face, hud, raw)
            check.settle()
            digest.update(struct.pack('<2f', width, height) + raw_node + raw_picture + raw)
    rng = random.Random(1000109)
    for _ in range(4000):
        digest.update(b''.join(bar(rng.randrange(2), rng.uniform(1.0, 900.0), rng.uniform(1.0, 200.0))))
    bound = 1.0 / 4096.0
    if worst > bound:
        raise RuntimeError(f'places differ from the original transforms by {worst}')
    check.report(digest, ['0x4a4060f4', '0x4a406ad4', '0x4a40309c', '0x4a4011a8', '0x4a3fd8bc', '0x4a157468', '0x4a157740', '0x4a15580c',
                          '0x4a400e04', '0x4a6ae1d4', '0x4a02855c'], {'Sf2FightPlace': PLACE},
                 ['Only the bar and the portrait; names, the style bar, "x2" counters, combo texts and indicators are built by the '
                  'original here but not ported', 'The pack in use is the 768 one (0x4a18d3b0 returns 0)',
                  'The HUD scale height / 768 (0x4a1c7150) and its position (0x4a3fe328) are read from the disassembly'],
                 **counted, place_bound=bound, place_max_difference=worst)


if __name__ == '__main__':
    main()
