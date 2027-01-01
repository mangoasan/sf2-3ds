#!/usr/bin/env python3
"""Marks of the won rounds vs original ARM, host and ARM11.

The original 0x4a406ad4 builds the whole HUD for 0..8 rounds to win (marks of
0x4a40193c); then every sequence of won rounds runs the original 0x4a3fe654 ->
0x4a401e64 from entry to return. Position, scale and picture of every mark match bit
for bit, the centres on the screen match the original node transforms.
"""
import ctypes as C
import hashlib
import random
import struct

from PIL import Image

from sf2_recovery import ROOT, sha256
from sf2_fight_hud_oracle import ASSETS, OBJECTS, POSITION, SCALE, SCRATCH, OriginalFightHud, bits, f32
from sf2_hud_check import Check

SIZE, MAX = 132, 8
PICTURES = ('textures/misc/Round_Undone.png', 'textures/misc/Round_Done.png')


def main():
    check = Check('fight-marks', __doc__)
    lib, arm, o = check.lib, check.arm, OriginalFightHud()
    lib.sf2_fight_marks_init.argtypes = [C.c_void_p, C.c_uint32, C.c_int32, C.c_float]
    lib.sf2_fight_marks_update.argtypes = [C.c_void_p, C.c_int32]
    sizes = [Image.open(ASSETS / p).size for p in PICTURES]
    if sizes[0] != sizes[1]:
        raise RuntimeError('the two pictures differ in size')
    width = float(sizes[1][0])
    host = C.create_string_buffer(SIZE)
    counted = dict(screens=0, updates=0, marks=0, transforms=0)
    digest, worst, rng = hashlib.sha256(), 0.0, random.Random(1000109)

    def compare(hud, side, places):
        nonlocal worst
        check.same(states[side], arm.read(arm.BASE + 0x200 * side, SIZE), 'marks')
        count = struct.unpack_from('<I', states[side])[0]
        mine = [struct.unpack_from('<4I', states[side], 4 + 16 * i) for i in range(count)]
        panel = o.read32(hud + 0x140 + 4 * side)
        begin, end = o.words(panel + 0x148, 2)
        nodes = o.words(begin, (end - begin) // 4) if end > begin else []
        names = {at: name for name, at in o.textures.items()}
        got = [(*o.words(n + POSITION, 2), o.read32(n + SCALE), PICTURES.index(names[o.read32(n + 0x134)])) for n in nodes]
        if got != mine:
            raise RuntimeError(f'marks of side {side} differ from the original: {got} {mine}')
        check.settle()
        children = o.children(panel)
        if any(n not in children or not o.visible(n) or o.read32(n + SCALE + 4) != bits(1.0) for n in nodes):
            raise RuntimeError('a mark is not shown')
        if places:
            for n, (x, y, scale, _) in zip(nodes, mine):
                cx, cy, sx, sy = o.place(n, hud)
                worst = max(worst, abs(cx - f32(x)), abs(cy - f32(y)), abs(sx - f32(scale)), abs(sy - 1.0))
                counted['transforms'] += 1
        counted['marks'] += count
        digest.update(struct.pack('<2I', side, count) + b''.join(struct.pack('<4I', *m) for m in mine))

    for rounds in range(MAX + 1):
        for trial in range(3):
            o.begin()
            hud = o.screen(99, rounds)
            o.put(SCRATCH + 0x12c, hud)                 # the fight screen of 4a3fe654 holds the HUD at +0x12c
            counted['screens'] += 1
            states = []
            for side in (0, 1):
                arm.fill(arm.BASE + 0x200 * side, SIZE)
                arm.write(arm.BASE + 0x200 * side, bytes(SIZE))
                C.memset(host, 0, SIZE)
                if lib.sf2_fight_marks_init(host, side, rounds, width) or \
                        arm.call('sf2_fight_marks_init', arm.BASE + 0x200 * side, side, rounds, width):
                    raise RuntimeError('init refused')
                states.append(host.raw)
                compare(hud, side, True)
            wins = [0, 0]
            for _ in range(2 * rounds + 3):
                best = rng.randrange(2)
                wins[best] = (wins[best] + 1) if trial < 2 else rng.randrange(-1, rounds + 3)
                for side in (0, 1):
                    o.put(OBJECTS + 0x1000 * side + 0x110, wins[side])
                    host.raw = states[side]
                    lib.sf2_fight_marks_update(host, wins[side])
                    arm.call('sf2_fight_marks_update', arm.BASE + 0x200 * side, wins[side] & 0xffffffff)
                    states[side] = host.raw
                o.run(0x4a3fe654, SCRATCH)
                counted['updates'] += 1
                for side in (0, 1):
                    compare(hud, side, trial == 1)
    if not lib.sf2_fight_marks_init(host, 0, MAX + 1, width) or not arm.call('sf2_fight_marks_init', arm.BASE, 0, MAX + 1, width):
        raise RuntimeError('too many rounds accepted')
    if worst:
        raise RuntimeError(f'places differ from the original transforms by {worst}')
    check.report(digest, ['0x4a4060f4', '0x4a406ad4', '0x4a40309c', '0x4a40193c', '0x4a3fe654', '0x4a401e64', '0x4a19013c', '0x4a02855c'],
                 {'Sf2FightMark': 16, 'Sf2FightMarks': SIZE},
                 [f'At most {MAX} rounds to win', 'The HUD scale height / 768 (0x4a1c7150) and its position (0x4a3fe328) are read from the disassembly',
                  'Pixels are drawn by citro2d, not by the original renderer'],
                 **counted, place_max_difference=worst, pictures={p: sha256((ASSETS / p).read_bytes()) for p in PICTURES})


if __name__ == '__main__':
    main()
